"""T20: 스케줄링 — 템포 변동·블록 경계·루프·연속/겹친 음표·정지 후 지속음 제거.

testpulse 정밀 시험은 C++ test_engine_core(CTest)가 맡고, 여기서는 같은 규칙을 Python 바인딩과
실제 백엔드(FluidSynth/sfizz/liquidsfz)에서 확인한다. '지속음 없음' = 일정 시간 후 활성 발음 0 + -90 dBFS 미만.
"""
import subprocess

import numpy as np
import pytest

import step0_common as C
import synth_probe as S

QUIET = 10 ** (-90 / 20)


def patches(fc):
    out = [("testpulse", "testpulse", "", 0)]
    if C.SF2_FLUIDR3.is_file():
        out.append(("fluidsynth_piano", "fluidsynth", str(C.SF2_FLUIDR3), 0))
    if C.SFZ_FLUTE_KS.is_file():
        for eng in ("sfizz", "liquidsfz"):
            if eng in fc.available_backends():
                out.append((f"{eng}_flute", eng, str(C.SFZ_FLUTE_KS), 0))
    return out


def scenario(fc, kind, path, prog, events, actions, total_s, tail_s=4.0):
    """actions: [(초, 메서드명, 인자...)]. 마지막 동작 이후 tail_s 동안 렌더해 지속음을 본다."""
    e = fc.Engine(48000.0, 4096, 960)
    t = e.add_track("x", kind, path, 0, prog, 256, True)
    e.set_events([(tick, t, *rest) for tick, *rest in events])
    e.play()
    done = 0
    parts = []
    for at, name, *args in actions:
        n = int(at * 48000) - done
        if n > 0:
            parts.append(e.render(n, 333))
            done += n
        getattr(e, name)(*args)
    n = int(total_s * 48000) - done
    if n > 0:
        parts.append(e.render(n, 333))
    tail = e.render(int(tail_s * 48000), 333)
    voices = e.tracks()[0]["active_voices"]
    st = e.stats()
    e.shutdown()
    last = tail[-48000:]
    return {"voices_end": voices, "tail_last_second_peak_dbfs": round(C.db(float(np.abs(last).max())), 1),
            "releases_sent": st["releases_sent"], "retriggers": st["retriggers"],
            "stuck": bool(voices != 0 or np.abs(last).max() >= QUIET)}


def test_t20_real_backends(fc):
    # C++ 정밀 시험 결과를 함께 기록
    ctest = subprocess.run(["ctest", "--test-dir", str(C.BUILD), "-R", "engine_core|tempo_map", "--output-on-failure"],
                           capture_output=True, text=True, timeout=120)
    sec = S.sec
    held = [(0, "cc", 0, 64, 127), (sec(0.1), "on", 0, 60, 100), (sec(0.1), "on", 0, 64, 100), (sec(0.1), "on", 0, 67, 100)]
    results = {}
    for label, kind, path, prog in patches(fc):
        r = {}
        # 1) 서스테인 페달을 누른 채 음표가 남아 있는 상태에서 정지
        r["stop_with_pedal"] = scenario(fc, kind, path, prog, held + [(sec(5.0), "off", 0, 60, 0)], [(1.0, "stop")], 1.5)
        # 2) 음표가 걸친 루프 경계(0~1초 루프, 음표는 0.5~3초) 후 루프 해제하고 정지
        loop_ev = [(sec(0.5), "on", 0, 72, 100), (sec(3.0), "off", 0, 72, 0)]
        r["loop_wrap"] = scenario(fc, kind, path, prog, loop_ev,
                                  [(0.0, "set_loop_ticks", 0, sec(1.0), True), (3.2, "set_loop_ticks", 0, 0, False),
                                   (3.3, "stop")], 3.5)
        # 3) 음표 중간으로 탐색(seek) 후 정지
        r["seek_mid_note"] = scenario(fc, kind, path, prog, [(sec(0.2), "on", 0, 62, 100), (sec(6.0), "off", 0, 62, 0)],
                                      [(0.8, "seek_tick", sec(4.0)), (1.2, "stop")], 1.5)
        # 4) 같은 음 겹침 + 연속 음(끝=시작)
        ov = [(sec(0.1), "on", 0, 65, 100), (sec(0.3), "on", 0, 65, 90), (sec(0.6), "off", 0, 65, 0),
              (sec(0.9), "off", 0, 65, 0), (sec(1.0), "on", 0, 67, 100), (sec(1.25), "off", 0, 67, 0),
              (sec(1.25), "on", 0, 67, 100), (sec(1.5), "off", 0, 67, 0)]
        r["overlap_same_pitch"] = scenario(fc, kind, path, prog, ov, [], 2.0)
        # 5) 템포 변화 구간을 지나는 재생 후 정지
        e_ev = [(i * 480, "on", 0, 60 + i % 12, 90) for i in range(16)] + [(i * 480 + 400, "off", 0, 60 + i % 12, 0) for i in range(16)]
        r["tempo_change"] = scenario(fc, kind, path, prog, e_ev, [(0.0, "set_tempo_map", [(0, 120.0), (3840, 72.0)]), (5.0, "stop")], 5.2)
        results[label] = r
    stuck = {k: [s for s, v in r.items() if v["stuck"]] for k, r in results.items()}
    retrig_ok = all(r["overlap_same_pitch"]["retriggers"] == 1 for r in results.values())
    ok = ctest.returncode == 0 and not any(stuck.values()) and retrig_ok
    C.record("T20", "PASS" if ok else "FAIL", {
        "ctest_returncode": ctest.returncode, "ctest_tail": ctest.stdout.strip().splitlines()[-4:],
        "criteria": "각 시나리오 종료 4초 후 활성 발음 0 그리고 마지막 1초 피크 < -90 dBFS; 겹친 같은 음 재발음 1회",
        "results": results, "stuck": stuck,
        "policy": {"stop": "보유 음표 note off + CC64=0 + 피치 벤드 중앙(릴리스 꼬리는 유지)",
                   "loop_wrap": "루프 끝 샘플에서 보유 음표 해제 후 시작점으로 이동(경계를 넘는 음은 잘림)",
                   "seek": "해제 후 이동, CC64만 chase. 음표 chase 없음",
                   "overlap": "같은 음 겹침은 재발음, note off는 마지막 짝에서만 전달"},
        "command": "pytest tests/step0/test_t20_scheduling.py"})
    assert ok, (stuck, ctest.stdout[-500:])
