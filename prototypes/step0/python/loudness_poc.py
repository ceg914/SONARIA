"""STEP 0 음압 측정 PoC: libebur128(ctypes) vs pyloudnorm vs FFmpeg ebur128 필터.

시험 신호는 EBU Tech 3341의 시험 신호 정의(1 kHz 스테레오 사인, 구간 레벨)를 따라 이 코드가 직접 만든 것이다.
공식 시험 파일이 아니므로 표준 적합성 증명이 아니라 sanity/구현 간 일치 확인이다.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import math
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 48000

# ---------------------------------------------------------------- libebur128 (ctypes)
MODE_M, MODE_S, MODE_I, MODE_LRA = 1, 3, 5, 11
MODE_SAMPLE_PEAK, MODE_TRUE_PEAK = 17, 49


def _lib():
    name = ctypes.util.find_library("ebur128") or "libebur128.so.1"
    lib = ctypes.CDLL(name)
    lib.ebur128_init.restype = ctypes.c_void_p
    lib.ebur128_init.argtypes = [ctypes.c_uint, ctypes.c_ulong, ctypes.c_int]
    lib.ebur128_destroy.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    lib.ebur128_add_frames_float.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.c_size_t]
    for fn in ("ebur128_loudness_global", "ebur128_loudness_momentary", "ebur128_loudness_shortterm", "ebur128_loudness_range"):
        getattr(lib, fn).argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_double)]
    for fn in ("ebur128_true_peak", "ebur128_sample_peak"):
        getattr(lib, fn).argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_double)]
    lib.ebur128_get_version.argtypes = [ctypes.POINTER(ctypes.c_int)] * 3
    return lib


def libebur128_version() -> str:
    lib = _lib()
    a, b, c = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
    lib.ebur128_get_version(ctypes.byref(a), ctypes.byref(b), ctypes.byref(c))
    return f"{a.value}.{b.value}.{c.value}"


def measure_libebur128(x: np.ndarray, sr: int = SR) -> dict:
    lib = _lib()
    x = np.ascontiguousarray(x.reshape(len(x), -1), dtype=np.float32)
    ch = x.shape[1]
    st = ctypes.c_void_p(lib.ebur128_init(ch, sr, MODE_I | MODE_LRA | MODE_TRUE_PEAK))
    max_m, max_s = -math.inf, -math.inf
    hop = sr // 10  # 100 ms 단위로 넣으며 M/S 최대값 추적
    for i in range(0, len(x), hop):
        blk = x[i:i + hop]
        lib.ebur128_add_frames_float(st, blk.ctypes.data_as(ctypes.POINTER(ctypes.c_float)), len(blk))
        m, s = ctypes.c_double(), ctypes.c_double()
        lib.ebur128_loudness_momentary(st, ctypes.byref(m))
        lib.ebur128_loudness_shortterm(st, ctypes.byref(s))
        if i + hop >= sr * 0.4:
            max_m = max(max_m, m.value)
        if i + hop >= sr * 3:
            max_s = max(max_s, s.value)
    g, lra = ctypes.c_double(), ctypes.c_double()
    lib.ebur128_loudness_global(st, ctypes.byref(g))
    lib.ebur128_loudness_range(st, ctypes.byref(lra))
    tp, sp = [], []
    for c in range(ch):
        v = ctypes.c_double()
        lib.ebur128_true_peak(st, c, ctypes.byref(v))
        tp.append(v.value)
        lib.ebur128_sample_peak(st, c, ctypes.byref(v))
        sp.append(v.value)
    lib.ebur128_destroy(ctypes.byref(st))
    db = lambda v: 20 * math.log10(v) if v > 0 else -math.inf
    return {"I": g.value, "M_max": max_m, "S_max": max_s, "LRA": lra.value,
            "true_peak_dbtp": db(max(tp)), "sample_peak_dbfs": db(max(sp))}


def measure_pyloudnorm(x: np.ndarray, sr: int = SR) -> dict:
    import pyloudnorm as pyln

    meter = pyln.Meter(sr)  # BS.1770-4
    try:
        i = meter.integrated_loudness(x)
    except Exception as e:  # 너무 짧은 신호 등
        return {"I": None, "error": str(e)}
    return {"I": float(i)}


def measure_ffmpeg(x: np.ndarray, sr: int = SR) -> dict:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.wav"
        sf.write(str(p), x, sr, subtype="FLOAT")
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-filter_complex", "ebur128=peak=true+sample",
                            "-f", "null", "-"], capture_output=True, text=True, timeout=300)
    tail = r.stderr[r.stderr.rfind("Summary:"):]
    def grab(pat):
        m = re.search(pat, tail, re.S)
        return float(m.group(1)) if m else None
    return {"I": grab(r"Integrated loudness:.*?I:\s+(-?[\d.]+|-inf)\s+LUFS"),
            "LRA": grab(r"Loudness range:.*?LRA:\s+(-?[\d.]+)\s+LU"),
            "true_peak_dbtp": grab(r"True peak:.*?Peak:\s+(-?[\d.]+)\s+dBFS"),
            "sample_peak_dbfs": grab(r"Sample peak:.*?Peak:\s+(-?[\d.]+)\s+dBFS"),
            "raw_summary": tail.strip().splitlines()[:14]}


def ffmpeg_version() -> str:
    r = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True)
    return r.stdout.splitlines()[0] if r.stdout else "unknown"


# ---------------------------------------------------------------- 시험 신호(EBU Tech 3341 정의 기반 자체 생성)
def sine(level_dbfs: float, seconds: float, freq: float = 1000.0, channels: int = 2, phase: float = 0.0) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    a = 10 ** (level_dbfs / 20)
    s = a * np.sin(2 * np.pi * freq * t + phase)
    return np.stack([s] * channels, axis=1).astype(np.float64)


def seq(*parts) -> np.ndarray:
    return np.concatenate([sine(l, s) for l, s in parts])


SIGNALS = {
    # 이름: (신호 생성 함수, 정의상 기대값)
    "3341_case1_-23dBFS_20s": (lambda: sine(-23, 20), {"I": -23.0, "M_max": -23.0, "S_max": -23.0}),
    "3341_case2_-33dBFS_20s": (lambda: sine(-33, 20), {"I": -33.0, "M_max": -33.0, "S_max": -33.0}),
    "3341_case3_gating_-36_-23_-36": (lambda: seq((-36, 10), (-23, 60), (-36, 10)), {"I": -23.0}),
    "3341_case4_gating_-72_-36_-23_-36_-72": (lambda: seq((-72, 10), (-36, 10), (-23, 60), (-36, 10), (-72, 10)), {"I": -23.0}),
    "3341_case5_-26_-20_-26": (lambda: seq((-26, 20), (-20, 20.1), (-26, 20)), {"I": -23.0}),
    "mono_-23dBFS_single_channel": (lambda: sine(-23, 20, channels=1), {"I": -26.0}),
    # True peak: fs/4 사인을 45° 위상으로 샘플링하면 샘플 피크는 진폭의 0.7071배, 실제 피크는 진폭과 같다
    "tp_fs4_45deg_-6dBFS": (lambda: sine(-6.0206, 5, freq=SR / 4, phase=np.pi / 4), {"true_peak_dbtp": -6.02, "sample_peak_dbfs": -9.03}),
    "tp_997Hz_-1dBFS": (lambda: sine(-1, 5, freq=997), {"true_peak_dbtp": -1.0}),
    "silence_10s": (lambda: np.zeros((SR * 10, 2)), {"I": -math.inf}),
}
