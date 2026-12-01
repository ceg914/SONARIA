#!/usr/bin/env python3
"""S1-07 대형 데이터 벤치마크(음표 100,000개). 각 항목 3회 측정의 중앙값을 JSON 한 줄로 출력한다.

  python tools/bench_step1.py [--notes 100000] [--repeat 3]
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sonaria.commands.base import CommandHistory  # noqa: E402
from sonaria.commands.edits import MoveNotes  # noqa: E402
from sonaria.model.factory import large_project  # noqa: E402
from sonaria.storage.session import ProjectSession  # noqa: E402


class _PMC:  # Windows PROCESS_MEMORY_COUNTERS(필요할 때 만든다)
    cls = None


def _win_counters():
    import ctypes
    from ctypes import wintypes

    if _PMC.cls is None:
        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        _PMC.cls = PMC
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    fn = k32.K32GetProcessMemoryInfo  # psapi의 GetProcessMemoryInfo와 같은 함수(Windows 7 이후 kernel32에 있음)
    fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC.cls), wintypes.DWORD]
    fn.restype = wintypes.BOOL
    pmc = _PMC.cls()
    pmc.cb = ctypes.sizeof(_PMC.cls)
    if not fn(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
        raise OSError(ctypes.get_last_error(), "K32GetProcessMemoryInfo 실패")
    return pmc


def peak_rss_mb() -> float:
    if os.name == "nt":
        return _win_counters().PeakWorkingSetSize / 1e6
    # ru_maxrss는 exec 전(부모 프로세스에서 fork한 상태)의 최대값을 이어받으므로 쓰지 않는다.
    # /proc/self/status의 VmHWM은 exec 뒤 이 프로세스 메모리의 최대값이다.
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024.0
    raise OSError("VmHWM을 읽지 못함")


def current_rss_mb() -> float:
    if os.name == "nt":
        return _win_counters().WorkingSetSize / 1e6
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024.0
    raise OSError("VmRSS를 읽지 못함")


def timed(fn):
    t0 = time.perf_counter()
    r = fn()
    return time.perf_counter() - t0, r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--notes", type=int, default=100_000)
    ap.add_argument("--repeat", type=int, default=3)
    a = ap.parse_args()
    rss0 = current_rss_mb()  # 시작 시점 사용량(모듈을 불러온 뒤)
    runs: dict[str, list[float]] = {k: [] for k in ("build", "save", "open", "move_apply", "move_undo", "move_redo",
                                                    "single_1000", "undo_1000", "snapshot")}
    hash_ok = []
    with tempfile.TemporaryDirectory(prefix="sonaria-bench-") as tmp:
        for rep in range(a.repeat):
            t, doc = timed(lambda: large_project(a.notes))
            runs["build"].append(t)
            s = ProjectSession.create(Path(tmp) / f"r{rep}", f"대형 {rep}", doc=doc)
            t, _ = timed(lambda: s.save("bench"))
            runs["save"].append(t)
            s.close()
            t, r = timed(lambda: ProjectSession.open(s.root, verify_resources=False))
            runs["open"].append(t)
            s2 = r.session
            d = s2.doc
            h: CommandHistory = s2.history
            ids = list(d.notes)
            # 전체 이동: 클립 안에 머무르도록 +0 tick, 음높이 +1
            t, _ = timed(lambda: h.execute(MoveNotes(ids, 0, 1)))
            runs["move_apply"].append(t)
            t, _ = timed(h.undo)
            runs["move_undo"].append(t)
            t, _ = timed(h.redo)
            runs["move_redo"].append(t)
            h.undo()
            start_hash = d.state_hash()
            sample = ids[:1000]
            t, _ = timed(lambda: [h.execute(MoveNotes([i], 0, 1)) for i in sample])
            runs["single_1000"].append(t)
            t, _ = timed(lambda: [h.undo() for _ in sample])
            runs["undo_1000"].append(t)
            hash_ok.append(d.state_hash() == start_hash)
            t, _ = timed(d.snapshot)
            runs["snapshot"].append(t)
            s2.close()
    med = {k: round(statistics.median(v), 4) for k, v in runs.items()}
    out = {"notes": a.notes, "repeat": a.repeat, "median_s": med, "all_s": {k: [round(x, 4) for x in v] for k, v in runs.items()},
           "undo_hash_equal": all(hash_ok), "rss_start_mb": round(rss0, 1), "rss_peak_mb": round(peak_rss_mb(), 1)}
    out["rss_increase_mb"] = round(out["rss_peak_mb"] - out["rss_start_mb"], 1)
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
