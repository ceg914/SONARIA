#!/usr/bin/env python3
"""원본 WAV마다 명세 4판의 음높이 계산(ike_pitch)을 돌려 정답과 견준다. 정답은 SFZ의 pitch_keycenter다.

  python docs/ike/tools/ike_pitch_recordings.py <패치.sfz> --out 결과.json
창은 PE-02와 같다: 0.3~1.0초, 그만큼 길지 않으면 0.05초부터 피크보다 30 dB 작아지기까지. 견주려고 다른 창(가장 큰 값의 10%를 넘는 구간)도 함께 적는다.
"""
import argparse
import hashlib
import json
from pathlib import Path

import ike_patch_probe as probe
import ike_pitch
import numpy as np
import soundfile as sf


def windows(x, sr):
    a = np.abs(x).max(axis=1)
    end = int(np.nonzero(a > a.max() * 10 ** (-30 / 20))[0][-1])
    seg = x[int(0.3 * sr):min(sr, end)]
    pe02 = seg if len(seg) >= 0.2 * sr else x[int(0.05 * sr):end]
    loud = np.nonzero(a >= 0.1 * a.max())[0]
    return {"pe02": pe02, "loud": x[loud[0]:loud[-1]] if len(x) < 1.5 * sr else x[loud[0] + int(0.3 * sr):loud[0] + sr]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    rows = []
    for wav, center in sorted({(r["_wav"], r["_center"]) for r in probe.static_checks(a.patch)["_regions"]}):
        x, sr = sf.read(wav, always_2d=True)
        row = {"sample": wav.name, "pitch_keycenter": center, "seconds": round(len(x) / sr, 2)}
        for k, seg in windows(x, sr).items():
            r = ike_pitch.estimate(seg, sr)
            row[k] = None if not r else {"cents": round(ike_pitch.cents(r["hz"], center), 1), "score": float(r["score"]), "fundamental_db": float(r["fundamental_db"])}
        rows.append(row)
    ok = {k: sum(bool(r[k]) and abs(r[k]["cents"]) <= 50 for r in rows) for k in ("pe02", "loud")}
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    a.out.write_text(json.dumps({"schema": "ike.pitch_recordings.v1", "patch": a.patch.name, "patch_sha256": sha(a.patch), "script": "docs/ike/tools/ike_pitch_recordings.py", "script_sha256": sha(__file__),
                                 "pitch_script_sha256": sha(ike_pitch.__file__), "within_cents": 50, "recordings": len(rows), "right": ok, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(rows), ok)
    for r in rows:
        if any(not r[k] or abs(r[k]["cents"]) > 50 for k in ("pe02", "loud")):
            print(r)


if __name__ == "__main__":
    main()
