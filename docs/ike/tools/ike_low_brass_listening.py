#!/usr/bin/env python3
"""트롬본·튜바 청취 자료. 파일 이름에 답을 적지 않고 짝이 있는 것은 순서를 섞는다. 무엇이 무엇인지는 key.json에만 있다.

  python docs/ike/tools/ike_low_brass_listening.py --vsco VSCO폴더 --out build/low_brass_listening
"""
import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_timpani_probe import SR, Src  # noqa: E402

SF2 = {"FluidR3 GM": "/usr/share/sounds/sf2/FluidR3_GM.sf2", "TimGM6mb": "/usr/share/sounds/sf2/TimGM6mb.sf2"}
QUESTIONS = [
    ("C1", "LV-01 음색", "같은 가락이 세 가지 소리로 나온다. 각각 트롬본으로 들리는가. 1=다른 악기, 3=알아볼 수 있음, 5=의심 없음"),
    ("C2", "LV-01 음색", "같은 가락이 세 가지 소리로 나온다. 각각 튜바로 들리는가. 1=다른 악기, 3=알아볼 수 있음, 5=의심 없음"),
    ("C3", "LV-02 세기의 이음매", "점점 세게 분다. 앞이 트롬본, 뒤가 튜바다. 갑자기 작아지거나 음색이 튀는 곳이 있는가. 1=뚜렷이 튐, 3=주의하면 들림, 5=안 들림"),
    ("C4", "LV-04 반복음", "빠른 반복이 두 번 나온다. 앞이 트롬본, 뒤가 튜바다. 각각 기계처럼 들리는가. 1=심함, 3=약간, 5=없음"),
    ("C5", "LV-02 음과 음 사이", "튜바가 반음씩 올라간다. 음색이나 크기가 튀는 이웃이 있는가. 1=뚜렷이 튐, 3=주의하면 들림, 5=안 들림"),
    ("C6", "LV-03 이어 불기", "붙여 쓴 가락이다. 앞이 트롬본, 뒤가 튜바다. 한 숨에 이어 부는 것처럼 들리는가. 1=음마다 끊김, 3=어색함, 5=자연스러움"),
    ("C7", "LV-05 긴 음", "음 하나를 12초 누른다. 앞이 트롬본, 뒤가 튜바다. 소리가 끝나는 모습이 거슬리는가. 1=거슬림, 3=들리지만 쓸 만함, 5=자연스러움"),
    ("C8", "LV-06 음높이", "튜바 소리 다음에 기준음이 나온다(다섯 번). 튜바의 높이가 기준음과 같은가. 번마다 같음, 튜바가 높음, 튜바가 낮음, 다른 음으로 들림 가운데 하나를 적는다"),
    ("C9", "LV-06 비브라토", "트롬본의 긴 음이 두 가지로 나온다. 떨림이 들리는 쪽은 몇 번째인가. 떨림이 자연스러운지도 1~5로 적는다"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vsco", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rnd, key = random.Random(20261225), {}
    P = {k: Src(a.vsco / f"{v}.sfz", 0) for k, v in {"tb": "TromboneSus", "tbv": "TromboneVib", "tbs": "TromboneStac", "tu": "TubaSus", "tus": "TubaStac"}.items()}
    on = lambda t, k, v=90: (t, "on", k, v)  # noqa: E731
    off = lambda t, k: (t, "off", k, 0)  # noqa: E731
    norm = lambda x: np.asarray(x) / max(np.abs(x).max(), 1e-9) * 0.5  # noqa: E731
    gap = np.zeros((SR, 2))
    line = lambda keys, d=.5, v=90, hold=1.0: [z for i, k in enumerate(keys) for z in (on(i * d, k, v), off((i + hold) * d, k))]  # noqa: E731

    def save(n, x, what):
        sf.write(a.out / f"{n}.wav", norm(x), SR, subtype="PCM_16")
        key[n] = {"what": what, "seconds": round(len(x) / SR, 1), "sha256": hashlib.sha256((a.out / f"{n}.wav").read_bytes()).hexdigest()}

    def join(*xs):
        return np.concatenate([z for x in xs for z in (norm(x), gap)])

    def shuffled(pairs):
        rnd.shuffle(pairs)
        return join(*[x for _, x in pairs]), [n for n, _ in pairs]

    tune = line([53, 55, 57, 58, 53], .6)
    save("C1", *shuffled([("VSCO TromboneSus", P["tb"](tune, 4))] + [(n, Src(Path(p), 57)(tune, 4)) for n, p in SF2.items()]))
    low = line([41, 43, 45, 46, 41], .6)
    save("C2", *shuffled([("VSCO TubaSus", P["tu"](low, 4))] + [(n, Src(Path(p), 58)(low, 4)) for n, p in SF2.items()]))
    up = lambda k: [z for i in range(9) for z in (on(.6 * i, k, 20 + 13 * i), off(.6 * i + .5, k))]  # noqa: E731
    save("C3", join(P["tb"](up(36), 6), P["tu"](up(59), 6)), "36번, 59번. velocity 20에서 124까지 13씩. 측정에서 트롬본은 63, 튜바는 84에서 작아졌다")
    rep = lambda k: [z for i in range(20) for z in (on(.14 * i, k), off(.14 * i + .1, k))]  # noqa: E731
    save("C4", join(P["tbs"](rep(53), 3.5), P["tus"](rep(41), 3.5)), "스타카토 패치, 53번과 41번을 0.14초마다 20번. 변주는 트롬본 둘(무작위), 튜바 넷(차례)")
    save("C5", P["tu"](line(range(40, 63), .5, 95, .9), 12), "40~62번. 측정에서 59-60번 사이가 11.0 dB 벌어졌다")
    save("C6", join(P["tb"](line([50, 53, 57, 55, 53, 52, 50], .45), 4), P["tu"](line([38, 43, 47, 45, 43, 42, 43], .45), 4)), "틈 없이 붙인 음. 이 음원에는 레가토 전환 녹음이 없다")
    long = lambda k: [on(0, k), off(12, k)]  # noqa: E731
    save("C7", join(P["tb"](long(53), 13), P["tu"](long(41), 13)), "53번, 41번. 루프가 없어 녹음이 끝나면 소리도 끝난다")
    x, used = [], [("tu", 30), ("tu", 41), ("tus", 30), ("tus", 33), ("tus", 48)]
    t = np.arange(int(1.5 * SR)) / SR
    for n, k in used:
        f = 440 * 2 ** ((k - 69) / 12)
        ref = sum(np.sin(2 * np.pi * f * h * t) / h for h in range(1, 7)) * np.minimum(1, np.minimum(t, t[-1] - t) / .03)
        x += [norm(P[n]([on(0, k), off(1.6, k)], 2)), norm(np.stack([ref, ref], 1)), gap]
    save("C8", np.concatenate(x), {"패치와 건반": used, "기준음": "평균율의 배음 여섯 개를 합친 소리. 녹음이 아니다"})
    one = [on(0, 53), off(3.5, 53)]
    save("C9", *shuffled([("TromboneSus", P["tb"](one, 4)), ("TromboneVib", P["tbv"](one, 4))]))
    doc = ["# 트롬본·튜바 청취 평가지", "", "아직 아무도 듣지 않았다. 헤드폰이나 스피커를 적고 점수와 한 줄 메모를 남긴다. 모르겠으면 비워 둔다. 듣기 전에 key.json을 열지 않는다.", "", "| 파일 | 항목 | 들을 것 | 점수 | 메모 |", "|---|---|---|---|---|"]
    doc += [f"| {n}.wav | {i} | {q} | | |" for n, i, q in QUESTIONS]
    (a.out / "평가지.md").write_text("\n".join(doc) + "\n", encoding="utf-8")
    (a.out / "key.json").write_text(json.dumps({"schema": "ike.listening_key.v1", "status": "미실시", "level": "소리마다 봉우리를 -6 dBFS로 맞춤. 묶음 사이의 크기는 견주지 않는다", "files": key}, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v["seconds"] for k, v in key.items()})


if __name__ == "__main__":
    main()
