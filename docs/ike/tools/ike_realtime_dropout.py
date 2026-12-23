#!/usr/bin/env python3
"""가상 장치(null)로 실시간 재생을 녹음해 소리가 빠지는지 잰다(TD-33). 측정만 하고 합격·불합격은 없다.

방법: docs/ike/IKE_P051_TEST_PLAN.md 2장. 같은 단선율을 부하 없이 6번, CPU 부하 상태로 12번 녹음하고, 샘플을 전부 메모리에 올린
오프라인 렌더와 0.1초 창의 크기를 비교해 3 dB 넘게 준 창이 있는 녹음을 센다. 실제 오디오 장치에서 잰 것이 아니다.
  python docs/ike/tools/ike_realtime_dropout.py <패치.sfz> --out 결과.json
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_export_matrix import KEYS, Load, ram_copy  # noqa: E402

SR, BLOCK, STEP = 48000, 256, 24000  # 음마다 0.5초


def engine(sn, sfz, offline):
    e = sn.Engine(float(SR), 4096, 960)
    t = e.add_track("p", "sfizz", str(sfz), 0, 0, 256, offline, "standard")
    ev = [(i * 960, t, "on", 0, k, 90) for i, k in enumerate(KEYS)] + [(i * 960 + 900, t, "off", 0, k, 0) for i, k in enumerate(KEYS)]
    e.set_events(sorted(ev))
    return e


def record(sn, sfz, frames):
    e = engine(sn, sfz, False)
    time.sleep(1.0)  # 앞부분을 읽는 로딩이 끝나기를 기다린다. 나머지 읽기는 재생 중에 일어난다
    e.enable_capture(frames)
    e.play()
    e.open_device(-1, float(SR), BLOCK, True)
    e.start_device()
    end = time.monotonic() + 3 * frames / SR
    while time.monotonic() < end and e.device_stats(False)["callbacks"] * BLOCK < frames + 4096:
        time.sleep(0.02)
    late = e.device_stats(False)["deadline_misses"]
    e.stop_device()
    x = np.asarray(e.take_capture())[:frames]
    e.shutdown()
    return x, late


def levels(x):
    w = SR // 10
    n = len(x) // w
    return 20 * np.log10(np.maximum(np.sqrt((x[: n * w].reshape(n, w, 2) ** 2).mean(axis=(1, 2))), 1e-9))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path)
    ap.add_argument("--build", type=Path, default=Path(__file__).resolve().parents[3] / "build" / "native")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    sys.path.insert(0, str(a.build))
    import sonaria_native as sn
    frames = STEP * len(KEYS)
    with tempfile.TemporaryDirectory() as d:
        e = engine(sn, ram_copy(a.patch, Path(d)), True)
        e.play()
        ref = levels(np.asarray(e.render(frames, BLOCK)))
        e.shutdown()
    audible = ref > ref.max() - 50
    res = {}
    for name, n, load in (("idle", 6, contextlib.nullcontext()), ("loaded", 12, Load())):
        rows = []
        with load:
            for _ in range(n):
                x, late = record(sn, a.patch, frames)
                drop = (ref - levels(x))[audible[: len(x) // (SR // 10)]] if len(x) == frames else np.array([999.0])
                rows.append({"windows_over_3db": int((drop > 3).sum()), "worst_drop_db": round(float(drop.max()), 1), "deadline_misses": int(late)})
        res[name] = {"recordings": n, "with_dropout": sum(r["windows_over_3db"] > 0 for r in rows), "windows_compared": int(audible.sum()), "runs": rows}
        print(name, res[name]["with_dropout"], "/", n, [r["windows_over_3db"] for r in rows])
    out = json.loads(a.out.read_text(encoding="utf-8")) if a.out.is_file() else {"schema": "ike.realtime_dropout.v1", "script": "docs/ike/tools/ike_realtime_dropout.py", "note": "측정만. 가상 장치, 리눅스 컨테이너. 실제 오디오 장치는 미검증", "patches": {}}
    out["patches"][a.patch.stem] = {"patch_sha256": hashlib.sha256(a.patch.read_bytes()).hexdigest(), **res}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
