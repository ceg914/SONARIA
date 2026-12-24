#!/usr/bin/env python3
"""팀파니 청취 자료. 파일 이름에 답을 적지 않고 짝이 있는 것은 순서를 섞는다. 무엇이 무엇인지는 key.json에만 있다.

  python docs/ike/tools/ike_timpani_listening.py --vsco VSCO폴더 --vcsl "VCSL/.../Timpani 2/Hit" --out build/timpani_listening
"""
import argparse
import hashlib
import json
import random
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_timpani_probe import SR, Src  # noqa: E402

SF2 = {"FluidR3 GM": "/usr/share/sounds/sf2/FluidR3_GM.sf2", "MuseScore General Lite": "/usr/share/sounds/sf3/MuseScore_General_Lite.sf3", "TimGM6mb": "/usr/share/sounds/sf2/TimGM6mb.sf2"}
QUESTIONS = [
    ("T1", "LV-01 음색", "세 소리(3초쯤 쉬고 이어짐)가 각각 팀파니로 들리는가. 1=다른 악기, 3=알아볼 수 있음, 5=의심 없음"),
    ("T2", "LV-06 음높이", "같은 음을 두 가지 연주로 이어서 낸다(다섯 번). 두 소리의 음높이가 같게 들리는가. 1=거슬리게 다름, 3=조금 다름, 5=같음. 어느 번에서 달랐는지도 적는다"),
    ("T3", "LV-02 세기의 이음매", "점점 세게 친다(두 음). 갑자기 크기나 음색이 튀는 곳이 있는가. 1=뚜렷이 튐, 3=주의하면 들림, 5=안 들림"),
    ("T4", "LV-04 반복음", "빠른 반복이 두 번 나온다. 각각 기계처럼 들리는가. 1=심함, 3=약간, 5=없음"),
    ("T5", "LV-04 롤", "이어지는 소리가 두 번 나온다. 각각 롤로 들리는가. 1=따로 치는 소리, 3=어색한 롤, 5=자연스러운 롤"),
    ("T6", "LV-05 울림 멈추기", "짧게 끊은 음 넷이다. 뗀 뒤에 울림이 남아 거슬리는가. 1=거슬림, 3=들리지만 쓸 만함, 5=알맞음"),
    ("T7", "LV-02 북 사이", "낮은 음부터 한 음씩 올라간다. 음색이나 크기가 튀는 이웃이 있는가. 1=뚜렷이 튐, 3=주의하면 들림, 5=안 들림"),
    ("T8", "LV-06 음높이", "낮은 음부터 네 음(E3, F3, A3, C4)을 두 번씩 친다. 음이 맞게 들리는가. 1=틀림, 3=애매함, 5=맞음"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vsco", type=Path, required=True)
    ap.add_argument("--vcsl", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rnd, key = random.Random(20261224), {}
    hit, roll = Src(a.vsco / "Timpani.sfz", 0), Src(a.vsco / "TimpaniRolls.sfz", 0)
    on = lambda t, k, v=100: (t, "on", k, v)  # noqa: E731
    off = lambda t, k: (t, "off", k, 0)  # noqa: E731
    norm = lambda x: x / max(np.abs(x).max(), 1e-9) * 0.5  # noqa: E731
    gap = np.zeros((SR, 2))

    def save(n, x, what):
        sf.write(a.out / f"{n}.wav", norm(x), SR, subtype="PCM_16")
        key[n] = {"what": what, "seconds": round(len(x) / SR, 1), "sha256": hashlib.sha256((a.out / f"{n}.wav").read_bytes()).hexdigest()}

    def shuffled(pairs):
        rnd.shuffle(pairs)
        return np.concatenate([z for _, x in pairs for z in (norm(x), gap)]), [n for n, _ in pairs]

    tune = [on(0, 45), on(.6, 52), on(1.2, 45), on(1.5, 45), on(1.8, 50)]
    w = {"VSCO": np.array(hit(tune, 4.5))}
    n = rnd.choice(list(SF2))
    w[n] = np.array(Src(Path(SF2[n]), 47)(tune, 4.5))
    m = rnd.choice([x for x in SF2 if x != n])
    w[m] = np.array(Src(Path(SF2[m]), 47)(tune, 4.5))
    save("T1", *shuffled(list(w.items())))
    x = [z for k in (42, 46, 49, 52, 54) for z in (norm(hit([on(0, k), off(1.2, k)], 1.5)), norm(roll([on(0, k), off(1.6, k)], 2.0)), gap[:SR // 2])]
    save("T2", np.concatenate(x), "42·46·49·52·54번. 단타 다음에 롤")
    save("T3", hit([on(.5 * i + (5 if k == 57 else 0), k, 24 + 11 * i) for k in (38, 57) for i in range(9)], 11), "38번, 57번. velocity 24에서 112까지")
    t = (a.vsco / "Timpani.sfz").read_text(errors="replace")
    head, *groups = re.split(r"(?=<group>)", t)
    one = a.vsco / "_listening_tmp.sfz"
    one.write_text(re.sub(r"seq_(length|position)=\d+", "", head + groups[0]))
    rep = [on(.125 * i, 46, 90) for i in range(24)]
    try:
        save("T4", *shuffled([("변주 둘을 번갈아", hit(rep, 4)), ("변주 하나만", Src(one, 0)(rep, 4))]))
    finally:
        one.unlink()
    save("T5", *shuffled([("롤 녹음", roll([on(0, 46, 90), off(4, 46)], 5)), ("단타를 1초에 14번", hit([on(i / 14, 46, 84) for i in range(56)], 5))]))
    save("T6", hit([z for i, k in enumerate((42, 46, 49, 54)) for z in (on(1.5 * i, k), off(1.5 * i + .3, k))], 7), "0.3초 누르고 뗌")
    save("T7", hit([on(.7 * i, 41 + i, 95) for i in range(17)], 13.5), "41~57번을 한 음씩")
    x = []
    G = json.loads((Path(__file__).resolve().parents[1] / "timpani/patch/tp_vcsl_t2.json").read_text(encoding="utf-8"))["groups"]
    used = []
    for k in (52, 53, 57, 60):
        g = min(G, key=lambda q: abs(1200 * np.log2(G[q]["main_hz"] / (440 * 2 ** ((k - 69) / 12)))))
        f = sorted(a.vcsl.glob(f"{g}_hit_v3_rr*.wav"))[:1] or sorted(a.vcsl.glob(f"{g}_hit_*.wav"))[:1]
        y, sr = sf.read(f[0], always_2d=True)
        y = np.stack([np.interp(np.arange(0, 1.6, 1 / SR), np.arange(len(c)) / sr, c) for c in (y.T if y.shape[1] == 2 else np.repeat(y.T, 2, 0))], axis=1)
        x += [norm(y), norm(y)]
        used.append(f"{f[0].name}(가장 큰 봉우리 {G[g]['main_hz']} Hz)")
    save("T8", np.concatenate(x), {"VCSL Timpani 2 원본 WAV": used, "note": "건반의 음과 가장 큰 봉우리가 가까운 묶음을 골랐다. 이름이 붙은 음높이가 아니다"})
    doc = ["# 팀파니 청취 평가지", "", "아직 아무도 듣지 않았다. 헤드폰이나 스피커를 적고 점수와 한 줄 메모를 남긴다. 모르겠으면 비워 둔다. 듣기 전에 key.json을 열지 않는다.", "", "| 파일 | 항목 | 들을 것 | 점수 | 메모 |", "|---|---|---|---|---|"] + [f"| {f}.wav | {i} | {q} | | |" for f, i, q in QUESTIONS]
    (a.out / "평가지.md").write_text("\n".join(doc) + "\n", encoding="utf-8")
    (a.out / "key.json").write_text(json.dumps({"schema": "ike.listening_key.v1", "status": "미실시", "level": "소리마다 봉우리를 -6 dBFS로 맞춤. 묶음 사이의 크기는 견주지 않는다", "files": key}, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v["seconds"] for k, v in key.items()})


if __name__ == "__main__":
    main()
