"""STEP 2 시험 공용 도구. 기준은 docs/STEP_2_TEST_PLAN.md(실행 전에 커밋, 87c2bc7)에 있다.

결과 기록: artifacts/step2/results/<ID>.json (상태 PASS/FAIL/BLOCKED/SKIPPED/측정, 환경, 세부)
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "src", ROOT / "prototypes" / "step0" / "python"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SONARIA_AUDIO_DEVICE", "null")
RESULTS = Path(os.environ.get("SONARIA_STEP2_RESULTS", ROOT / "artifacts" / "step2" / "results"))
TEST_INSTR = ROOT / "artifacts" / "step2" / "test_instruments"
SR = 48000
BEAT = 24000  # 120 BPM 기본 템포에서 1박(960 tick)


def environment() -> dict:
    return {"platform": platform.platform(), "python": sys.version.split()[0], "machine": platform.machine(),
            "cpu_count": os.cpu_count(), "ci": os.environ.get("GITHUB_ACTIONS") == "true",
            "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def record(test_id: str, status: str, details: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    data = {"id": test_id, "status": status, "environment": environment(), **details}
    (RESULTS / f"{test_id}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def wait_until(app, cond, timeout: float = 20.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if app is not None:
            app.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return False


def build_dir() -> Path:
    if os.environ.get("SONARIA_BUILD"):
        return Path(os.environ["SONARIA_BUILD"])
    for d in (ROOT / "build" / "native", ROOT / "build" / "win"):
        if d.is_dir():
            return d
    return ROOT / "build" / "native"


def synth_instruments() -> dict:
    """합성 사인파 SF2·SF3·SFZ(시험 전용, 커밋하지 않음)를 만든다."""
    sf2 = TEST_INSTR / "sonaria_test_sine.sf2"
    if not (sf2.is_file() and sf2.with_suffix(".sf3").is_file()):
        subprocess.run([sys.executable, str(ROOT / "tools" / "make_test_instruments.py"), str(TEST_INSTR)], check=True,
                       capture_output=True)
    return {"sf2": str(sf2), "sf3": str(sf2.with_suffix(".sf3")), "sfz": str(TEST_INSTR / "sonaria_test_sine.sfz")}


def real_instruments() -> dict:
    """실제 음원(있을 때만). 키: fluidr3, musescore_sf3, vsco_harp, vsco_flute."""
    import step0_common as C

    out = {}
    for k, p in (("fluidr3", C.SF2_FLUIDR3), ("musescore_sf3", C.SF3_MUSESCORE), ("vsco_harp", C.SFZ_HARP),
                 ("vsco_flute", C.SFZ_FLUTE_KS)):
        if Path(p).is_file():
            out[k] = str(p)
    return out


def pulses(x: np.ndarray, thr: float = 0.0) -> list[int]:
    """testpulse 임펄스 위치(왼쪽 채널 양수 샘플)."""
    return [int(i) for i in np.flatnonzero(x[:, 0] > thr)]


def onsets(x: np.ndarray, quiet: int = 64) -> list[int]:
    out, on, q = [], False, 0
    nz = np.abs(x[:, 0]) > 1e-9
    for i, v in enumerate(nz):
        if v and not on:
            out.append(i)
            on = True
        q = 0 if v else q + 1
        if q > quiet:
            on = False
    return out


def db(x: float) -> float:
    return 20.0 * np.log10(x) if x > 0 else -144.0


def tail_peak_db(x: np.ndarray, seconds: float = 1.0) -> float:
    n = int(seconds * SR)
    return db(float(np.abs(x[-n:]).max())) if len(x) else -144.0
