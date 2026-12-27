"""HTTPS 전송: 주소 고정, 시간 제한, 취소, 제한된 재시도, SSE 읽기. 요청·응답 본문과 머리글은 로그에 남기지 않는다.

- 리다이렉트를 따라가지 않는다(키가 다른 서버로 가지 않게). https가 아니면 이 컴퓨터(127.0.0.1)로만 보낸다.
- 재시도는 서버가 일을 시작하지 않았다고 볼 수 있을 때만 한다: 연결 자체가 안 됐거나 408·429·5xx를 받은 때.
  요청을 보낸 뒤 연결이 끊겼으면 다시 보내지 않는다(요금이 두 번 나올 수 있다).
"""
from __future__ import annotations

import http.client
import json
import logging
import os
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from ..core.errors import SonariaError
from ..core.tasks import CancelToken
from .providers import HttpRequest, Reply, StreamReader, parse_models
from .schema import MAX_RESPONSE_BYTES

log = logging.getLogger("sonaria.ai")
RETRY = {408, 429, 500, 502, 503, 504, 529}
NO_RETRY_CODES = {"credit_balance_exhausted", "organization_spend_limit_exceeded", "project_spend_limit_exceeded",
                  "api_key_spend_limit_exceeded", "organization_usage_limit_exceeded", "insufficient_quota"}


@dataclass(frozen=True)
class Limits:
    connect_s: float = 10.0
    idle_s: float = 90.0      # 이벤트 사이에 기다리는 시간. ping 간격이 30초까지 벌어질 수 있다
    total_s: float = 300.0
    retries: int = 2
    backoff_s: float = 0.5
    max_wait_s: float = 20.0  # 서버가 이보다 오래 기다리라고 하면 재시도하지 않고 알린다


class _Guard:
    """막힌 읽기를 취소·전체 시간 제한에서 풀어 준다. 소켓을 끊는 것 말고는 읽는 스레드를 깨울 방법이 없다."""

    def __init__(self, sock, token: CancelToken, deadline: float):
        self.why = ""
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, args=(sock, token, deadline), name="sonaria-ai-guard", daemon=True)
        self._t.start()

    def _run(self, sock, token, deadline):
        while not self._stop.wait(0.05):
            if token.cancelled or time.monotonic() > deadline:
                self.why = "cancel" if token.cancelled else "timeout"
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                    if os.name == "nt":                      # Windows에서는 shutdown만으로 기다리던 select가 깨지 않는다(CI에서 약 5초)
                        socket.close(sock.detach())
                except OSError:
                    pass
                return

    def close(self):
        self._stop.set()
        self._t.join()


def _connect(base: str, limits: Limits, left: float):
    u = urlsplit(base)
    timeout = max(0.05, min(limits.connect_s, left))
    if u.scheme == "https":
        c = http.client.HTTPSConnection(u.hostname, u.port, timeout=timeout, context=ssl.create_default_context())
    elif u.scheme == "http" and u.hostname in ("127.0.0.1", "::1", "localhost"):
        c = http.client.HTTPConnection(u.hostname, u.port, timeout=timeout)
    else:
        raise SonariaError("error.ai.insecure")
    c.connect()
    c.sock.settimeout(limits.idle_s)
    return c


def _error_code(raw: bytes) -> str:
    try:
        e = json.loads(raw)["error"]
        return str(e.get("code") or e.get("type") or e.get("status") or "")
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return ""


def _status_error(status: int) -> SonariaError:
    key = {401: "error.ai.auth", 403: "error.ai.denied", 404: "error.ai.not_found", 413: "error.ai.too_long", 429: "error.ai.busy"}.get(status)
    if key is None:
        key = "error.ai.redirect" if 300 <= status < 400 else "error.ai.unavailable" if status >= 500 or status == 408 else "error.ai.bad_request"
    return SonariaError(key, status=status)


def _events(resp):
    """SSE의 data를 JSON으로. 크기를 세어 끝없는 응답을 막는다."""
    size, data = 0, []
    while True:
        line = resp.readline(MAX_RESPONSE_BYTES + 1)
        size += len(line)
        if size > 8 * MAX_RESPONSE_BYTES or len(line) > MAX_RESPONSE_BYTES:
            raise SonariaError("error.ai.too_large", limit=MAX_RESPONSE_BYTES)
        s = line.rstrip(b"\r\n")
        if s.startswith(b"data:"):
            data.append(s[5:].removeprefix(b" "))
        elif not s and data:
            raw, data = b"\n".join(data), []
            if raw != b"[DONE]":
                try:
                    ev = json.loads(raw)
                except (ValueError, RecursionError):
                    raise SonariaError("error.ai.format") from None
                if not isinstance(ev, dict):
                    raise SonariaError("error.ai.format")
                yield ev
        if not line:
            return


def _call(base: str, req: HttpRequest, token: CancelToken, limits: Limits, read):
    deadline = time.monotonic() + limits.total_s
    for attempt in range(limits.retries + 1):
        token.check()
        wait = min(limits.backoff_s * 2 ** attempt, 8.0)
        conn = guard = None
        try:
            try:
                conn = _connect(base, limits, deadline - time.monotonic())
            except ssl.SSLCertVerificationError:
                raise SonariaError("error.ai.certificate") from None
            except OSError as e:
                token.check()
                err = SonariaError("error.ai.offline")
                log.info("AI 서버에 연결하지 못함(%s), 시도 %d", type(e).__name__, attempt + 1)
            else:
                guard = _Guard(conn.sock, token, deadline)
                try:
                    conn.request(req.method, req.path, body=req.body or None, headers=req.headers)
                    resp = conn.getresponse()
                    log.info("AI 응답 상태 %d, 시도 %d", resp.status, attempt + 1)
                    if resp.status == 200:
                        return read(resp)
                    code = _error_code(resp.read(65536))
                    err = _status_error(resp.status)
                    if code in NO_RETRY_CODES:
                        raise SonariaError("error.ai.spend_limit")
                    if resp.status not in RETRY or resp.getheader("x-should-retry") == "false":
                        raise err
                    try:
                        wait = max(wait, float(resp.getheader("retry-after") or 0))
                    except ValueError:
                        pass
                except (OSError, http.client.HTTPException, ValueError) as e:
                    token.check()
                    if guard.why == "timeout" or isinstance(e, TimeoutError):
                        raise SonariaError("error.ai.timeout") from None
                    raise SonariaError("error.ai.interrupted") from None
                except SonariaError:
                    token.check()                     # 취소하느라 끊긴 것을 서버 오류로 알리지 않는다
                    if guard.why == "timeout":
                        raise SonariaError("error.ai.timeout") from None
                    raise
        finally:
            if guard is not None:
                guard.close()
            if conn is not None:
                conn.close()
        if attempt == limits.retries or wait > limits.max_wait_s or time.monotonic() + wait > deadline:
            raise err
        until = time.monotonic() + wait
        while time.monotonic() < until:
            token.check()
            time.sleep(0.02)
    raise AssertionError


def stream(base: str, provider: str, req: HttpRequest, token: CancelToken, on_text=lambda s: None, limits: Limits = Limits()) -> Reply:
    def read(resp):
        r, size = StreamReader(provider), 0
        for ev in _events(resp):
            token.check()
            new = r.feed(ev)
            size += len(new.encode("utf-8", "surrogatepass"))
            if size > MAX_RESPONSE_BYTES:
                raise SonariaError("error.ai.too_large", limit=MAX_RESPONSE_BYTES)
            if new:
                on_text(new)
            if r.reply.stop or r.error:
                break
        return r.finish()
    return _call(base, req, token, limits, read)


def fetch_models(base: str, provider: str, req: HttpRequest, token: CancelToken, limits: Limits = Limits(total_s=30.0)) -> list[dict]:
    def read(resp):
        raw = resp.read(MAX_RESPONSE_BYTES * 4 + 1)
        if len(raw) > MAX_RESPONSE_BYTES * 4:
            raise SonariaError("error.ai.too_large", limit=MAX_RESPONSE_BYTES * 4)
        try:
            return parse_models(provider, json.loads(raw))
        except (ValueError, RecursionError):
            raise SonariaError("error.ai.format") from None
    return _call(base, req, token, limits, read)
