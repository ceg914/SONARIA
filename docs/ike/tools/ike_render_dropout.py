#!/usr/bin/env python3
"""새 엔진을 만들자마자 오프라인 렌더를 반복해 결과가 달라지는지 본다(PE-10). 부하 없을 때와 CPU 부하가 있을 때.

제품 내보내기(sonaria.audio.render)와 같은 호출 순서다: Engine → add_track(offline) → set_events → play → render_chunk.
달라지면 처음 달라지는 시각을 음 시작 기준으로 적는다.
  python docs/ike/tools/ike_render_dropout.py <패치.sfz> [--engine sfizz|liquidsfz] [--keyswitch 36] [--keys 62,71,78,88,93]
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[3] / "build" / "native"


def _busy(stop):
    x = 0
    while not stop.is_set():
        for _ in range(20000):
            x = (x * 1103515245 + 12345) & 0x7FFFFFFF


def _renders(sfz, build, kind, ks, keys, n):
    import numpy as np
    sys.path.insert(0, str(build))
    import sonaria_native as sn
    out, tick, gap = [], 960, 24000
    for _ in range(n):
        e = sn.Engine(48000.0, 512, 960)
        t = e.add_track("p", kind, str(sfz), 0, 0, 64, True)
        ev = [(i * tick, t, "on", 0, k, 100) for i, k in enumerate(keys)] + [(i * tick + 900, t, "off", 0, k, 0) for i, k in enumerate(keys)]
        if ks is not None:
            e.live_note(t, ks, 100, True)
            e.live_note(t, ks, 0, False)
        e.set_events(sorted(ev))
        e.play()
        out.append(np.array(e.render_chunk(gap * (len(keys) + 1), 512)[0]))
        e.shutdown()
    groups = {}
    for x in out:
        groups.setdefault(x.tobytes(), []).append(x)
    ref = max(groups.values(), key=len)[0]
    # 소리를 가장 많이 담은 결과를 기준으로 삼는다(부하가 심하면 잘린 쪽이 다수일 수 있다)
    ref = max((g[0] for g in groups.values()), key=lambda x: float((x ** 2).sum()))
    rms = lambda x: float(20 * np.log10(max(np.sqrt((x ** 2).mean()), 1e-12)))  # noqa: E731
    starts, loss = [], []
    for g in groups.values():
        d = np.nonzero(np.abs(g[0] - ref).max(axis=1))[0]
        if len(d):
            starts.append(round((int(d[0]) % gap) / 48.0, 1))
            loss.append(round(rms(g[0]) - rms(ref), 1))
    return {"renders": n, "different": n - len(groups[ref.tobytes()]), "variants": len(groups),
            "first_difference_ms_after_note": sorted(set(starts)), "level_change_db": sorted(loss)}


def run(sfz, build=BUILD, kind="sfizz", ks=None, keys=(62, 71, 78, 88, 93), n=16) -> dict:
    ctx = mp.get_context("spawn")
    idle = _renders(sfz, build, kind, ks, keys, n)
    stop = ctx.Event()
    procs = [ctx.Process(target=_busy, args=(stop,), daemon=True) for _ in range(2 * (os.cpu_count() or 2))]
    for p in procs:
        p.start()
    try:
        load = _renders(sfz, build, kind, ks, keys, n)
    finally:
        stop.set()
        for p in procs:
            p.join(5)
    return {"engine": kind, "keys": list(keys), "busy_processes": len(procs), "idle": idle, "loaded": load,
            "different_renders": idle["different"] + load["different"]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--engine", default="sfizz")
    ap.add_argument("--keyswitch", type=int)
    ap.add_argument("--keys", default="62,71,78,88,93")
    ap.add_argument("--build", type=Path, default=BUILD)
    a = ap.parse_args()
    r = run(a.patch, a.build, a.engine, a.keyswitch, tuple(int(k) for k in a.keys.split(",")))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(1 if r["different_renders"] else 0)
