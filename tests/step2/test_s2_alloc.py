"""S2-08 실시간 경로 무할당. 기준: docs/STEP_2_TEST_PLAN.md 6장.

S2-08a: glibc malloc 가로채기(rt_alloc_probe, Linux). STEP 0.5의 21개 조건 + STEP 2 시나리오(ilc=2).
S2-08b: 전역 operator new/delete 교체(rt_alloc_probe_cxx, Windows·Linux). 다른 DLL의 malloc은 셀 수 없다.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from .s2util import build_dir, real_instruments, record, synth_instruments

SECONDS = int(os.environ.get("SONARIA_PROBE_SECONDS", "20"))
STEP2_SECONDS = int(os.environ.get("SONARIA_PROBE_STEP2_SECONDS", "15"))


def _backends():
    inst = {**synth_instruments(), **real_instruments()}
    out = [("testpulse", "testpulse", "-", 0), ("fluidsynth_test_sine", "fluidsynth", inst["sf2"], 0),
           ("sfizz_test_sine", "sfizz", inst["sfz"], 0)]
    blocked = []
    for label, kind, key in (("fluidsynth_sf2", "fluidsynth", "fluidr3"), ("fluidsynth_sf3", "fluidsynth", "musescore_sf3"),
                             ("sfizz_harp", "sfizz", "vsco_harp"), ("liquidsfz_harp", "liquidsfz", "vsco_harp"),
                             ("sfizz_flute", "sfizz", "vsco_flute"), ("liquidsfz_flute", "liquidsfz", "vsco_flute")):
        if key in inst:
            out.append((label, kind, inst[key], 0))
        else:
            blocked.append(label)
    return out, blocked


def _run(cmd, timeout=900):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    line = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
    if p.returncode != 0 or not line:
        return {"error": (p.stderr or p.stdout)[-400:], "returncode": p.returncode}
    return json.loads(line[-1])


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="glibc 전용 계측")
def test_s2_08a_glibc_probe(native):
    probe = build_dir() / "rt_alloc_probe"
    if not probe.is_file():
        record("S2-08a", "BLOCKED", {"reason": f"{probe} 없음"})
        pytest.skip("계측기 없음")
    backends, blocked = _backends()
    available = native.available_backends()
    modes = {"base": (0, 1, 1, SECONDS), "ilc": (1, 1, 1, SECONDS), "ilc_par4": (1, 4, 4, SECONDS), "step2_par4": (2, 4, 4, STEP2_SECONDS)}
    runs, ok = [], True
    for label, kind, path, prog in backends:
        if kind not in available:
            blocked.append(f"{label}(빌드에 없음)")
            continue
        for mode, (ilc, threads, tracks, secs) in modes.items():
            r = _run([str(probe), kind, str(path), str(prog), str(secs), "256", str(ilc), str(threads), str(tracks)])
            r.update(backend=label, mode=mode)
            if "error" in r:
                r["pass"] = False
            else:
                passed = r["mallocs_after_first_second"] == 0 and r["mallocs_first_second"] == 0 and r["control_mallocs_own"] > 0
                if kind == "fluidsynth":
                    passed &= r["control_mallocs_shared_lib"] > 0
                if threads > 1:
                    passed &= r["worker_hook_starts"] == threads - 1 and r["control_mallocs_worker"] >= threads - 1
                r["pass"] = passed
            ok &= r["pass"]
            runs.append(r)
    record("S2-08a", "PASS" if ok else "FAIL", {"runs": runs, "blocked_backends": blocked, "seconds": SECONDS,
                                                "step2_seconds": STEP2_SECONDS,
                                                "criterion": "오디오·작업 스레드 할당 0(처음 1초와 그 뒤 모두), 양성 대조군(실행 파일·공유 라이브러리·작업 스레드)을 모두 잡음",
                                                "step2_scenario": "보정·반복 + 메트로놈·카운트인, 오디오 클립, 재생 중 타임라인 교체, 믹서 명령, 실시간 음표, 패닉, "
                                                                  "마감 정책(강제), 미터 읽기, 재생 중 트랙 추가·제거(실제 블록 길이마다 처리)"})
    assert ok, [r for r in runs if not r.get("pass")][:3]


def test_s2_08b_cxx_probe(native):
    exe = build_dir() / ("rt_alloc_probe_cxx.exe" if os.name == "nt" else "rt_alloc_probe_cxx")
    if not exe.is_file():
        record("S2-08b", "BLOCKED", {"reason": f"{exe} 없음"})
        pytest.skip("계측기 없음")
    inst = synth_instruments()
    cases = [("testpulse", "testpulse", "-")]
    if "fluidsynth" in native.available_backends():
        cases.append(("fluidsynth_test_sine", "fluidsynth", inst["sf2"]))
    if "sfizz" in native.available_backends():
        cases.append(("sfizz_test_sine", "sfizz", inst["sfz"]))
    runs, ok = [], True
    for label, kind, path in cases:
        for scenario, threads, tracks in (("base", 1, 1), ("ilc", 4, 4), ("step2", 4, 4)):
            r = _run([str(exe), kind, str(path), "0", str(STEP2_SECONDS if scenario == "step2" else 10), "256", str(threads),
                      str(tracks), scenario])
            r.update(backend=label)
            if "error" in r:
                r["pass"] = False
            else:
                r["pass"] = (r["news_total"] == 0 and r["audio_positive_control"] >= 1
                             and (threads == 1 or r["worker_positive_control"] >= threads - 1) and r["clean_shutdown"])
            ok &= r["pass"]
            runs.append(r)
    record("S2-08b", "PASS" if ok else "FAIL", {"runs": runs, "platform": sys.platform,
                                                "limit": "전역 operator new/delete 교체: 같은 실행 파일(엔진·sfizz 정적 링크)의 C++ 할당만 센다. "
                                                         "FluidSynth DLL·CRT 안의 malloc은 이 도구로 셀 수 없다(Linux는 S2-08a가 malloc까지 셈)",
                                                "criterion": "오디오·작업 스레드 C++ 할당 0, 양성 대조군(콜백 안 new, 작업 스레드 new) 검출"})
    assert ok, [r for r in runs if not r.get("pass")][:3]


# ---------------------------------------------------------------- S2A-09(ADDENDUM)
# step2(ilc=2 / scenario="step2") 자체는 바꾸지 않는다. 체인 추가·제거·순서바꿈·파라미터 변경·바이패스는
# 새 시나리오(glibc: ilc=3, cxx: "step2_chain")로만 추가해, 기존 S2-08a·b가 재는 것과 뒤섞이지 않게 한다.
# 두 계측기 결과를 한 record() 호출에 같이 담는다(record는 파일을 통째로 덮어써서, test_id가 같은 두 번째
# 호출이 첫 번째 결과를 지워 버리기 때문).
def test_s2a_09_chain_alloc(native):
    runs, ok, blocked = [], True, []
    probe = build_dir() / "rt_alloc_probe"
    if sys.platform.startswith("linux") and probe.is_file():
        r = _run([str(probe), "testpulse", "-", "0", str(STEP2_SECONDS), "256", "3", "4", "8"])
        r.update(tool="rt_alloc_probe(ilc=3)")
        r["pass"] = ("error" not in r and r["mallocs_after_first_second"] == 0 and r["mallocs_first_second"] == 0
                     and r["control_mallocs_own"] > 0 and r["worker_hook_starts"] == 3 and r["control_mallocs_worker"] >= 3)
        ok &= r["pass"]
        runs.append(r)
    elif sys.platform.startswith("linux"):
        blocked.append("rt_alloc_probe 없음")
    exe = build_dir() / ("rt_alloc_probe_cxx.exe" if os.name == "nt" else "rt_alloc_probe_cxx")
    if exe.is_file():
        r = _run([str(exe), "testpulse", "-", "0", str(STEP2_SECONDS), "256", "4", "8", "step2_chain"])
        r.update(tool="rt_alloc_probe_cxx(step2_chain)")
        r["pass"] = ("error" not in r and r["news_total"] == 0 and r["audio_positive_control"] >= 1
                     and r["worker_positive_control"] >= 3 and r["clean_shutdown"])
        ok &= r["pass"]
        runs.append(r)
    else:
        blocked.append("rt_alloc_probe_cxx 없음")
    if not runs:
        record("S2A-09", "BLOCKED", {"reason": "; ".join(blocked)})
        pytest.skip("계측기 없음")
    record("S2A-09", "PASS" if ok else "FAIL",
          {"runs": runs, "blocked": blocked, "platform": sys.platform,
           "criterion": "재생 중 트랙·마스터 체인 추가·제거·순서바꿈·파라미터 변경·바이패스를 기존 step2 믹서 "
                        "명령과 섞어도 오디오·작업 스레드 할당 0, 양성 대조군은 검출됨(12.3). rt_alloc_probe는 "
                        "Linux(glibc)만, rt_alloc_probe_cxx는 Linux·Windows 모두"})
    assert ok, [r for r in runs if not r.get("pass")]
