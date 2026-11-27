#!/usr/bin/env python3
"""STEP 0 실시간 출력 시험 실행기(T07/T09/T21). 결과는 artifacts/step0/results/*.json.

  python tools/run_realtime_step0.py t21              # 실시간(null 장치) 캡처 vs 오프라인 렌더
  python tools/run_realtime_step0.py t07 --minutes 10 --block 256
  python tools/run_realtime_step0.py t07sweep --seconds 60
  python tools/run_realtime_step0.py t09              # 장치 변경/실패 복구(PortAudio 가상 장치 + null)

실제 Windows 오디오 장치(WASAPI)에서 실행한 결과가 아니다. 장치는 결과 파일의 device_stats에 기록된다.
"""
from __future__ import annotations

import argparse
import os
import resource
import signal
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402
import synth_probe as S  # noqa: E402

fc = C.load_engine_module()

TRACKS = [
    ("piano_sf2", "fluidsynth", C.SF2_FLUIDR3, 0),
    ("musicbox_sf2", "fluidsynth", C.SF2_FLUIDR3, 10),
    ("organ_sf2", "fluidsynth", C.SF2_FLUIDR3, 19),
    ("strings_sf3", "fluidsynth", C.SF3_MUSESCORE, 48),
    ("harp_sfizz", "sfizz", C.SFZ_HARP, 0),
    ("flute_sfizz", "sfizz", C.SFZ_FLUTE_KS, 0),
    ("harp_liquidsfz", "liquidsfz", C.SFZ_HARP, 0),
    ("flute_liquidsfz", "liquidsfz", C.SFZ_FLUTE_KS, 0),
]


def build(offline: bool, bars: int = 16):
    e = fc.Engine(48000.0, 4096, 960)
    ids = [e.add_track(n, k, str(p), 0, prog, 256, offline) for n, k, p, prog in TRACKS]
    ev = []
    scale = [60, 62, 64, 65, 67, 69, 71, 72]
    for i, tid in enumerate(ids):
        for b in range(bars):
            for j in range(8):  # 8분음표, 트랙마다 화음 2성
                t0 = b * 3840 + j * 480 + (i * 37) % 120
                for dk in (0, 4 if i % 2 else 7):
                    key = scale[(j + b + i) % 8] + dk - (12 if i in (0, 3) else 0)
                    ev += [(t0, tid, "on", 0, key, 60 + (j * 9 + i * 5) % 60), (t0 + 900, tid, "off", 0, key, 0)]
            if i == 0 and b % 2 == 0:
                ev += [(b * 3840, tid, "cc", 0, 64, 127), (b * 3840 + 3600, tid, "cc", 0, 64, 0)]
    e.set_events(ev)
    return e, ids, bars * 3840


def t21(args):
    seconds = 8.0
    n = int(seconds * 48000)
    out = {}
    for label, offline_rt in (("rt_same_config", True), ("rt_live_streaming", False)):
        ref, _, _ = build(offline=True)
        ref.play()
        a = ref.render(n, 256)
        ref.shutdown()
        e, _, _ = build(offline=offline_rt)
        e.enable_capture(n)
        e.play()  # 첫 콜백에서 재생 시작
        e.open_device(-1, 48000.0, 256, True)
        e.start_device()
        time.sleep(seconds + 0.5)
        e.stop_device()
        b = e.take_capture()
        ds = e.device_stats()
        e.close_device()
        e.shutdown()
        m = min(len(a), len(b))
        diff = np.abs(a[:m] - b[:m])
        out[label] = {"frames_compared": m, "bit_identical": bool(np.array_equal(a[:m], b[:m])),
                      "max_abs_diff": float(diff.max()) if m else None,
                      "diff_rms_db": C.db(C.rms(a[:m] - b[:m])) if m else None,
                      "first_diff_sample": int(np.argmax(diff.max(axis=1) > 0)) if m and diff.max() > 0 else None,
                      "device": ds["backend"], "callbacks": ds["callbacks"]}
    # 블록 크기만 다른 오프라인 렌더 비교(256 vs 1000)
    r1, _, _ = build(offline=True)
    r1.play()
    x1 = r1.render(n, 256)
    r1.shutdown()
    r2, _, _ = build(offline=True)
    r2.play()
    x2 = r2.render(n, 1000)
    r2.shutdown()
    out["offline_block_256_vs_1000"] = {"bit_identical": bool(np.array_equal(x1, x2)),
                                        "max_abs_diff": float(np.abs(x1 - x2).max()),
                                        "diff_rms_db": C.db(C.rms(x1 - x2))}
    ok = out["rt_same_config"]["bit_identical"]
    C.record("T21", "PASS" if ok else "FAIL", {
        "scope": "동일 코어(Engine::process) 사용 확인 + null 장치 콜백 캡처와 오프라인 렌더 비교. 실제 장치 출력 캡처(루프백)는 BLOCKED",
        "results": out, "command": "python tools/run_realtime_step0.py t21"})
    print(out)


def sample_proc():
    ru = resource.getrusage(resource.RUSAGE_SELF)
    return ru.ru_utime + ru.ru_stime, ru.ru_maxrss / 1024.0


def t07(args, minutes=None, block=None, record_id=None):
    minutes = minutes if minutes is not None else args.minutes
    block = block if block is not None else args.block
    rt = bool(getattr(args, "rt", False))
    record_id = record_id or ("T07_null_rt" if rt else "T07_null")
    e, ids, loop_ticks = build(offline=False)
    e.set_loop_ticks(0, loop_ticks, True)
    e.play()
    e.open_device(-1, 48000.0, block, True, 0.0, rt)
    cpu0, _ = sample_proc()
    t0 = time.time()
    e.start_device()
    max_voices, samples = 0, []
    end = t0 + minutes * 60
    while time.time() < end:
        time.sleep(1.0)
        v = sum(t["active_voices"] for t in e.tracks())
        max_voices = max(max_voices, v)
        samples.append(v)
    e.stop_device()
    wall = time.time() - t0
    cpu1, rss = sample_proc()
    ds = e.device_stats()
    dur = e.device_durations()
    cpu = e.device_cpu_durations()
    np.save(C.ARTIFACTS / f"{record_id}_callback_us.npy", dur)
    np.save(C.ARTIFACTS / f"{record_id}_callback_cpu_us.npy", cpu)
    budget = 1e6 * block / 48000
    over = np.nonzero(dur > budget)[0]
    spikes = {"count_over_budget": int(len(over)),
              "first_over_budget_seconds": [round(float(i) * block / 48000, 2) for i in over[:20]],
              "count_over_budget_after_first_10s": int((over > 10 * 48000 / block).sum()),
              "top10_us": [round(float(v), 1) for v in np.sort(dur)[-10:]],
              "cpu_time_of_over_budget_callbacks_us_max": round(float(cpu[over].max()), 1) if len(over) else None,
              "over_budget_where_cpu_also_over": int((cpu[over] > budget).sum()) if len(over) else 0,
              "cpu_us_p99": round(float(np.percentile(cpu, 99)), 1), "cpu_us_max": round(float(cpu.max()), 1),
              "interpretation": "벽시계 시간만 길고 스레드 CPU 시간이 짧으면 처리량이 아니라 선점(스케줄링)으로 늦어진 것"}
    st = e.stats()
    e.close_device()
    e.shutdown()
    res = {"minutes": minutes, "block": block, "tracks": len(TRACKS), "wall_seconds": round(wall, 1), "realtime_priority_requested": rt,
           "device_stats": ds, "engine_stats": st, "max_active_voices_sampled_1s": max_voices,
           "mean_active_voices": round(float(np.mean(samples)), 1) if samples else 0,
           "process_cpu_percent_of_one_core": round(100 * (cpu1 - cpu0) / wall, 1),
           "max_rss_mb": round(rss, 1), "spikes": spikes, "sample_size_note": "VSCO 하프/플루트 일부 + FluidR3(148MB) + MuseScore Lite SF3(40MB)",
           "underrun_method": "null 장치: 콜백 완료 시각이 다음 버퍼 마감(벽시계)을 넘기면 1회. deadline_misses: 콜백 처리시간 > 버퍼 길이"}
    ok = ds["underflow_flags"] == 0 and ds["deadline_misses"] == 0 and st["non_finite_samples"] == 0
    C.record(record_id, "PASS" if ok else "FAIL", {**res, "command": f"python tools/run_realtime_step0.py t07 --minutes {minutes} --block {block}" + (" --rt" if rt else ""),
                                                   "scope": "null(벽시계) 장치. 실제 Windows 장치의 T07은 BLOCKED"})
    print({k: res[k] for k in ("block", "wall_seconds", "max_active_voices_sampled_1s", "process_cpu_percent_of_one_core")},
          {k: ds[k] for k in ("callbacks", "underflow_flags", "deadline_misses", "max_callback_us", "p95_callback_us", "p99_callback_us", "budget_us")})
    return ok


def t07sweep(args):
    rows = {}
    for b in (128, 256, 512, 1024, 2048):
        t07(args, minutes=args.seconds / 60.0, block=b, record_id=f"T07_null_sweep_{b}")
        rows[b] = str(C.RESULTS / f"T07_null_sweep_{b}.json")
    print(rows)


def pulse_running() -> bool:
    return subprocess.run(["pactl", "info"], capture_output=True).returncode == 0


def t09(args):
    """장치 A(PortAudio/pulse 가상 장치) → 실패 주입(pulseaudio 강제 종료) → 장치 B(null)로 전환 → 정지/재개."""
    log = []
    res = {"steps": log}
    e, ids, loop_ticks = build(offline=False)
    e.set_loop_ticks(0, loop_ticks, True)
    pa_dev = None
    if pulse_running():
        for d in fc.list_devices():
            if d["name"] == "pulse":
                pa_dev = d["index"]
    if pa_dev is None:
        res["portaudio"] = "가상 장치(pulse) 없음 — PortAudio 실패 주입 단계 BLOCKED"
    else:
        e.open_device(pa_dev, 48000.0, 512, False)
        e.play()
        e.start_device()
        time.sleep(3)
        s1 = e.device_stats()
        log.append({"step": "portaudio 재생 3초", "callbacks": s1["callbacks"], "active": s1["stream_active"]})
        # 실패 주입: 사운드 서버 강제 종료
        subprocess.run(["pkill", "-9", "pulseaudio"])
        time.sleep(2)
        c_before = e.device_stats()["callbacks"]
        time.sleep(2)
        s2 = e.device_stats()
        log.append({"step": "pulseaudio 강제 종료 후 4초", "callbacks_delta_last2s": s2["callbacks"] - c_before,
                    "stream_active": s2["stream_active"], "last_error": s2["last_error"], "process_alive": True})
        e.stop()  # 장치가 멈춘 상태에서도 명령은 큐에 쌓여야 한다
        t0 = time.time()
        e.close_device()
        log.append({"step": "PortAudio 장치 닫기", "seconds": round(time.time() - t0, 2)})
    # 장치 B(null)로 전환 후 재개
    e.open_device(-1, 48000.0, 256, True)
    e.start_device()
    time.sleep(0.5)
    v_after_stop = sum(t["active_voices"] for t in e.tracks())
    time.sleep(13)  # 하프 릴리스(12초) 이후
    v_tail = sum(t["active_voices"] for t in e.tracks())
    log.append({"step": "null 장치로 전환, 정지 명령 반영 후", "active_voices_0.5s": v_after_stop,
                "active_voices_13.5s": v_tail, "playing": e.playing})
    e.play()
    time.sleep(3)
    s3 = e.device_stats()
    v_play = sum(t["active_voices"] for t in e.tracks())
    e.stop()
    time.sleep(13)
    v_end = sum(t["active_voices"] for t in e.tracks())
    log.append({"step": "null 장치에서 재개 3초 후 정지", "callbacks": s3["callbacks"], "active_voices_playing": v_play,
                "active_voices_13s_after_stop": v_end, "underflows": s3["underflow_flags"]})
    e.stop_device()
    e.close_device()
    e.shutdown()
    ok = v_tail == 0 and v_end == 0 and v_play > 0
    res["stuck_notes"] = not ok
    status = "PASS" if ok else "FAIL"
    C.record("T09_virtual", status, {**res, "scope": "가상 장치(PulseAudio null sink via ALSA) 실패 주입 + null 장치 전환. 실제 USB/WASAPI 장치 분리는 BLOCKED",
                                     "command": "python tools/run_realtime_step0.py t09"})
    print(res)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["t21", "t07", "t07sweep", "t09"])
    ap.add_argument("--minutes", type=float, default=10.0)
    ap.add_argument("--block", type=int, default=256)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--rt", action="store_true", help="null 장치 스레드 SCHED_FIFO(Linux)")
    a = ap.parse_args()
    {"t21": t21, "t07": t07, "t07sweep": t07sweep, "t09": t09}[a.what](a)
