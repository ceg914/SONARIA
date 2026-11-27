"""T16: 음압(LUFS-I/M/S, True Peak). 공식 기준 음원이 없으므로 표준 적합성은 BLOCKED, sanity와 구현 간 일치만 판정."""
import math

import numpy as np
import soundfile as sf

import step0_common as C
import loudness_poc as L

TOL_DEF = 0.1   # 정의상 기대값과의 차이(EBU 3341 허용 ±0.1 LU를 sanity 기준으로 차용)
TOL_IMPL = 0.2  # 구현 간 차이(STEP_0_SPEC 9장 초기 목표)


def close(a, b, tol):
    if a is None or b is None:
        return False
    if math.isinf(a) or math.isinf(b):
        return a == b or (a < -70 and b < -70)
    return abs(a - b) <= tol


def test_t16_loudness():
    rows, ok = {}, True
    for name, (gen, expect) in L.SIGNALS.items():
        x = gen()
        a = L.measure_libebur128(x)
        b = L.measure_pyloudnorm(x)
        f = L.measure_ffmpeg(x)
        checks = {}
        for k, v in expect.items():
            tol = 0.25 if k == "true_peak_dbtp" else TOL_DEF  # 3341 true peak 허용 +0.2/-0.4 dB
            checks[f"libebur128.{k}"] = close(a.get(k), v, tol)
        if "I" in expect and not math.isinf(expect["I"]):
            checks["pyloudnorm.I_vs_libebur128"] = close(b.get("I"), a["I"], TOL_IMPL)
            checks["ffmpeg.I_vs_libebur128"] = close(f.get("I"), a["I"], TOL_IMPL)
        info = {}
        if "true_peak_dbtp" in expect:
            # True Peak는 구현끼리가 아니라 해석적 정답과 비교한다(구현 차이는 기록만)
            ff_tp = f.get("true_peak_dbtp")
            info["ffmpeg_tp_error_db"] = None if ff_tp is None else round(ff_tp - expect["true_peak_dbtp"], 3)
            info["libebur128_tp_error_db"] = round(a["true_peak_dbtp"] - expect["true_peak_dbtp"], 3)
            info["ffmpeg_within_3341_tp_tolerance"] = ff_tp is not None and -0.4 <= ff_tp - expect["true_peak_dbtp"] <= 0.2
        f.pop("raw_summary", None)
        rows[name] = {"expected": expect, "libebur128": a, "pyloudnorm": b, "ffmpeg": f, "checks": checks, "info": info}
        ok &= all(checks.values())
    # 실제 음악(엔진 렌더 믹스)에서 구현 간 차이
    music = {}
    mix = C.ARTIFACTS / "wav" / "T06_mix_8tracks_float32.wav"
    if mix.is_file():
        x, sr = sf.read(str(mix), dtype="float64", always_2d=True)
        a, b, f = L.measure_libebur128(x, sr), L.measure_pyloudnorm(x, sr), L.measure_ffmpeg(x, sr)
        f.pop("raw_summary", None)
        music = {"file": str(mix), "libebur128": a, "pyloudnorm": b, "ffmpeg": f,
                 "I_spread": max(a["I"], b["I"], f["I"]) - min(a["I"], b["I"], f["I"]),
                 "TP_diff_ffmpeg": None if f["true_peak_dbtp"] is None else f["true_peak_dbtp"] - a["true_peak_dbtp"]}
    C.record("T16_sanity", "PASS" if ok else "FAIL", {
        "versions": {"libebur128": L.libebur128_version(), "ffmpeg": L.ffmpeg_version(), "pyloudnorm": "0.2.0"},
        "signals": rows, "music_mix": music,
        "note": "EBU Tech 3341 정의에 따라 자체 생성한 신호. 공식 시험 파일이 아니다",
        "command": "pytest tests/step0/test_t16_loudness.py"})
    C.record("T16", "BLOCKED", {
        "reason": "공식 기준 음원(EBU Tech 3341/3342 시험 세트 등)과 독립 참조 측정기 결과를 확보하지 못함. sanity 결과는 T16_sanity",
        "to_unblock": "EBU 'loudness test set' WAV를 받아 tools 경로에 두고 같은 시험을 실행(호스트 tech.ebu.ch 허용 필요)"})
    assert ok, {k: v["checks"] for k, v in rows.items()}
