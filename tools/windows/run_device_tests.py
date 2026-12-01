#!/usr/bin/env python3
"""사용자 Windows PC에서 실제 오디오 장치로 T07(연속 재생)·T09(장치 변경/분리 복구)를 실행한다.

  python tools/windows/run_device_tests.py --list
  python tools/windows/run_device_tests.py t07 --device 12 --minutes 10 --block 256
  python tools/windows/run_device_tests.py t09 --device 12 --fallback 7

T09는 사람이 직접 장치를 바꾸거나 빼야 한다. 안내 문구가 나오면 30초 안에 USB 오디오/헤드폰을 분리하거나
Windows 기본 출력 장치를 바꾼다. 스크립트는 스트림이 멈춘 것을 감지하면 --fallback 장치로 옮겨 재생을 이어 가고,
남는 음(stuck note)이 없는지 확인한다. 결과는 artifacts/step0/results/T07_W_*.json, T09_W.json.
API 키나 사용자 경로는 기록하지 않는다(장치 이름과 호스트 API만 기록).
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "prototypes" / "step0" / "python"))
sys.path.insert(0, str(ROOT / "tools"))
import step0_common as C  # noqa: E402

fc = C.load_engine_module()


def build(offline=False):
    import run_realtime_step0 as R  # 같은 8트랙 구성(STEP 0 T07과 동일)

    return R.build(offline=offline)


def device_info(idx):
    for d in fc.list_devices():
        if d["index"] == idx:
            return d
    raise SystemExit(f"장치 {idx}를 찾을 수 없습니다. --list로 확인하세요")


def t07(a):
    dev = device_info(a.device)
    e, ids, loop_ticks = build()
    e.set_loop_ticks(0, loop_ticks, True)
    e.play()
    e.open_device(a.device, 48000.0, a.block, False)
    t0 = time.time()
    e.start_device()
    voices = []
    while time.time() - t0 < a.minutes * 60:
        time.sleep(1.0)
        voices.append(sum(t["active_voices"] for t in e.tracks()))
        if not e.device_stats()["stream_active"]:
            break
    e.stop_device()
    ds = e.device_stats()
    st = e.stats()
    e.close_device()
    e.shutdown()
    ok = ds["underflow_flags"] == 0 and ds["deadline_misses"] == 0 and st["non_finite_samples"] == 0
    C.record(f"T07_W_{a.block}", "PASS" if ok else "FAIL", {
        "device": {k: dev[k] for k in ("name", "host_api", "default_sample_rate", "default_low_latency")},
        "platform": platform.platform(), "minutes": a.minutes, "block": a.block, "device_stats": ds, "engine_stats": st,
        "max_active_voices": max(voices) if voices else 0,
        "criteria": "PortAudio underflow 0, 처리 시간 > 버퍼 길이 0, NaN/Inf 0",
        "command": f"python tools/windows/run_device_tests.py t07 --device {a.device} --minutes {a.minutes} --block {a.block}"})
    print(json.dumps({"ok": ok, **{k: ds[k] for k in ("callbacks", "underflow_flags", "deadline_misses", "p99_callback_us", "max_callback_us", "actual_sample_rate", "reported_output_latency")}}, ensure_ascii=False))


def t09(a):
    log = []
    e, ids, loop_ticks = build()
    e.set_loop_ticks(0, loop_ticks, True)
    e.play()
    e.open_device(a.device, 48000.0, a.block, False)
    e.start_device()
    time.sleep(3)
    log.append({"step": "재생 시작", "callbacks": e.device_stats()["callbacks"]})
    print("지금 30초 안에 출력 장치를 분리하거나 Windows 기본 출력 장치를 바꾸세요...")
    t0, failed_at = time.time(), None
    while time.time() - t0 < 30:
        time.sleep(0.5)
        if not e.device_stats()["stream_active"]:
            failed_at = round(time.time() - t0, 1)
            break
    log.append({"step": "장치 변화 감시", "stream_stopped_after_s": failed_at, "last_error": e.device_stats()["last_error"]})
    e.stop()
    e.close_device()
    e.open_device(a.fallback, 48000.0, a.block, False)
    e.start_device()
    time.sleep(0.5)
    v0 = sum(t["active_voices"] for t in e.tracks())
    time.sleep(13)
    v1 = sum(t["active_voices"] for t in e.tracks())
    e.play()
    time.sleep(3)
    vplay = sum(t["active_voices"] for t in e.tracks())
    e.stop()
    time.sleep(13)
    vend = sum(t["active_voices"] for t in e.tracks())
    ds = e.device_stats()
    e.stop_device()
    e.close_device()
    e.shutdown()
    log.append({"step": "대체 장치로 전환 후", "voices_0_5s": v0, "voices_13s": v1, "voices_playing": vplay, "voices_after_stop_13s": vend,
                "fallback_device": device_info(a.fallback)["name"], "underflows": ds["underflow_flags"]})
    ok = failed_at is not None and v1 == 0 and vend == 0 and vplay > 0
    C.record("T09_W", "PASS" if ok else "FAIL", {"steps": log, "platform": platform.platform(),
                                                 "note": "stream_stopped_after_s가 None이면 장치 변화를 감지하지 못한 것(사람이 장치를 바꾸지 않았거나 PortAudio가 감지 못함)",
                                                 "command": f"python tools/windows/run_device_tests.py t09 --device {a.device} --fallback {a.fallback}"})
    print(json.dumps({"ok": ok, "steps": log}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", nargs="?", choices=["t07", "t09"])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--device", type=int, default=-1)
    ap.add_argument("--fallback", type=int, default=-1)
    ap.add_argument("--minutes", type=float, default=10.0)
    ap.add_argument("--block", type=int, default=256)
    a = ap.parse_args()
    if a.list or not a.what:
        for d in fc.list_devices():
            print(f"{d['index']:3d}  [{d['host_api']}]  {d['name']}  (기본 {d['default_sample_rate']:.0f} Hz, 저지연 {d['default_low_latency']*1000:.1f} ms)")
        sys.exit(0)
    {"t07": t07, "t09": t09}[a.what](a)
