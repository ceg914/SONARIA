#!/usr/bin/env python3
"""capture_addendum_baseline.py를 여러 기계에서 돌린 결과를 모아, 해시가 갈리는 곳과 샘플 차이의 크기를 낸다.

  python tools/compare_renders.py <폴더>   # 폴더 안에 <이름>.json과 <이름>.npz가 짝으로 있다
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


def main() -> int:
    rows = [(f, json.loads(f.read_text(encoding="utf-8-sig"))) for f in sorted(Path(sys.argv[1]).rglob("*.json"))]
    groups: dict[str, list] = {}
    for f, d in rows:
        print(f.stem, d["offline_master_sha256"][:10], d["cpu"]["name"], "|", d["cpu"]["id"], "|", " ".join(d["cpu"]["features"]))
        groups.setdefault(d["offline_master_sha256"], []).append((f, d))
    first = None
    for h, xs in groups.items():
        print(f"\n해시 {h[:10]}: {len(xs)}개. CPU {sorted({d['cpu']['name'] for _, d in xs})}")
        z = np.load(xs[0][0].with_suffix(".npz"))
        if first is None:
            first = (h, z, xs[0][1])
            continue
        names = ["마스터", *(f"트랙 {i} {d_[0]} {d_[1]}" for i, d_ in ((i, first[2]["patches"][i % len(first[2]["patches"])]) for i in range(len(z["stems"]))))]
        for name, a, b in zip(names, [first[1]["master"], *first[1]["stems"]], [z["master"], *z["stems"]]):
            e = np.abs(a.astype("f8") - b)
            i = np.nonzero(e.max(1))[0]
            peak = float(np.abs(a).max())
            if len(i):
                print(f"  {name}: 다른 샘플 {len(i)}/{len(a)}, 처음 {i[0]}, 최대 차이 {e.max():.3g} ({20 * np.log10(e.max()):.1f} dBFS, 피크 대비 {20 * np.log10(e.max() / peak):.1f} dB)")
            else:
                print(f"  {name}: 같음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
