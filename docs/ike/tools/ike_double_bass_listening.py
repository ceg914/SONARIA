#!/usr/bin/env python3
"""더블베이스 청취 평가용 WAV 8개. 소리를 만드는 함수는 바이올린·하프 것을 쓴다.

  python docs/ike/tools/ike_double_bass_listening.py --out artifacts/ike/double_bass_listening --key docs/ike/double_bass/listening_key.json --sso build/ike_bass/sso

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
from ike_violin_listening import Patch, line  # noqa: E402

SEED = 20261226


def make(out: Path, sso: Path) -> dict:
    rng, files = np.random.default_rng(SEED), {}
    p = {n: Patch(f"Contrabass{n}.sfz") for n in ("SusNV", "SusVB", "Trem", "Spic", "Pizz")}
    s = {n: Patch((sso / n / f"{n}.sfz").resolve()) for n in ("BassSoloSustain", "BassesSustain", "BassesPizzicato")}

    def put(n, title, x, answer):
        x = np.concatenate([gap(0.4), x, gap(0.4)])
        g = 10 ** (-3 / 20) / np.abs(x).max()
        name = f"B{n}_{title}.wav"
        sf.write(out / name, np.clip(x * g + (rng.random(x.shape) - rng.random(x.shape)) / 2 ** 16, -1, 1 - 2 ** -15), SR, subtype="PCM_16")
        files[name] = {"item": f"BL-0{n}", "seconds": round(len(x) / SR, 1), "file_gain_db": round(db(g), 1), "answer": answer}

    def shuffled(rows):
        rows = [rows[i] for i in rng.permutation(len(rows))]
        x = matched([a for _, a in rows])
        return np.concatenate([y for a in x for y in (a, gap(0.8))]), [n for n, _ in rows]

    mel = line([(38, 2), 41, 45, (50, 3), 48, (45, 2), 46, 43, (45, 4)], 0.45, 1.05, [84, 78, 88, 96, 86])
    x, order = shuffled([("독주(VSCO 2 CE)", p["SusVB"].play(mel)), ("독주(SSO)", s["BassSoloSustain"].play(mel)), ("합주(SSO)", s["BassesSustain"].play(mel))])
    put(1, "melody", x, {"order": order, "level": "세 구절의 크기를 맞춤"})
    walk = [28, 31, 33, 35, 36, 33, 31, 29]
    put(2, "short", np.concatenate([p["Spic"].play(line(walk, 0.3, 0.8, [100, 82, 90, 82])), gap(0.4), p["Pizz"].play(line(walk, 0.4, 0.9, [100, 84, 92, 84]))]), {"order": ["스피카토", "피치카토"], "midi": walk})
    a, b, c = list(range(39, 49)), list(range(38, 46)), list(range(34, 42))
    put(3, "steps", np.concatenate([fade(p["SusNV"].note(k, 0.7)) for k in a] + [gap(0.8)] + [fade(p["Trem"].note(k, 0.7)) for k in b] + [gap(0.8)] + [fade(p["Pizz"].note(k, 0.7)) for k in c]),
        {"order": ["지속음", "트레몰로", "피치카토"], "midi": [a, b, c], "largest_step": ["42-43", "41-42", "36-37"]})
    rows = [("Trem", 55, "반음쯤 낮음"), ("Trem", 45, None), ("Pizz", 36, "39.5센트 낮음"), ("Pizz", 45, None), ("SusVB", 40, None), ("Trem", 31, "계산으로 정하지 못함"), ("SusVB", 28, None)]
    rows, xs = [rows[i] for i in rng.permutation(len(rows))], []
    for n, k, _ in rows:
        r, x = matched([ref(k), fade(p[n].note(k, 1.6))])
        xs += [r, gap(0.2), x, gap(0.2), (r + x) * 0.7, gap(1.2)]
    put(4, "tuning", np.concatenate(xs), {"items": [{"patch": n, "midi": k, "suspect": w} for n, k, w in rows]})
    e = s["BassesPizzicato"]
    put(5, "alternate", np.concatenate([np.concatenate([e.play(line([k] * 6, 0.6, 0.9)), gap(0.5)]) for k in (36, 43, 48)]),
        {"patch": "Sonatina 합주 피치카토", "midi": [36, 43, 48], "suspect": "두 녹음이 번갈아 나온다. 하나가 반음 가까이 높게 측정됐다"})
    v = list(range(22, 107, 7))
    put(6, "louder", np.concatenate([fade(p["SusNV"].note(k, 0.7, q)) for k in (42,) for q in v]), {"patch": "지속음", "midi": 42, "velocity": v, "layer_boundary": "62와 63 사이"})
    x = [(n, np.concatenate([fade(p[n].note(k, 2.5)) for k in (33, 38, 45)])) for n in ("SusNV", "SusVB")]
    x, order = shuffled(x)
    put(7, "vibrato", x, {"order": ["비브라토 없음" if n == "SusNV" else "비브라토라고 적힘" for n in order]})
    put(8, "repeat_low", np.concatenate([*(p[n].play(line([38] * 8, 0.2, 0.85)) for n in ("SusNV", "Spic", "Pizz")), gap(0.6), *(fade(p["SusNV"].note(k, 1.5)) for k in (31, 30, 29, 28, 27, 26, 25, 24))]),
        {"order": ["지속음 반복", "스피카토 반복", "피치카토 반복", "G1에서 C1까지 내려가는 지속음"], "midi_low": [31, 30, 29, 28, 27, 26, 25, 24], "note": "마지막 네 음은 익스텐션이 없는 표준 악기에 없는 음"})
    for q in [*p.values(), *s.values()]:
        q.e.shutdown()
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--key", type=Path, required=True)
    ap.add_argument("--sso", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    files = make(a.out, a.sso)
    for n in files:
        files[n]["file_check"] = check(a.out / n)
        files[n]["sha256"] = hashlib.sha256((a.out / n).read_bytes()).hexdigest()
    a.key.write_text(json.dumps({"schema": "ike.listening_key.v1", "instrument": "double_bass", "status": "not_done", "note": "평가를 마친 뒤에 여는 정답지. 숫자는 측정값이고 들어 본 결과가 아니다",
                                 "library": "VSCO 2 CE 6dd651d (CC0 1.0)", "compared": "Sonatina Symphonic Orchestra 825e240 (CC Sampling Plus 1.0)", "seed": SEED, "files": files}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for n, f in files.items():
        print(n, f["seconds"], f["file_gain_db"], f["file_check"]["peak_dbfs"], f["file_check"]["clipped"])


if __name__ == "__main__":
    main()
