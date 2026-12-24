#!/usr/bin/env python3
"""비올라·첼로 청취 평가용 WAV. 악기마다 7개. 소리를 만드는 함수는 바이올린·하프 것을 쓴다.

  python docs/ike/tools/ike_bowed_listening.py viola --out artifacts/ike/viola_listening --key docs/ike/viola/listening_key.json --solo build/ike_bowed/sso/Viola/ViolaSoloSustain.sfz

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
from ike_harp_listening import SR, check, db, fade, gap, matched, ref  # noqa: E402
from ike_violin_listening import LIB, Patch, line  # noqa: E402

SEED = 20261225
CFG = {
    "viola": dict(name="비올라", letter="A", lib="Viola", down=7, steps=("Sus", range(62, 75), "Pizz", range(52, 61)), tune=("Trem", [54, 56, 60, 64, 71, 76], [54, 56, 71]),
                  low=("Pizz", [48, 49, 50, 55], [48, 49]), louder=67, double=[(48, 55), (55, 62), (57, 62), (55, 64), (59, 62), (62, 69), (62, 67), (48, 55)]),
    "cello": dict(name="첼로", letter="C", lib="Cello", down=19, steps=("Sus", range(48, 57), "Trem", range(36, 50)), tune=("Trem", [43, 47, 50, 63, 70, 74], [43, 63, 70, 74]),
                  low=("Trem", [56, 58, 59, 62], [58, 59]), louder=38, double=[(36, 43), (43, 50), (45, 50), (43, 52), (47, 50), (50, 57), (50, 55), (36, 43)]),
}


def make(inst: str, out: Path, solo: Path) -> dict:
    c, rng, files = CFG[inst], np.random.default_rng(SEED), {}
    p = {n: Patch(f"{c['lib']}Ens{f}.sfz") for n, f in (("Sus", "SusVib"), ("Trem", "Trem"), ("Spic", "Spic"), ("Pizz", "Pizz"))}
    alone = Patch(solo.resolve())
    label = {"Sus": "지속음", "Trem": "트레몰로", "Spic": "스피카토", "Pizz": "피치카토"}

    def put(n, title, x, answer):
        x = np.concatenate([gap(0.4), x, gap(0.4)])
        g = 10 ** (-3 / 20) / np.abs(x).max()
        name = f"{c['letter']}{n}_{title}.wav"
        sf.write(out / name, np.clip(x * g + (rng.random(x.shape) - rng.random(x.shape)) / 2 ** 16, -1, 1 - 2 ** -15), SR, subtype="PCM_16")
        files[name] = {"item": f"{c['letter']}L-0{n}", "seconds": round(len(x) / SR, 1), "file_gain_db": round(db(g), 1), "answer": answer}

    mel = [(k[0] - c["down"], k[1]) if isinstance(k, tuple) else k - c["down"] for k in [(62, 2), 65, 69, (74, 3), 72, (69, 2), 70, 67, (69, 4), (67, 2), 70, 74, (77, 3), 76, (74, 4)]]
    tune = line(mel, 0.45, 1.05, [84, 78, 88, 96, 86])
    pair = [("합주(VSCO 2 CE)", p["Sus"].play(tune)), ("독주 후보(SSO)", alone.play(tune))]
    if rng.integers(2):
        pair.reverse()
    a, b = matched([x for _, x in pair])
    put(1, "melody", np.concatenate([a, gap(0.8), b]), {"order": [n for n, _ in pair], "level": "두 구절의 크기를 맞춤"})
    fig = [k - c["down"] for k in (62, 69, 66, 69, 62, 69, 66, 69, 64, 69, 67, 69, 61, 69, 67, 69)] + [(62 - c["down"], 2), (74 - c["down"], 2)]
    put(2, "short", np.concatenate([p["Spic"].play(line(fig, 0.17, 0.8, [100, 82, 90, 82])), gap(0.3), p["Pizz"].play(line(fig, 0.2, 0.9, [100, 84, 92, 84]))]), {"order": ["스피카토", "피치카토"]})
    s1, k1, s2, k2 = c["steps"]
    put(3, "steps", np.concatenate([fade(p[s1].note(k, 0.7)) for k in k1] + [gap(0.8)] + [fade(p[s2].note(k, 0.7)) for k in k2]), {"order": [label[s1], label[s2]], "midi": [list(k1), list(k2)]})
    t, keys, off = c["tune"]
    order, rows = [int(k) for k in rng.permutation(keys)], []
    for k in order:
        r, x = matched([ref(k), fade(p[t].note(k, 1.6))])
        rows += [r, gap(0.2), x, gap(0.2), (r + x) * 0.7, gap(1.2)]
    put(4, "tuning", np.concatenate(rows), {"patch": label[t], "order_midi": order, "over_20_cents": off})
    t, keys, sus = c["low"]
    order, rows = [int(k) for k in rng.permutation(keys)], []
    for k in order:
        r, x = matched([ref(k), fade(p[t].note(k, 1.4))])
        rows += [r, gap(0.2), x, gap(1.2)]
    put(5, "octave", np.concatenate(rows), {"patch": label[t], "order_midi": order, "suspect": sus})
    put(6, "louder", np.concatenate([fade(p["Sus"].note(c["louder"], 0.7, v)) for v in range(22, 107, 7)]), {"patch": "지속음", "midi": c["louder"], "velocity": list(range(22, 107, 7))})
    rep = c["double"][3][1]
    put(7, "repeat_double", np.concatenate([*(p[n].play(line([rep] * 8, 0.2, 0.85)) for n in ("Sus", "Spic", "Pizz")), gap(0.6), alone.play([(i * 0.9, 0.93, k, 86) for i, d in enumerate(c["double"]) for k in d])]),
        {"order": ["지속음 반복", "스피카토 반복", "피치카토 반복", "독주 후보의 겹음"], "pairs_midi": c["double"]})
    for x in [*p.values(), alone]:
        x.e.shutdown()
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("instrument", choices=list(CFG))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--key", type=Path, required=True)
    ap.add_argument("--solo", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    files = make(a.instrument, a.out, a.solo)
    for n in files:
        files[n]["file_check"] = check(a.out / n)
        files[n]["sha256"] = hashlib.sha256((a.out / n).read_bytes()).hexdigest()
    a.key.write_text(json.dumps({"schema": "ike.listening_key.v1", "instrument": a.instrument, "status": "not_done", "note": "평가를 마친 뒤에 여는 정답지. 숫자는 측정값이고 들어 본 결과가 아니다", "library": str(LIB.name), "solo_candidate": "Sonatina Symphonic Orchestra 825e240 (CC Sampling Plus 1.0)", "seed": SEED, "files": files}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for n, f in files.items():
        print(n, f["seconds"], f["file_gain_db"], f["file_check"]["peak_dbfs"], f["file_check"]["clipped"])


if __name__ == "__main__":
    main()
