#!/usr/bin/env python3
"""트럼펫·호른 청취 자료. 파일 이름에 답을 적지 않고 짝이 있는 것은 순서를 섞는다. 무엇이 무엇인지는 key.json에만 있다.

  python docs/ike/tools/ike_brass_listening.py --vsco VSCO폴더 --out build/brass_listening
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
    ("B1", "LV-01 음색", "같은 가락이 세 가지 소리로 나온다. 각각 트럼펫으로 들리는가. 1=다른 악기, 3=알아볼 수 있음, 5=의심 없음"),
    ("B2", "LV-01 음색", "같은 가락이 세 가지 소리로 나온다. 각각 호른으로 들리는가. 1=다른 악기, 3=알아볼 수 있음, 5=의심 없음"),
    ("B3", "LV-01 약음기", "같은 가락이 네 가지 소리로 나온다. 약음기를 낀 트럼펫으로 들리는 것은 몇 번째인가. 번호를 모두 적는다"),
    ("B4", "LV-02 세기의 이음매", "점점 세게 분다. 앞이 트럼펫, 뒤가 호른이다. 갑자기 크기나 음색이 튀는 곳이 있는가. 1=뚜렷이 튐, 3=주의하면 들림, 5=안 들림"),
    ("B5", "LV-04 반복음", "빠른 반복이 두 번 나온다. 앞이 트럼펫, 뒤가 호른이다. 각각 기계처럼 들리는가. 1=심함, 3=약간, 5=없음"),
    ("B6", "LV-02 음과 음 사이", "호른이 낮은 음부터 반음씩 올라간다. 음색이나 크기가 튀는 이웃이 있는가. 1=뚜렷이 튐, 3=주의하면 들림, 5=안 들림"),
    ("B7", "LV-03 이어 불기", "붙여 쓴 가락이다. 앞이 트럼펫, 뒤가 호른이다. 한 숨에 이어 부는 것처럼 들리는가. 1=음마다 끊김, 3=어색함, 5=자연스러움"),
    ("B8", "LV-05 긴 음", "음 하나를 12초 누른다. 앞이 트럼펫, 뒤가 호른이다. 소리가 끝나는 모습이 거슬리는가. 1=거슬림, 3=들리지만 쓸 만함, 5=자연스러움"),
    ("B9", "LV-06 옥타브", "호른 소리 다음에 기준음이 나온다(네 번). 두 소리가 같은 옥타브로 들리는가. 번마다 같음, 호른이 높음, 호른이 낮음 가운데 하나를 적는다"),
    ("B10", "LV-06 비브라토", "트럼펫의 긴 음이 두 가지로 나온다. 떨림이 들리는 쪽은 몇 번째인가. 떨림이 자연스러운지도 1~5로 적는다"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vsco", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rnd, key = random.Random(20261225), {}
    P = {k: Src(a.vsco / f"{v}.sfz", 0) for k, v in {"tr": "TrumpetSus", "trv": "TrumpetSusVib", "trs": "TrumpetStac", "st": "TrumpetStraightMuteSus", "ha": "TrumpetHarmonMuteSus", "hn": "FHornSus", "hns": "FHornStac"}.items()}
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

    tune = line([67, 69, 71, 72, 67], .6)
    save("B1", *shuffled([("VSCO TrumpetSus", P["tr"](tune, 4))] + [(n, Src(Path(p), 56)(tune, 4)) for n, p in SF2.items()]))
    low = line([53, 55, 57, 60, 53], .6)
    save("B2", *shuffled([("VSCO FHornSus", P["hn"](low, 4))] + [(n, Src(Path(p), 60)(low, 4)) for n, p in SF2.items()]))
    save("B3", *shuffled([("VSCO 약음기 없음", P["tr"](tune, 4)), ("VSCO 스트레이트", P["st"](tune, 4)), ("VSCO 하먼", P["ha"](tune, 4)), ("FluidR3 GM 59번", Src(Path(SF2["FluidR3 GM"]), 59)(tune, 4))]))
    up = lambda k: [z for i in range(9) for z in (on(.6 * i, k, 20 + 13 * i), off(.6 * i + .5, k))]  # noqa: E731
    save("B4", join(P["tr"](up(70), 6), P["hn"](up(57), 6)), "70번, 57번. velocity 20에서 124까지 13씩")
    rep = lambda k: [z for i in range(20) for z in (on(.14 * i, k), off(.14 * i + .1, k))]  # noqa: E731
    save("B5", join(P["trs"](rep(70), 3.5), P["hns"](rep(60), 3.5)), "스타카토 패치, 70번과 60번을 0.14초마다 20번")
    save("B6", P["hn"](line(range(41, 73), .5, 95, .9), 16.5), "41~72번. 측정에서 47-48번과 66-67번 사이가 8.8 dB 넘게 벌어졌다")
    save("B7", join(P["tr"](line([67, 71, 74, 72, 71, 69, 67], .45), 4), P["hn"](line([55, 60, 64, 62, 60, 59, 60], .45), 4)), "틈 없이 붙인 음. 이 음원에는 레가토 전환 녹음이 없다")
    long = lambda k: [on(0, k), off(12, k)]  # noqa: E731
    save("B8", join(P["tr"](long(67), 13), P["hn"](long(57), 13)), "67번, 57번. 루프가 없어 녹음이 끝나면 소리도 끝난다")
    x, used = [], [36, 41, 45, 53]
    t = np.arange(int(1.5 * SR)) / SR
    for k in used:
        f = 440 * 2 ** ((k - 69) / 12)
        ref = sum(np.sin(2 * np.pi * f * h * t) / h for h in range(1, 7)) * np.minimum(1, np.minimum(t, t[-1] - t) / .03)
        x += [norm(P["hn"]([on(0, k), off(1.6, k)], 2)), norm(np.stack([ref, ref], 1)), gap]
    save("B9", np.concatenate(x), {"건반 번호": used, "기준음": "배음 여섯 개를 합친 소리. 녹음이 아니다"})
    one = [on(0, 67), off(3.5, 67)]
    save("B10", *shuffled([("TrumpetSus", P["tr"](one, 4)), ("TrumpetSusVib", P["trv"](one, 4))]))
    doc = ["# 트럼펫·호른 청취 평가지", "", "아직 아무도 듣지 않았다. 헤드폰이나 스피커를 적고 점수와 한 줄 메모를 남긴다. 모르겠으면 비워 둔다. 듣기 전에 key.json을 열지 않는다.", "", "| 파일 | 항목 | 들을 것 | 점수 | 메모 |", "|---|---|---|---|---|"]
    doc += [f"| {n}.wav | {i} | {q} | | |" for n, i, q in QUESTIONS]
    (a.out / "평가지.md").write_text("\n".join(doc) + "\n", encoding="utf-8")
    (a.out / "key.json").write_text(json.dumps({"schema": "ike.listening_key.v1", "status": "미실시", "level": "소리마다 봉우리를 -6 dBFS로 맞춤. 묶음 사이의 크기는 견주지 않는다", "files": key}, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v["seconds"] for k, v in key.items()})


if __name__ == "__main__":
    main()
