"""팩 내려받기. HTTPS만 쓰고, 끊기거나 취소하면 받은 만큼 남겨 두었다가 이어받는다.

받은 파일은 SHA-256이 맞을 때만 완성 이름을 얻는다. 이어받기는 서버가 준 ETag나 Last-Modified가 그대로일 때만 한다.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from ..core.fsutil import atomic_write_json
from .index import LibraryError

MAX_BYTES = 1 << 36
_CHUNK = 1 << 18


class DownloadError(LibraryError):
    pass


def check_url(url: str) -> str:
    url = url.strip()
    try:
        u = urlsplit(url)
        ok = u.scheme == "https" and bool(u.hostname) and not u.username and not u.password and not re.search(r"[\s\x00-\x1f]", url)
        u.port
    except ValueError:
        ok = False
    if not ok:
        raise DownloadError("library.download.error.url")
    return url


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)                               # http로 돌려보내면 여기서 멈춘다
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _hash_into(h, path: Path, token) -> None:
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            if token is not None:
                token.check()
            h.update(b)


def download(url: str, sha256: str, folder: Path, token=None, progress=None, context=None, timeout: float = 30.0) -> Path:
    """받은 파일의 경로. 이미 받아 둔 파일의 해시가 맞으면 다시 받지 않는다. 취소는 token.check()의 예외로 나온다."""
    url, sha256 = check_url(url), sha256.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise DownloadError("library.download.error.sha256")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    final, part, info = (folder / f"{sha256}{e}" for e in (".zip", ".part", ".json"))
    if final.is_file():
        h = hashlib.sha256()
        _hash_into(h, final, token)
        if h.hexdigest() == sha256:
            return final
        final.unlink()

    tag, have, h = "", 0, hashlib.sha256()
    try:
        old = json.loads(info.read_text(encoding="utf-8"))
        if old["url"] == url and old["tag"] and part.is_file():
            tag, have = str(old["tag"]), part.stat().st_size
            _hash_into(h, part, token)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    req = urllib.request.Request(url, headers={"User-Agent": "SONARIA", "Accept-Encoding": "identity"})
    if have:
        req.add_header("Range", f"bytes={have}-")
        req.add_header("If-Range", tag)
    opener = urllib.request.build_opener(_HttpsOnly, urllib.request.HTTPSHandler(context=context))
    try:
        with opener.open(req, timeout=timeout) as r:
            m = re.fullmatch(r"bytes (\d+)-\d+/(\d+)", r.headers.get("Content-Range", "")) if r.status == 206 else None
            if have and not (m and int(m[1]) == have):
                if r.status == 206:
                    raise DownloadError("library.download.error.server", detail="Content-Range")
                have, h = 0, hashlib.sha256()           # 서버의 파일이 바뀌었거나 이어받기를 모르는 서버. 처음부터 받는다
            n = r.headers.get("Content-Length", "")
            total = int(m[2]) if m else int(n) if n.isdigit() else 0
            if total > MAX_BYTES:
                raise DownloadError("library.download.error.too_big")
            etag = r.headers.get("ETag", "")
            tag = etag if etag and not etag.startswith("W/") else r.headers.get("Last-Modified", "")
            atomic_write_json(info, {"url": url, "tag": tag})
            with open(part, "ab" if have else "wb") as f:
                while b := r.read(_CHUNK):
                    f.write(b)
                    h.update(b)
                    have += len(b)
                    if have > MAX_BYTES:
                        raise DownloadError("library.download.error.too_big")
                    if token is not None:
                        token.check()
                    if progress is not None and total:
                        progress(min(1.0, have / total))
                f.flush()
                os.fsync(f.fileno())
            if total and have < total:                  # http.client는 짧게 끝난 응답을 예외 없이 끝내기도 한다
                raise DownloadError("library.download.error.interrupted")
    except urllib.error.HTTPError as e:
        if e.code == 416:                               # 받아 둔 조각이 서버의 파일보다 길거나 같다
            if h.hexdigest() != sha256:
                part.unlink(missing_ok=True)
                raise DownloadError("library.download.error.interrupted") from e
        else:
            raise DownloadError("library.download.error.server", detail=str(e.code)) from e
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
        if isinstance(e, OSError) and not isinstance(e, urllib.error.URLError) and e.errno == 28:
            raise
        why = getattr(e, "reason", e)
        raise DownloadError("library.download.error.interrupted" if have else "library.download.error.connect",
                            detail=type(why).__name__) from e
    if h.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        info.unlink(missing_ok=True)
        raise DownloadError("library.download.error.hash")
    os.replace(part, final)
    info.unlink(missing_ok=True)
    return final
