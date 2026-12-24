#!/usr/bin/env python3
"""음높이 계산이 한 옥타브쯤 어긋난 녹음에서, 정답 높이의 홀수 배음이 실제로 들어 있는지 본다(명세 밖의 원인 확인, 판정을 바꾸지 않는다).

  python docs/ike/tools/ike_octave_check.py 결과.json 패치.sfz...
"가"는 녹음이 정답의 두 배 높이인가: 정답 f의 홀수 배음(1, 3, 5배)이 짝수 배음(2, 4, 6배)보다 몇 dB 약한가.
"나"는 녹음이 정답의 절반 높이인가: f/2의 홀수 배음(0.5, 1.5, 2.5배)이 f의 배음(1, 2, 3배)보다 몇 dB 약한가. 각각 30 dB 넘게 약하면 그 성분이 없다고 본다.
"""
import json
import sys
from pathlib import Path

import ike_patch_probe as probe
import numpy as np
import soundfile as sf


def measure(p: Path, key: int) -> dict:
    x, sr = sf.read(p, always_2d=True, dtype="float64")
    x = x.mean(1)
    on = int(np.argmax(np.abs(x) > 0.1 * np.abs(x).max()))
    x = x[on + int(0.05 * sr):on + int(1.05 * sr)]
    n = 1 << 18
    s = np.abs(np.fft.rfft(x * np.hanning(len(x)), n)) ** 2
    f = 440 * 2 ** ((key - 69) / 12)

    def e(m):
        a, b = (int(m * f * 2 ** (c / 1200) * n / sr) for c in (-60, 60))
        return s[a:b + 1].max()
    db = lambda a, b: round(float(10 * np.log10(sum(map(e, a)) / sum(map(e, b)))), 1)  # noqa: E731
    return {"odd_vs_even_db": db((1, 3, 5), (2, 4, 6)), "half_vs_whole_db": db((.5, 1.5, 2.5), (1, 2, 3))}


def main():
    out = {"schema": "ike.octave_check.v1", "script": "docs/ike/tools/ike_octave_check.py", "rows": []}
    for patch in map(Path, sys.argv[2:]):
        regions, _ = probe.parse_sfz(patch)
        for r in {r["sample"]: r for r in regions}.values():
            p = patch.parent / (r["_default_path"] + r["sample"]).replace("\\", "/")
            row = {"patch": patch.name, "sample": r["sample"], "pitch_keycenter": probe.midi(r["pitch_keycenter"]) if hasattr(probe, "midi") else int(r["pitch_keycenter"])}
            out["rows"].append(row | measure(p, row["pitch_keycenter"]))
    out["double_pitch"] = [r["sample"] for r in out["rows"] if r["odd_vs_even_db"] < -30]
    out["half_pitch"] = [r["sample"] for r in out["rows"] if r["half_vs_whole_db"] > -6]
    Path(sys.argv[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("두 배 높이", out["double_pitch"], "/ 절반 높이", out["half_pitch"])


if __name__ == "__main__":
    main()
