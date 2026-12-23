#!/usr/bin/env python3
"""새 엔진을 만들자마자 오프라인 렌더를 반복해 결과가 달라지는지 본다(PE-10). 부하 없을 때와 CPU 부하가 있을 때.

제품 내보내기(sonaria.audio.render)와 같은 호출 순서다: Engine → add_track(offline) → set_events → play → render_chunk.
달라지면 처음 달라지는 시각을 음 시작 기준으로 적는다.
  python docs/ike/tools/ike_render_dropout.py <패치.sfz> [--engine sfizz|liquidsfz] [--keyswitch 36] [--keys 62,71,78,88,93]
  python docs/ike/tools/ike_render_dropout.py <패치.sfz> --product    # 제품의 render_project로 WAV를 내보내 비교(소스는 읽기만)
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


def _renders(sfz, build, kind, ks, keys, n, keep=None):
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
        if keep is not None:
            keep.append((out[-1], e.tracks()[0].get("sample_failures")))
        e.shutdown()
    groups = {}
    for x in out:
        groups.setdefault(x.tobytes(), []).append(x)
    # 소리를 가장 많이 담은 결과를 기준으로 삼는다(부하가 심하면 잘린 쪽이 다수일 수 있다)
    ref = max((g[0] for g in groups.values()), key=lambda x: float((x ** 2).sum()))
    rms = lambda x: float(20 * np.log10(max(np.sqrt((x ** 2).mean()), 1e-12)))  # noqa: E731
    starts, loss, tail = [], [], []
    for g in groups.values():
        d = np.nonzero(np.abs(g[0] - ref).max(axis=1))[0]
        if len(d):
            starts.append(round((int(d[0]) % gap) / 48.0, 1))
            loss.append(round(rms(g[0]) - rms(ref), 1))
        for i in range(len(keys)):  # 음마다 0.3~0.45초 구간(아직 누르고 있는 때)이 기준보다 얼마나 작은가
            a, b = (x[i * gap + 14400: i * gap + 21600] for x in (g[0], ref))
            if not np.array_equal(a, b):
                tail.append(round(rms(a) - rms(b), 1))
    return {"renders": n, "different": n - len(groups[ref.tobytes()]), "variants": len(groups),
            "first_difference_ms_after_note": sorted(set(starts)), "level_change_db": sorted(loss),
            "held_note_level_change_db": [min(tail), max(tail)] if tail else []}


def _exports(sfz, build, n):
    import hashlib
    import tempfile

    import numpy as np
    import soundfile as sf
    repo = Path(__file__).resolve().parents[3]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path[:0] = [str(repo / "src"), str(build), str(repo)]
    import sonaria_native as native
    from sonaria.audio.render import RenderSettings, render_project
    from tests.step2.test_s2_render import _project
    src, res, status = _project({"a": ("sfizz", str(sfz))}, bars=2).snapshot(), {}, set()
    for _ in range(n):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "o.wav"
            status.add(render_project(native, src, None, RenderSettings(path=f)).status)
            x, _ = sf.read(f)
            res.setdefault(hashlib.sha256(x.tobytes()).hexdigest(), []).append(round(float(20 * np.log10(np.sqrt((x ** 2).mean()))), 2))
    loud = max(res.values(), key=lambda v: v[0])
    return {"exports": n, "status": sorted(status), "different": n - len(loud), "variants": len(res), "rms_db": sorted(v[0] for v in res.values())}


def _with_load(fn):
    ctx = mp.get_context("spawn")
    stop = ctx.Event()
    procs = [ctx.Process(target=_busy, args=(stop,), daemon=True) for _ in range(2 * (os.cpu_count() or 2))]
    for p in procs:
        p.start()
    try:
        return fn(), len(procs)
    finally:
        stop.set()
        for p in procs:
            p.join(5)


def run_product(sfz, build=BUILD, n=12) -> dict:
    idle = _exports(sfz, build, n)
    load, k = _with_load(lambda: _exports(sfz, build, n))
    return {"function": "sonaria.audio.render.render_project", "busy_processes": k, "idle": idle, "loaded": load, "different_renders": idle["different"] + load["different"]}


def run(sfz, build=BUILD, kind="sfizz", ks=None, keys=(62, 71, 78, 88, 93), n=16, truth=False) -> dict:
    """truth: 샘플을 전부 메모리에 올린 렌더와도 비교한다(음원 기준 2판 PE-10). 모두 똑같이 잘린 경우까지 드러난다."""
    keep = [] if truth else None
    idle = _renders(sfz, build, kind, ks, keys, n, keep)
    load, k = _with_load(lambda: _renders(sfz, build, kind, ks, keys, n, keep))
    r = {"engine": kind, "keys": list(keys), "busy_processes": k, "idle": idle, "loaded": load,
         "different_renders": idle["different"] + load["different"]}
    if truth:
        import tempfile

        import numpy as np
        from ike_export_matrix import ram_copy
        ref = []
        with tempfile.TemporaryDirectory() as d:
            _renders(ram_copy(Path(sfz), Path(d)), build, kind, ks, keys, 1, ref)
        r["different_from_ram_render"] = sum(not np.array_equal(x, ref[0][0]) for x, _ in keep)
        r["sample_failures"] = sum(1 for _, f in keep if f and (f["missing"] or f["unread"]))
        r["different_renders"] = max(r["different_renders"], r["different_from_ram_render"])
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--engine", default="sfizz")
    ap.add_argument("--keyswitch", type=int)
    ap.add_argument("--keys", default="62,71,78,88,93")
    ap.add_argument("--build", type=Path, default=BUILD)
    ap.add_argument("--product", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    r = run_product(a.patch, a.build) if a.product else run(a.patch, a.build, a.engine, a.keyswitch, tuple(int(k) for k in a.keys.split(",")))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if a.out:  # 여러 번 돌린 결과를 한 파일에 모은다
        import hashlib
        k = f"{a.patch.stem}/{'product' if a.product else a.engine}"
        d = json.loads(a.out.read_text(encoding="utf-8")) if a.out.is_file() else {"schema": "ike.dropout_results.v1", "script": "docs/ike/tools/ike_render_dropout.py", "runs": {}}
        d["runs"][k] = {**r, "patch_sha256": hashlib.sha256(a.patch.read_bytes()).hexdigest()}
        a.out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(1 if r["different_renders"] else 0)
