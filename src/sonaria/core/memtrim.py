"""닫은 프로젝트의 메모리를 운영체제에 돌려주기.

glibc malloc은 작업 스레드마다 따로 아레나를 쓰고, 해제한 메모리를 아레나에 남겨 둔다. 10만 음표 프로젝트를
열고 닫을 때마다 RSS가 약 3 MB씩 늘었는데(S2-09g 첫 실행), 살아 있는 파이썬 객체 수와 pymalloc 아레나 수는
그대로였고 malloc_trim(0) 한 번으로 늘어난 만큼이 돌아왔다. 프로젝트를 닫고 문서를 비운 뒤 한 번 부른다.

- Linux(glibc): malloc_trim(0)
- 그 밖(Windows CRT 힙, macOS): 아무것도 하지 않는다. Windows에서의 RSS 변화는 따로 재야 한다(TECHNICAL_DEBT).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import sys
import time

_trim = None
_checked = False


def _load():
    global _trim, _checked
    if _checked:
        return _trim
    _checked = True
    if sys.platform.startswith("linux"):
        try:
            libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
            fn = libc.malloc_trim
            fn.argtypes = [ctypes.c_size_t]
            fn.restype = ctypes.c_int
            _trim = fn
        except (OSError, AttributeError):  # musl 등 malloc_trim이 없는 libc
            _trim = None
    return _trim


def release_free_memory() -> float:
    """해제된 힙 메모리를 OS에 돌려준다. 걸린 시간(초)을 돌려준다. 지원하지 않는 플랫폼에서는 0."""
    fn = _load()
    if fn is None:
        return 0.0
    t0 = time.perf_counter()
    fn(0)
    return time.perf_counter() - t0
