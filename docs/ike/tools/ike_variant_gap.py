#!/usr/bin/env python3
"""무작위 변주가 1.0을 다 덮지 못하는 (건반, 속도)를 파일에서 찾고, 그 음을 여러 번 쳐서 소리가 빠지는지 센다.

  python docs/ike/tools/ike_variant_gap.py <패치.sfz> [--times 40] --out 결과.json

명세 4판의 PE-08은 변주를 하나씩 고정해 velocity 100에서 재므로 여린 층의 빈 변주를 보지 못한다.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ike_patch_probe as probe  # noqa: E402

SR = 48000


def gaps(regions) -> list[dict]:
    out = []
    for ks in sorted({r["_ks"] for r in regions}, key=str):
        rs = [r for r in regions if r["_ks"] == ks]
        for key in range(128):
            here = [r for r in rs if r["_lo"] <= key <= r["_hi"]]
            for lo, hi in sorted({(int(r.get("lovel", 0)), int(r.get("hivel", 127))) for r in here}):
                cover = sum(float(r.get("hirand", 1)) - float(r.get("lorand", 0)) for r in here if int(r.get("lovel", 0)) <= lo and hi <= int(r.get("hivel", 127)))
                if cover < 0.999:
                    out.append({"keyswitch": ks, "key": key, "velocity": [lo, hi], "covered": round(cover, 3)})
    return out


def silent(sfz: Path, ks, key: int, vel: int, times: int) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
    from sonaria.engine import native as N
    e = N.load()[0].Engine(float(SR), 4096, 960)
    t = e.add_track("p", "sfizz", str(sfz), 0, 0, 256, True)
    miss = 0
    for _ in range(times):
        e.panic()
        e.render(SR // 32 * 1, 512)
        if ks is not None:
            e.live_note(t, int(ks), 100, True)
            e.render(512, 512)
            e.live_note(t, int(ks), 0, False)
        e.live_note(t, key, vel, True)
        miss += float(np.abs(np.asarray(e.render(SR // 2 // 64 * 64, 512))).max()) < 10 ** (-90 / 20)
        e.live_note(t, key, 0, False)
    e.shutdown()
    return miss


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--times", type=int, default=40)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    found = gaps(probe.static_checks(a.patch)["_regions"])
    for g in found:
        mid = sum(g["velocity"]) // 2
        g.update(played_velocity=mid, times=a.times, silent=silent(a.patch, g["keyswitch"], g["key"], mid, a.times), silent_on_neighbour=silent(a.patch, g["keyswitch"], g["key"] - 1, mid, a.times))
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    a.out.write_text(json.dumps({"schema": "ike.variant_gap.v1", "patch": a.patch.name, "patch_sha256": sha(a.patch), "script": "docs/ike/tools/ike_variant_gap.py", "script_sha256": sha(__file__), "gaps": found}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(found, ensure_ascii=False))


if __name__ == "__main__":
    main()
