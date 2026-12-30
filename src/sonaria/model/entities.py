"""프로젝트 개체(스키마 v1). 모든 개체는 불변(frozen)이다. 바꿀 때는 새 객체로 교체한다.

불변 개체를 쓰는 이유: 백그라운드 저장이 사전(dict)의 얕은 사본만으로 일관된 스냅샷을 얻을 수 있고,
실행 취소는 바꾸기 전 객체를 그대로 보관하면 된다.
"""
from __future__ import annotations

import re
import time
import uuid
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .synth import SynthPatch
from .timebase import PPQ, TONICS, KeyPoint, MeterPoint, TempoPoint

SCHEMA_VERSION = 1

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-.:]{0,63}$")
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _check_id(v: str) -> str:
    if not _ID_RE.match(v):
        raise ValueError("ID 형식 오류(영문·숫자·_-.: 1~64자, 경로 문자 불가)")
    return v


def _check_hex(v: str) -> str:
    if not _HEX_RE.match(v):
        raise ValueError("색은 #RRGGBB 형식이어야 합니다")
    return v.upper()


Id = Annotated[str, AfterValidator(_check_id)]
HexColor = Annotated[str, AfterValidator(_check_hex)]
Name = Annotated[str, Field(min_length=1, max_length=128)]


def new_id() -> str:
    """새 개체 ID(UUID4). 삭제한 ID는 다시 쓰지 않고, 복제하면 새 ID를 받는다."""
    return str(uuid.uuid4())


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


# ---------------------------------------------------------------- 작곡(원본)
class Note(Frozen):
    id: Id
    clip_id: Id
    pitch: int = Field(ge=0, le=127)
    start_tick: int = Field(ge=0)  # 클립 시작 기준 상대 위치
    length_tick: int = Field(gt=0)
    velocity: int = Field(ge=1, le=127)
    tuning_cents: float = Field(default=0.0, ge=-100.0, le=100.0)
    protected: bool = False


# ---------------------------------------------------------------- 연주 표현(원본과 분리)
class NoteExpression(Frozen):
    note_id: Id
    timing_offset_ms: float = Field(default=0.0, ge=-500.0, le=500.0)
    length_scale: float = Field(default=1.0, gt=0.0, le=4.0)
    velocity: int | None = Field(default=None, ge=1, le=127)
    articulation: str | None = Field(default=None, max_length=64)
    humanize_seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    # STEP 4: 연주자가 고른 현(1이 가장 높은 현). 고르지 않았으면 파일에 쓰지 않아 이전 파일과 바이트까지 같다
    string: int | None = Field(default=None, ge=1, le=12, exclude_if=lambda v: v is None)


# ---------------------------------------------------------------- 배치
TrackKind = Literal["instrument", "audio", "group", "return", "master"]
TrackCategory = Literal["keys", "strings", "woodwinds", "brass", "music_box", "percussion", "choir", "synth",
                        "ambience", "source_audio"]


class Freeze(Frozen):
    """악기와 인서트 이펙터까지 녹음해 둔 소리. key는 녹음에 들어간 것들의 지문이다(audio/freeze.py)."""
    asset_id: Id
    key: str = Field(min_length=1, max_length=128)


class Track(Frozen):
    id: Id
    name: Name
    kind: TrackKind = "instrument"
    category: TrackCategory = "keys"
    color: HexColor | None = None  # None이면 테마의 분류 색
    instrument_id: Id | None = None
    protected: bool = False
    freeze: Freeze | None = Field(default=None, exclude_if=lambda v: v is None)  # 있으면 녹음해 둔 소리로 재생한다


class ControlPoint(Frozen):
    tick: int = Field(ge=0)               # 클립 시작 기준
    value: int = Field(ge=-8192, le=8191)  # CC는 0~127, 피치 벤드는 -8192~8191


# 음색·음량·팬·은행과 RPN 번호는 악기와 믹서가 정하므로 레인으로 두지 않는다
CONTROL_TARGETS = ("bend", *(f"cc{n}" for n in range(1, 120) if n not in (6, 7, 10, 32, 38, *range(96, 102))))


class ControlLane(Frozen):
    """클립의 연주 컨트롤러(STEP 5). 다음 지점까지 값을 지킨다(계단). 음표에는 손대지 않는다."""
    target: Literal[CONTROL_TARGETS]  # type: ignore[valid-type]
    points: Annotated[tuple[ControlPoint, ...], Field(min_length=1, max_length=20000)]


class Clip(Frozen):
    id: Id
    track_id: Id
    name: str = Field(default="", max_length=128)
    start_tick: int = Field(ge=0)
    length_tick: int = Field(gt=0)
    # STEP 2 오디오 클립 재생 기반(오디오 트랙 전용). 원본은 프로젝트 자산(assets)이고, 원본 안 시작 위치는 초 단위다.
    # 기본값이면 기존(STEP 1) 프로젝트와 같은 의미이고, 기존 파일은 그대로 읽힌다.
    asset_id: Id | None = None
    source_offset_s: float = Field(default=0.0, ge=0.0, le=86400.0)
    gain_db: float = Field(default=0.0, ge=-96.0, le=24.0)
    # STEP 5: CC·피치 벤드. 클립에 붙어 있어 옮기기·복제·지우기를 함께 한다. 없으면 파일에 쓰지 않는다
    controls: tuple[ControlLane, ...] = ()


class Marker(Frozen):
    id: Id
    tick: int = Field(ge=0)
    name: Name


class LoopRange(Frozen):
    start_tick: int = Field(ge=0)
    end_tick: int = Field(gt=0)


# ---------------------------------------------------------------- 악기
class LatencySettings(Frozen):
    """발음 지연 보정 설정(STEP 1 결정: 기본 지표 t10, 패치별 사용자 정의, 연주법별 보정)."""
    enabled: bool = True
    metric: Literal["t10", "t01", "attack50", "manual", "off"] = "t10"
    manual_offset_ms: float = Field(default=0.0, ge=0.0, le=250.0)
    profile_ref: str | None = Field(default=None, max_length=256)  # 측정 표 위치(STEP 3에서 라이브러리 인덱스로)
    per_articulation: dict[str, str] = Field(default_factory=dict)  # 연주법 → 표 위치


class KeySwitch(Frozen):
    key: int = Field(ge=0, le=127)
    name: str = Field(min_length=1, max_length=64)
    default: bool = False      # 주법을 적지 않은 음이 쓰는 스위치


class Instrument(Frozen):
    id: Id
    name: Name
    engine: Literal["fluidsynth", "sfizz", "liquidsfz", "wav", "testpulse", "synth"]
    source_kind: Literal["file", "library"] = "file"
    source: str = Field(default="", max_length=1024)  # 파일 경로(프로젝트 기준 상대 또는 절대) 또는 라이브러리 ID
    bank: int = Field(default=0, ge=0, le=16383)
    program: int = Field(default=0, ge=0, le=127)
    version: str = Field(default="", max_length=64)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    latency: LatencySettings = LatencySettings()
    # STEP 5. 쓰지 않으면 파일에 적지 않는다
    keyswitches: tuple[KeySwitch, ...] = Field(default=(), max_length=128, exclude_if=lambda v: not v)  # 음원이 이름을 붙인 주법 스위치
    synth: SynthPatch | None = Field(default=None, exclude_if=lambda v: v is None)                       # engine이 synth일 때의 음색


# ---------------------------------------------------------------- 자동화·믹스·마스터
class AutomationPoint(Frozen):
    tick: int = Field(ge=0)
    value: float


class AutomationLane(Frozen):
    id: Id
    track_id: Id | None  # None이면 마스터
    parameter: str = Field(pattern=r"^(gain_db|pan|send:[^:]+|fx:[^:]+:[a-z0-9_]+)$", max_length=256)  # model/automation.py
    interpolation: Literal["step", "linear"] = "linear"
    points: tuple[AutomationPoint, ...] = ()


class Send(Frozen):
    target_track_id: Id
    level_db: float = Field(default=-6.0, ge=-96.0, le=12.0)
    pre_fader: bool = Field(default=False, exclude_if=lambda v: not v)  # 참이면 음량·팬·뮤트를 거치기 전 소리를 보낸다


class EffectInstance(Frozen):
    """트랙·마스터 인서트 이펙터 한 개(STEP 2 ADDENDUM). instance_id가 같으면 엔진이 같은 처리기 객체를
    재사용해 파라미터·스무딩 상태를 이어간다(재생성하면 클릭이 날 수 있음, 12.1). type_id가 지금 빌드의
    레지스트리(audio.effects.EFFECT_REGISTRY)에 없으면 엔진은 조용히 바이패스하고, 저장·열기 왕복에서는
    그대로 보존한다(12.2) — 그래서 type_id를 알려진 값으로 제한하지 않는다. params의 값 범위는 알려진
    타입에 대해서만 validate_document가 검사한다(모르는 타입은 건너뜀)."""
    instance_id: Id
    type_id: Id
    enabled: bool = True
    params: dict[str, float] = Field(default_factory=dict)
    asset_id: Id | None = Field(default=None, exclude_if=lambda v: v is None)  # 캐비닛 응답 파일. None이면 내장 응답


class ChannelStrip(Frozen):
    track_id: Id
    gain_db: float = Field(default=0.0, ge=-96.0, le=12.0)
    pan: float = Field(default=0.0, ge=-1.0, le=1.0)
    mute: bool = False
    solo: bool = False
    output: Id | None = Field(default=None, exclude_if=lambda v: v is None)  # 소리를 모을 그룹 트랙. None이면 마스터
    sends: tuple[Send, ...] = ()
    insert_effects: tuple[EffectInstance, ...] = Field(default_factory=tuple, max_length=8)  # kMaxChainEffects


class Master(Frozen):
    gain_db: float = Field(default=0.0, ge=-24.0, le=12.0)
    loudness_target_lufs: float | None = Field(default=None, ge=-30.0, le=-5.0)
    export_quality: Literal["standard", "high"] = "standard"  # STEP 1 결정: 표준(실시간과 같음) / 고품질
    export_sample_rate: Literal[44100, 48000] = 48000
    export_bit_depth: Literal[16, 24, 32] = 24
    insert_effects: tuple[EffectInstance, ...] = Field(default_factory=tuple, max_length=8)


# ---------------------------------------------------------------- 시간·자산·정보
class Timing(Frozen):
    ppq: Literal[960] = PPQ
    sample_rate: Literal[44100, 48000] = 48000
    tempo: tuple[TempoPoint, ...] = (TempoPoint(tick=0, bpm=120.0),)
    meter: tuple[MeterPoint, ...] = (MeterPoint(tick=0, numerator=4, denominator=4),)
    key: tuple[KeyPoint, ...] = (KeyPoint(tick=0, tonic="C", mode="major"),)


class Asset(Frozen):
    id: Id
    path: str = Field(min_length=1, max_length=1024)  # 프로젝트 디렉터리 기준 상대 경로
    kind: Literal["audio", "midi", "image", "other"] = "audio"
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(ge=0)


class ProjectInfo(Frozen):
    id: Id
    name: Name
    description: str = Field(default="", max_length=4000)
    created_at: float = Field(default_factory=time.time)
    copied_from: Id | None = None  # 사본이면 원본 프로젝트 ID


# ---------------------------------------------------------------- 확장 규격(기능은 해당 STEP에서)
class Branch(Frozen):
    """편곡 분기(STEP 7 AI 편곡에서 사용). 분기는 원본 스냅샷 세대와 부모 세대를 보존한다."""
    id: Id
    name: Name
    parent_revision: str | None = None
    base_revision: str | None = None
    created_at: float = 0.0
    origin: Literal["user", "ai"] = "user"
    description: str = Field(default="", max_length=2000)


class AnalysisItem(Frozen):
    """분석 결과 참조(STEP 6). 결과 본문은 analysis/ 디렉터리에 따로 둔다."""
    id: Id
    asset_id: Id | None = None
    kind: Literal["melody", "tempo", "key", "chords", "reference", "other"]
    created_at: float = 0.0
    params: dict[str, str] = Field(default_factory=dict)
    result_path: str = Field(default="", max_length=1024)


class GameSegment(Frozen):
    """수평 구성의 한 구간. 끝 tick은 구간에 들지 않는다."""
    name: Annotated[str, Field(min_length=1, max_length=40)]
    start_tick: int = Field(ge=0)
    end_tick: int = Field(gt=0)
    loop: bool = False


class GameLayer(Frozen):
    """수직 구성의 한 층. 어느 층에도 없는 트랙은 내보낼 때 나머지 층이 된다."""
    name: Annotated[str, Field(min_length=1, max_length=40)]
    tracks: tuple[Id, ...] = ()


class GameTransition(Frozen):
    """source를 듣다가 target으로 넘어가는 규칙. sync는 기다리는 경계, via는 사이에 한 번 들려주는 구간이다."""
    source: Annotated[str, Field(min_length=1, max_length=40)]
    target: Annotated[str, Field(min_length=1, max_length=40)]
    sync: Literal["now", "beat", "bar", "end"] = "bar"
    fade_ms: int = Field(default=0, ge=0, le=10000)
    via: str | None = None


class GameMetadata(Frozen):
    """게임 음악 메타데이터(STEP 10)."""
    cue_name: str = Field(default="", max_length=128)
    usage: Literal["bgm", "ambience", "stinger", "jingle", "other"] = "bgm"
    intro_end_tick: int | None = Field(default=None, ge=0)
    loop_start_tick: int | None = Field(default=None, ge=0)
    loop_end_tick: int | None = Field(default=None, gt=0)
    layers: tuple[GameLayer, ...] = Field(default=(), max_length=32)
    tags: tuple[str, ...] = ()
    segments: tuple[GameSegment, ...] = Field(default=(), max_length=64, exclude_if=lambda v: not v)
    transitions: tuple[GameTransition, ...] = Field(default=(), max_length=256, exclude_if=lambda v: not v)


class LibraryState(Frozen):
    """악기 라이브러리(STEP 3)의 프로젝트별 설정. realistic은 악기 지식으로 경고하고, free는 음원이 낼 수 없는 것만 알린다."""
    compose_mode: Literal["realistic", "free"] = "realistic"
    profiles: dict[Id, str] = Field(default_factory=dict)  # 악기 ID → 지식 프로필 ID(사용자가 고른 것만)


CHORDS = {"": (0, 4, 7), "m": (0, 3, 7), "dim": (0, 3, 6), "aug": (0, 4, 8), "sus2": (0, 2, 7), "sus4": (0, 5, 7), "6": (0, 4, 7, 9), "m6": (0, 3, 7, 9),
          "7": (0, 4, 7, 10), "maj7": (0, 4, 7, 11), "m7": (0, 3, 7, 10), "mM7": (0, 3, 7, 11), "m7b5": (0, 3, 6, 10), "dim7": (0, 3, 6, 9),
          "7sus4": (0, 5, 7, 10), "add9": (0, 4, 7, 14), "9": (0, 4, 7, 10, 14), "maj9": (0, 4, 7, 11, 14), "m9": (0, 3, 7, 10, 14)}


class ChordPoint(Frozen):
    """코드 트랙의 한 지점. 다음 지점까지 이어진다. root가 없으면 코드 없음(N.C.)."""
    tick: int = Field(ge=0)
    root: Literal[TONICS] | None = None  # type: ignore[valid-type]
    quality: Literal[tuple(CHORDS)] = ""  # type: ignore[valid-type]
    bass: Literal[TONICS] | None = None  # type: ignore[valid-type]


class PatternNote(Frozen):
    pitch: int = Field(ge=0, le=127)
    start_tick: int = Field(ge=0)
    length_tick: int = Field(gt=0)
    velocity: int = Field(ge=1, le=127)


class Pattern(Frozen):
    id: Id
    name: Name
    length_tick: int = Field(gt=0)
    notes: tuple[PatternNote, ...] = ()


class CompositionState(Frozen):
    """작곡 도구(STEP 4): 코드 트랙, 다시 쓰는 음형, 현악기 튜닝."""
    chords: tuple[ChordPoint, ...] = ()
    patterns: tuple[Pattern, ...] = ()
    # 트랙 ID → 현의 개방음(굵은 현부터). 사용자가 정한 트랙만 있다
    tunings: dict[Id, Annotated[tuple[Annotated[int, Field(ge=0, le=127)], ...], Field(min_length=1, max_length=12)]] = Field(
        default_factory=dict, exclude_if=lambda v: not v)


class ProjectMemory(Frozen):
    """프로젝트 기억(STEP 7). 사용자가 적고 고치는 글이다. AI 요청에 넣을지는 요청할 때 고른다."""
    summary: str = Field(default="", max_length=4000)     # 곡 요약
    purpose: str = Field(default="", max_length=4000)     # 세계관·작곡 목적
    constraints: tuple[Annotated[str, Field(min_length=1, max_length=500)], ...] = Field(default=(), max_length=50)
    themes: tuple[Annotated[str, Field(min_length=1, max_length=500)], ...] = Field(default=(), max_length=50)


class SharedLink(Frozen):
    """작업 공간의 공유 자료를 참조하는 자리(STEP 9). 내용은 프로젝트 안에 사본으로 있으므로 작업 공간이 없어도 곡이 열린다."""
    kind: Literal["motif", "chain"]
    local_id: str = Field(min_length=1, max_length=64)   # 음형 ID, 트랙 ID, 마스터면 "master"
    shared_id: Id
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")       # 마지막으로 맞춘 공유본 내용의 지문


class TrackNotation(Frozen):
    """트랙을 악보에 적는 방법(STEP 11). 소리에는 영향이 없다."""
    track_id: Id
    transpose: int = Field(default=0, ge=-36, le=36)    # 들리는 음 - 적는 음(반음). B♭ 클라리넷은 -2
    clef: Literal["auto", "treble", "bass", "alto", "tenor", "grand"] = "auto"


class NotationState(Frozen):
    pickup: bool = False        # 첫 마디를 못갖춘마디로 적는다
    tracks: tuple[TrackNotation, ...] = Field(default=(), max_length=1000)


class Extensions(Frozen):
    branches: tuple[Branch, ...] = ()
    active_branch_id: Id | None = None
    analysis: tuple[AnalysisItem, ...] = ()
    game: GameMetadata = GameMetadata()
    library: LibraryState = LibraryState()
    composition: CompositionState = CompositionState()
    memory: ProjectMemory = ProjectMemory()
    links: tuple[SharedLink, ...] = Field(default=(), max_length=2000, exclude_if=lambda v: not v)
    notation: NotationState = Field(default=NotationState(), exclude_if=lambda v: v == NotationState())


# ---------------------------------------------------------------- 작업 공간(STEP 9 확장)
STATUSES = ("idea", "writing", "mixing", "done")


class WorkspaceProject(Frozen):
    project_id: Id
    path: str = Field(min_length=1, max_length=1024)  # workspace.json 기준 상대 경로(/ 구분). 다른 드라이브면 절대 경로
    name: Name
    status: Literal[STATUSES] = "idea"  # type: ignore[valid-type]
    tags: tuple[Annotated[str, Field(min_length=1, max_length=40)], ...] = Field(default=(), max_length=20)


class World(Frozen):
    """세계관. 사용자가 적는 글이다."""
    story: str = Field(default="", max_length=20000)
    characters: str = Field(default="", max_length=20000)
    places: str = Field(default="", max_length=20000)


class Workspace(Frozen):
    """OST 작업 공간. 1판은 규격만 있었고 공유 파일 경로 목록을 담았다. 2판은 공유 자료를 motifs/, presets/ 폴더에서 직접 읽는다."""
    schema_version: Literal[2] = 2
    id: Id
    name: Name
    projects: tuple[WorkspaceProject, ...] = Field(default=(), max_length=2000)
    world: World = World()


MOTIF_RELATIONS = ("peace", "battle", "tragedy", "musicbox", "other")


class ChainEffect(Frozen):
    type_id: str = Field(min_length=1, max_length=64)
    enabled: bool = True
    params: dict[str, float] = Field(default_factory=dict)


class SharedItem(Frozen):
    """공유 자료 파일 하나. 모티프는 pattern_notes와 length_tick을, 체인 프리셋은 effects를 쓴다."""
    schema_version: Literal[1] = 1
    id: Id
    kind: Literal["motif", "chain"]
    name: Name
    length_tick: int = Field(default=0, ge=0)
    notes: tuple[PatternNote, ...] = ()
    effects: tuple[ChainEffect, ...] = ()
    derived_from: Id | None = None                       # 변주면 원본 모티프
    relation: Literal[MOTIF_RELATIONS] | None = None     # type: ignore[valid-type]
    updated_at: float = 0.0
