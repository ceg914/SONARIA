#!/usr/bin/env python3
"""STEP 2 Windows 실기기 시험(S2-05h). 사용자 PC에서 실행한다. CI 결과로 대신하지 않는다.

하는 일
  1) 출력 장치·호스트 API 목록과 WASAPI 기본 장치, 샘플레이트별 지원 여부를 기록한다.
  2) 실제 음원 8트랙(있는 것: VSCO·FluidR3·MuseScore, 없으면 합성 사인 악기)을 WASAPI로 10분 연속 재생한다.
     underrun(PortAudio 출력 부족 플래그)·마감 초과·콜백 시간·메모리를 기록하고, 정지 뒤 남은 음을 확인한다.
  3) (대화형) 재생 중 사용 중인 출력 장치를 뽑게 한 뒤 복구(다른 장치로 다시 열기)와 재생 상태를 기록한다.
  4) 할당 계측(rt_alloc_probe_cxx, 전역 operator new 교체)을 실기기 PC에서 한 번 돌린다.
판정(docs/STEP_2_TEST_PLAN.md S2-05h): 10분 underrun 0, 남은 음 0, 분리 뒤 복구.
결과: artifacts/step2/windows_device/result.json(그대로 저장소 담당자에게 보내 주세요. 음원 경로는 파일 이름만 남김)

  python tools/windows/step2_device_test.py [--minutes 10] [--device "장치 이름"] [--no-unplug]
환경 변수: SONARIA_BUILD(기본 build\\win), SONARIA_DLL_DIRS(vcpkg bin), SONARIA_SAMPLES·SONARIA_SF2_FLUIDR3(음원 위치)
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("OMP_NUM_THREADS", "1")
OUT = ROOT / "artifacts" / "step2" / "windows_device"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10.0)
    ap.add_argument("--device", default="", help="장치 이름(비우면 WASAPI 기본 출력)")
    ap.add_argument("--buffer", type=int, default=256)
    ap.add_argument("--no-unplug", action="store_true", help="장치 분리 시험을 건너뜀")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    from run_long_playback import build_doc

    from bench_step1 import current_rss_mb
    from sonaria.audio import devices as D
    from sonaria.audio.service import AudioEngineService, DeviceSettings
    from sonaria.engine import native as N
    from sonaria.model.entities import LoopRange

    mod, st = N.load()
    if mod is None:
        print("엔진 모듈을 찾지 못했습니다. SONARIA_BUILD·SONARIA_DLL_DIRS를 확인하세요:", st.error_key)
        return 2
    result: dict = {"machine": {"platform": platform.platform(), "processor": platform.processor(), "cpu_count": os.cpu_count(),
                                "python": sys.version.split()[0]}, "build": mod.build_info(),
                    "portaudio": mod.portaudio_version(), "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    devices, apis = list(mod.list_devices()), list(mod.host_apis())
    result["host_apis"] = [h["name"] for h in apis]
    result["devices"] = [{k: d[k] for k in ("index", "name", "host_api", "max_output_channels", "default_sample_rate")} for d in devices]
    choice, notice = D.select(devices, apis, "Windows WASAPI" if a.device else "", a.device, sys.platform)
    result["chosen_device"] = {"name": choice.name, "host_api": choice.host_api, "null": choice.null, "notice": notice}
    if choice.null:
        result["status"] = "BLOCKED"
        result["reason"] = "출력 장치를 찾지 못함"
        (OUT / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print("출력 장치를 찾지 못했습니다.")
        return 2
    result["formats"] = list(mod.probe_formats(choice.index, [44100.0, 48000.0, 96000.0], a.buffer))
    print(f"장치: {choice.name} ({choice.host_api}), 버퍼 {a.buffer}")

    events = []
    doc, patches = build_doc()
    result["patches"] = [(n, e, Path(p).name, pr) for n, e, p, pr in patches]
    doc.loop = LoopRange(start_tick=0, end_tick=3840 * 8)
    svc = AudioEngineService(mod, worker_threads=4, search_dirs=[], notify=events.append)
    svc.load_project(doc.snapshot(), None).result()
    svc.open_device(DeviceSettings(choice.host_api, choice.name, 48000, a.buffer)).result()
    dev0 = svc.engine.device_stats(False)
    result["opened"] = {k: dev0[k] for k in ("device_name", "host_api", "actual_sample_rate", "requested_frames", "reported_output_latency")}
    result["worker_realtime_applied"] = svc.engine.worker_realtime_applied
    svc.set_loop(0, 3840 * 8, True)
    svc.play()
    t0 = time.monotonic()
    rss0 = current_rss_mb()
    samples = []
    print(f"{a.minutes:.0f}분 연속 재생 중입니다(소리가 납니다). 다른 프로그램은 평소처럼 써도 됩니다.")
    while time.monotonic() - t0 < a.minutes * 60:
        time.sleep(10)
        s = svc.engine.device_stats(False)
        samples.append({"t": round(time.monotonic() - t0), "underflows": s["underflow_flags"], "misses": s["deadline_misses"],
                        "callbacks": s["callbacks"], "rss_mb": round(current_rss_mb(), 1), "cpu_load": round(s["cpu_load"], 3)})
        print(f"  {samples[-1]['t']:4d}초  underrun {s['underflow_flags']}  마감 초과 {s['deadline_misses']}  CPU {s['cpu_load']:.2f}")
    fin = svc.engine.device_stats(True)
    svc.set_loop(0, 0, False)
    svc.pause()
    time.sleep(4)
    held = svc.engine.stats()["held_notes"]
    voices = sum(t["active_voices"] for t in svc.engine.tracks())
    result["playback"] = {"minutes": a.minutes, "callbacks": fin["callbacks"], "underflow_flags": fin["underflow_flags"],
                          "deadline_misses": fin["deadline_misses"], "p99_callback_us": round(fin["p99_callback_us"]),
                          "max_callback_us": round(fin["max_callback_us"]), "budget_us": round(fin["budget_us"]),
                          "min_callback_frames": fin["min_callback_frames"], "max_callback_frames": fin["max_callback_frames"],
                          "held_notes_after_stop": held, "voices_after_stop": voices, "rss_start_mb": round(rss0, 1),
                          "rss_end_mb": round(current_rss_mb(), 1), "track_blocks_dropped": svc.engine.stats()["track_blocks_dropped"],
                          "samples": samples}
    unplug = {"skipped": True}
    if not a.no_unplug:
        print("\n장치 분리 시험: 다시 재생합니다. 지금 쓰는 출력 장치(헤드폰·USB 등)를 뽑아 주세요. 30초 기다립니다.")
        svc.play()
        n0 = len(svc.recoveries)
        end = time.monotonic() + 30
        while time.monotonic() < end and len(svc.recoveries) == n0:
            time.sleep(0.2)
        unplug = {"skipped": False, "recovered": len(svc.recoveries) > n0, "recoveries": svc.recoveries[n0:],
                  "events": [(e.kind, e.key) for e in events[-6:]], "playing_after": svc.is_playing()}
        print("복구:", "됨" if unplug["recovered"] else "안 됨(분리를 감지하지 못했거나 다시 열지 못함)")
        print("장치를 다시 꽂아 주세요. 10초 뒤 마칩니다.")
        time.sleep(10)
        unplug["device_after"] = svc.engine.device_stats(False).get("device_name")
        svc.pause()
    result["unplug"] = unplug
    svc.shutdown()
    # 할당 계측(실기기 PC의 MSVC 런타임)
    exe = Path(os.environ.get("SONARIA_BUILD", ROOT / "build" / "win")) / "rt_alloc_probe_cxx.exe"
    if exe.is_file():
        p = subprocess.run([str(exe), patches[0][1], patches[0][2], str(patches[0][3]), "15", str(a.buffer), "4", "4", "step2"],
                           capture_output=True, text=True, timeout=600)
        line = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
        result["alloc_probe"] = json.loads(line[-1]) if line else {"error": p.stderr[-300:]}
    pb = result["playback"]
    ok = pb["underflow_flags"] == 0 and pb["held_notes_after_stop"] == 0 and pb["voices_after_stop"] == 0 and \
        (unplug.get("skipped") or unplug.get("recovered"))
    result["status"] = "PASS" if ok and not unplug.get("skipped") else ("FAIL" if not ok else "PASS(분리 시험 건너뜀)")
    (OUT / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\n판정:", result["status"], "→", OUT / "result.json")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
