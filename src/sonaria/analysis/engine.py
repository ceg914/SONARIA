"""구간 하나의 분석과 캐시. 원본 파일은 읽기만 한다. 캐시는 다시 만들 수 있는 파일이라 깨지면 버리고 다시 계산한다."""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from ..core.errors import SonariaError
from ..core.fsutil import atomic_write_bytes
from . import dsp, poly
from .result import ALGORITHM, AnalysisResult

log = logging.getLogger("sonaria.analysis")
MAX_SECONDS = 900.0
MIN_SECONDS = 0.5
MAX_CACHE_BYTES = 64 * 1024 * 1024


class AnalysisError(SonariaError):
    pass


@dataclass(frozen=True)
class Request:
    path: Path
    sha256: str
    name: str = ""
    start_s: float = 0.0
    end_s: float | None = None        # None이면 끝까지
    melody: str = "mono"              # none / mono / poly
    poly: "poly.PolyRuntime | None" = None

    @property
    def algorithm(self) -> str:
        return f"{ALGORITHM}+{self.poly.version}" if self.melody == "poly" and self.poly else ALGORITHM

    def cache_key(self) -> str:
        """원본 해시, 구간, 설정, 알고리즘과 모델의 버전이 모두 같을 때만 같은 값이다."""
        e = None if self.end_s is None else round(self.end_s, 6)
        d = [self.sha256, round(self.start_s, 6), e, self.melody, self.algorithm]
        return hashlib.sha256(json.dumps(d).encode()).hexdigest()


def file_sha256(path: Path, check: Callable[[], None] = lambda: None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            check()
            h.update(b)
    return h.hexdigest()


def cache_file(directory: Path, key: str) -> Path:
    return Path(directory) / f"{key}.json"


def load_result(directory: Path, key: str) -> AnalysisResult | None:
    p = cache_file(directory, key)
    try:
        if p.stat().st_size > MAX_CACHE_BYTES:
            return None
        return AnalysisResult.model_validate_json(p.read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:                       # 깨진 캐시는 없는 것과 같다
        log.warning("분석 캐시를 읽지 못함 %s: %s", p.name, type(e).__name__)
        return None


def save_result(directory: Path, key: str, r: AnalysisResult) -> None:
    Path(directory).mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(cache_file(directory, key), r.model_dump_json().encode())


def prune(directory: Path, keep: set[str]) -> int:
    n = 0
    for p in Path(directory).glob("*.json"):
        if len(p.stem) == 64 and p.stem not in keep:
            p.unlink(missing_ok=True)
            n += 1
    return n


def read_audio(req: Request) -> tuple[np.ndarray, int, float, float]:
    import soundfile as sf

    try:
        with sf.SoundFile(str(req.path)) as f:
            sr, total = f.samplerate, f.frames
            a = int(round(req.start_s * sr))
            b = total if req.end_s is None else min(total, int(round(req.end_s * sr)))
            if b - a < MIN_SECONDS * sr:
                raise AnalysisError("error.analysis.too_short", seconds=MIN_SECONDS)
            if b - a > MAX_SECONDS * sr:
                raise AnalysisError("error.analysis.too_long", minutes=int(MAX_SECONDS // 60))
            f.seek(a)
            x = f.read(b - a, dtype="float32", always_2d=True)
    except sf.LibsndfileError as e:
        raise AnalysisError("error.analysis.decode") from e
    if not np.all(np.isfinite(x)):
        raise AnalysisError("error.analysis.decode")
    return x, sr, a / sr, (a + len(x)) / sr


def _shift(d: dict, t0: float, end: float) -> dict:
    out = dict(d)
    for k in ("start_s", "end_s"):
        if k in out:
            out[k] = round(min(end, max(0.0, out[k]) + t0), 4)
    return out


def analyze(req: Request, check: Callable[[], None] = lambda: None, progress: Callable[[float], None] = lambda v: None) -> AnalysisResult:
    if file_sha256(req.path, check) != req.sha256:            # 등록한 뒤 파일이 바뀌었으면 다른 음원이다
        raise AnalysisError("error.analysis.source_changed", file=req.name or req.path.name)
    x, sr, t0, t1 = read_audio(req)
    progress(0.05)
    lufs, peak = dsp.loudness(x, sr, check), float(np.abs(x).max())
    mono, r = dsp.decimate(x.mean(1), sr, check)
    if np.sqrt((mono ** 2).mean()) < 0.3 * np.sqrt((x ** 2).mean()):   # 좌우가 반대 위상이면 합치면 사라진다
        mono, r = dsp.decimate(x[:, 0], sr, check)
    del x
    progress(0.15)
    length = len(mono) / r
    env, low, erate = dsp.onset_envelope(mono, r, check)
    tm = dsp.tempo(env, low, erate, check)
    progress(0.3)
    chroma, bass, crate = dsp.chromagram(mono, r, check)
    beats = tm["tempo"].get("beats", ()) if tm["tempo"].get("certainty") in ("clear", "unsure") else ()
    mel = dsp.melody(mono, r, check) if req.melody == "mono" else {}
    voiced = mel.get("voiced")
    progress(0.6)
    snd = dsp.sound(mono, r, env, erate, chroma, voiced)
    snd.update(lufs=lufs, peak_db=round(20 * np.log10(peak), 2) if peak > 0 else None)
    tonal = snd.get("pitched", 0) >= 0.3
    ky = dsp.key(chroma) if tonal else {}
    ch = dsp.chords(chroma, bass, crate, beats, length) if tonal else []
    check()
    n = tm["meter"].get("numerator") or 4
    first = tm["meter"].get("downbeat", 0)
    grid = [b for b in beats[first::n * 2]] if len(beats) >= n * 4 else list(np.arange(0, length, 4.0))
    sec = dsp.sections(chroma, crate, env, erate, [*grid, length] if grid and length - grid[-1] > 0.5 * (grid[1] - grid[0] if len(grid) > 1 else 4) else grid)
    if req.melody == "poly":
        if req.poly is None:
            raise AnalysisError("error.analysis.no_poly")
        progress(0.65)
        mel = poly.transcribe(req.poly, mono, r, check)
    progress(0.97)
    if "beats" in tm["tempo"]:
        tm["tempo"]["beats"] = tuple(round(b + t0, 4) for b in tm["tempo"]["beats"])
    if "notes" in mel:
        mel["notes"] = tuple(_shift(v, t0, t1) for v in mel["notes"])
    return AnalysisResult.model_validate(dict(
        algorithm=req.algorithm, source_sha256=req.sha256, source_name=req.name, start_s=round(t0, 6), end_s=round(t1, 6), tempo=tm["tempo"],
        meter=tm["meter"], key=ky, chords=tuple(_shift(c, t0, t1) for c in ch), melody=mel, sections=tuple(_shift(s, t0, t1) for s in sec), sound=snd))


def run(req: Request, directory: Path, check=lambda: None, progress=lambda v: None, *, force: bool = False) -> tuple[AnalysisResult, bool]:
    """(결과, 캐시에서 읽었는지). 취소되면 캐시에 아무것도 남기지 않는다."""
    key = req.cache_key()
    if not force and (r := load_result(directory, key)) is not None:
        return r, True
    r = analyze(req, check, progress)
    check()
    save_result(directory, key, r)
    return r, False
