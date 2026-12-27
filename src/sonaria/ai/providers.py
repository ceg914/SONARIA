"""공급자 어댑터: 요청 만들기, 응답과 스트림을 공통 형식으로 바꾸기, 모델 목록. 네트워크는 transport.py가 맡는다.

공식 문서와 대조한 형식(2026-12-27, 해시는 docs/step7_evidence/api_docs_sha256.txt):
- OpenAI Responses: POST /v1/responses, text.format(json_schema, strict), store=false. 이벤트 response.output_text.delta,
  response.completed / incomplete / failed, error. 거부는 content[].type="refusal"
- Anthropic Messages: POST /v1/messages, anthropic-version 2026-10-21(temperature 등은 없어짐), output_config.format.
  이벤트 message_start / content_block_* / message_delta / message_stop, error. 거부는 stop_reason="refusal"
- Gemini Interactions: POST /v1beta/interactions, response_format(type=text, mime_type, schema), store=false.
  이벤트 step.start / step.delta / step.stop / interaction.completed, error. 상태가 completed가 아니면 쓰지 않는다
실제 호출은 하지 않았다(TD-07).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ..core.errors import SonariaError
from .schema import provider_schema

PROVIDERS = ("openai", "anthropic", "gemini")
LABELS = {"openai": "OpenAI", "anthropic": "Anthropic", "gemini": "Gemini"}
ENDPOINTS = {"openai": "https://api.openai.com", "anthropic": "https://api.anthropic.com", "gemini": "https://generativelanguage.googleapis.com"}
MAX_OUTPUT_TOKENS = 16000
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\-/]{0,127}$")


@dataclass(frozen=True)
class HttpRequest:
    method: str
    path: str
    headers: dict[str, str] = field(repr=False)     # 키가 들어 있어 repr에 내지 않는다
    body: bytes = b""


@dataclass
class Reply:
    text: str = ""
    stop: str = ""                                  # 공급자가 준 종료 이유
    complete: bool = False                          # 정상으로 끝난 응답인가
    refusal: str | None = None
    usage: dict[str, int] = field(default_factory=dict)


def _headers(provider: str, key: str) -> dict[str, str]:
    h = {"Accept": "text/event-stream, application/json", "User-Agent": "SONARIA"}
    if provider == "openai":
        h["Authorization"] = f"Bearer {key}"
    elif provider == "anthropic":
        h |= {"x-api-key": key, "anthropic-version": "2026-10-21"}
    else:
        h |= {"x-goog-api-key": key, "Api-Revision": "2026-05-20"}
    return h


def build_request(provider: str, model: str, key: str, system: str, user: str, mode: str) -> HttpRequest:
    """교사는 글만 받는다(스키마 없음). 나머지 역할은 구조화 응답을 요구한다."""
    if provider not in PROVIDERS:
        raise SonariaError("error.ai.provider")
    if not _MODEL.match(model or ""):
        raise SonariaError("error.ai.model")
    schema = None if mode == "teacher" else provider_schema(provider, mode)
    if provider == "openai":
        body = {"model": model, "instructions": system, "input": user, "stream": True, "store": False, "max_output_tokens": MAX_OUTPUT_TOKENS}
        if schema:
            body["text"] = {"format": {"type": "json_schema", "name": "sonaria_suggestion", "strict": True, "schema": schema}}
        path = "/v1/responses"
    elif provider == "anthropic":
        body = {"model": model, "max_tokens": MAX_OUTPUT_TOKENS, "system": system, "stream": True, "messages": [{"role": "user", "content": user}]}
        if schema:
            body["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
        path = "/v1/messages"
    else:
        body = {"model": model, "system_instruction": system, "input": user, "stream": True, "store": False,
                "generation_config": {"max_output_tokens": MAX_OUTPUT_TOKENS}}
        if schema:
            body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
        path = "/v1beta/interactions"
    return HttpRequest("POST", path, {**_headers(provider, key), "Content-Type": "application/json"},
                       json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def models_request(provider: str, key: str) -> HttpRequest:
    return HttpRequest("GET", {"openai": "/v1/models", "anthropic": "/v1/models?limit=100", "gemini": "/v1beta/models?pageSize=200"}[provider],
                       _headers(provider, key))


def parse_models(provider: str, raw: dict) -> list[dict]:
    """[{id, structured}]. structured는 문서가 기능 정보를 주는 Anthropic에서만 True/False이고 나머지는 None(모름)이다."""
    rows = raw.get("models" if provider == "gemini" else "data") if isinstance(raw, dict) else None
    if not isinstance(rows, list):
        raise SonariaError("error.ai.format")
    out = []
    for r in rows[:1000]:
        if not isinstance(r, dict):
            continue
        mid = str(r.get("name" if provider == "gemini" else "id") or "").removeprefix("models/")
        if not _MODEL.match(mid):
            continue
        cap = r.get("capabilities")
        so = cap.get("structured_outputs") if isinstance(cap, dict) else None
        out.append({"id": mid, "structured": so.get("supported") if isinstance(so, dict) and isinstance(so.get("supported"), bool) else None})
    return sorted(out, key=lambda m: m["id"])


def _usage(u, i: str, o: str) -> dict[str, int]:
    u = u if isinstance(u, dict) else {}
    return {k: u[s] for k, s in (("input", i), ("output", o)) if type(u.get(s)) is int and u[s] >= 0}


class StreamReader:
    """SSE 이벤트를 모아 Reply로 만든다. 끝났다는 이벤트를 받기 전의 글은 화면 표시용일 뿐 편집으로 쓰지 않는다."""

    def __init__(self, provider: str):
        self.provider, self.reply, self.error = provider, Reply(), None
        self._text: list[str] = []
        self._refusal: list[str] = []
        self._size = 0

    def feed(self, ev: dict) -> str:
        """새로 온 글(없으면 빈 문자열)."""
        try:
            new = getattr(self, "_" + self.provider)(ev) or ""
        except (KeyError, TypeError, AttributeError, IndexError):
            raise SonariaError("error.ai.format") from None
        if not isinstance(new, str):
            raise SonariaError("error.ai.format")
        self._text.append(new)
        return new

    def finish(self) -> Reply:
        if self.error is not None:
            raise SonariaError("error.ai.server", kind=self.error)
        r = self.reply
        if not r.stop:
            raise SonariaError("error.ai.interrupted")           # 끝났다는 이벤트 없이 연결이 끊겼다
        r.text = "".join(self._text)
        if self._refusal or r.refusal is not None:
            r.refusal = ("".join(self._refusal) or r.refusal or r.text)[:2000]
        return r

    def _fail(self, e) -> None:
        code = (e.get("type") or e.get("code")) if isinstance(e, dict) else None
        self.error = re.sub(r"[^A-Za-z0-9_.\-]", "", str(code or "error"))[:60]   # 서버가 준 문장은 옮기지 않는다

    def _openai(self, ev):
        t = ev.get("type", "")
        if t == "response.output_text.delta":
            return ev["delta"]
        if t == "response.refusal.delta":
            self._refusal.append(str(ev["delta"]))
        elif t in ("response.completed", "response.incomplete", "response.failed"):
            resp = ev["response"]
            if t == "response.failed":
                self._fail(resp.get("error"))
            for item in resp.get("output") or []:
                if item.get("type") not in ("message", "reasoning"):
                    raise KeyError("허용하지 않은 출력")                 # 도구를 준 적이 없으니 함수 호출이 오면 안 된다
                for c in item.get("content") or []:
                    if c.get("type") == "refusal":
                        self.reply.refusal = str(c.get("refusal", ""))
            self.reply.stop = str((resp.get("incomplete_details") or {}).get("reason") or resp["status"])
            self.reply.complete = t == "response.completed" and resp["status"] == "completed"
            self.reply.usage = _usage(resp.get("usage"), "input_tokens", "output_tokens")
        elif t == "error":
            self._fail(ev.get("error") if isinstance(ev.get("error"), dict) else {"code": ev.get("code")})
        return ""

    def _anthropic(self, ev):
        t = ev.get("type", "")
        if t == "message_start":
            self.reply.usage = _usage(ev["message"].get("usage"), "input_tokens", "output_tokens")
        elif t == "content_block_start":
            if ev["content_block"]["type"] not in ("text", "thinking", "redacted_thinking"):
                raise KeyError("허용하지 않은 블록")
        elif t == "content_block_delta":
            if ev["delta"]["type"] == "text_delta":
                return ev["delta"]["text"]
        elif t == "message_delta":
            self._stop = ev["delta"].get("stop_reason") or getattr(self, "_stop", "")
            self.reply.usage |= _usage(ev.get("usage"), "input_tokens", "output_tokens")
        elif t == "message_stop":
            self.reply.stop = str(getattr(self, "_stop", "") or "unknown")
            self.reply.complete = self.reply.stop == "end_turn"
            if self.reply.stop == "refusal":
                self.reply.refusal = ""
        elif t == "error":
            self._fail(ev.get("error"))
        return ""

    def _gemini(self, ev):
        t = ev.get("event_type", "")
        if t == "step.start":
            if ev["step"]["type"] not in ("model_output", "thought", "user_input"):
                raise KeyError("허용하지 않은 단계")
            self._steps = getattr(self, "_steps", {}) | {ev["index"]: ev["step"]["type"]}
        elif t == "step.delta":
            d = ev["delta"]
            if d.get("type") == "text" and getattr(self, "_steps", {}).get(ev["index"]) == "model_output":
                return d["text"]
        elif t == "interaction.completed":
            i = ev["interaction"]
            self.reply.stop = str(i["status"])
            self.reply.complete = i["status"] == "completed"
            self.reply.usage = _usage(i.get("usage"), "total_input_tokens", "total_output_tokens")
            if i["status"] == "failed":
                self._fail(i.get("error"))
        elif t == "error":
            self._fail(ev.get("error"))
        return ""
