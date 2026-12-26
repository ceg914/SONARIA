#!/usr/bin/env python3
"""더블베이스 청취 WAV 8개를 중립 이름의 ZIP으로 묶는다. 원래 이름과의 대응은 정답표 쪽에만 남긴다(P2-F.1).

  python docs/ike/tools/ike_listening_zip.py --wav <WAV 폴더> --zip DOUBLE_BASS_LISTENING.zip --map docs/ike/p2f1/listening_zip_map.json
"""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf

# 우선 항목 둘을 앞에 두고 나머지는 섞었다. (원래 이름, 들을 것, 적을 칸)
ITEMS = [
    ("B4_tuning", "일곱 문제. 문제마다 `기준음 → 더블베이스 → 둘을 함께` 차례다", "문제마다 기준음과 견주어 어떻게 들리는지", 7),
    ("B5_alternate", "세 묶음. 한 묶음은 여섯 번 친다", "묶음마다 여섯 음이 서로 어떻게 들리는지(음높이, 크기, 음색)", 3),
    ("B7_vibrato", "앞 묶음 세 음, 뒤 묶음 세 음", "앞과 뒤가 어떻게 다른지. 다르지 않으면 `같음`", 2),
    ("B2_short", "앞 묶음과 뒤 묶음. 같은 음들을 다른 주법으로 낸다", "묶음마다 실제 악기 소리로 쓸 만한지", 2),
    ("B8_repeat_low", "반복음 세 묶음, 잠깐 쉬고 이어지는 여덟 음", "반복음은 묶음마다, 여덟 음은 한꺼번에 들리는 대로", 4),
    ("B1_melody", "같은 가락 세 번", "번마다 몇 사람이 켜는 것으로 들리는지, 쓸 만한지", 3),
    ("B6_louder", "한 음을 13번", "크기와 음색이 어떻게 바뀌는지. 눈에 띄는 번호가 있으면 함께", 1),
    ("B3_steps", "이어지는 음 세 묶음(10개, 8개, 8개)", "묶음마다 음들이 고른지. 눈에 띄는 번호가 있으면 함께", 3),
]


def longest_silence(x, sr):
    q = np.abs(x).max(1) < 10 ** (-60 / 20)
    e = np.flatnonzero(np.diff(np.concatenate([[0], q.astype(int), [0]])))
    return round(float((e[1::2] - e[::2]).max()) / sr, 2) if len(e) else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", type=Path, required=True)
    ap.add_argument("--zip", type=Path, required=True)
    ap.add_argument("--map", type=Path, required=True)
    a = ap.parse_args()
    rows, guide, form = [], [], []
    with zipfile.ZipFile(a.zip, "w", zipfile.ZIP_DEFLATED) as z:
        for n, (src, what, say, blanks) in enumerate(ITEMS, 1):
            p, new = a.wav / f"{src}.wav", f"S{n:02d}.wav"
            x, sr = sf.read(p, always_2d=True)
            r = {"zip_name": new, "original": p.name, "seconds": round(len(x) / sr, 1), "sample_rate": sr, "peak_dbfs": round(20 * float(np.log10(np.abs(x).max())), 1), "longest_silence_s": longest_silence(x, sr), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
            assert len(x) and r["peak_dbfs"] > -20 and r["longest_silence_s"] < 4, r
            rows.append(r)
            z.write(p, new)
            guide.append(f"| {n} | `{new}` ({r['seconds']:.0f}초) | {what} | {say} |")
            form.append(f"## S{n:02d}\n" + "\n".join(f"- {k}: " for k in range(1, blanks + 1)) + "\n- 확신(높음/보통/낮음): \n- 덧붙일 말: \n")
        total = sum(r["seconds"] for r in rows)
        z.writestr("안내서.md", f"""# 더블베이스 소리 들어 보기

WAV 8개, 모두 {int(total // 60)}분 {int(total % 60)}초쯤이다. 맞히는 시험이 아니다. 들리는 대로 적고, 모르겠으면 `모르겠음`이라고 적는다.

- **헤드폰으로 듣는다.** 낮은 소리가 많아 노트북이나 휴대폰 스피커로는 거의 들리지 않는다.
- `S06.wav`로 편한 크기를 맞춘 뒤 끝까지 손대지 않는다.
- 시간이 모자라면 **S01과 S02를 먼저** 듣는다. 나머지는 다음에 들어도 된다.
- 여러 번 들어도 된다. 다시 들어 답이 바뀌면 둘 다 적는다.
- 보고서나 측정 자료는 답을 다 적은 뒤에 본다.

| 차례 | 파일 | 나오는 것 | 적을 것 |
|---|---|---|---|
""" + "\n".join(guide) + """

답은 `응답양식.md`에 적어 대화창에 붙여 넣거나 파일로 보낸다. 모두 채우지 않아도 된다.

소리는 VSCO 2 CE(CC0 1.0)와 Sonatina Symphonic Orchestra(CC Sampling Plus 1.0)로 만들었다. 이펙터는 없다. 48 kHz, 16비트.
""")
        z.writestr("응답양식.md", "# 응답 양식\n\n들은 날짜: \n헤드폰/스피커: \n측정 결과를 이미 본 항목(있으면): \n\n" + "\n".join(form))
    a.map.write_text(json.dumps({"schema": "ike.listening_zip.v1", "status": "not_done", "note": "ZIP 안의 이름과 원래 이름. 답을 다 적은 뒤에 연다. 사용자가 P2-F의 측정 요약을 이미 보았을 수 있어 완전한 블라인드가 아니다",
                                 "zip_sha256": hashlib.sha256(a.zip.read_bytes()).hexdigest(), "files": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in rows:
        print(r["zip_name"], r["seconds"], r["peak_dbfs"], r["longest_silence_s"])


if __name__ == "__main__":
    main()
