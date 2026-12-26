#!/usr/bin/env python3
"""원본 패치와 측정용 사본에서 루프가 같은지 견준다: WAV 메타데이터, 표본 구간, SFZ 설정, 긴 음 렌더(TD-72).

  python docs/ike/tools/ike_loop_check.py 결과.json --build build/native --copy 이름=사본.sfz ... [--original 원본.sfz] [--keys 28,41,55] [--hold 20]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ike_flatten_sfz as F  # noqa: E402
import ike_patch_probe as P  # noqa: E402

SR = 48000
LOOPY = ("loop_mode", "loopmode", "loop_start", "loopstart", "loop_end", "loopend", "offset", "end")


def files(sfz: Path) -> dict:
    regions, _ = P.parse_sfz(sfz)
    out = {}
    for r in regions:
        p = sfz.parent / (r["_default_path"] + r["sample"]).replace("\\", "/")
        s = F.smpl_of(p)
        out[f"{p.stem.replace('#', 's')}"] = {"smpl": s is not None, "loops": F.loops_of(s), "frames": P.sf.info(p).frames if hasattr(P, "sf") else F.sf.info(p).frames,
                                               "sfz": {k: r[k] for k in LOOPY if k in r}, "key": [r.get("lokey", r.get("key")), r.get("hikey", r.get("key"))]}
    return out


def render(sfz: Path, build: Path, keys, hold: float) -> dict:
    sys.path.insert(0, str(build))
    import sonaria_native as sn
    e = sn.Engine(float(SR), 4096, 960)
    t = e.add_track("p", "sfizz", str(sfz.resolve()), 0, 0, 64, True)
    out = {}
    for k in keys:
        e.panic()
        e.render(SR // 64 * 64, 512)
        e.live_note(t, k, 100, True)
        x = np.abs(e.render(int(hold * SR) // 64 * 64, 512)).max(axis=1)
        e.live_note(t, k, 0, False)
        e.render(2 * SR // 64 * 64, 512)
        w = x[:len(x) // (SR // 10) * (SR // 10)].reshape(-1, SR // 10).max(1)
        db = 20 * np.log10(np.maximum(w, 1e-9) / max(w.max(), 1e-9))
        dead = np.nonzero(db > -40)[0]
        out[str(k)] = {"last_above_-40dB_s": round((dead[-1] + 1) / 10, 1) if len(dead) else 0.0, "end_db": round(float(db[-1]), 1)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--build", type=Path)
    ap.add_argument("--original", type=Path)
    ap.add_argument("--copy", action="append", default=[])
    ap.add_argument("--keys", default="28,41,55")
    ap.add_argument("--hold", type=float, default=20)
    a = ap.parse_args()
    keys = [int(k) for k in a.keys.split(",")]
    res = {"schema": "ike.loop_check.v1", "hold_s": a.hold, "copies": {}}
    if a.original and a.build:
        res["original"] = {"patch": a.original.name, "render": render(a.original, a.build, keys, a.hold)}
    for c in a.copy:
        n, p = c.split("=", 1)
        f = files(Path(p))
        res["copies"][n] = {"files": len(f), "with_smpl": sum(v["smpl"] for v in f.values()), "with_loop": sum(bool(v["loops"]) for v in f.values()),
                            "sfz_loop_opcodes": sum(bool(v["sfz"]) for v in f.values()), "per_file": f, "render": render(Path(p), a.build, keys, a.hold) if a.build else None}
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for n, v in ([("원본", {"render": res["original"]["render"]})] if "original" in res else []) + list(res["copies"].items()):
        print(n, {k: v.get(k) for k in ("files", "with_smpl", "with_loop", "sfz_loop_opcodes")}, v["render"])


if __name__ == "__main__":
    main()
