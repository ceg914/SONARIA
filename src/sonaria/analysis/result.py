"""분석 결과 자료형. 시간은 모두 원본 파일의 처음부터 잰 초다. 이 형식이 그대로 캐시 파일이고 교환 파일이다."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from ..model.entities import CHORDS, Frozen
from ..model.timebase import TONICS

FORMAT = "sonaria.analysis"
FORMAT_VERSION = 1
# 알고리즘을 고쳐 결과가 달라지면 올린다. 캐시 키에 들어가므로 이전 결과는 저절로 쓰이지 않는다
ALGORITHM = "builtin-1"

Sec = Annotated[float, Field(ge=0.0, le=86400.0)]
# clear: 근거가 뚜렷함, unsure: 다른 답도 가능함, unknown: 답하지 않음
Certainty = Literal["clear", "unsure", "unknown"]


class Candidate(Frozen):
    value: str = Field(max_length=32)
    score: float


class Tempo(Frozen):
    certainty: Certainty = "unknown"
    bpm: float | None = Field(default=None, ge=10, le=1000)
    clarity: float = 0.0                       # 박의 자기상관 높이(0~1). 확률이 아니다
    drift: float = 0.0                         # 박 간격이 흔들린 정도(중앙값 대비 비율)
    beats: tuple[Sec, ...] = Field(default=(), max_length=200000)
    candidates: tuple[Candidate, ...] = Field(default=(), max_length=16)


class Meter(Frozen):
    certainty: Certainty = "unknown"
    numerator: int | None = Field(default=None, ge=1, le=32)
    downbeat: int = Field(default=0, ge=0)     # beats에서 첫 마디 첫 박의 번호
    contrast: float = 0.0


class KeyEstimate(Frozen):
    certainty: Certainty = "unknown"
    tonic: Literal[TONICS] | None = None       # type: ignore[valid-type]
    mode: Literal["major", "minor"] = "major"
    margin: float = 0.0                        # 1위와 2위의 상관 차이
    candidates: tuple[Candidate, ...] = Field(default=(), max_length=24)


class ChordSpan(Frozen):
    start_s: Sec
    end_s: Sec
    root: Literal[TONICS] | None = None        # type: ignore[valid-type]
    quality: Literal[tuple(CHORDS)] = ""       # type: ignore[valid-type]
    certainty: Certainty = "unsure"


class HeardNote(Frozen):
    start_s: Sec
    end_s: Sec
    pitch: int = Field(ge=0, le=127)
    velocity: int = Field(default=80, ge=1, le=127)
    cents: float = Field(default=0.0, ge=-100.0, le=100.0)
    bend_cents: float = Field(default=0.0, ge=0.0, le=2400.0)   # 음 안에서 음높이가 움직인 폭. 음표로 바꾸면 사라진다
    certainty: Certainty = "clear"


class Melody(Frozen):
    method: Literal["none", "mono", "poly", "import"] = "none"
    certainty: Certainty = "unknown"
    voiced: float = 0.0                        # 음높이가 잡힌 시간의 비율
    notes: tuple[HeardNote, ...] = Field(default=(), max_length=100000)


class Section(Frozen):
    start_s: Sec
    end_s: Sec
    label: str = Field(min_length=1, max_length=8)


class Sound(Frozen):
    """소리의 성격. 악기 이름이나 스템 분리가 아니다."""
    kind: Literal["percussive", "decaying", "sustained", "mixed", "unknown"] = "unknown"
    certainty: Certainty = "unknown"
    pitched: float = 0.0
    decay_db_s: float | None = None
    lufs: float | None = None
    peak_db: float | None = None
    centroid_hz: float | None = None
    bands: tuple[float, float, float] = (0.0, 0.0, 0.0)   # 250 Hz 아래, 250~4000 Hz, 4000 Hz 위의 에너지 비율


class AnalysisResult(Frozen):
    format: Literal["sonaria.analysis"] = FORMAT
    version: Literal[1] = FORMAT_VERSION
    algorithm: str = Field(default=ALGORITHM, max_length=200)
    source_sha256: str = Field(default="", pattern=r"^([0-9a-f]{64})?$")
    source_name: str = Field(default="", max_length=1024)
    start_s: Sec = 0.0
    end_s: Sec
    tempo: Tempo = Tempo()
    meter: Meter = Meter()
    key: KeyEstimate = KeyEstimate()
    chords: tuple[ChordSpan, ...] = Field(default=(), max_length=20000)
    melody: Melody = Melody()
    sections: tuple[Section, ...] = Field(default=(), max_length=5000)
    sound: Sound = Sound()
    # 교환 파일에만 쓴다: 사용자가 고친 값(프로젝트 안에서는 분석 기록에 있다)
    edits: dict[str, str] = Field(default_factory=dict, exclude_if=lambda v: not v)
