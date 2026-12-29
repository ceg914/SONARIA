"""프로젝트 문서: 불변 개체를 담는 가변 컨테이너, 색인, 교차 검증, 파일 조각 직렬화, 상태 해시.

파일 조각(한 세대 = 아래 파일 묶음):
  info · timing · arrangement · composition · performance · instruments · automation · mix · master · assets · extensions
원본 작곡(composition)과 연주 표현(performance)은 다른 파일이다.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from ..core.errors import ValidationFailed
from .entities import (SCHEMA_VERSION, Asset, AutomationLane, ChannelStrip, Clip, Extensions, Instrument, CompositionState, LibraryState, LoopRange,
                       Marker, Master, Note, NoteExpression, ProjectInfo, ProjectMemory, Timing, Track)
from .automation import value_range
from .effects_registry import clamp_range
from .timebase import MeterMap, TempoMap, TimeMapError

PART_NAMES = ("info", "timing", "arrangement", "composition", "performance", "instruments", "automation", "mix",
              "master", "assets", "extensions")


# ---------------------------------------------------------------- 파일 조각 스키마
class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
    part: str
    schema_version: int


class InfoPart(_Part):
    info: ProjectInfo


class TimingPart(_Part):
    timing: Timing


class ArrangementPart(_Part):
    track_order: list[str]
    tracks: list[Track]
    clips: list[Clip]
    markers: list[Marker] = []
    loop: LoopRange | None = None


class CompositionPart(_Part):
    notes: list[Note]


class PerformancePart(_Part):
    expressions: list[NoteExpression]


class InstrumentsPart(_Part):
    instruments: list[Instrument]


class AutomationPart(_Part):
    lanes: list[AutomationLane]


class MixPart(_Part):
    strips: list[ChannelStrip]


class MasterPart(_Part):
    master: Master


class AssetsPart(_Part):
    assets: list[Asset]


class ExtensionsPart(_Part):
    extensions: Extensions


PART_MODELS: dict[str, type[_Part]] = {
    "info": InfoPart, "timing": TimingPart, "arrangement": ArrangementPart, "composition": CompositionPart,
    "performance": PerformancePart, "instruments": InstrumentsPart, "automation": AutomationPart, "mix": MixPart,
    "master": MasterPart, "assets": AssetsPart, "extensions": ExtensionsPart,
}
_PART_ADAPTERS = {k: TypeAdapter(v) for k, v in PART_MODELS.items()}
_NOTES = TypeAdapter(list[Note])
_EXPR = TypeAdapter(list[NoteExpression])
NOTE_CHUNK = 1000  # 한 줄(덩어리)에 담는 음표 수. 읽고 쓸 때 GIL을 한 번에 몇 ms 이상 잡지 않도록(S1-08)


def _extensions_json(ext: Extensions) -> dict:
    d = ext.model_dump(mode="json")
    if ext.library == LibraryState():
        d.pop("library")  # 쓰지 않은 프로젝트의 파일은 STEP 2와 바이트까지 같다
    if ext.composition == CompositionState():
        d.pop("composition")
    if ext.memory == ProjectMemory():
        d.pop("memory")
    return d


def _dump_small(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1, allow_nan=False) + "\n").encode("utf-8")


def _dump_list_pieces(adapter: TypeAdapter, items: list, yield_fn: Callable[[], None] | None) -> list[bytes]:
    """JSON 배열 조각 목록. 호출한 쪽이 b"".join으로 한 번에 합친다(큰 bytes를 여러 번 복사하면 그동안 GIL을 쥔다)."""
    if not items:
        return [b"[]"]
    out = [b"[\n"]
    for i in range(0, len(items), NOTE_CHUNK):
        if i:
            out.append(b",\n")
        out.append(adapter.dump_json(items[i:i + NOTE_CHUNK])[1:-1])
        if yield_fn is not None:
            yield_fn()
    out.append(b"\n]")
    return out


def _dump_list_chunked(adapter: TypeAdapter, items: list, yield_fn: Callable[[], None] | None) -> bytes:
    return b"".join(_dump_list_pieces(adapter, items, yield_fn))


def _sorted_yielding(items, key, yield_fn: Callable[[], None] | None) -> list:
    """sorted()와 같은 결과. 큰 목록은 덩어리별로 정렬한 뒤 병합해 C 수준 정렬이 GIL을 오래 쥐지 않게 한다.
    (STEP 2: 10만 음표를 한 번에 정렬하면 약 40 ms 동안 GIL을 놓지 않아, 저장 중 GUI 응답성이 떨어졌다.)"""
    items = list(items)
    if yield_fn is None or len(items) <= NOTE_CHUNK * 4:
        return sorted(items, key=key)
    import heapq

    chunks = []
    for i in range(0, len(items), NOTE_CHUNK * 4):
        chunks.append(sorted(items[i:i + NOTE_CHUNK * 4], key=key))
        yield_fn()
    out = []
    for k, x in enumerate(heapq.merge(*chunks, key=key)):
        out.append(x)
        if k % (NOTE_CHUNK * 4) == 0:
            yield_fn()
    return out


# STEP 2에서 Clip에 더한 오디오 클립 필드. 기본값이면 파일에 쓰지 않아, 오디오 클립을 쓰지 않는 프로젝트는
# STEP 1 형식과 바이트 단위로 같다(STEP 1 빌드에서도 열림). 읽을 때는 빠진 필드를 기본값으로 채운다.
_CLIP_OPTIONAL_DEFAULTS = {"asset_id": None, "source_offset_s": 0.0, "gain_db": 0.0, "controls": []}


def _clip_json(c) -> dict:
    d = c.model_dump(mode="json")
    for k, v in _CLIP_OPTIONAL_DEFAULTS.items():
        if d.get(k) == v:
            d.pop(k, None)
    return d


# STEP 2 ADDENDUM에서 ChannelStrip·Master에 더한 인서트 체인 필드. 비어 있으면 파일에 쓰지 않아, 체인을
# 쓰지 않는 프로젝트는 ADDENDUM 이전 형식과 바이트 단위로 같다(S2A-08). 읽을 때는 빠진 필드가 기본값(빈
# 튜플)으로 채워진다(pydantic 기본값, 별도 코드 없음).
def _strip_or_master_json(m) -> dict:
    d = m.model_dump(mode="json")
    if not d.get("insert_effects"):
        d.pop("insert_effects", None)
    return d


# ---------------------------------------------------------------- 스냅샷
@dataclass(frozen=True)
class Snapshot:
    """특정 시점 문서의 얕은 사본. 개체가 불변이라 백그라운드 스레드가 안전하게 직렬화할 수 있다."""
    info: ProjectInfo
    timing: Timing
    track_order: tuple[str, ...]
    tracks: dict
    clips: dict
    markers: dict
    loop: LoopRange | None
    notes: dict
    expressions: dict
    instruments: dict
    automation: dict
    mix: dict
    master: Master
    assets: dict
    extensions: Extensions
    version: int

    def to_parts(self, yield_fn: Callable[[], None] | None = None) -> dict[str, bytes]:
        sv = SCHEMA_VERSION
        notes = _sorted_yielding(self.notes.values(), lambda n: n.id, yield_fn)
        exprs = _sorted_yielding(self.expressions.values(), lambda e: e.note_id, yield_fn)
        comp = b"".join([b'{"notes": ', *_dump_list_pieces(_NOTES, notes, yield_fn),
                         b', "part": "composition", "schema_version": ', str(sv).encode(), b"}\n"])
        perf = b"".join([b'{"expressions": ', *_dump_list_pieces(_EXPR, exprs, yield_fn),
                         b', "part": "performance", "schema_version": ', str(sv).encode(), b"}\n"])

        def d(models: Iterable[BaseModel]) -> list:
            return [m.model_dump(mode="json") for m in models]

        def by_id(dct: dict) -> list:
            return [dct[k] for k in sorted(dct)]

        return {
            "info": _dump_small({"part": "info", "schema_version": sv, "info": self.info.model_dump(mode="json")}),
            "timing": _dump_small({"part": "timing", "schema_version": sv, "timing": self.timing.model_dump(mode="json")}),
            "arrangement": _dump_small({"part": "arrangement", "schema_version": sv, "track_order": list(self.track_order),
                                        "tracks": d(by_id(self.tracks)), "clips": [_clip_json(c) for c in by_id(self.clips)],
                                        "markers": d(by_id(self.markers)),
                                        "loop": self.loop.model_dump(mode="json") if self.loop else None}),
            "composition": comp,
            "performance": perf,
            "instruments": _dump_small({"part": "instruments", "schema_version": sv, "instruments": d(by_id(self.instruments))}),
            "automation": _dump_small({"part": "automation", "schema_version": sv, "lanes": d(by_id(self.automation))}),
            "mix": _dump_small({"part": "mix", "schema_version": sv,
                               "strips": [_strip_or_master_json(s) for s in by_id(self.mix)]}),
            "master": _dump_small({"part": "master", "schema_version": sv, "master": _strip_or_master_json(self.master)}),
            "assets": _dump_small({"part": "assets", "schema_version": sv, "assets": d(by_id(self.assets))}),
            "extensions": _dump_small({"part": "extensions", "schema_version": sv,
                                       "extensions": _extensions_json(self.extensions)}),
        }


def _parse_chunked(raw: bytes, field_name: str, part: str, adapter: TypeAdapter, model: type[_Part],
                   yield_fn: Callable[[], None] | None) -> _Part:
    """저장 형식(한 줄에 음표 덩어리 하나)이면 덩어리별로 검증한다. 다른 형식(손으로 고친 파일 등)이면 통째로 검증."""
    prefix = b'{"' + field_name.encode() + b'": [\n'
    suffix = b'\n], "part": "' + part.encode() + b'", "schema_version": ' + str(SCHEMA_VERSION).encode() + b"}\n"
    if not (raw.startswith(prefix) and raw.endswith(suffix)) or len(raw) < len(prefix) + len(suffix):
        return _PART_ADAPTERS[part].validate_json(raw)
    items: list = []
    pos, end = len(prefix), len(raw) - len(suffix)
    while pos < end:  # 파일 전체를 한 번에 split하면 그 동안 GIL을 잡으므로 줄을 하나씩 찾는다
        j = raw.find(b",\n", pos, end)
        j = end if j < 0 else j
        items.extend(adapter.validate_json(b"[" + raw[pos:j] + b"]"))
        pos = j + 2
        if yield_fn is not None:
            yield_fn()
    return model.model_construct(part=part, schema_version=SCHEMA_VERSION, **{field_name: items})


def state_hash(parts: dict[str, bytes], include_info: bool = True) -> str:
    h = hashlib.sha256()
    for name in PART_NAMES:
        if name == "info" and not include_info:
            continue
        h.update(name.encode())
        h.update(b"\0")
        h.update(parts[name])
    return h.hexdigest()


# ---------------------------------------------------------------- 문서
@dataclass
class ChangeSet:
    notes: set = field(default_factory=set)
    clips: set = field(default_factory=set)
    tracks: set = field(default_factory=set)
    timing: bool = False
    other: bool = False

    def merge(self, o: "ChangeSet") -> None:
        self.notes |= o.notes
        self.clips |= o.clips
        self.tracks |= o.tracks
        self.timing |= o.timing
        self.other |= o.other


class ProjectDocument:
    def __init__(self, info: ProjectInfo, timing: Timing | None = None):
        self.info = info
        self.timing = timing or Timing()
        self.track_order: list[str] = []
        self.tracks: dict[str, Track] = {}
        self.clips: dict[str, Clip] = {}
        self.markers: dict[str, Marker] = {}
        self.loop: LoopRange | None = None
        self.notes: dict[str, Note] = {}
        self.notes_by_clip: dict[str, set[str]] = {}
        self.clips_by_track: dict[str, set[str]] = {}
        self.expressions: dict[str, NoteExpression] = {}
        self.instruments: dict[str, Instrument] = {}
        self.automation: dict[str, AutomationLane] = {}
        self.mix: dict[str, ChannelStrip] = {}
        self.master = Master()
        self.assets: dict[str, Asset] = {}
        self.extensions = Extensions()
        self.version = 0  # 변경할 때마다 증가(저장 여부 판단에 사용)
        self._tempo_cache: TempoMap | None = None
        self._meter_cache: MeterMap | None = None
        self.listeners: list[Callable[[ChangeSet], None]] = []

    # ---- 시간 맵
    @property
    def tempo_map(self) -> TempoMap:
        if self._tempo_cache is None:
            self._tempo_cache = TempoMap(list(self.timing.tempo), self.timing.sample_rate, self.timing.ppq)
        return self._tempo_cache

    @property
    def meter_map(self) -> MeterMap:
        if self._meter_cache is None:
            self._meter_cache = MeterMap(list(self.timing.meter), self.timing.ppq)
        return self._meter_cache

    # ---- 변경 알림
    def touch(self, cs: ChangeSet) -> None:
        self.version += 1
        for fn in list(self.listeners):
            fn(cs)

    # ---- 기본 조작(검증은 명령 계층이 먼저 한다. 여기서는 색인을 맞춘다)
    def put_note(self, n: Note) -> Note | None:
        old = self.notes.get(n.id)
        if old is not None and old.clip_id != n.clip_id:
            self.notes_by_clip[old.clip_id].discard(n.id)
        self.notes[n.id] = n
        self.notes_by_clip.setdefault(n.clip_id, set()).add(n.id)
        return old

    def pop_note(self, note_id: str) -> Note:
        n = self.notes.pop(note_id)
        self.notes_by_clip[n.clip_id].discard(note_id)
        return n

    def put_clip(self, c: Clip) -> Clip | None:
        old = self.clips.get(c.id)
        if old is not None and old.track_id != c.track_id:
            self.clips_by_track[old.track_id].discard(c.id)
        self.clips[c.id] = c
        self.clips_by_track.setdefault(c.track_id, set()).add(c.id)
        self.notes_by_clip.setdefault(c.id, set())
        return old

    def pop_clip(self, clip_id: str) -> Clip:
        c = self.clips.pop(clip_id)
        self.clips_by_track[c.track_id].discard(clip_id)
        if not self.notes_by_clip.get(clip_id):
            self.notes_by_clip.pop(clip_id, None)
        return c

    def insert_track(self, t: Track, index: int) -> None:
        self.tracks[t.id] = t
        self.track_order.insert(index, t.id)
        self.clips_by_track.setdefault(t.id, set())

    def remove_track_entry(self, track_id: str) -> tuple[Track, int]:
        idx = self.track_order.index(track_id)
        self.track_order.pop(idx)
        t = self.tracks.pop(track_id)
        if not self.clips_by_track.get(track_id):
            self.clips_by_track.pop(track_id, None)
        return t, idx

    def set_timing(self, timing: Timing) -> Timing:
        old = self.timing
        self.timing = timing
        self._tempo_cache = None
        self._meter_cache = None
        return old

    def dispose(self, yield_fn: Callable[[], None] | None = None, chunk: int = 2000) -> None:
        """큰 문서를 조금씩 비운다. 한 번에 버리면 객체 10만 개의 해제가 GIL을 오래 잡아 GUI가 멈춘다."""
        self.listeners.clear()
        for name in ("notes", "expressions", "notes_by_clip", "clips", "clips_by_track", "tracks", "automation", "mix",
                     "instruments", "assets", "markers"):
            d = getattr(self, name)
            keys = list(d)
            for i in range(0, len(keys), chunk):
                for k in keys[i:i + chunk]:
                    d.pop(k, None)
                if yield_fn is not None:
                    yield_fn()
            d.clear()  # pop은 해시 테이블을 줄이지 않는다. 빈 dict의 큰 테이블(10만 칸이면 수 MB)도 놓는다
        self.track_order.clear()

    # ---- 조회
    def notes_in_clip(self, clip_id: str) -> list[Note]:
        return [self.notes[i] for i in self.notes_by_clip.get(clip_id, ())]

    def clips_in_track(self, track_id: str) -> list[Clip]:
        return sorted((self.clips[i] for i in self.clips_by_track.get(track_id, ())), key=lambda c: (c.start_tick, c.id))

    def absolute_tick(self, n: Note) -> int:
        return self.clips[n.clip_id].start_tick + n.start_tick

    # ---- 스냅샷·직렬화
    def snapshot(self) -> Snapshot:
        return Snapshot(info=self.info, timing=self.timing, track_order=tuple(self.track_order), tracks=dict(self.tracks),
                        clips=dict(self.clips), markers=dict(self.markers), loop=self.loop, notes=dict(self.notes),
                        expressions=dict(self.expressions), instruments=dict(self.instruments),
                        automation=dict(self.automation), mix=dict(self.mix), master=self.master,
                        assets=dict(self.assets), extensions=self.extensions, version=self.version)

    def to_parts(self) -> dict[str, bytes]:
        return self.snapshot().to_parts()

    def state_hash(self) -> str:
        return state_hash(self.to_parts())

    @classmethod
    def from_parts(cls, parts: dict[str, bytes], yield_fn: Callable[[], None] | None = None) -> "ProjectDocument":
        """파일 조각에서 문서를 만든다. 형식·교차 참조를 모두 검증한다(ValidationFailed).
        yield_fn을 주면 큰 목록을 덩어리로 나눠 읽으면서 사이사이 호출한다(백그라운드 열기 중 GUI 응답성)."""
        problems: list[tuple[str, dict]] = []
        loaded = {}
        for name in PART_NAMES:
            if name not in parts:
                problems.append(("error.model.part_missing", {"part": name}))
                continue
            try:
                if name == "composition":
                    p = _parse_chunked(parts[name], "notes", name, _NOTES, CompositionPart, yield_fn)
                elif name == "performance":
                    p = _parse_chunked(parts[name], "expressions", name, _EXPR, PerformancePart, yield_fn)
                else:
                    p = _PART_ADAPTERS[name].validate_json(parts[name])
            except ValidationError as e:
                err = e.errors()[0]
                problems.append(("error.model.schema", {"part": name, "where": ".".join(map(str, err["loc"]))[:120],
                                                        "detail": err["type"]}))
                continue
            if p.part != name or p.schema_version != SCHEMA_VERSION:
                problems.append(("error.model.part_header", {"part": name}))
                continue
            loaded[name] = p
        if problems:
            raise ValidationFailed(problems)
        doc = cls(loaded["info"].info, loaded["timing"].timing)
        arr = loaded["arrangement"]
        for t in arr.tracks:
            doc.tracks[t.id] = t
            doc.clips_by_track.setdefault(t.id, set())
        doc.track_order = list(arr.track_order)
        for c in arr.clips:
            doc.put_clip(c)
        doc.markers = {m.id: m for m in arr.markers}
        doc.loop = arr.loop
        for n in loaded["composition"].notes:
            doc.put_note(n)
        doc.expressions = {e.note_id: e for e in loaded["performance"].expressions}
        doc.instruments = {i.id: i for i in loaded["instruments"].instruments}
        doc.automation = {a.id: a for a in loaded["automation"].lanes}
        doc.mix = {s.track_id: s for s in loaded["mix"].strips}
        doc.master = loaded["master"].master
        doc.assets = {a.id: a for a in loaded["assets"].assets}
        doc.extensions = loaded["extensions"].extensions
        counts = {"tracks": (len(arr.tracks), len(doc.tracks)), "clips": (len(arr.clips), len(doc.clips)),
                  "notes": (len(loaded["composition"].notes), len(doc.notes)),
                  "expressions": (len(loaded["performance"].expressions), len(doc.expressions)),
                  "instruments": (len(loaded["instruments"].instruments), len(doc.instruments)),
                  "automation": (len(loaded["automation"].lanes), len(doc.automation)),
                  "mix": (len(loaded["mix"].strips), len(doc.mix)), "markers": (len(arr.markers), len(doc.markers)),
                  "assets": (len(loaded["assets"].assets), len(doc.assets))}
        for what, (a, b) in counts.items():
            if a != b:
                problems.append(("error.model.duplicate_id", {"what": what}))
        problems += validate_document(doc)
        if problems:
            raise ValidationFailed(problems)
        return doc


# STEP 2 ADDENDUM: instance_id 중복은 엔진에서 두 슬롯이 같은 EffectProcessor를 가리키게 해 블록마다
# process()가 두 번 돌아 게인이 제곱되는 등 잘못된 결과를 낳으므로 반드시 거부한다. 파라미터 범위는 알려진
# 타입(effects_registry.EFFECT_REGISTRY)에 대해서만 검사한다 — 모르는 타입은 엔진이 바이패스할 뿐이라
# 범위를 모르고, 미래 버전이 쓴 더 넓은 범위를 이 버전이 거부해 파일을 못 열게 하면 안 되기 때문이다.
def _check_insert_effects(effects) -> list[tuple[str, dict]]:
    P: list[tuple[str, dict]] = []
    seen: set[str] = set()
    for fx in effects:
        if fx.instance_id in seen:
            P.append(("error.model.effect_duplicate_instance", {"id": fx.instance_id}))
        seen.add(fx.instance_id)
        for name, value in fx.params.items():
            ok, _ = clamp_range(fx.type_id, name, value)
            if not ok:
                P.append(("error.model.effect_param_range", {"id": fx.instance_id, "name": name}))
    return P


def route_cycle(doc, extra: tuple[str, str] | None = None) -> bool:
    """보내기와 그룹 출력이 자기에게 돌아오는가. extra는 (보내는 트랙, 받는 트랙) 하나를 더해 본다."""
    out = {t: {s.target_track_id for s in m.sends} | ({m.output} if m.output else set()) for t, m in doc.mix.items()}
    if extra:
        out.setdefault(extra[0], set()).add(extra[1])
    left = {t: len([1 for v in out.values() if t in v]) for t in set(out) | {x for v in out.values() for x in v}}
    ready, seen = [t for t, n in left.items() if n == 0], 0
    while ready:
        t = ready.pop()
        seen += 1
        for x in out.get(t, ()):
            left[x] -= 1
            if left[x] == 0:
                ready.append(x)
    return seen < len(left)


def validate_document(doc: ProjectDocument) -> list[tuple[str, dict]]:
    """문서 전체 교차 검증. 문제 목록(문자열 키, 매개변수)을 돌려준다."""
    P: list[tuple[str, dict]] = []
    try:
        tm = doc.tempo_map
        doc.meter_map
        if len({k.tick for k in doc.timing.key}) != len(doc.timing.key) or [k.tick for k in doc.timing.key] != sorted(
                k.tick for k in doc.timing.key) or doc.timing.key[0].tick != 0:
            P.append(("error.time.not_increasing", {"tick": "key"}))
    except TimeMapError as e:
        P.append((e.code, e.params))
        tm = None
    if len(set(doc.track_order)) != len(doc.track_order) or set(doc.track_order) != set(doc.tracks):
        P.append(("error.model.track_order", {}))
    if set(doc.notes) & set(doc.clips) or set(doc.tracks) & set(doc.clips):
        P.append(("error.model.duplicate_id", {"what": "cross"}))
    for t in doc.tracks.values():
        if t.instrument_id is not None and t.instrument_id not in doc.instruments:
            P.append(("error.model.ref_missing", {"what": "instrument", "id": t.instrument_id}))
    for c in doc.clips.values():
        if c.track_id not in doc.tracks:
            P.append(("error.model.ref_missing", {"what": "track", "id": c.track_id}))
        if c.asset_id is not None:
            a = doc.assets.get(c.asset_id)
            if a is None or a.kind != "audio":
                P.append(("error.model.ref_missing", {"what": "asset", "id": c.asset_id}))
            elif c.track_id in doc.tracks and doc.tracks[c.track_id].kind != "audio":
                P.append(("error.model.audio_clip_track", {"id": c.id}))
        P += check_controls(c.controls)
    for n in doc.notes.values():
        c = doc.clips.get(n.clip_id)
        if c is None:
            P.append(("error.model.ref_missing", {"what": "clip", "id": n.clip_id}))
        elif n.start_tick >= c.length_tick:
            P.append(("error.model.note_outside_clip", {"id": n.id}))
    for e in doc.expressions.values():
        n = doc.notes.get(e.note_id)
        if n is None:
            P.append(("error.model.ref_missing", {"what": "note", "id": e.note_id}))
            continue
        P += check_expression(doc, n, e, tm)
    for s in doc.mix.values():
        if s.track_id not in doc.tracks:
            P.append(("error.model.ref_missing", {"what": "track", "id": s.track_id}))
        for snd in s.sends:
            tgt = doc.tracks.get(snd.target_track_id)
            if tgt is None or tgt.kind != "return":
                P.append(("error.model.ref_missing", {"what": "return", "id": snd.target_track_id}))
        if s.output is not None and (s.output not in doc.tracks or doc.tracks[s.output].kind != "group"):
            P.append(("error.model.ref_missing", {"what": "group", "id": s.output}))
        P += _check_insert_effects(s.insert_effects)
    if route_cycle(doc):
        P.append(("error.cmd.send_cycle", {}))
    P += _check_insert_effects(doc.master.insert_effects)
    for a in doc.automation.values():
        rng = value_range(doc, a.track_id, a.parameter)
        if rng is None:
            P.append(("error.model.ref_missing", {"what": "automation", "id": f"{a.track_id or ''} {a.parameter}"}))
        ticks = [p.tick for p in a.points]
        if ticks != sorted(set(ticks)):
            P.append(("error.model.automation_order", {"id": a.id}))
        lo, hi = rng or (-1e9, 1e9)
        if any(not (lo <= p.value <= hi) for p in a.points):
            P.append(("error.model.automation_range", {"id": a.id}))
    lanes = [(a.track_id, a.parameter) for a in doc.automation.values()]
    if len(set(lanes)) != len(lanes):
        P.append(("error.model.automation_order", {"id": "-"}))
    refs = [t.freeze.asset_id for t in doc.tracks.values() if t.freeze] + [f.asset_id for s in (*doc.mix.values(), doc.master) for f in s.insert_effects if f.asset_id]
    P += [("error.model.ref_missing", {"what": "asset", "id": i}) for i in refs if i not in doc.assets]
    if doc.loop is not None and doc.loop.end_tick <= doc.loop.start_tick:
        P.append(("error.model.loop_range", {}))
    ch = [c.tick for c in doc.extensions.composition.chords]
    if ch != sorted(set(ch)):
        P.append(("error.cmd.chords", {}))
    g = doc.extensions.game
    if g.loop_start_tick is not None and g.loop_end_tick is not None and g.loop_end_tick <= g.loop_start_tick:
        P.append(("error.model.loop_range", {}))
    return P + check_game(g)


def check_game(g) -> list[tuple[str, dict]]:
    names = [s.name for s in g.segments]
    out = [("error.game.segment_range", {"name": s.name}) for s in g.segments if s.end_tick <= s.start_tick]
    for what in (names, [y.name for y in g.layers]):
        out += [("error.game.same_name", {"name": n}) for n in sorted({n for n in what if what.count(n) > 1})]
    tracks = [t for y in g.layers for t in y.tracks]
    if len(set(tracks)) != len(tracks):
        out.append(("error.game.track_twice", {}))
    out += [("error.game.no_segment", {"name": n}) for t in g.transitions for n in (t.source, t.target, t.via) if n is not None and n not in names]
    return out


def check_controls(lanes) -> list[tuple[str, dict]]:
    """레인이 겹치지 않고, 지점이 시간순이며, 값이 범위 안인지."""
    if len({x.target for x in lanes}) != len(lanes):
        return [("error.model.controls", {"target": "-"})]
    for x in lanes:
        ts = [p.tick for p in x.points]
        if ts != sorted(set(ts)) or (x.target != "bend" and any(not 0 <= p.value <= 127 for p in x.points)):
            return [("error.model.controls", {"target": x.target})]
    return []


def check_expression(doc: ProjectDocument, n: Note, e: NoteExpression, tm: TempoMap | None = None) -> list[tuple[str, dict]]:
    """표현 레이어를 적용한 실제 위치가 음수가 되거나 길이가 0이 되지 않는지 확인."""
    tm = tm or doc.tempo_map
    c = doc.clips.get(n.clip_id)
    if c is None:
        return []
    start = tm.tick_to_sample(c.start_tick + n.start_tick) + e.timing_offset_ms * doc.timing.sample_rate / 1000.0
    if start < 0 or not math.isfinite(start):
        return [("error.model.expression_negative", {"id": n.id})]
    if round(n.length_tick * e.length_scale) < 1:
        return [("error.model.expression_zero_length", {"id": n.id})]
    return []


def new_document(name: str, *, project_id: str | None = None, timing: Timing | None = None) -> ProjectDocument:
    from .entities import new_id

    return ProjectDocument(ProjectInfo(id=project_id or new_id(), name=name, created_at=time.time()), timing)
