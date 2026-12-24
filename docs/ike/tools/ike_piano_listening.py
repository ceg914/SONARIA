#!/usr/bin/env python3
"""그랜드·업라이트 청취 평가용 WAV 8개. 비교 함수는 하프·바이올린 것을, 렌더는 ike_piano_probe의 것을 쓴다.

  python docs/ike/tools/ike_piano_listening.py --samples <vcsl·vsco가 든 폴더> --out artifacts/ike/piano_listening --key docs/ike/piano/listening_key.json

원본 음원은 고치지 않는다. WAV는 커밋하지 않는다. 확인하는 것은 파일뿐이고 들어 본 결과가 아니다.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_harp_listening import SR, db, fade, gap, matched, ref  # noqa: E402
from ike_piano_probe import Src  # noqa: E402

SEED = 20261226
Z = "vcsl/Chordophones/Zithers/"
LIB = {"그랜드 Steinway B": Z + "Grand Piano, Steinway B.sfz", "그랜드 Kawai": Z + "Grand Piano, Kawai.sfz", "업라이트 Knight": Z + "Upright Piano, Knight.sfz",
       "업라이트 Yamaha": Z + "Upright Piano, Yamaha.sfz", "업라이트 VSCO": "vsco/UprightPiano.sfz"}


def make(root: Path, out: Path) -> dict:
    rng, files = np.random.default_rng(SEED), {}
    src = {n: Src(root / p) for n, p in LIB.items()}
    S, K, N, Y, V = src

    def play(who, notes, sec, cc=()):
        """notes: (시작 초, 길이 초, 건반, 세기). cc: (초, 번호, 값)."""
        ev = [(t, "cc", n, v) for t, n, v in cc] + [(t, "on", k, v) for t, _, k, v in notes] + [(t + d, "off", k, 0) for t, d, k, _ in notes]
        return fade(np.asarray(src[who](sorted(ev, key=lambda e: (e[0], e[1] == "on")), sec), dtype=np.float64))

    def put(n, title, x, answer):
        x = np.concatenate([gap(0.4), x, gap(0.4)])
        g = 10 ** (-3 / 20) / np.abs(x).max()
        name = f"P{n}_{title}.wav"
        y = np.clip(x * g + (rng.random(x.shape) - rng.random(x.shape)) / 2 ** 16, -1, 1 - 2 ** -15)
        sf.write(out / name, y, SR, subtype="PCM_16")
        files[name] = {"item": f"PL-0{n}", "seconds": round(len(x) / SR, 1), "file_gain_db": round(db(g), 1), "peak_db": round(db(np.abs(y).max()), 2),
                       "clipped": int((np.abs(y) >= 1 - 2 ** -15).sum()), "sha256": hashlib.sha256((out / name).read_bytes()).hexdigest(), "answer": answer}

    def shuffled(items):
        return [items[i] for i in rng.permutation(len(items))]

    # 1. 같은 짧은 곡: 두 손, 페달 갈아 밟기, 여리게 시작해 세게
    bars = [((45, 52), (72, 76, 74, 72)), ((41, 48), (69, 72, 71, 69)), ((36, 43), (67, 72, 76, 79)), ((43, 50), (74, 71, 67, 71))]
    notes, cc = [], []
    for b, (lo, hi) in enumerate(bars):
        t, v = b * 1.6, 55 + 15 * b
        notes += [(t, 1.5, k, v - 8) for k in lo] + [(t + i * 0.4, 0.38, k, v) for i, k in enumerate(hi)]
        cc += [(t, 64, 0), (t + 0.08, 64, 127)]
    notes += [(6.4, 1.6, k, 100) for k in (45, 52, 60, 64, 69)]
    cc += [(6.4, 64, 0), (6.48, 64, 127), (8.2, 64, 0)]
    order = shuffled(list(LIB))
    put(1, "melody", np.concatenate([p for x in matched([play(n, notes, 9.0, cc) for n in order]) for p in (x, gap(0.8))]), {"order": order, "level": "다섯 구절의 크기를 맞춤"})

    # 2·3. 기준음과 견주는 음높이
    def tuning(n, title, items):
        rows, items = [], shuffled(items)
        for who, k, _ in items:
            r, x = matched([ref(k), play(who, [(0, 1.5, k, 100)], 1.6)])
            m = min(len(r), len(x))
            rows += [r, gap(0.2), x, gap(0.2), (r[:m] + x[:m]) * 0.7, gap(1.2)]
        put(n, title, np.concatenate(rows), {"order": [{"patch": w, "midi": k, "measured": c} for w, k, c in items]})

    tuning(2, "tuning_grand", [(K, 23, "약 -107센트(반음 낮음)"), (K, 48, "-19~-22센트"), (S, 48, "20센트 안"), (K, 60, "20센트 안"), (S, 72, "20센트 안")])
    tuning(3, "tuning_upright", [(N, 24, "-45~-54센트"), (N, 40, "-17~-21센트"), (Y, 24, "두 방법이 어긋남. 귀로 정할 것"), (Y, 42, "약 -20센트"), (V, 60, "20센트 안"), (N, 60, "20센트 안")])
    # 4. 점점 세게
    vel = list(range(10, 121, 10))
    sets = shuffled([(S, 60), (Y, 105), (V, 65)])
    put(4, "louder", np.concatenate([p for w, k in sets for x in ([m for m in [np.concatenate([play(w, [(0, 0.45, k, v)], 0.6) for v in vel])]]) for p in (x / np.abs(x).max() * 0.7, gap(0.9))]),
        {"order": [{"patch": w, "midi": k} for w, k in sets], "velocity": vel, "level": "묶음끼리만 크기를 맞춤"})
    # 5. 반음씩 올라가기
    sets = shuffled([(S, range(86, 97)), (V, range(93, 104)), (K, range(60, 71))])
    put(5, "steps", np.concatenate([p for w, ks in sets for x in [np.concatenate([play(w, [(0, 0.4, k, 100)], 0.5) for k in ks])] for p in (x / np.abs(x).max() * 0.7, gap(0.9))]),
        {"order": [{"patch": w, "midi": list(ks)} for w, ks in sets], "level": "묶음끼리만 크기를 맞춤"})
    # 6. 페달 없이, 밟고
    fig = [(i * 0.3, 0.25, k, 80) for i, k in enumerate((48, 55, 60, 64, 67, 72))]
    order = shuffled([S, N, Y])
    put(6, "pedal", np.concatenate([p for w in order for x in [np.concatenate([play(w, fig, 3.0), gap(0.4), play(w, fig, 4.5, [(0, 64, 127), (4.0, 64, 0)])])] for p in (x / np.abs(x).max() * 0.7, gap(0.9))]),
        {"order": order, "each": ["페달 없음", "CC64=127"], "level": "한 음원 안의 두 번은 크기를 맞추지 않음"})
    # 7. 같은 음 빨리 치기
    order = shuffled([S, N, Y, V])
    put(7, "repeat", np.concatenate([p for x in matched([play(w, [(i * 0.13, 0.1, 64, 92) for i in range(10)], 2.0) for w in order]) for p in (x, gap(0.8))]), {"order": order, "midi": 64, "interval_ms": 130})
    # 8. 맨 위 음을 짧게
    top = [(i * 0.7, 0.12, k, 95) for i, k in enumerate((90, 95, 100, 103, 106))]
    order = shuffled([S, K, N, V])
    put(8, "top", np.concatenate([p for x in [play(w, top, 4.5) for w in order] for p in (x / np.abs(x).max() * 0.7, gap(0.8))]), {"order": order, "midi": [90, 95, 100, 103, 106]})
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--key", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    f = make(a.samples.resolve(), a.out)
    key = {"schema": "ike.listening_key.v1", "instrument": "grand_piano, upright_piano", "status": "미실시", "seed": SEED, "patches": LIB, "files": f}
    a.key.write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: (v["seconds"], v["peak_db"], v["clipped"]) for k, v in f.items()})


if __name__ == "__main__":
    main()
