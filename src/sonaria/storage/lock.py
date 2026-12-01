"""프로젝트 잠금. 같은 프로젝트를 두 프로세스가 동시에 열지 못하게 한다.

- 잠금 파일 `.sonaria.lock`에 경로·호스트·PID·세션을 적는다.
- 같은 경로·같은 컴퓨터·살아 있는 PID → 거부. 죽은 PID → 비정상 종료로 보고 인수(복구 확인 대상).
- 잠금에 적힌 경로가 지금 경로와 다르면 복사·이동된 프로젝트다 → 잠금을 무시하고 새로 잡는다(사본 열기를 막지 않음).
- 다른 컴퓨터의 잠금(네트워크 드라이브) → 거부. 사용자가 확인하면 force로 인수할 수 있다.
"""
from __future__ import annotations

import json
import os
import socket
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from ..core.errors import ProjectLocked
from ..core.fsutil import atomic_write_bytes, dump_json

LOCK_NAME = ".sonaria.lock"


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5  # 접근 거부 = 프로세스는 있음
        try:
            code = wintypes.DWORD()
            if k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return code.value == 259  # STILL_ACTIVE
            return True
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


@dataclass
class LockResult:
    info: dict
    stale_taken_over: bool = False   # 죽은 PID의 잠금을 인수(비정상 종료 흔적)
    copied_lock_ignored: bool = False  # 다른 경로의 잠금(복사·이동된 프로젝트)
    previous: dict | None = None


class ProjectLock:
    def __init__(self, project_dir: Path, session: str | None = None):
        self.dir = Path(project_dir).resolve()
        self.path = self.dir / LOCK_NAME
        self.session = session or uuid.uuid4().hex
        self.held = False

    def _info(self) -> dict:
        return {"pid": os.getpid(), "host": socket.gethostname(), "path": str(self.dir), "session": self.session,
                "started_at": time.time()}

    def read(self) -> dict | None:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return {}  # 읽을 수 없는 잠금 = 오래된 것으로 본다

    def acquire(self, force: bool = False) -> LockResult:
        info = self._info()
        data = dump_json(info)
        res = LockResult(info=info)
        try:  # 잠금이 없으면 배타 생성(두 프로세스가 동시에 만들 때의 경쟁 방지)
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            self.held = True
            return res
        except FileExistsError:
            pass
        cur = self.read()
        res.previous = cur
        if cur and cur.get("session") == self.session:
            self.held = True
            return res
        if cur and cur.get("path") and cur.get("path") != str(self.dir):
            res.copied_lock_ignored = True
        elif cur:
            same_host = cur.get("host") == info["host"]
            if same_host and pid_alive(int(cur.get("pid", -1))) and int(cur.get("pid", -1)) != os.getpid():
                raise ProjectLocked("error.lock.same_host", pid=cur.get("pid"))
            if not same_host and not force:
                raise ProjectLocked("error.lock.other_host", host=cur.get("host"))
            res.stale_taken_over = True
        else:
            res.stale_taken_over = True
        atomic_write_bytes(self.path, data)
        self.held = True
        return res

    def release(self) -> None:
        if not self.held:
            return
        cur = self.read()
        if cur and cur.get("session") == self.session:
            try:
                self.path.unlink()
            except OSError:
                pass
        self.held = False
