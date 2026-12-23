#!/usr/bin/env python3
"""이명동음으로 겹친 글리산도처럼 같은 건반이 50 ms 간격으로 잇달아 나올 때 빠지는 음이 있는지 제품의 렌더 경로로 잰다.

비교 검토(harp/review.json)가 짚은 미시험 위험을 확인하는 추가 측정이다. 명세 3판의 판정 항목이 아니며 어떤 판정도 바꾸지 않는다.
방법: 홀수째 음만 친 렌더와 짝수째 음만 친 렌더를 더한 것과, 전부 친 렌더를 비교한다. 음이 서로를 끊지 않으면 둘은 같다.
  python docs/ike/tools/ike_regliss_check.py <패치.sfz> --build build/native --out 결과.json
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ike_export_matrix as X  # noqa: E402
import ike_harp_rules as H  # noqa: E402

STEP = 96  # 120 BPM에서 50 ms


def gliss_keys(pedals: dict[str, int], lo: int, hi: int) -> list[int]:
    """줄 번호 lo부터 hi까지 차례로 뜯을 때 나는 건반."""
    return [12 * (s // 7 + 1) + H.NATURAL[H.LETTERS[s % 7]] + pedals[H.LETTERS[s % 7]] for s in range(lo, hi + 1)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--build", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path[:0] = [str(a.build), str(X.REPO / "src")]
    import soundfile as sf
    import sonaria_native as native
    from sonaria.audio.render import RenderSettings, render_project

    def render(notes):
        with tempfile.TemporaryDirectory() as d:
            r = render_project(native, X.project(a.patch, [notes]), None, RenderSettings(path=Path(d) / "o.wav", bit_depth=32))
            return sf.read(r.files[0], dtype="float64")[0]

    dim7 = {"C": 0, "D": 1, "E": -1, "F": 1, "G": -1, "A": 0, "B": 1}  # 도 레# 미b 파# 솔b 라 시#
    songs = {"감7화음(같은 건반이 잇달아 나옴)": gliss_keys(dim7, 14, 44), "다장조(대조군, 겹침 없음)": gliss_keys(dict.fromkeys("CDEFGAB", 0), 14, 44)}
    rms = lambda x: float(np.sqrt((x ** 2).mean()))  # noqa: E731
    out = {}
    for name, keys in songs.items():
        for label, length in (("50 ms씩 끊어 적음", STEP), ("1초씩 겹쳐 적음", 1920)):
            notes = [(k, i * STEP, length) for i, k in enumerate(keys)]
            # 제품은 같은 건반이 겹치면 앞 음을 다음 음의 시작에서 뗀다(AD-04의 재발음 규칙). 나눠 렌더할 때도 그렇게 자른다
            cut = [(k, t, min([n] + [u - t for q, u, _ in notes[i + 1:] if q == k])) for i, (k, t, n) in enumerate(notes)]
            full, parts = render(notes), [render(cut[j::2]) for j in (0, 1)]
            n = min(map(len, (full, *parts)))
            res = 20 * np.log10(max(rms(full[:n] - parts[0][:n] - parts[1][:n]), 1e-12) / rms(full[:n]))
            out[f"{name}, {label}"] = {"notes": len(keys), "same_key_in_a_row": sum(x == y for x, y in zip(keys, keys[1:], strict=False)), "residual_db": round(float(res), 1)}
            print(name, label, out[f"{name}, {label}"])
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    a.out.write_text(json.dumps({"schema": "ike.regliss_check.v1", "patch": a.patch.name, "patch_sha256": sha(a.patch), "module_sha256": sha(native.__file__), "script": "docs/ike/tools/ike_regliss_check.py", "script_sha256": sha(__file__),
                                 "note": "판정 아님. 잔차가 아주 작으면 같은 건반을 잇달아 쳐도 앞 음이 끊기거나 빠지지 않는다는 뜻", "cases": out}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
