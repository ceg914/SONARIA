#!/usr/bin/env python3
"""바이올린 청취 평가용 WAV. 불합격·경고가 난 것을 먼저 고르고 대표 구절을 함께 넣는다. 순서와 이름에 정답을 드러내지 않는다.

  python docs/ike/tools/ike_violin_listening.py --out artifacts/ike/violin_listening --key docs/ike/violin/listening_key.json

원본 음원은 고치지 않는다. WAV는 커밋하지 않는다. 확인하는 것은 파일뿐이고 들어 본 결과가 아니다. 소리를 만드는 함수는 하프 것을 불러 쓴다.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_harp_listening import SR, Harp, check, db, fade, gap, matched, ref  # noqa: E402

LIB = Path.home() / "step0-samples/vsco2ce"
SEED = 20261224


class Patch(Harp):
    def __init__(self, name):
        from sonaria.engine import native as N
        self.e = N.load()[0].Engine(float(SR), 4096, 960)
        self.t = self.e.add_track("p", "sfizz", str(LIB / name), 0, 0, 256, True)

    def play(self, notes, tail=1.2):
        """notes: (시작 초, 길이 초, 건반, 세기). 64샘플 단위로 맞춘다."""
        self.e.panic()
        self.r(0.5)
        ev = sorted([(round(t * SR / 64), 1, k, v) for t, _, k, v in notes] + [(round((t + d) * SR / 64), 0, k, 0) for t, d, k, _ in notes])
        out, now = [], 0
        for at, on, k, v in ev:
            if at > now:
                out.append(np.asarray(self.e.render((at - now) * 64, 512), dtype=np.float64))
                now = at
            self.e.live_note(self.t, k, v, bool(on))
        return np.concatenate([*out, self.r(tail)])


def line(pitches, beat, length=1.0, vels=None, start=0.0):
    t, out = start, []
    for i, p in enumerate(pitches):
        k, n = p if isinstance(p, tuple) else (p, 1)
        if k:
            out.append((t, beat * n * length, k, vels[i % len(vels)] if vels else 90))
        t += beat * n
    return out


def make(out: Path) -> dict:
    rng, files = np.random.default_rng(SEED), {}
    sus, trem, spic, pizz = (Patch(f"SViolin{n}.sfz") for n in ("Vib", "Trem", "Spic", "Pizz"))

    def put(name, x, item, level, answer):
        x = np.concatenate([gap(0.4), x, gap(0.4)])
        g = 10 ** (-3 / 20) / np.abs(x).max()
        sf.write(out / name, np.clip(x * g + (rng.random(x.shape) - rng.random(x.shape)) / 2 ** 16, -1, 1 - 2 ** -15), SR, subtype="PCM_16")
        files[name] = {"item": item, "seconds": round(len(x) / SR, 1), "level": level, "file_gain_db": round(db(g), 1), "answer": answer}

    peak = "파일마다 피크를 맞춤. 파일 안의 크기 차이는 그대로"
    # 1. 대표 구절: 지속음 선율(직접 지은 것). 음을 5% 겹침
    mel = [(62, 2), 65, 69, (74, 3), 72, (69, 2), 70, 67, (69, 4), (67, 2), 70, 74, (77, 3), 76, (74, 2), 73, 76, (74, 4)]
    put("V1_melody.wav", sus.play(line(mel, 0.42, 1.05, [84, 78, 88, 96, 86])), "VL-01", peak, {"patch": "지속음", "reason": "대표 구절", "tests": "PE-10·11·13 합격"})
    # 2. 대표 구절: 스피카토와 피치카토
    fig = [62, 69, 66, 69, 62, 69, 66, 69, 64, 69, 67, 69, 61, 69, 67, 69, (62, 2), (74, 2)]
    put("V2_short_phrase.wav", np.concatenate([spic.play(line(fig, 0.17, 0.8, [100, 82, 90, 82])), gap(0.3), pizz.play(line(fig, 0.2, 0.9, [100, 84, 92, 84]))]), "VL-02", peak, {"order": ["스피카토", "피치카토"], "reason": "대표 구절"})
    # 3. 빠지는 음. 건반 넷을 섞어 여섯 번씩 연달아 침
    order = [int(k) for k in rng.permutation([91, 93, 95, 96])]
    rows, silent = [], {}
    for k in order:
        hits = [pizz.note(k, 0.45, 100) for _ in range(6)]
        silent[k] = [i + 1 for i, h in enumerate(hits) if np.abs(h).max() < 10 ** (-90 / 20)]
        rows += [*hits, gap(1.0)]
    put("V3_count.wav", np.concatenate(rows), "VL-03", peak, {"order_midi": order, "silent_hits": silent, "each": "한 묶음에 0.45초마다 6번, 묶음 사이 1초"})
    # 4·5. 이웃 건반의 크기 차이
    a, b = list(range(55, 64)), list(range(82, 91))
    put("V4_steps_a.wav", np.concatenate([fade(sus.note(k, 0.8)) for k in a] + [gap(0.8)] + [fade(sus.note(k, 0.8)) for k in b]), "VL-04", peak, {"patch": "지속음", "order_midi": a + b, "steps_over_6db": [[58, 59], [85, 86]]})
    put("V5_steps_b.wav", np.concatenate([spic.note(k, 0.5) for k in a] + [gap(0.8)] + [spic.note(k, 0.5) for k in b]), "VL-04", peak, {"patch": "스피카토", "order_midi": a + b, "steps_over_6db": [[55, 56], [58, 59], [89, 90]]})
    # 6. 세게 칠수록 커지는가. 두 번째 묶음은 견주려고 넣은 지속음
    vel = list(range(41, 86, 4))
    pair = [("트레몰로", trem), ("지속음", sus)]
    if rng.integers(2):
        pair.reverse()
    put("V6_louder.wav", np.concatenate([np.concatenate([*(fade(p.note(57, 0.7, v)) for v in vel), gap(1.0)]) for _, p in pair]), "VL-05", peak, {"order": [n for n, _ in pair], "midi": 57, "velocities": vel, "layer_boundary": 63, "tremolo_drops_db": 5.4})
    # 7. 조율. 기준음 → 트레몰로 → 함께
    tune = [int(k) for k in rng.permutation([59, 62, 65, 69, 74, 77])]
    rows = []
    for k in tune:
        r, x = matched([ref(k), fade(trem.note(k, 1.6))])
        rows += [r, gap(0.2), x, gap(0.2), (r + x) * 0.7, gap(1.2)]
    put("V7_tuning.wav", np.concatenate(rows), "VL-06", "기준음과 음원의 크기를 맞춤", {"order_midi": tune, "over_20_cents": [59, 62, 65, 77], "each_seconds": 6.4})
    # 8. 녹음 끝. 여린 긴 음을 끝까지 누름(마지막 6초만)
    ends = []
    for k in (int(k) for k in rng.permutation([57, 69, 72])):
        x = sus.note(k, 19.0, 50)
        end = int(np.nonzero(np.abs(x).max(axis=1) > np.abs(x).max() * 1e-4)[0][-1])
        ends.append((k, round(end / SR, 1), np.concatenate([x[max(0, end - 6 * SR):end + 1], gap(1.5)])))
    put("V8_ends.wav", np.concatenate([x for *_, x in ends]), "VL-07", peak, {"order_midi": [k for k, *_ in ends], "sound_ends_at_s": [s for _, s, _ in ends]})
    # 9. 반복음
    put("V9_repeat.wav", np.concatenate([p.play(line([74] * 12, ms, 0.85)) for ms in (0.25, 0.125) for p in (sus, spic)]), "VL-08", peak, {"order": ["지속음 250ms", "스피카토 250ms", "지속음 125ms", "스피카토 125ms"], "distinct_recordings": {"지속음": 1, "스피카토": 2}})
    # 10. 겹음
    ds = [(55, 62), (62, 69), (64, 69), (62, 71), (66, 69), (62, 69), (62, 74), (55, 62)]
    notes = [(i * 0.9, 0.93, k, 86) for i, c in enumerate(ds) for k in c]
    put("V10_double.wav", sus.play(notes), "VL-09", peak, {"pairs_midi": ds, "reason": "따로 렌더해 더한 것과 같음(PE-13)이 자연스럽게 들리는지는 모름"})
    for p in (sus, trem, spic, pizz):
        p.e.shutdown()
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--key", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    files = make(a.out)
    for n in files:
        files[n]["file_check"] = check(a.out / n)
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    a.key.write_text(json.dumps({"schema": "ike.listening_key.v1", "instrument": "violin", "note": "평가를 마친 뒤에 여는 정답지. 숫자는 측정값이고 들어 본 결과가 아니다", "patch_sha256": {n: sha(LIB / f"SViolin{n}.sfz") for n in ("Vib", "Trem", "Spic", "Pizz")}, "script": "docs/ike/tools/ike_violin_listening.py", "seed": SEED, "results": "미실시", "files": files}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("합계", round(sum(f["seconds"] for f in files.values())), "초")
    for n, f in files.items():
        print(n, f["seconds"], f["file_gain_db"], f["file_check"]["peak_dbfs"], f["file_check"]["clipped"], json.dumps(f["answer"], ensure_ascii=False)[:200])


if __name__ == "__main__":
    main()
