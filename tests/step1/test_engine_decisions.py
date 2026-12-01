"""S1-15 엔진 결정 반영: 내보내기 표준/고품질 모드, sfizz 버전 고정."""
from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from .s1util import ROOT, record

sys.path.insert(0, str(ROOT / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

SR = 48000


def _build(fc, kind, path, offline, quality="standard", program=0):
    e = fc.Engine(48000.0, 4096, 960)
    e.set_tempo_map([(0, 120.0)])
    t = e.add_track("x", kind, str(path), 0, program, 256, offline, quality)
    ev = []
    for beat in range(20):
        for n in range(4):
            tick = 960 + beat * 960 + n * 240
            key = 48 + (beat * 5 + n * 7) % 36
            ev += [(tick, t, "on", 0, key, 60 + (beat * 7 + n * 11) % 60), (tick + 1920, t, "off", 0, key, 0)]
    e.set_events(ev)
    return e


def _offline(fc, kind, path, quality, program=0):
    e = _build(fc, kind, path, True, quality, program)
    x = e.render_from(0, 14 * SR, 256)
    e.shutdown()
    return x


def _live_paced(fc, kind, path, program=0):
    """실시간 모드(백그라운드 로더) 렌더. 로더가 따라오도록 2,048프레임마다 10 ms 쉰다."""
    e = _build(fc, kind, path, False, "standard", program)
    time.sleep(1.0)
    e.play()
    chunks = []
    for _ in range(14 * SR // 2048):
        chunks.append(np.asarray(e.render(2048, 256)))
        time.sleep(0.01)
    e.shutdown()
    return np.concatenate(chunks)


def test_s1_15ab_export_quality(native):
    if native is None:
        record("S1-15a", "BLOCKED", {"reason": "엔진 없음"})
        record("S1-15b", "BLOCKED", {"reason": "엔진 없음"})
        pytest.skip("엔진 없음")
    fc = native
    avail = fc.available_backends()
    res = {}
    if "sfizz" in avail and C.SFZ_HARP.is_file():
        std = _offline(fc, "sfizz", C.SFZ_HARP, "standard")
        high = _offline(fc, "sfizz", C.SFZ_HARP, "high")
        live = _live_paced(fc, "sfizz", C.SFZ_HARP)
        n = min(len(std), len(live))
        res["sfizz"] = {"standard_equals_live": bool(np.array_equal(std[:n], live[:n])),
                        "high_differs_from_standard": not bool(np.array_equal(std, high)),
                        "high_vs_standard_rms_db": round(float(20 * np.log10(np.sqrt(np.mean((std - high) ** 2)) /
                                                                         np.sqrt(np.mean(std ** 2)) + 1e-30)), 1)}
    else:
        res["sfizz"] = "BLOCKED: sfizz 또는 VSCO 하프 없음"
    for kind, path, prog in (("liquidsfz", C.SFZ_HARP, 0), ("fluidsynth", C.SF2_FLUIDR3, 0)):
        if kind in avail and Path(path).is_file():
            a = _offline(fc, kind, path, "standard", prog)
            b = _offline(fc, kind, path, "high", prog)
            res[kind] = {"high_equals_standard": bool(np.array_equal(a, b))}
        else:
            res[kind] = f"BLOCKED: {kind} 또는 음원 없음"
    sf = res["sfizz"]
    a_ok = isinstance(sf, dict) and sf["standard_equals_live"]
    b_ok = isinstance(sf, dict) and sf["high_differs_from_standard"] and all(
        isinstance(res[k], dict) and res[k]["high_equals_standard"] for k in ("liquidsfz", "fluidsynth") if isinstance(res[k], dict))
    blocked_a = not isinstance(sf, dict)
    record("S1-15a", "BLOCKED" if blocked_a else ("PASS" if a_ok else "FAIL"), {"results": res})
    record("S1-15b", "BLOCKED" if blocked_a else ("PASS" if b_ok else "FAIL"), {"results": res})
    if not blocked_a:
        assert a_ok and b_ok, res


def test_s1_15c_sfizz_pin(tmp_path):
    import os

    # STEP 2: 네이티브 소스가 저장소 최상위로 옮겨졌다(경로만 바꿈, 기준은 그대로)
    build_dir = Path(os.environ["SONARIA_BUILD"]) if os.environ.get("SONARIA_BUILD") else next(
        (d for d in (ROOT / "build" / "native", ROOT / "build" / "step0") if d.is_dir()), ROOT / "build" / "native")
    cache = build_dir / "CMakeCache.txt"
    pinned = "4e70dc0bef53b41f2853ed46e26f5911114c92d0"
    res = {}
    if cache.is_file():
        txt = cache.read_text(encoding="utf-8", errors="replace")
        res["build_cache_commit"] = f"SONARIA_SFIZZ_COMMIT:INTERNAL={pinned}" in txt
    else:
        res["build_cache_commit"] = "BLOCKED: 빌드 없음"
    if shutil.which("cmake") is None:
        record("S1-15c", "BLOCKED", {"reason": "cmake 없음", **res})
        pytest.skip("cmake 없음")
    fake = tmp_path / "fake-sfizz"
    fake.mkdir()
    (fake / "CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.13)\nproject(libsfizz\n    LANGUAGES CXX C\n    VERSION 1.2.2\n)\n",
                                         encoding="utf-8")
    cmd = ["cmake", "-S", str(ROOT), "-B", str(tmp_path / "b"), f"-DSONARIA_SFIZZ_SOURCE_DIR={fake}",
           "-DSONARIA_LIQUIDSFZ_SOURCE_DIR=", f"-Dpybind11_DIR={_pybind_dir()}"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    out = p.stdout + p.stderr
    res["wrong_version_rejected"] = p.returncode != 0 and "sfizz 버전이 고정 버전과 다릅니다" in out
    res["message_excerpt"] = next((ln.strip() for ln in out.splitlines() if "sfizz 버전" in ln), "")[:200]
    ok = res["wrong_version_rejected"] and res["build_cache_commit"] is True
    record("S1-15c", "PASS" if ok else "FAIL", res)
    assert ok, res


def _pybind_dir() -> str:
    try:
        import pybind11

        return pybind11.get_cmake_dir()
    except ImportError:
        return ""
