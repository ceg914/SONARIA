#!/usr/bin/env python3
"""패치가 쓰는 원본 WAV의 음높이·크기·끝을 직접 잰다. 렌더 시험의 원인을 가르는 참고 자료이고 판정은 하지 않는다.

음높이는 배음 여러 개의 간격으로 구한다(가장 센 배음에서 30 dB 안에 든 1~7번째 배음의 f/k 중앙값).
그래서 기본음이 거의 없는 낮은 현에서도 옥타브를 잘못 짚지 않는다(렌더 시험 PE-02는 그 경우 틀린다. 명세 7장).
  python docs/ike/tools/ike_sample_check.py <패치.sfz> --out 결과.json
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ike_patch_probe as probe  # noqa: E402

db = lambda v: float(20 * np.log10(max(float(v), 1e-12)))  # noqa: E731


def harmonics(x, sr, midi):
    """(배음별 상대 크기 dB, 배음 간격으로 구한 센트 오차, 쓴 배음)"""
    f0 = 440 * 2 ** ((midi - 69) / 12)
    n = 1 << 19
    sp = np.abs(np.fft.rfft(x * np.hanning(len(x)), n))
    hz, lev, freq = sr / n, [], []
    for k in range(1, 8):
        if f0 * k > sr / 2.2:
            break
        a, b = int(f0 * k * 0.965 / hz), int(f0 * k * 1.035 / hz) + 1
        i = a + int(np.argmax(sp[a:b]))
        lev.append(sp[i]); freq.append(i * hz)
    rel = [round(db(v / max(lev)), 1) for v in lev]
    use = [k for k, r in enumerate(rel) if r >= -30]
    return rel, round(float(np.median([1200 * np.log2(freq[k] / (f0 * (k + 1))) for k in use])), 1), [k + 1 for k in use]


def check(sfz: Path) -> list[dict]:
    import soundfile as sf
    rows = []
    for r in sorted(probe.static_checks(sfz)["_regions"], key=lambda r: (r["_center"], r["_vel"])):
        x, sr = sf.read(r["_wav"], always_2d=True)
        a = np.abs(x).max(axis=1)
        i0 = int(np.argmax(a > 0.1 * a.max()))
        rel, cents, used = harmonics(x[i0 + int(0.1 * sr): i0 + int(2.1 * sr)].mean(axis=1), sr, r["_center"])
        rms = lambda y: db(np.sqrt((y ** 2).mean()))  # noqa: E731
        head = rms(x[i0: i0 + sr // 2])
        rows.append({"sample": Path(r["sample"].replace("\\", "/")).name, "keys": [r["_lo"], r["_hi"]], "root": r["_center"], "seconds": round(len(x) / sr, 2), "peak_dbfs": round(db(a.max()), 1),
                     "first_half_second_rms_dbfs": round(head, 1), "last_50ms_minus_start_db": round(rms(x[-int(0.05 * sr):]) - head, 1),
                     "harmonics_db": rel, "pitch_error_cents_from_harmonics": cents, "harmonics_used": used})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    rows = check(a.patch)
    a.out.write_text(json.dumps({"schema": "ike.sample_check.v1", "patch": a.patch.name, "patch_sha256": sha(a.patch), "script": "docs/ike/tools/ike_sample_check.py", "script_sha256": sha(__file__),
                                 "note": "판정 아님. 원본 WAV를 직접 잰 값", "samples": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print(r["sample"], r["keys"], r["first_half_second_rms_dbfs"], r["last_50ms_minus_start_db"], r["pitch_error_cents_from_harmonics"], r["harmonics_db"][0])


if __name__ == "__main__":
    main()
