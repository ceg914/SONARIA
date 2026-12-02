#!/usr/bin/env python3
"""STEP 2 ADDENDUM S2A-01 기준선 캡처.

ADDENDUM(이펙터 체인) 구현 전의 HEAD에서 한 번 실행해 결정적 신호의 SHA-256 해시를 남긴다.
구현 뒤 빈 체인·안정된 바이패스 상태에서 같은 신호를 같은 해시로 재현해야 S2A-01이 PASS다
(docs/STEP_2_TEST_PLAN.md ADDENDUM 장). 커밋 bfd3d35(ADDENDUM 작업 시작 직전)에서 실행했다.

결과: artifacts/step2/results/S2A-01_baseline.json(원본, Git 제외), docs/step2_evidence/results/에 사본.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("SONARIA_AUDIO_DEVICE", "null")

from step2.s2util import real_instruments, synth_instruments  # noqa: E402
from sonaria.engine import native as N  # noqa: E402

SR = 48000


def sha(x) -> str:
    return hashlib.sha256(x.tobytes()).hexdigest()


def main() -> int:
    mod, st = N.load("")
    if mod is None:
        print("네이티브 모듈 없음:", st)
        return 1
    inst = {**synth_instruments(), **real_instruments()}
    patches = []
    if "fluidr3" in inst:
        patches += [("fluidsynth", inst["fluidr3"], p) for p in (0, 40, 48, 73, 10)]
    if "vsco_harp" in inst and "sfizz" in mod.available_backends():
        patches.append(("sfizz", inst["vsco_harp"], 0))
    if "vsco_flute" in inst and "sfizz" in mod.available_backends():
        patches.append(("sfizz", inst["vsco_flute"], 0))
    real = bool(patches)
    if not patches:
        patches = [("fluidsynth", inst["sf2"], 0), ("sfizz", inst["sfz"], 0)]
    patches.append(("testpulse", "", 0))

    n_tracks = 8
    out = {"real_instruments": real, "patches": [(k, Path(p).name if p else "", pr) for k, p, pr in patches]}

    # 1) 결정적 오프라인 렌더: 멀티트랙 + stem, 스레드 1 vs 4 비트 동일, 마스터·stem 해시
    def build(threads: int):
        e = mod.Engine(48000.0, 4096, 960)
        ids = [e.add_track(f"t{i}", *patches[i % len(patches)][:2], 0, patches[i % len(patches)][2], 128, True, "standard")
               for i in range(n_tracks)]
        ev = []
        for t in ids:
            for b in range(16):
                for k in (0, 4, 7):
                    key = 48 + (t * 5 + b * 2 + k) % 36
                    ev += [(b * 960 + t * 3, t, "on", 0, key, 60 + (b * 7 + t) % 60), (b * 960 + 1700, t, "off", 0, key, 0)]
        e.set_events(ev)
        for t in ids:
            e.set_track_pan(t, -1.0 + (t % 9) * 0.25)
            e.set_track_gain_db(t, -3.0 + (t % 5))
        e.set_worker_threads(threads)
        e.play()
        master, stems = e.render_chunk(SR * 6, 256, ids)
        e.shutdown()
        return master, stems, ids

    m1, s1, ids = build(1)
    m4, s4, _ = build(4)
    out["offline_threads_identical"] = bool(m1.shape == m4.shape and (m1 == m4).all())
    out["offline_master_sha256"] = sha(m1)
    out["offline_master_peak_dbfs"] = round(20.0 * __import__("numpy").log10(max(1e-9, float(abs(m1).max()))), 2)
    out["offline_stem_sha256"] = {f"track{i}": sha(s1[i]) for i in range(len(s1))}
    out["offline_frames"] = int(m1.shape[0])

    # 2) null 장치 실시간 캡처(고정 블록 256): 한 트랙(testpulse)으로 짧게
    e = mod.Engine(48000.0, 4096, 960)
    t = e.add_track("a", "testpulse", "", 0, 0, 256, False, "standard")
    ev = [(b * 4800, t, "on", 0, 60, 90) for b in range(20)] + [(b * 4800 + 2000, t, "off", 0, 60, 0) for b in range(20)]
    e.set_events(ev)
    frames = 3 * SR
    e.enable_capture(frames)
    e.play()
    e.open_device(-1, 48000.0, 256, True)
    e.start_device()
    t_end = time.monotonic() + 10
    while time.monotonic() < t_end and e.device_stats(False)["callbacks"] * 256 < frames + 4096:
        time.sleep(0.05)
    e.stop_device()
    rt = e.take_capture()[:frames]
    e.shutdown()
    out["realtime_capture_sha256"] = sha(rt)
    out["realtime_capture_frames"] = int(rt.shape[0])

    out["sample_rate"] = SR
    out["source_commit"] = os.environ.get("SONARIA_BASELINE_COMMIT", "bfd3d35")
    out["captured_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")

    dst = ROOT / "artifacts" / "step2" / "results" / "S2A-01_baseline.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if "sha256" not in k or not isinstance(v, dict)}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
