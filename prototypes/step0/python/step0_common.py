"""STEP 0 공용 도우미: 경로 설정, 결과 기록, 신호 분석. 제품 코드가 아니다."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
ARTIFACTS = Path(os.environ.get("SONARIA_ARTIFACTS", REPO / "artifacts" / "step0"))
RESULTS = ARTIFACTS / "results"
def _default_build() -> Path:
    # STEP 2에서 네이티브 소스를 저장소 최상위 native/로 옮기고 기본 빌드 경로를 build/native로 바꿨다.
    # 이전 빌드(build/step0)가 있으면 그것을 쓴다(호환 모듈 sonaria_poc는 두 빌드 모두에 있음).
    for d in (REPO / "build" / "native", REPO / "build" / "step0"):
        if d.is_dir():
            return d
    return REPO / "build" / "native"


BUILD = Path(os.environ.get("SONARIA_BUILD") or _default_build())
SAMPLES = Path(os.environ.get("SONARIA_SAMPLES", Path.home() / "step0-samples"))

# 음원 경로는 환경 변수로 바꿀 수 있다. 기본값은 Linux 검증 환경(apt 패키지) 위치.
SF2_FLUIDR3 = Path(os.environ.get("SONARIA_SF2_FLUIDR3", "/usr/share/sounds/sf2/FluidR3_GM.sf2"))
SF2_TIMGM6MB = Path(os.environ.get("SONARIA_SF2_TIMGM6MB", "/usr/share/sounds/sf2/TimGM6mb.sf2"))
SF3_MUSESCORE = Path(os.environ.get("SONARIA_SF3_MUSESCORE", "/usr/share/sounds/sf3/MuseScore_General_Lite.sf3"))
SFZ_HARP = Path(os.environ.get("SONARIA_SFZ_HARP", SAMPLES / "vsco2ce" / "Harp.sfz"))
SFZ_FLUTE_KS = Path(os.environ.get("SONARIA_SFZ_FLUTE_KS", SAMPLES / "vsco2ce" / "Flute-KS.sfz"))

SR = 48000


def load_engine_module():
    sys.path.insert(0, str(BUILD))
    if os.name == "nt":
        # Windows(Python 3.8+)는 확장 모듈의 의존 DLL을 PATH에서 찾지 않는다. vcpkg bin 등을 명시적으로 추가한다.
        for d in filter(None, os.environ.get("SONARIA_DLL_DIRS", "").split(os.pathsep)):
            if Path(d).is_dir():
                os.add_dll_directory(d)
    import sonaria_poc  # noqa: E402

    return sonaria_poc


def environment_summary() -> dict:
    info = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "cpu": _cpu_model(),
        "cpu_count": os.cpu_count(),
        "ram_gb": _ram_gb(),
        "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    return info


def _cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def _ram_gb() -> float | None:
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal"):
                return round(int(line.split()[1]) / 1024 / 1024, 1)
    except OSError:
        pass
    return None


def record(test_id: str, status: str, payload: dict) -> Path:
    """시험 결과를 artifacts/step0/results/<test_id>.json에 기록한다. status는 PASS/FAIL/BLOCKED/SKIPPED."""
    assert status in {"PASS", "FAIL", "BLOCKED", "SKIPPED"}
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{test_id}.json"
    data = {"id": test_id, "status": status, "environment": environment_summary(), **payload}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")
    return path


def _json_default(o):
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, Path):
        return str(o)
    raise TypeError(type(o))


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ---------------------------------------------------------------- 신호 분석
def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if x.size else 0.0


def db(v: float) -> float:
    return 20.0 * np.log10(max(v, 1e-12))


def first_nonzero(x: np.ndarray, start: int = 0, thresh: float = 1e-7) -> int | None:
    """start 이후 |x| > thresh인 첫 샘플(모노 또는 (n,2))."""
    m = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    idx = np.nonzero(m[start:] > thresh)[0]
    return int(start + idx[0]) if idx.size else None


def dominant_freq(x: np.ndarray, sr: int = SR, fmin: float = 50.0, fmax: float = 4000.0) -> float:
    """해닝 창 FFT + 포물선 보간으로 가장 강한 성분 주파수를 추정."""
    mono = x.mean(axis=1) if x.ndim == 2 else x
    n = len(mono)
    w = np.hanning(n)
    spec = np.abs(np.fft.rfft(mono * w, n=n * 4))
    freqs = np.fft.rfftfreq(n * 4, 1.0 / sr)
    band = (freqs >= fmin) & (freqs <= fmax)
    k = np.argmax(np.where(band, spec, 0))
    if 0 < k < len(spec) - 1:
        a, b, c = np.log(spec[k - 1] + 1e-20), np.log(spec[k] + 1e-20), np.log(spec[k + 1] + 1e-20)
        p = 0.5 * (a - c) / (a - 2 * b + c)
        return float((k + p) * sr / (n * 4))
    return float(freqs[k])


def onset_envelope_peaks(x: np.ndarray, sr: int = SR, hop: int = 240, rel_db: float = 18.0) -> list[int]:
    """간단한 에너지 상승 기반 onset 후보(샘플 위치)."""
    mono = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    n = len(mono) // hop
    env = np.array([mono[i * hop:(i + 1) * hop].max() for i in range(n)])
    envdb = 20 * np.log10(env + 1e-9)
    onsets = []
    floor = envdb.max() - 60
    for i in range(1, n):
        if envdb[i] > floor and envdb[i] - envdb[i - 1] > rel_db / 3 and (not onsets or i * hop - onsets[-1] > sr * 0.05):
            onsets.append(i * hop)
    return onsets
