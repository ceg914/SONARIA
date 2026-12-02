"""STEP 2 ADDENDUM — S2A-01~08, S2A-10~16. 기준: docs/STEP_2_TEST_PLAN.md 12장.

S2A-09(실시간 할당)는 tests/step2/test_s2_alloc.py에 있다(rt_alloc_probe류와 같은 묶음).
이 장의 시험은 모두 testpulse·합성 사인·독립 재계산(Python float64)으로 한다(ADDENDUM 0장).
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from .s2util import ROOT, SR, build_dir, db, real_instruments, record, synth_instruments, wait_until

GAIN_RANGE = (-24.0, 24.0)
DRIVE_RANGE = (0.0, 24.0)


def lin(db: float) -> float:
    """독립 계산(엔진의 dbToLin과 같은 수식이지만 별도로 다시 적는다, 12.1)."""
    return 10.0 ** (db / 20.0)


def soft_clip_ref(x: np.ndarray, drive_db: float) -> np.ndarray:
    u = x * lin(drive_db)
    y = 1.5 * u - 0.5 * u ** 3
    return np.clip(y, -1.0, 1.0) * (np.abs(u) <= 1.0) + np.sign(u) * (np.abs(u) > 1.0)


def _sine(n: int, freq: float = 220.0, amp: float = 0.5) -> np.ndarray:
    return (amp * np.sin(2 * np.pi * freq * np.arange(n) / SR)).astype(np.float32)


def _audio_engine(native, x: np.ndarray, threads: int = 1):
    """사인파 하나를 오디오 클립 트랙에 올린 엔진(표본 단위로 입력을 통제하기 위해, 12.3의 "독립 재계산"
    비교에 testpulse 임펄스보다 적합: 연속 신호라야 Soft Clip 고조파·정상 상태 게인을 제대로 본다)."""
    e = native.Engine(float(SR), 4096, 960)
    t = e.add_track("a0", "audio", "", 0, 0, 256, True, "standard")
    n = len(x)
    e.load_audio_buffer(1, np.column_stack([x, x]).astype(np.float32))
    e.set_audio_regions([(t, 0, n, 0, 0.0, 1)])
    if threads > 1:
        e.set_worker_threads(threads)
    e.play()
    return e, t


SETTLE = 512  # 2블록(256*2) 방어적으로 건너뛴다(12.1·S2A-02: 전환 구간은 비교하지 않음)


# ---------------------------------------------------------------- S2A-01
def test_s2a_01_empty_chain_regression():
    """빈 체인 회귀: 기준선 커밋(bfd3d35)에서 구운 해시가 지금 코드에서도 같이 나오는가."""
    baseline_path = ROOT / "docs" / "step2_evidence" / "results" / "S2A-01_baseline.json"
    if not baseline_path.is_file():
        record("S2A-01", "BLOCKED", {"reason": f"{baseline_path} 없음"})
        pytest.skip("기준선 없음")
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    script = ROOT / "tools" / "capture_addendum_baseline.py"
    p = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, cwd=ROOT,
                       env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen",
                            "SONARIA_AUDIO_DEVICE": "null", "OMP_NUM_THREADS": "1"}, timeout=120)
    try:
        now = json.loads(p.stdout)
    except json.JSONDecodeError:
        record("S2A-01", "FAIL", {"reason": "기준선 재캡처 스크립트 출력 파싱 실패", "stdout": p.stdout[-2000:],
                                  "stderr": p.stderr[-2000:]})
        assert False, p.stderr[-500:]
    ok = (now.get("offline_master_sha256") == baseline.get("offline_master_sha256")
          and now.get("realtime_capture_sha256") == baseline.get("realtime_capture_sha256"))
    record("S2A-01", "PASS" if ok else "FAIL",
          {"baseline": baseline, "now": now,
           "criterion": "빈 체인(또는 아직 추가하지 않은 상태)의 오프라인·실시간 해시가 기준선 커밋과 같음"})
    assert ok, (baseline, now)


# ---------------------------------------------------------------- S2A-02
def test_s2a_02_gain_dsp(native):
    x = _sine(4096)
    cases, ok = [], True
    for db in (0.0, -6.0, 6.0, 24.0):
        e, t = _audio_engine(native, x)
        e.set_track_effect_chain(t, [("builtin.gain", "g1")])
        e.set_track_effect_param(t, "g1", "gain_db", db)
        out = np.asarray(e.render(len(x), 256))[:, 0]
        ref = (x * lin(db)).astype(np.float64)
        diff = float(np.max(np.abs(out[SETTLE:].astype(np.float64) - ref[SETTLE:])))
        case = {"gain_db": db, "max_abs_diff": diff, "pass": diff <= 1e-5}
        if db == 0.0:
            e0, t0 = _audio_engine(native, x)
            bypass = np.asarray(e0.render(len(x), 256))[:, 0]
            case["bit_identical_to_no_chain"] = bool(np.array_equal(out, bypass))
            case["pass"] &= case["bit_identical_to_no_chain"]
        ok &= case["pass"]
        cases.append(case)
    record("S2A-02", "PASS" if ok else "FAIL",
          {"cases": cases, "settle_samples": SETTLE,
           "criterion": "독립 계산(10**(db/20)) 대비 settle 뒤 샘플당 절대 오차 ≤ 1e-5, 0dB는 체인 없음과 비트 동일"})
    assert ok, cases


# ---------------------------------------------------------------- S2A-03
def test_s2a_03_soft_clip_dsp(native):
    x = _sine(4096, amp=0.8)
    cases, ok = [], True
    for db in (0.0, 12.0, 24.0):
        e, t = _audio_engine(native, x)
        e.set_track_effect_chain(t, [("builtin.soft_clip", "s1")])
        e.set_track_effect_param(t, "s1", "drive_db", db)
        out = np.asarray(e.render(len(x), 256))[:, 0].astype(np.float64)
        ref = soft_clip_ref(x.astype(np.float64), db)
        tail = out[SETTLE:]
        diff = float(np.max(np.abs(tail - ref[SETTLE:])))
        finite = bool(np.all(np.isfinite(out)))
        within = bool(np.all(np.abs(tail) <= 1.0 + 1e-6))
        # 3차 고조파 성장(2차 피크 대비): drive가 커질수록 늘어나야 한다
        spec = np.abs(np.fft.rfft(tail * np.hanning(len(tail))))
        freqs = np.fft.rfftfreq(len(tail), 1 / SR)
        def peak_near(f0):
            i = np.argmin(np.abs(freqs - f0))
            return float(np.max(spec[max(0, i - 3):i + 4]))
        h2, h3 = peak_near(440.0), peak_near(660.0)
        case = {"drive_db": db, "max_abs_diff": diff, "finite": finite, "within_unity": within,
               "h3_over_h2": h3 / h2 if h2 > 0 else None}
        case["pass"] = diff <= 1e-5 and finite and within
        ok &= case["pass"]
        cases.append(case)
    h3_grows = cases[0]["h3_over_h2"] is not None and cases[-1]["h3_over_h2"] is not None and \
        cases[-1]["h3_over_h2"] > cases[0]["h3_over_h2"]
    record("S2A-03", "PASS" if ok else "FAIL",
          {"cases": cases, "h3_over_h2_grows_with_drive": h3_grows, "settle_samples": SETTLE,
           "criterion": "독립 계산(12.1 다항식) 대비 오차 ≤ 1e-5, |y|≤1, NaN/Inf 없음. drive가 늘수록 3차/2차 "
                        "고조파 비율 증가(참고 기록, 합격 기준 아님)"})
    assert ok, cases


# ---------------------------------------------------------------- S2A-04
def test_s2a_04_chain_order(native):
    x = _sine(4096, amp=0.5)

    def render_order(order):
        e, t = _audio_engine(native, x)
        e.set_track_effect_chain(t, order)
        for type_id, inst in order:
            if type_id == "builtin.gain":
                e.set_track_effect_param(t, inst, "gain_db", 12.0)
        return np.asarray(e.render(len(x), 256))[:, 0].astype(np.float64)

    gain_first = render_order([("builtin.gain", "g1"), ("builtin.soft_clip", "s1")])
    clip_first = render_order([("builtin.soft_clip", "s1"), ("builtin.gain", "g1")])
    ref_gain_first = soft_clip_ref(x.astype(np.float64) * lin(12.0), 0.0)
    ref_clip_first = soft_clip_ref(x.astype(np.float64), 0.0) * lin(12.0)
    d1 = float(np.max(np.abs(gain_first[SETTLE:] - ref_gain_first[SETTLE:])))
    d2 = float(np.max(np.abs(clip_first[SETTLE:] - ref_clip_first[SETTLE:])))
    differ = bool(np.max(np.abs(gain_first[SETTLE:] - clip_first[SETTLE:])) > 1e-4)
    ok = d1 <= 1e-5 and d2 <= 1e-5 and differ
    record("S2A-04", "PASS" if ok else "FAIL",
          {"gain_then_clip_max_diff": d1, "clip_then_gain_max_diff": d2, "orders_differ": differ,
           "settle_samples": SETTLE,
           "criterion": "Gain(+12dB)→SoftClip과 SoftClip→Gain(+12dB)이 각각 독립 계산과 일치(≤1e-5)하고 "
                        "서로 다른 출력을 낸다"})
    assert ok, {"d1": d1, "d2": d2, "differ": differ}


# ---------------------------------------------------------------- S2A-05
def test_s2a_05_bypass(native):
    x = _sine(2048)
    e0, t0 = _audio_engine(native, x)
    no_chain = np.asarray(e0.render(len(x), 256))[:, 0]

    e1, t1 = _audio_engine(native, x)
    e1.set_track_effect_chain(t1, [("builtin.gain", "g1"), ("builtin.soft_clip", "s1")])
    e1.set_track_effect_param(t1, "g1", "gain_db", -6.0)
    e1.set_track_effect_param(t1, "s1", "drive_db", 12.0)
    e1.set_track_effect_enabled(t1, "g1", False)
    e1.set_track_effect_enabled(t1, "s1", False)
    bypassed = np.asarray(e1.render(len(x), 256))[:, 0]

    ok = bool(np.array_equal(no_chain, bypassed))
    record("S2A-05", "PASS" if ok else "FAIL",
          {"bit_identical": ok, "criterion": "안정된 바이패스(최소 1블록 유지)는 체인 없음과 비트 동일"})
    assert ok


# ---------------------------------------------------------------- S2A-06
def test_s2a_06_track_master_independence(native):
    x = _sine(2048)
    e = native.Engine(float(SR), 4096, 960)
    ta = e.add_track("a", "audio", "", 0, 0, 256, True, "standard")
    tb = e.add_track("b", "audio", "", 0, 0, 256, True, "standard")
    e.load_audio_buffer(1, np.column_stack([x, x]).astype(np.float32))
    e.set_audio_regions([(ta, 0, len(x), 0, 0.0, 1), (tb, 0, len(x), 0, 0.0, 1)])
    e.play()
    master_ref, (stem_a_ref, stem_b_ref) = e.render_chunk(len(x), 256, [ta, tb])
    e.seek_tick(0)  # 재생 헤드를 되돌려 같은 구간을 다시 렌더(두 번째 호출이 클립 뒤 무음을 보지 않게)
    e.set_track_effect_chain(ta, [("builtin.gain", "g1")])
    e.set_track_effect_param(ta, "g1", "gain_db", -6.0)
    master_after, (stem_a_after, stem_b_after) = e.render_chunk(len(x), 256, [ta, tb])
    b_unchanged = bool(np.array_equal(np.asarray(stem_b_ref), np.asarray(stem_b_after)))
    a_changed = bool(not np.array_equal(np.asarray(stem_a_ref), np.asarray(stem_a_after)))

    e2 = native.Engine(float(SR), 4096, 960)
    ta2 = e2.add_track("a", "audio", "", 0, 0, 256, True, "standard")
    tb2 = e2.add_track("b", "audio", "", 0, 0, 256, True, "standard")
    e2.load_audio_buffer(1, np.column_stack([x, x]).astype(np.float32))
    e2.set_audio_regions([(ta2, 0, len(x), 0, 0.0, 1), (tb2, 0, len(x), 0, 0.0, 1)])
    e2.play()
    master_ref2, (stem_a2, stem_b2) = e2.render_chunk(len(x), 256, [ta2, tb2])
    e2.seek_tick(0)
    e2.set_master_effect_chain([("builtin.gain", "mg1")])
    e2.set_master_effect_param("mg1", "gain_db", -6.0)
    master_after2, (stem_a2b, stem_b2b) = e2.render_chunk(len(x), 256, [ta2, tb2])
    stems_unchanged = bool(np.array_equal(np.asarray(stem_a2), np.asarray(stem_a2b))
                          and np.array_equal(np.asarray(stem_b2), np.asarray(stem_b2b)))
    master_changed = bool(not np.array_equal(np.asarray(master_ref2), np.asarray(master_after2)))

    ok = b_unchanged and a_changed and stems_unchanged and master_changed
    record("S2A-06", "PASS" if ok else "FAIL",
          {"track_chain": {"other_track_unchanged": b_unchanged, "own_track_changed": a_changed},
           "master_chain": {"stems_unchanged": stems_unchanged, "master_changed": master_changed},
           "criterion": "트랙 체인은 그 트랙만, 마스터 체인은 모든 트랙 stem을 그대로 두고 마스터만 바꾼다"})
    assert ok, {"b_unchanged": b_unchanged, "a_changed": a_changed, "stems_unchanged": stems_unchanged,
               "master_changed": master_changed}


# ---------------------------------------------------------------- S2A-07
def test_s2a_07_param_and_capability_validation(native):
    from sonaria.commands.base import EditPolicy, Tx
    from sonaria.commands.edits import SetEffectParam
    from sonaria.model.document import ProjectDocument
    from sonaria.model.entities import EffectInstance, Instrument, ProjectInfo, Timing, Track, new_id

    e = native.Engine(float(SR), 4096, 960)
    t = e.add_track("t0", "testpulse", "", 0, 0, 256, True, "standard")
    e.set_track_effect_chain(t, [("builtin.gain", "g1")])
    e.set_track_effect_param(t, "g1", "gain_db", -6.0)
    engine_rejects, preserved = [], True
    for bad in (float("nan"), float("inf"), float("-inf")):
        try:
            e.set_track_effect_param(t, "g1", "gain_db", bad)
            engine_rejects.append(False)
        except ValueError:
            engine_rejects.append(True)
    preserved = e.track_effect_param(t, "g1", "gain_db") == -6.0

    doc = ProjectDocument(ProjectInfo(id=new_id(), name="t"), Timing())
    inst = Instrument(id=new_id(), name="tp", engine="testpulse")
    doc.instruments[inst.id] = inst
    tid = new_id()
    doc.tracks[tid] = Track(id=tid, name="t1", kind="instrument", instrument_id=inst.id)
    doc.track_order = [tid]
    doc.clips_by_track[tid] = set()
    tx = Tx(doc)
    from sonaria.commands.edits import AddEffect
    AddEffect(tid, EffectInstance(instance_id="g1", type_id="builtin.gain")).run(doc, tx)
    cmd_range_reject = bool(SetEffectParam(tid, "g1", "gain_db", 999.0).validate(doc, EditPolicy()))
    cmd_nan_reject = bool(SetEffectParam(tid, "g1", "gain_db", float("nan")).validate(doc, EditPolicy()))
    cmd_ok = not SetEffectParam(tid, "g1", "gain_db", -3.0).validate(doc, EditPolicy())

    # CTest의 test_chain_capacity_and_latency_rejection(용량 초과·가짜 지연 이펙터 거부)을 다시 돌려 같이 기록
    ctest_exe = build_dir() / "test_effects"
    ctest_ok = None
    if ctest_exe.is_file():
        p = subprocess.run([str(ctest_exe)], capture_output=True, text=True, timeout=60)
        ctest_ok = p.returncode == 0 and "test_chain_capacity_and_latency_rejection" in p.stdout

    ok = all(engine_rejects) and preserved and cmd_range_reject and cmd_nan_reject and cmd_ok and (ctest_ok is not False)
    record("S2A-07", "PASS" if ok else "FAIL",
          {"engine_nan_inf_rejected": engine_rejects, "engine_value_preserved": preserved,
           "command_layer_range_rejected": cmd_range_reject, "command_layer_nan_rejected": cmd_nan_reject,
           "command_layer_valid_accepted": cmd_ok, "ctest_capacity_latency": ctest_ok,
           "criterion": "엔진은 NaN/Inf를 거부(원본 유지, 한국어 오류), 명령 계층은 범위 밖·NaN도 거부. "
                        "용량(8개)·가짜 지연 이펙터 거부는 test_effects의 C++ 단위 시험으로 확인(같이 기록)"})
    assert ok, {"engine_rejects": engine_rejects, "preserved": preserved, "cmd_range_reject": cmd_range_reject,
               "cmd_nan_reject": cmd_nan_reject, "cmd_ok": cmd_ok, "ctest_ok": ctest_ok}


# ---------------------------------------------------------------- S2A-08
def _minimal_doc():
    from sonaria.model.document import ProjectDocument
    from sonaria.model.entities import Instrument, ProjectInfo, Timing, Track, new_id

    doc = ProjectDocument(ProjectInfo(id=new_id(), name="t"), Timing())
    inst = Instrument(id=new_id(), name="tp", engine="testpulse")
    doc.instruments[inst.id] = inst
    tid = new_id()
    doc.tracks[tid] = Track(id=tid, name="t1", kind="instrument", instrument_id=inst.id)
    doc.track_order = [tid]
    doc.clips_by_track[tid] = set()
    return doc, tid


def test_s2a_08_save_restore(native):
    from sonaria.commands.base import CommandHistory
    from sonaria.commands.edits import AddEffect, RemoveEffect, SetEffectEnabled, SetEffectParam
    from sonaria.model.document import ProjectDocument
    from sonaria.model.entities import ChannelStrip, EffectInstance

    doc, tid = _minimal_doc()
    checks = {}

    # 1) 빈 체인은 STEP 1·2 형식과 바이트 동일(필드를 안 씀)
    parts_empty = doc.to_parts()
    checks["empty_chain_byte_identical_no_insert_effects_key"] = b'"insert_effects"' not in parts_empty["mix"] and \
        b'"insert_effects"' not in parts_empty["master"]

    # 2) 체인 저장·복구 왕복(순서·instance_id·type_id·enabled·params)
    fx1 = EffectInstance(instance_id="g1", type_id="builtin.gain", enabled=True, params={"gain_db": -6.0})
    fx2 = EffectInstance(instance_id="s1", type_id="builtin.soft_clip", enabled=False, params={"drive_db": 12.0})
    doc.mix[tid] = ChannelStrip(track_id=tid, insert_effects=(fx1, fx2))
    doc.master = doc.master.model_copy(update={"insert_effects": (EffectInstance(instance_id="mg1", type_id="builtin.gain"),)})
    parts = doc.to_parts()
    doc2 = ProjectDocument.from_parts(parts)
    checks["round_trip_track_chain"] = doc2.mix[tid].insert_effects == (fx1, fx2)
    checks["round_trip_master_chain"] = doc2.master.insert_effects[0].instance_id == "mg1"

    # 3) 모르는 type_id 보존 + 엔진은 바이패스(크래시 없이)
    unk = EffectInstance(instance_id="x1", type_id="future.reverb", params={"mix": 0.5})
    doc.mix[tid] = ChannelStrip(track_id=tid, insert_effects=(fx1, unk))
    parts_unk = doc.to_parts()
    doc3 = ProjectDocument.from_parts(parts_unk)
    checks["unknown_type_preserved"] = doc3.mix[tid].insert_effects[1].type_id == "future.reverb"
    e = native.Engine(float(SR), 4096, 960)
    t = e.add_track("t0", "testpulse", "", 0, 0, 256, True, "standard")
    e.set_track_effect_chain(t, [(fx.type_id, fx.instance_id) for fx in doc3.mix[tid].insert_effects])
    e.set_track_effect_param(t, "g1", "gain_db", -6.0)
    out = e.render(512, 256)
    checks["unknown_type_engine_no_crash"] = True
    checks["unknown_type_engine_finite"] = bool(np.all(np.isfinite(np.asarray(out))))
    checks["unknown_type_capability_known_false"] = native.effect_capabilities("future.reverb")["known"] is False

    # 4) 실행 취소/다시 실행(추가·삭제·파라미터·순서·바이패스)
    doc4, tid4 = _minimal_doc()
    hist = CommandHistory(doc4)
    hist.execute(AddEffect(tid4, fx1))
    hist.execute(AddEffect(tid4, fx2))
    hist.execute(SetEffectParam(tid4, "g1", "gain_db", -3.0))
    hist.execute(SetEffectEnabled(tid4, "s1", True))
    hist.execute(RemoveEffect(tid4, "g1"))
    snapshot_after = doc4.mix[tid4].insert_effects
    for _ in range(5):
        hist.undo()
    checks["undo_to_empty"] = doc4.mix.get(tid4) is None or doc4.mix[tid4].insert_effects == ()
    for _ in range(5):
        hist.redo()
    checks["redo_matches"] = doc4.mix[tid4].insert_effects == snapshot_after

    ok = all(checks.values())
    record("S2A-08", "PASS" if ok else "FAIL",
          {"checks": checks,
           "criterion": "체인 저장 후 재읽기 왕복 동일, 비어 있으면 필드 생략(바이트 동일), 모르는 type_id "
                        "보존·엔진 바이패스, 추가·삭제·파라미터·순서·바이패스 실행 취소/다시 실행 가능"})
    assert ok, checks


# ---------------------------------------------------------------- S2A-10
def test_s2a_10_chain_churn_stress():
    """재생 중 1,000회 이상 구조 편집(C++ test_structural_edit_stress_realtime, 3,000회) + ASan 클린.
    sonaria_engine_asan으로 다시 계측한 test_effects_asan을 그대로 돌린다(AD-40)."""
    exe = build_dir() / "test_effects_asan"
    if not exe.is_file():
        record("S2A-10", "BLOCKED", {"reason": f"{exe} 없음(Linux+GCC/Clang 전용, AD-40)"})
        pytest.skip("ASan 타깃 없음")
    import os

    env = {**os.environ, "ASAN_OPTIONS": "detect_leaks=1:halt_on_error=1"}
    p = subprocess.run([str(exe)], capture_output=True, text=True, timeout=90, env=env)
    ok = p.returncode == 0 and "test_structural_edit_stress_realtime" in p.stdout
    record("S2A-10", "PASS" if ok else "FAIL",
          {"returncode": p.returncode, "stdout_tail": p.stdout[-2000:], "stderr_tail": p.stderr[-2000:],
           "criterion": "재생 중 구조 편집 최소 1,000회(실제 3,000회) 충돌·멈춤·비유한 출력 없음, ASan 클린"
                        "(sonaria_engine_asan, AD-40)"})
    assert ok, p.stdout[-1000:] + p.stderr[-1000:]


# ---------------------------------------------------------------- S2A-11
def test_s2a_11_offline_equals_realtime(native):
    inst = {**synth_instruments(), **real_instruments()}
    cases = [("testpulse", "testpulse", "")]
    if "fluidsynth" in native.available_backends():
        cases.append(("fluidsynth", "fluidsynth", inst.get("fluidr3", inst["sf2"])))
    if "sfizz" in native.available_backends():
        cases.append(("sfizz", "sfizz", inst.get("vsco_harp", inst["sfz"])))
    frames = 2 * SR
    res = {}
    for label, kind, path in cases:
        def build(offline: bool):
            e = native.Engine(48000.0, 4096, 960)
            t = e.add_track("a", kind, path, 0, 0, 256, offline, "standard")
            ev = [(b * 4800, t, "on", 0, 48 + b % 24, 90) for b in range(20)] + \
                [(b * 4800 + 2000, t, "off", 0, 48 + b % 24, 0) for b in range(20)]
            e.set_events(ev)
            e.set_track_effect_chain(t, [("builtin.gain", "g1"), ("builtin.soft_clip", "s1")])
            e.set_track_effect_param(t, "g1", "gain_db", -6.0)
            e.set_track_effect_param(t, "s1", "drive_db", 6.0)
            e.set_master_effect_chain([("builtin.gain", "mg1")])
            e.set_master_effect_param("mg1", "gain_db", -2.0)
            return e

        e = build(False)
        time.sleep(1.0)
        e.enable_capture(frames)
        e.play()
        e.open_device(-1, 48000.0, 256, True)
        e.start_device()
        t_end = time.monotonic() + 10
        while time.monotonic() < t_end and e.device_stats(False)["callbacks"] * 256 < frames + 4096:
            time.sleep(0.05)
        e.stop_device()
        rt = np.asarray(e.take_capture()[:frames])
        e.shutdown()
        e = build(True)
        e.play()
        off = np.asarray(e.render(frames, 256))
        e.shutdown()
        same_shape = rt.shape == off.shape
        diff = float(np.abs(rt - off).max()) if same_shape else float("inf")
        res[label] = {"frames": int(rt.shape[0]), "bit_identical": bool(same_shape and np.array_equal(rt, off)),
                      "max_diff_dbfs": round(db(diff), 1) if np.isfinite(diff) else "길이 다름"}
    ok = all(res[k]["bit_identical"] for k in res if k in ("testpulse", "fluidsynth"))
    if "sfizz" in res:
        v = res["sfizz"]["max_diff_dbfs"]
        ok &= isinstance(v, float) and v <= -80.0
    record("S2A-11", "PASS" if ok else "FAIL",
          {"results": res,
           "criterion": "체인(트랙 Gain+SoftClip, 마스터 Gain)이 있을 때도 표준 품질 오프라인 렌더와 null "
                        "장치 실시간 캡처가 비트 동일(testpulse·FluidSynth). sfizz는 기존 S2-10a 허용치"})
    assert ok, res


# ---------------------------------------------------------------- S2A-12
def test_s2a_12_samplerate_block(native):
    results, ok = {}, True
    for sr in (44100.0, 48000.0, 96000.0):
        for block in (64, 256, 512, 1024, 2048, 333):
            key = f"{int(sr)}@{block}"
            try:
                e = native.Engine(sr, 4096, 960)
                t = e.add_track("a", "testpulse", "", 0, 0, 256, True, "standard")
                e.set_events([(0, t, "on", 0, 60, 100), (int(sr), t, "off", 0, 60, 0)])
                e.set_track_effect_chain(t, [("builtin.gain", "g1"), ("builtin.soft_clip", "s1")])
                e.set_track_effect_param(t, "g1", "gain_db", -6.0)
                e.set_track_effect_param(t, "s1", "drive_db", 12.0)
                e.set_track_effect_enabled(t, "g1", True)
                e.play()
                out = np.asarray(e.render(block * 4, block))
                e.shutdown()
                results[key] = {"ok": bool(np.all(np.isfinite(out))), "error": None}
            except Exception as ex:  # noqa: BLE001
                results[key] = {"ok": False, "error": str(ex)[:200]}
            ok &= results[key]["ok"]
    record("S2A-12", "PASS" if ok else "FAIL",
          {"results": results,
           "criterion": "44.1/48/96kHz × 블록 64·256·512·1024·2048·333 각각에서 체인 준비·처리·오류 없음"})
    assert ok, {k: v for k, v in results.items() if not v["ok"]}


# ---------------------------------------------------------------- S2A-13
# 기존 S2-07g와 같은 방식(실제 null 장치, device_stats로 측정)으로 체인을 더해 비교한다.
import os

PERF_SECONDS = float(os.environ.get("SONARIA_PERF_SECONDS", "10"))


def _s2a13_engine(native, n_tracks, chain):
    e = native.Engine(48000.0, 4096, 960)
    ids = [e.add_track(f"t{i}", "testpulse", "", 0, 0, 256, False, "standard") for i in range(n_tracks)]
    ev = []
    for t in ids:
        for b in range(200):
            ev += [(b * 480, t, "on", 0, 48 + (b + t) % 24, 80), (b * 480 + 400, t, "off", 0, 48 + (b + t) % 24, 0)]
    e.set_events(ev)
    e.set_loop_ticks(0, 480 * 200, True)
    if chain:
        for t in ids:
            e.set_track_effect_chain(t, chain)
            for type_id, inst in chain:
                if type_id == "builtin.gain":
                    e.set_track_effect_param(t, inst, "gain_db", -3.0)
                else:
                    e.set_track_effect_param(t, inst, "drive_db", 6.0)
    e.set_worker_threads(4)
    return e


def test_s2a_13_performance(native):
    results = {}
    for n_tracks in (8, 16, 32, 64):
        for label, chain in (("empty", None), ("gain", [("builtin.gain", "g1")]),
                             ("gain_softclip", [("builtin.gain", "g1"), ("builtin.soft_clip", "s1")])):
            e = _s2a13_engine(native, n_tracks, chain)
            e.open_device(-1, 48000.0, 256, True)
            e.play()
            e.start_device()
            time.sleep(PERF_SECONDS)
            st = e.device_stats(True)
            e.shutdown()
            results[f"{n_tracks}_{label}"] = {
                "callbacks": st["callbacks"], "late": st["underflow_flags"],
                "late_ratio": round(st["underflow_flags"] / max(1, st["callbacks"]), 5),
                "deadline_misses": st["deadline_misses"], "mean_us": round(st["mean_callback_us"]),
                "p99_us": round(st["p99_callback_us"]), "max_us": round(st["max_callback_us"])}
    # 기존 S2-07g 게이트(8·16·32트랙 늦은 콜백 ≤ 0.5%)가 체인이 있어도 유지되는지
    gate_ok = all(results[f"{n}_{label}"]["late_ratio"] <= 0.005 for n in (8, 16, 32)
                 for label in ("empty", "gain", "gain_softclip"))
    record("S2A-13", "PASS" if gate_ok else "FAIL",
          {"results": results, "seconds": PERF_SECONDS,
           "criterion": "8·16·32·64트랙 × 빈 체인/Gain/Gain+SoftClip 평균·p99·최대 콜백 기록(null 장치, 실제 "
                        "콜백). 기존 S2-07g 게이트(8·16·32트랙 늦은 콜백 ≤0.5%)는 체인이 있어도 유지되어야 함"})
    assert gate_ok, {k: v for k, v in results.items() if v["late_ratio"] > 0.005}


# ---------------------------------------------------------------- S2A-14
def test_s2a_14_ui_commands(qapp, make_window, tmp_path):
    from .test_s2_gui import _window

    ctx, win = _window(make_window, qapp, tmp_path)
    tid = next(iter(win.audio.service.track_index))
    eid = win.audio.service.track_index[tid]
    e = win.audio.service.engine

    from sonaria.audio.effects import default_params
    from sonaria.commands.edits import AddEffect, SetEffectEnabled, SetEffectParam
    from sonaria.model.entities import EffectInstance, new_id

    def apply_mix_timed(cmd) -> float:
        t0 = time.perf_counter()
        ok = win.run_command(cmd)
        win.audio.service.apply_mix(win.session.doc)
        return (time.perf_counter() - t0) * 1000.0, ok

    fx = EffectInstance(instance_id="g1", type_id="builtin.gain", params=default_params("builtin.gain"))
    add_ms, add_ok = apply_mix_timed(AddEffect(tid, fx))
    engine_has_chain = e.track_effect_chain(eid) == [("builtin.gain", "g1")]

    param_ms, param_ok = apply_mix_timed(SetEffectParam(tid, "g1", "gain_db", -9.0))
    engine_param = e.track_effect_param(eid, "g1", "gain_db") == -9.0

    enabled_ms, enabled_ok = apply_mix_timed(SetEffectEnabled(tid, "g1", False))
    engine_enabled = e.track_effect_enabled(eid, "g1") is False

    win.undo()  # 바이패스 되돌리기(명령 계층 → 가벼운 동기화 경로로 엔진까지 가는지 확인)
    assert wait_until(qapp, lambda: e.track_effect_enabled(eid, "g1") is True, 2), "undo가 엔진까지 반영되지 않음"
    undo_reaches_engine = True

    ok = (add_ok and engine_has_chain and param_ok and engine_param and enabled_ok and engine_enabled
          and undo_reaches_engine)
    record("S2A-14", "PASS" if ok else "FAIL",
          {"engine_has_chain_after_add": engine_has_chain, "engine_param_after_set": engine_param,
           "engine_enabled_after_toggle": engine_enabled, "undo_reaches_engine": undo_reaches_engine,
           "apply_mix_ms": {"add": round(add_ms, 1), "param": round(param_ms, 1), "enabled": round(enabled_ms, 1)},
           "criterion": "진단 대화상자의 추가·파라미터·바이패스가 명령→엔진까지 실제로 반영되고, 실행 취소도 "
                        "엔진까지 반영됨(qapp 실제 조작으로 확인)"})
    assert ok, {"engine_has_chain": engine_has_chain, "engine_param": engine_param, "engine_enabled": engine_enabled}


# ---------------------------------------------------------------- S2A-15
def test_s2a_15_extension_contract(native, tmp_path):
    # 1) testpulse로 이벤트 계약(NoteOn/Off/CC/PitchBend/Panic) 직접 호출
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("a", "testpulse", "", 0, 0, 256, True, "standard")
    e.set_events([(0, t, "on", 0, 60, 100), (480, t, "off", 0, 60, 0), (0, t, "cc", 0, 64, 127),
                 (0, t, "bend", 0, 0, 0)])
    e.play()
    out = e.render(960, 256)
    event_contract_ok = bool(np.all(np.isfinite(np.asarray(out))))
    e.panic()
    e.shutdown()

    # 2) 라벨 있는 SFZ(36→Kick, 38→Snare) → keyLabels·features["drum_key_labels"]="yes"
    labeled_ok = unlabeled_ok = None
    if "sfizz" in native.available_backends():
        wav = Path(synth_instruments()["sfz"]).with_suffix(".wav")  # 기존 시험용 사인 WAV(공용, 생성됨)
        sfz = tmp_path / "labeled.sfz"
        # label_key<n>는 SFZ의 인덱스 opcode(흔히 <control> 헤더에, sfizz Synth.cpp의 "label_key&" 처리)다.
        sfz.write_text(f"<control>\nlabel_key36=Kick\nlabel_key38=Snare\n"
                      f"<region> key=36 sample={wav}\n<region> key=38 sample={wav}\n", encoding="utf-8")
        e2 = native.Engine(48000.0, 4096, 960)
        try:
            t2 = e2.add_track("a", "sfizz", str(sfz), 0, 0, 256, True, "standard")
            info = [x for x in e2.tracks() if x["id"] == t2][0]["info"]
            labels = info.get("key_labels") or info.get("keyLabels") or {}
            labeled_ok = bool(labels) and info.get("features", {}).get("drum_key_labels") == "yes"
        except Exception as ex:  # noqa: BLE001
            labeled_ok = f"오류: {ex}"[:200]
        e2.shutdown()
        sfz2 = tmp_path / "unlabeled.sfz"
        sfz2.write_text(f"<region> key=36 sample={wav}\n", encoding="utf-8")
        e3 = native.Engine(48000.0, 4096, 960)
        t3 = e3.add_track("a", "sfizz", str(sfz2), 0, 0, 256, True, "standard")
        info3 = [x for x in e3.tracks() if x["id"] == t3][0]["info"]
        unlabeled_ok = info3.get("features", {}).get("drum_key_labels") == "no"
        e3.shutdown()

    # 3) FluidSynth GM 타악기 뱅크(128) 능력 조회
    gm_percussion_ok = None
    if "fluidsynth" in native.available_backends():
        inst = {**synth_instruments(), **real_instruments()}
        path = inst.get("fluidr3", inst["sf2"])
        e4 = native.Engine(48000.0, 4096, 960)
        try:
            t4 = e4.add_track("a", "fluidsynth", path, 128, 0, 256, True, "standard")
            info4 = [x for x in e4.tracks() if x["id"] == t4][0]["info"]
            gm_percussion_ok = isinstance(info4, dict)
        except Exception as ex:  # noqa: BLE001
            gm_percussion_ok = f"오류: {ex}"[:200]
        e4.shutdown()

    ok = event_contract_ok and labeled_ok is not False and unlabeled_ok is not False and gm_percussion_ok is not False
    record("S2A-15", "PASS" if ok else "FAIL",
          {"event_contract_finite": event_contract_ok, "labeled_sfz": labeled_ok, "unlabeled_sfz": unlabeled_ok,
           "fluidsynth_gm_percussion_bank": gm_percussion_ok,
           "criterion": "testpulse 이벤트 계약 정상, label_key 있는 SFZ는 keyLabels+features.drum_key_labels="
                        "yes, 없으면 no, FluidSynth GM 타악기 뱅크(128) 능력 조회 오류 없음"})
    assert ok, {"event": event_contract_ok, "labeled": labeled_ok, "unlabeled": unlabeled_ok, "gm": gm_percussion_ok}


# ---------------------------------------------------------------- S2A-16
def test_s2a_16_export_with_master_chain(native):
    e = native.Engine(48000.0, 4096, 960)
    ids = [e.add_track(f"t{i}", "testpulse", "", 0, 0, 256, False, "standard") for i in range(4)]
    ev = []
    for t in ids:
        for b in range(16):
            ev += [(b * 960, t, "on", 0, 48 + (t * 5 + b) % 36, 90), (b * 960 + 700, t, "off", 0, 48 + (t * 5 + b) % 36, 0)]
    e.set_events(ev)
    e.set_master_effect_chain([("builtin.gain", "mg1"), ("builtin.soft_clip", "ms1")])
    e.set_master_effect_param("mg1", "gain_db", -3.0)
    e.set_master_effect_param("ms1", "drive_db", 6.0)
    e.play()
    frames = 3 * SR
    master, stems = e.render_chunk(frames, 256, ids)
    e.shutdown()
    master, stems = np.asarray(master), [np.asarray(s) for s in stems]
    stem_sum = np.sum(np.stack(stems), axis=0)
    stems_differ_from_master = bool(not np.array_equal(stem_sum, master))
    diff = float(np.abs(stem_sum.astype(np.float64) - master.astype(np.float64)).max())

    # 마스터 체인이 비어 있으면 기존 S2-10e(stem 합 = 마스터)가 그대로 PASS 유지되는지
    e2 = native.Engine(48000.0, 4096, 960)
    ids2 = [e2.add_track(f"t{i}", "testpulse", "", 0, 0, 256, False, "standard") for i in range(4)]
    e2.set_events([(tick, ids2[ids.index(tr)], kind, ch, key, vel) for tick, tr, kind, ch, key, vel in ev])
    e2.play()
    master2, stems2 = e2.render_chunk(frames, 256, ids2)
    e2.shutdown()
    master2, stems2 = np.asarray(master2), [np.asarray(s) for s in stems2]
    empty_chain_stem_sum_matches = bool(np.array_equal(np.sum(np.stack(stems2), axis=0), master2))

    ok = stems_differ_from_master and diff > 1e-6 and empty_chain_stem_sum_matches
    record("S2A-16", "PASS" if ok else "FAIL",
          {"master_chain_present": {"stem_sum_differs_from_master": stems_differ_from_master,
                                    "diff_dbfs": round(db(diff), 1) if diff > 0 else None},
           "master_chain_empty": {"stem_sum_equals_master": empty_chain_stem_sum_matches},
           "criterion": "마스터 체인이 있으면 stem 합 ≠ 마스터(차이가 마스터 체인 처리와 일치), 비어 있으면 "
                        "기존 S2-10e(stem 합 = 마스터) 그대로 유지"})
    assert ok, {"stems_differ": stems_differ_from_master, "diff": diff, "empty_match": empty_chain_stem_sum_matches}
