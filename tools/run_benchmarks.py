#!/usr/bin/env python3
"""BENCHMARK 실행기: sonaria_bench를 설정마다 별도 프로세스로 실행하고 결과를 artifacts/step0/results/BENCH.json에 모은다.

  python tools/run_benchmarks.py            # 전체(약 15분)
  python tools/run_benchmarks.py --quick    # 짧게(각 5초)
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

BIN = C.BUILD / ("sonaria_bench.exe" if sys.platform == "win32" else "sonaria_bench")
ASSETS = [str(C.SF2_FLUIDR3), str(C.SF3_MUSESCORE), str(C.SFZ_HARP), str(C.SFZ_FLUTE_KS)]


def run(mode, tracks, block, density, threads, seconds):
    r = subprocess.run([str(BIN), mode, str(tracks), str(block), str(density), str(threads), str(seconds), *ASSETS],
                       capture_output=True, text=True, timeout=1800)
    line = next((l for l in r.stdout.splitlines() if l.startswith("{")), None)
    if not line:
        return {"mode": mode, "tracks": tracks, "block": block, "density": density, "threads": threads,
                "error": (r.stderr or "")[-400:]}
    d = json.loads(line)
    print(json.dumps({k: d[k] for k in ("mode", "tracks", "block", "density", "threads", "mean_us", "p99_us", "max_us",
                                         "over_budget_blocks", "realtime_factor", "max_voices", "max_rss_mb")}), flush=True)
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    sec = 5 if a.quick else 15
    rt_sec = 10 if a.quick else 30
    res = {"series_tracks": [], "series_buffer": [], "series_polyphony": [], "series_realtime_null": []}
    t0 = time.time()
    for tracks in (8, 16, 32, 64):
        for th in (1, 2, 4):
            res["series_tracks"].append(run("offline", tracks, 256, 4, th, sec))
    for block in (64, 128, 256, 512, 1024, 2048):
        for th in (1, 4):
            res["series_buffer"].append(run("offline", 32, block, 2, th, sec))
    for density in (1, 2, 4, 8, 16):
        for th in (1, 4):
            res["series_polyphony"].append(run("offline", 16, 256, density, th, sec))
    for tracks in (8, 16, 32, 64):
        for th in (1, 4):
            res["series_realtime_null"].append(run("null", tracks, 256, 2, th, rt_sec))
    res["series_realtime_null"].append(run("null", 32, 512, 2, 4, rt_sec))
    res["series_realtime_null"].append(run("null", 64, 1024, 2, 4, rt_sec))
    C.record("BENCH", "PASS", {
        "results": res, "wall_seconds": round(time.time() - t0, 1),
        "method": "offline: 블록마다 벽시계 처리 시간(작업 스레드 포함), over_budget = 처리 시간 > 버퍼 길이(실장치였다면 underrun). "
                  "null: 벽시계 구동 가상 장치 + SCHED_FIFO, late_wakeups = 콜백 완료가 다음 마감을 넘김",
        "instrument_mix": "트랙마다 FluidR3 피아노/현/오르간, MuseScore SF3 현, VSCO 하프·플루트(sfizz/liquidsfz) 8종 순환",
        "status_meaning": "PASS = 측정을 수행하고 기록함(성능 합격 판정 아님). 판정은 BENCHMARK_REPORT.md",
        "command": "python tools/run_benchmarks.py"})


if __name__ == "__main__":
    main()
