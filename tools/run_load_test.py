#!/usr/bin/env python3
"""STEP 12 부하 시험: 48 kHz float32, 활성 악기 32트랙, 동시 발음 256 이상을 유지하며 실시간으로 재생한다.

콜백 시간의 P50·P95·P99·최대와 늦은 콜백, 마감을 넘긴 트랙, CPU, 메모리를 남긴다. 버퍼마다 한 번씩 돈다.
가상 장치(null)의 결과는 실제 장치의 통과로 세지 않는다. 실제 장치는 --device default.

  python tools/run_load_test.py [--minutes 10] [--buffers 256] [--device null] [--out 파일]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools"), str(ROOT / "tests")]
os.environ.setdefault("OMP_NUM_THREADS", "1")

from bench_step1 import current_rss_mb  # noqa: E402
from step2.test_s2_perf import _patches  # noqa: E402

TRACKS, PER_TRACK, BARS = 32, 8, 8


def engine(mod, threads: int):
    """트랙마다 8음을 반복 구간 내내 이어서 누른다. 마디마다 한 음씩 갈아 치워 발음 시작과 끝도 계속 일어난다."""
    patches = _patches(mod)
    e = mod.Engine(48000.0, 4096, 960)
    ids = []
    for i in range(TRACKS):
        eng, path, prog = patches[i % len(patches)]
        ids.append(e.add_track(f"t{i}", eng, path, 0, prog, 256, True, "standard"))
        e.set_track_gain_db(ids[-1], -18.0)
        if i % 4 == 0:
            e.set_track_effect_chain(ids[-1], [(f"r{i}", "builtin.reverb")])
    ev, end = [], 3840 * BARS
    for i, t in enumerate(ids):
        for k in range(PER_TRACK):
            key = 40 + i % 12 + 5 * k
            for b in range(BARS):
                a = b * 3840 + k * 480
                ev += [(a, t, "on", 0, key, 70 + k), (min(end, a + 3800), t, "off", 0, key, 0)]
    e.set_events(ev)
    e.set_loop_ticks(0, end, True)
    if threads > 1:
        e.set_worker_threads(threads)
    return e, patches


def run(mod, minutes: float, block: int, threads: int, device: int) -> dict:
    e, patches = engine(mod, threads)
    if device == -1:
        e.open_device(-1, 48000.0, block, True)
    else:
        e.open_device(device, 48000.0, block, False)
    e.play()
    e.start_device()
    time.sleep(3.0)
    first = e.device_stats(False)           # 횟수는 처음 3초를 빼고 센다. 시간 분포에는 처음 3초도 들어간다
    rss0, cpu0, t0 = current_rss_mb(), time.process_time(), time.monotonic()
    voices, rows = [], []
    while (el := time.monotonic() - t0) < minutes * 60:
        time.sleep(min(1.0, max(0.01, minutes * 60 - el)))
        voices.append(sum(t["active_voices"] for t in e.tracks()))
        if len(voices) % 60 == 0:
            rows.append({"t": round(time.monotonic() - t0), "rss_mb": round(current_rss_mb(), 1), "voices": voices[-1]})
    st = e.device_stats(True)
    calls, late, misses = (st[k] - first[k] for k in ("callbacks", "underflow_flags", "deadline_misses"))
    cpu = (time.process_time() - cpu0) / (time.monotonic() - t0)
    rss1 = current_rss_mb()
    e.set_loop_ticks(0, 0, False)
    e.stop()
    time.sleep(4.0)
    held = e.stats()["held_notes"]
    e.shutdown()
    us = lambda k: round(st[k]) if k in st else None  # noqa: E731
    return {"block": block, "threads": threads, "minutes": minutes, "tracks": TRACKS, "patches": sorted({Path(p).name for _, p, _ in patches}),
            "voices_min": min(voices), "voices_mean": round(sum(voices) / len(voices)), "voices_max": max(voices),
            "callbacks": calls, "late": late, "late_ratio": round(late / max(1, calls), 6),
            "deadline_misses": misses, "budget_us": us("budget_us"), "mean_us": us("mean_callback_us"), "p50_us": us("p50_callback_us"),
            "p95_us": us("p95_callback_us"), "p99_us": us("p99_callback_us"), "max_us": us("max_callback_us"), "cpu_cores": round(cpu, 2),
            "rss_start_mb": round(rss0, 1), "rss_end_mb": round(rss1, 1), "held_after_stop": held, "samples": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10.0)
    ap.add_argument("--buffers", default="256")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--device", default="null", help="null, default 또는 장치 번호")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    from sonaria.engine import native as N

    mod, _ = N.load()
    dev = -1 if a.device == "null" else next(d["index"] for d in mod.list_devices() if d["is_default_output"]) if a.device == "default" else int(a.device)
    rows = [run(mod, a.minutes, int(b), a.threads, dev) for b in a.buffers.split(",")]
    out = {"id": "STEP12-LOAD", "device": a.device, "environment": {"platform": sys.platform, "cpu_count": os.cpu_count()}, "rows": rows,
           "criterion": "실제 장치 10분에서 늦은 콜백 0. 가상 장치의 값은 참고"}
    if a.out:
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in rows:
        print(json.dumps({k: v for k, v in r.items() if k != "samples"}, ensure_ascii=False))
    return 0 if all(r["late"] == 0 for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
