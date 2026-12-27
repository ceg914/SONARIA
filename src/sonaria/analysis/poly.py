"""여러 음이 겹친 단일 악기의 채보. 사용자가 고른 별도 Python 환경의 Basic Pitch를 하위 프로세스로 부른다(AD-11)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..core.errors import SonariaError

RUNNER = Path(__file__).with_name("poly_runner.py")
TIMEOUT_S = 1800.0


class PolyError(SonariaError):
    pass


@dataclass(frozen=True)
class PolyRuntime:
    python: str
    version: str


def _spawn(cmd: list[str], check, timeout: float) -> str:
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    with tempfile.TemporaryFile() as out:
        try:
            p = subprocess.Popen(cmd, stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=flags)
        except OSError as e:
            raise PolyError("error.analysis.poly_failed", reason=type(e).__name__) from e
        end = time.monotonic() + timeout
        try:
            while p.poll() is None:
                check()                                       # 취소되면 아래 finally가 프로세스를 끝낸다
                if time.monotonic() > end:
                    raise PolyError("error.analysis.poly_failed", reason="timeout")
                time.sleep(0.05)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        if p.returncode:
            raise PolyError("error.analysis.poly_failed", reason=f"exit {p.returncode}")
        out.seek(0)
        return out.read(1 << 20).decode("utf-8", "replace")


def probe(python: str, check=lambda: None) -> PolyRuntime:
    try:
        d = json.loads(_spawn([python, "-I", str(RUNNER), "--probe"], check, 120).strip().splitlines()[-1])
        return PolyRuntime(python, f"basic-pitch-{d['basic_pitch']}-ort-{d['onnxruntime']}-{d['model'][:16]}")
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise PolyError("error.analysis.poly_failed", reason=type(e).__name__) from e


def transcribe(rt: PolyRuntime, x: np.ndarray, sr: float, check) -> dict:
    with tempfile.TemporaryDirectory(prefix="sonaria-poly-") as d:
        wav, out = Path(d) / "in.wav", Path(d) / "out.json"
        rate = int(round(sr))
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
        _spawn([rt.python, "-I", str(RUNNER), str(wav), str(out)], check, TIMEOUT_S)
        try:
            rows = json.loads(out.read_text(encoding="utf-8"))
            k, end = rate / sr, len(x) / sr                   # 정수로 적은 샘플레이트의 차이를 되돌린다
            notes = [{"start_s": round(max(0.0, a * k), 4), "end_s": round(min(end, b * k), 4), "pitch": int(p),
                      "velocity": int(np.clip(round(v * 127), 1, 127)), "certainty": "clear" if v > 0.45 else "unsure"} for a, b, p, v in rows]
        except (OSError, ValueError, TypeError) as e:
            raise PolyError("error.analysis.poly_failed", reason=type(e).__name__) from e
    notes = sorted((n for n in notes if n["end_s"] > n["start_s"] and 0 <= n["pitch"] <= 127), key=lambda n: (n["start_s"], n["pitch"]))
    return {"method": "poly", "certainty": "unsure" if notes else "unknown", "notes": tuple(notes)}
