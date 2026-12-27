"""변경 내역 파일(ai_history/edits.jsonl). 저장할 때 그 저장본에 들어간 편집만 한 줄씩 덧붙인다(TD-14).

저장하지 않고 닫은 편집은 프로젝트에도 없으니 적지 않는다. 내역은 참고용이라 쓰지 못해도 프로젝트 저장은 성공이다.
깨진 줄(쓰다가 중단)은 읽을 때 건너뛰고 다음 줄에 이어 쓴다. 한 줄: {v, at, action, label, params, summary, revision}.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

from ..core.fsutil import atomic_write_bytes

log = logging.getLogger("sonaria.storage")
MAX_BYTES = 4_000_000
KEEP_LINES = 5000


class EditLog:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def flush(self, history, doc_version: int, revision: str) -> int:
        """작업 스레드에서 부를 수 있다. 저장하는 동안 더한 편집은 다음 저장 때 적는다."""
        with self._lock:
            es = [e for e in list(history.entries) if e.seq > history.logged_seq and e.doc_version <= doc_version]
            if not es:
                return 0
            try:
                lines = b"".join(json.dumps({"v": 1, "at": round(e.at, 3), "action": e.action, "label": e.label_key, "params": e.label_params, "summary": e.summary,
                                             "revision": revision}, ensure_ascii=False, default=str).encode("utf-8") + b"\n" for e in es)
                self.path.parent.mkdir(exist_ok=True)
                with open(self.path, "ab+") as f:
                    if f.tell():
                        f.seek(-1, os.SEEK_END)
                        if f.read(1) != b"\n":
                            f.write(b"\n")
                    f.write(lines)
                    f.flush()
                    os.fsync(f.fileno())
                    size = f.tell()
                history.logged_seq = es[-1].seq
                if size > MAX_BYTES:
                    keep = self.path.read_bytes().splitlines(keepends=True)[-KEEP_LINES:]
                    while sum(map(len, keep)) > MAX_BYTES // 2 and len(keep) > 1:
                        keep = keep[len(keep) // 2:]
                    atomic_write_bytes(self.path, b"".join(keep))
            except (OSError, ValueError) as e:
                log.warning("변경 내역을 적지 못함(%s)", type(e).__name__)
                return 0
            return len(es)

    def read(self, limit: int = 1000) -> list[dict]:
        try:
            raw = self.path.read_bytes().splitlines()[-KEEP_LINES:]
        except OSError:
            return []
        out = []
        for line in raw:
            try:
                d = json.loads(line)
                if isinstance(d, dict) and isinstance(d["label"], str) and isinstance(d["at"], (int, float)) and isinstance(d.get("params"), dict) \
                        and isinstance(d.get("summary"), dict) and d["action"] in ("do", "undo", "redo", "restore"):
                    out.append(d)
            except (ValueError, KeyError, RecursionError):
                continue
        return out[-limit:]
