"""프로젝트 문서 → 엔진 재생 계획(트랙·이벤트·메트로놈·오디오 클립·믹서 값).

엔진 호출 없이 순수 함수로 만든다. 같은 함수를 실시간 재생 서비스와 오프라인 렌더러가 함께 쓰므로
"들은 소리 = 내보낸 소리"의 입력이 같다(STEP 2 S2-04c·S2-10a).
입력은 ProjectDocument 또는 그 스냅샷(document.Snapshot)이다. 둘 다 같은 필드 이름(track_order, tracks, clips,
notes, expressions, instruments, mix, timing, assets)을 가진다. 백그라운드 스레드에서는 GUI 스레드가 만든
스냅샷만 읽는다(문서 사전을 동시에 바꾸는 일을 피함).

규칙
- 음표 절대 위치 = 클립 시작 + 음표 시작. 클립 끝을 넘는 부분은 클립 끝에서 자른다.
- 연주 표현(NoteExpression)의 velocity·길이 배율·타이밍 오프셋(ms)을 적용한다. 오프셋은 그 위치의 템포로 tick으로 바꾼다.
- 모든 음은 MIDI 채널 0. 트랙 하나 = 엔진 트랙 하나(트랙별 신스 상태 분리, S2-07a).
- 뮤트·솔로·게인·팬은 이벤트를 바꾸지 않고 엔진 믹서 값으로 보낸다(재컴파일 없이 즉시 반영).
"""
from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from ..model.articulation import find_switch, shape_of
from ..model.entities import Clip, Instrument, Track
from ..model.synth import SynthPatch
from ..model.timebase import MeterMap, TempoMap

PPQ = 960


@dataclass(frozen=True)
class BackendSpec:
    """엔진 트랙 하나를 만드는 데 필요한 값. 같은 값이면 같은 악기 인스턴스로 볼 수 있다."""
    kind: str             # fluidsynth / sfizz / liquidsfz / testpulse / click / audio
    path: str = ""
    bank: int = 0
    program: int = 0
    polyphony: int = 256

    def key(self) -> tuple:
        return (self.kind, self.path, self.bank, self.program, self.polyphony)


@dataclass
class TrackPlan:
    track_id: str
    name: str
    spec: BackendSpec | None          # None이면 소리를 낼 수 없음(악기 없음·파일 없음)
    problem: str = ""                 # spec이 None인 이유(문자열 키)
    problem_detail: str = ""
    compensation: list[int] | None = None  # 128×8 보정 표(샘플). None이면 끔
    has_notes: bool = False
    is_audio: bool = False


@dataclass
class MixState:
    gain_db: float
    pan: float
    mute: bool          # 솔로를 반영한 최종 뮤트
    user_mute: bool
    solo: bool


@dataclass
class PlaybackPlan:
    tracks: list[TrackPlan] = field(default_factory=list)
    end_tick: int = 0


YIELD_EVERY = 512  # 백그라운드 스레드가 이만큼 처리할 때마다 GIL을 양보한다(GUI 응답성, S1-08)


def _yield() -> None:
    # 잠깐(0.2 ms) 쉬면서 GIL을 놓는다. GUI 스레드는 Qt 호출마다 GIL을 다시 얻어야 하므로, 계산 스레드가 GIL을
    # 계속 쥐고 전환 간격(1 ms)마다만 놓으면 Qt 호출이 많은 화면 그리기가 수십 ms로 늘어난다(STEP 2 S1-08 재측정).
    # sleep(0)은 곧바로 GIL을 다시 요청하므로 GUI가 받을 틈이 적었다. 10만 음표 전체 컴파일에 약 60 ms가 더 든다.
    time.sleep(0.0002)


class Index:
    """스냅샷에 없는 색인(트랙별 클립, 클립별 음표)을 한 번 만든다."""

    def __init__(self, src):
        self.src = src
        self.clips_by_track: dict[str, list[Clip]] = {}
        for c in src.clips.values():
            self.clips_by_track.setdefault(c.track_id, []).append(c)
        self.notes_by_clip: dict[str, list[str]] = {}
        nbc = self.notes_by_clip
        k = 0
        # setdefault(…, [])는 매번 빈 목록을 새로 만들어 GC 세대 계수를 올린다(10만 번). 있는지 먼저 본다.
        for nid, n in src.notes.items():
            lst = nbc.get(n.clip_id)
            if lst is None:
                lst = nbc[n.clip_id] = []
            lst.append(nid)
            k += 1
            if k % (YIELD_EVERY * 2) == 0:
                _yield()

    def tempo_map(self, sample_rate: int | None = None) -> TempoMap:
        return TempoMap(list(self.src.timing.tempo), sample_rate or self.src.timing.sample_rate, PPQ)


# ---------------------------------------------------------------- 악기 해석(STEP 3 라이브러리 관리자 전까지의 임시 규칙)
# 라이브러리 ID → 파일 이름 후보. 검색 경로에서 처음 찾은 파일을 쓴다.
KNOWN_LIBRARY = {
    "fluidr3.gm": ("FluidR3_GM.sf2",),
    "timgm6mb": ("TimGM6mb.sf2",),
    "musescore.general_lite": ("MuseScore_General_Lite.sf3",),
    "musescore.general": ("MuseScore_General.sf3",),
    "vsco2ce.harp": ("vsco2ce/Harp.sfz",),
    "vsco2ce.flute_ks": ("vsco2ce/Flute-KS.sfz",),
    "vsco2ce.flute_sus": ("vsco2ce/FluteSusVib.sfz",),
}


def library_search_dirs(extra: list[str] | None = None) -> list[Path]:
    out = [Path(p) for p in (extra or []) if p]
    if os.environ.get("SONARIA_SAMPLES"):
        out.append(Path(os.environ["SONARIA_SAMPLES"]))
    out += [Path.home() / "step0-samples", Path("/usr/share/sounds/sf2"), Path("/usr/share/sounds/sf3")]
    return out


def resolve_instrument_path(inst: Instrument, project_root: Path | None, search_dirs: list[Path]) -> Path | None:
    if inst.source_kind == "file":
        p = Path(inst.source)
        if not p.is_absolute() and project_root is not None:
            p = project_root / p
        return p if p.is_file() else None
    for name in KNOWN_LIBRARY.get(inst.source, ()):
        for d in search_dirs:
            c = d / name
            if c.is_file():
                return c
    return None


def _latency_table(inst: Instrument, profile_dirs: list[Path], sample_rate: int) -> list[int] | None:
    lat = inst.latency
    if not lat.enabled or lat.metric == "off":
        return None
    if lat.metric == "manual":
        n = int(round(lat.manual_offset_ms * sample_rate / 1000.0))
        return [n] * (128 * 8) if n > 0 else None
    ref = lat.profile_ref or lat.per_articulation.get("sustain")
    if not ref:
        return None
    for d in profile_dirs:
        f = d / f"{ref}.json"
        if not f.is_file():
            continue
        try:
            prof = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if int(prof.get("sample_rate", 0)) != sample_rate:
            return None  # 다른 샘플레이트에서 잰 표는 쓰지 않는다(재측정 필요)
        key = "table_samples" if lat.metric == "t10" else f"table_samples_{lat.metric}"
        table = prof.get(key)
        if not table or len(table) != 128:
            return None
        flat = [int(v) for row in table for v in row]
        return flat if len(flat) == 128 * 8 else None
    return None


def default_instrument_spec(search_dirs: list[Path]) -> BackendSpec | None:
    for d in search_dirs:
        f = d / "FluidR3_GM.sf2"
        if f.is_file():
            return BackendSpec("fluidsynth", str(f), 0, 0)
    return None


def plan_tracks(doc, project_root: Path | None = None, *, search_dirs: list[Path] | None = None,
                profile_dirs: list[Path] | None = None, default_spec: BackendSpec | None | str = "auto",
                available: list[str] | None = None, sample_rate: int | None = None, index: Index | None = None) -> PlaybackPlan:
    """트랙마다 엔진 백엔드 설정을 정한다. 엔진에 없는 백엔드(예: Windows의 liquidsfz)는 sfizz로 바꾼다."""
    ix = index or Index(doc)
    dirs = search_dirs if search_dirs is not None else library_search_dirs()
    sr = sample_rate or doc.timing.sample_rate
    if default_spec == "auto":
        default_spec = default_instrument_spec(dirs)
    plan = PlaybackPlan(end_tick=song_end_tick(doc))
    for tid in doc.track_order:
        t: Track = doc.tracks[tid]
        clips = ix.clips_by_track.get(tid, [])
        has_notes = any(ix.notes_by_clip.get(c.id) for c in clips)
        if t.kind == "audio":
            plan.tracks.append(TrackPlan(tid, t.name, BackendSpec("audio"),
                                         has_notes=any(c.asset_id is not None for c in clips), is_audio=True))
            continue
        if t.kind in ("group", "return"):
            plan.tracks.append(TrackPlan(tid, t.name, BackendSpec("bus"), has_notes=True))  # 받는 소리가 없어도 늘 올려 둔다
            continue
        if t.kind != "instrument":
            plan.tracks.append(TrackPlan(tid, t.name, None, "audio.problem.track_kind", t.kind, has_notes=has_notes))
            continue
        if t.instrument_id is None:
            spec = default_spec if isinstance(default_spec, BackendSpec) else None
            plan.tracks.append(TrackPlan(tid, t.name, spec, "" if spec else "audio.problem.no_instrument",
                                         has_notes=has_notes))
            continue
        inst = doc.instruments[t.instrument_id]
        kind = inst.engine
        if kind == "testpulse":
            plan.tracks.append(TrackPlan(tid, t.name, BackendSpec("testpulse", inst.source), has_notes=has_notes))
            continue
        if kind == "wav":
            plan.tracks.append(TrackPlan(tid, t.name, None, "audio.problem.engine_unsupported", kind, has_notes=has_notes))
            continue
        if available is not None and kind not in available:
            if kind == "liquidsfz" and "sfizz" in available:
                kind = "sfizz"  # STEP 2 결정: Windows는 liquidsfz를 이식하지 않고 sfizz로 재생
            else:
                plan.tracks.append(TrackPlan(tid, t.name, None, "audio.problem.engine_unsupported", kind, has_notes=has_notes))
                continue
        if kind == "synth":
            plan.tracks.append(TrackPlan(tid, t.name, BackendSpec("synth", (inst.synth or SynthPatch()).spec()), has_notes=has_notes))
            continue
        path = resolve_instrument_path(inst, project_root, dirs)
        if path is None:
            plan.tracks.append(TrackPlan(tid, t.name, None, "audio.problem.instrument_missing", inst.source,
                                         has_notes=has_notes))
            continue
        comp = _latency_table(inst, profile_dirs or [], sr)
        if comp and inst.keyswitches:      # 키스위치는 함께 나가는 음보다 늦지 않아야 한다
            for x in inst.keyswitches:
                comp[x.key * 8:x.key * 8 + 8] = [max(comp)] * 8
        plan.tracks.append(TrackPlan(tid, t.name, BackendSpec(kind, str(path), inst.bank, inst.program),
                                     compensation=comp, has_notes=has_notes))
    return plan


# ---------------------------------------------------------------- 이벤트
def song_end_tick(doc) -> int:
    end = 0
    for c in doc.clips.values():
        end = max(end, c.start_tick + c.length_tick)
    return end


def _expr_offset_ticks(tm: TempoMap, tick: int, ms: float) -> int:
    if ms == 0.0:
        return 0
    sec = tm.tick_to_seconds(tick) + ms / 1000.0
    return tm.seconds_to_tick(max(0.0, sec)) - tick


class EventArrays:
    """엔진 이벤트 열 배열. 큰 목록을 파이썬 튜플 대신 numpy 배열로 넘겨 바인딩이 GIL을 짧게 잡게 한다."""
    TYPES = {"off": 0, "cc": 1, "bend": 2, "on": 3}
    NAMES = {v: k for k, v in TYPES.items()}

    def __init__(self, tick, track, type_, ch, d1, d2, bend=None):
        import numpy as np

        self.tick = np.asarray(tick, dtype=np.int64)
        self.track = np.asarray(track, dtype=np.int32)
        self.type = np.asarray(type_, dtype=np.int8)
        self.ch = np.asarray(ch, dtype=np.uint8)
        self.d1 = np.asarray(d1, dtype=np.uint8)
        self.d2 = np.asarray(d2, dtype=np.uint8)
        self.bend = np.zeros(len(self.tick), dtype=np.int32) if bend is None else np.asarray(bend, dtype=np.int32)

    @staticmethod
    def from_tuples(evs: list[tuple]) -> "EventArrays":
        T = EventArrays.TYPES
        return EventArrays([e[0] for e in evs], [e[1] for e in evs], [T[e[2]] for e in evs], [e[3] for e in evs],
                           [e[4] for e in evs], [e[5] for e in evs], [e[6] if len(e) > 6 else 0 for e in evs])

    def __len__(self) -> int:
        return int(self.tick.shape[0])

    def cols(self):
        return (self.tick, self.track, self.type, self.ch, self.d1, self.d2, self.bend)

    def concat(self, o: "EventArrays") -> "EventArrays":
        import numpy as np

        return EventArrays(*(np.concatenate([a, b]) for a, b in zip(self.cols(), o.cols())))

    def equals(self, o: "EventArrays | None") -> bool:
        import numpy as np

        return o is not None and len(self) == len(o) and all(np.array_equal(a, b) for a, b in zip(self.cols(), o.cols()))

    def to_tuples(self) -> list[tuple]:
        N = self.NAMES
        return [(int(t), int(tr), N[int(ty)], int(c), int(a), int(b)) for t, tr, ty, c, a, b in
                zip(self.tick, self.track, self.type, self.ch, self.d1, self.d2)]




def switches_of(doc, track_id: str) -> tuple[tuple[int, str], ...]:
    """트랙의 음원이 이름을 붙인 키스위치."""
    inst = doc.instruments.get(doc.tracks[track_id].instrument_id or "")
    return tuple((x.key, x.name) for x in inst.keyswitches) if inst is not None else ()


def note_span(n, e, c_start: int, c_end: int, tm: TempoMap, switches=()) -> tuple[int, int, int, int] | None:
    """음표 하나의 (시작, 끝, 음높이, velocity) 절대 tick. 연주 표현을 적용하고 클립 끝에서 자른다. 소리 없으면 None.
    switches는 음원의 키스위치다. 음원이 내지 못하는 주법은 길이와 세기로 만든다."""
    start = c_start + n.start_tick
    length = n.length_tick
    vel = n.velocity
    if e is not None:
        if e.velocity is not None:
            vel = e.velocity
        if e.length_scale != 1.0:
            length = max(1, int(round(length * e.length_scale)))
        start = max(0, start + _expr_offset_ticks(tm, start, e.timing_offset_ms))
        if (sh := shape_of(e.articulation, switches)) is not None:
            length = max(1, int(round(length * sh.length)))
            if sh.overlap_ms:
                length += _expr_offset_ticks(tm, start + length, sh.overlap_ms)
            vel = max(1, min(127, round(vel * sh.velocity)))
    end = min(start + length, c_end)
    if start >= c_end or end <= start:
        return None
    return (start, end, n.pitch, vel)


def clip_spans(doc, clip, tm: TempoMap, ids, cache: dict | None = None, recompute=None) -> list:
    """ids 순서대로 note_span 목록. cache(음표 ID → span)를 주면 recompute에 없는 음표는 캐시를 쓰고,
    새로 계산한 값은 캐시에 넣는다(재생 중 편집 때 바뀐 음표만 다시 계산, STEP 2 S2-11h)."""
    exprs = doc.expressions
    notes = doc.notes
    sw = switches_of(doc, clip.track_id) if exprs else ()
    c_start, c_end = clip.start_tick, clip.start_tick + clip.length_tick
    out = []
    for k, nid in enumerate(ids):
        if cache is not None and (recompute is None or nid not in recompute):
            s = cache.get(nid, _MISSING)
            if s is not _MISSING:
                out.append(s)
                continue
        s = note_span(notes[nid], exprs.get(nid), c_start, c_end, tm, sw)
        out.append(s)
        if cache is not None:
            cache[nid] = s
        if k % YIELD_EVERY == YIELD_EVERY - 1:
            _yield()
    return out


_MISSING = object()


def spans_to_events(spans: list, ti: int) -> EventArrays:
    """span 목록 → 음표마다 (note on, note off) 순서의 열 배열. 엔진 트랙 번호 ti, 채널 0."""
    import numpy as np

    valid = [s for s in spans if s is not None]
    n = len(valid)
    if n == 0:
        return EventArrays([], [], [], [], [], [])
    a = np.array(valid, dtype=np.int64).reshape(n, 4)
    tick = np.empty(2 * n, dtype=np.int64)
    tick[0::2] = a[:, 0]
    tick[1::2] = a[:, 1]
    typ = np.empty(2 * n, dtype=np.int8)
    typ[0::2] = 3
    typ[1::2] = 0
    vel = np.zeros(2 * n, dtype=np.uint8)
    vel[0::2] = a[:, 3]
    return EventArrays(tick, np.full(2 * n, ti, dtype=np.int32), typ, np.zeros(2 * n, dtype=np.uint8),
                       np.repeat(a[:, 2], 2).astype(np.uint8), vel)


CONTROL_REST = {"bend": 0, "cc1": 0, "cc2": 0, "cc11": 127, "cc64": 0, "cc65": 0, "cc66": 0, "cc67": 0, "cc68": 0}   # 클립이 끝나면 돌아갈 값


def control_events(clip, ti: int) -> list[tuple]:
    """클립의 CC·벤드 → 엔진 이벤트. 페달(CC64)은 64를 경계로 0과 127로 정리한다. sfizz는 1부터, FluidSynth는 64부터 밟은 것으로
    보기 때문이다(TD-54, AD-45). 클립 끝 직전에 쉬는 값으로 돌려 다음 클립에 남지 않게 한다."""
    out = []
    for x in clip.controls:
        bend, prev = x.target == "bend", None
        num = 0 if bend else int(x.target[2:])
        rest = CONTROL_REST.get(x.target)

        def put(tick, v):
            out.append((tick, ti, "bend", 0, 0, 0, v) if bend else (tick, ti, "cc", 0, num, v, 0))

        for q in x.points:
            if q.tick >= clip.length_tick:
                break
            v = (127 if q.value >= 64 else 0) if x.target == "cc64" else q.value
            if v != prev:
                put(clip.start_tick + q.tick, v)
                prev = v
        if prev is not None and rest is not None and prev != rest:
            put(clip.start_tick + clip.length_tick - 1, rest)
    return out


GESTURE_MS = 10.0      # 피치 벤드 움직임의 지점 간격
SEMITONE = 4096        # 벤드 폭 ±2반음(엔진의 모든 음원이 같은 기본값)


def gesture_curve(kind: str, length_s: float) -> list[tuple[float, int]]:
    """주법의 피치 움직임. (음 시작부터의 초, 벤드 값). 마지막은 언제나 0이다."""
    step = GESTURE_MS / 1000.0
    n = max(1, int(length_s / step))
    if kind == "vibrato":              # 1/4 지점부터 깊어지는 ±35센트, 5.5 Hz
        a = length_s * 0.25
        pts = [(k * step, 0.35 * min(1.0, (k * step - a) / 0.3) * math.sin(2 * math.pi * 5.5 * (k * step - a))) for k in range(n) if k * step >= a]
    else:                              # bend는 2반음 아래에서 끌어 올리고, slide는 짧게 미끄러진다
        d = min(length_s * 0.5, 0.25 if kind == "bend" else 0.09)
        m = max(1, int(d / step))
        pts = [(k * step, -2.0 * (1 - k / m)) for k in range(m)]
    out, prev = [], None
    for t, semi in [*pts, ((pts[-1][0] + step) if pts and kind != "vibrato" else length_s, 0.0)]:
        v = max(-8192, min(8191, round(semi * SEMITONE)))
        if v != prev:
            out.append((min(t, length_s), v))
            prev = v
    return out


def articulation_events(doc, clip, ti: int, tm: TempoMap, ids, spans) -> tuple[list[int], list[tuple]]:
    """(소리 나는 음마다 누를 키스위치, 피치 움직임 이벤트). 키스위치가 없는 음원이면 첫 목록은 비어 있다. 클립에 벤드 레인이 있으면 레인이 이기고 움직임은 만들지 않는다.
    키스위치는 음마다 다시 누른다. 중간부터 재생해도 앞 음의 주법이 남지 않는다."""
    exprs = doc.expressions
    inst = doc.instruments.get(doc.tracks[clip.track_id].instrument_id or "")
    sw = tuple((x.key, x.name) for x in inst.keyswitches) if inst is not None else ()
    if not sw and not exprs:
        return [], []
    base = next((x.key for x in inst.keyswitches if x.default), sw[0][0]) if sw else None
    lane = any(x.target == "bend" for x in clip.controls)
    keys, moves = [], []
    for nid, s in zip(ids, spans):
        e = exprs.get(nid)
        name = e.articulation if e is not None else None
        if s is None or (name is None and base is None):
            continue
        if sw:
            key = find_switch(name, sw)
            keys.append(base if key is None else key)
        sh = shape_of(name, sw)
        if sh is not None and sh.gesture and not lane:
            moves.append((s[0], s[1], sh.gesture))
    ev = []
    for a, b, kind in sorted(moves):
        t0 = tm.tick_to_seconds(a)
        ev += [(min(b, max(a, tm.seconds_to_tick(t0 + t))), ti, "bend", 0, 0, 0, v) for t, v in gesture_curve(kind, tm.tick_to_seconds(b) - t0)]
    return keys, ev


def with_switches(ev: EventArrays, spans, keys: list[int], ti: int) -> EventArrays:
    """음마다 키스위치를 자기 음 바로 앞에 둔다. 같은 시각의 화음에서도 음마다 다른 주법을 쓸 수 있다."""
    import numpy as np

    n = len(keys)
    k = np.array(keys, dtype=np.uint8)
    t = np.array([s[0] for s in spans if s is not None], dtype=np.int64)
    cols = [np.empty(4 * n, dtype=a.dtype) for a in ev.cols()]
    rows = (t, np.full(n, ti), np.full(n, 3), np.zeros(n), k, np.ones(n), np.zeros(n))
    for dst, src, sw in zip(cols, ev.cols(), rows):
        dst[0::4], dst[1::4], dst[2::4], dst[3::4] = sw, src[0::2], src[1::2], sw
    cols[0][3::4] = t + 1
    cols[2][3::4] = 0
    cols[5][3::4] = 0
    return EventArrays(*cols)


def routes(doc, track_index: dict[str, int]) -> list[tuple]:
    """그룹·센드 → 엔진 경로. 엔진에 올라가지 않은 트랙과 받는 곳은 뺀다."""
    out = []
    for tid, m in sorted(doc.mix.items()):
        sends = [(track_index[s.target_track_id], float(s.level_db), s.pre_fader) for s in m.sends if s.target_track_id in track_index]
        to = track_index.get(m.output, -1) if m.output else -1
        if tid in track_index and (sends or to >= 0):
            out.append((track_index[tid], to, sends))
    return out


def automation_specs(doc, track_index: dict[str, int]) -> list[tuple]:
    """믹서 자동화 → 엔진 형식. 실시간 재생과 내보내기가 함께 쓴다."""
    out = []
    for a in sorted(doc.automation.values(), key=lambda a: a.id):
        ti = -1 if a.track_id is None else track_index.get(a.track_id)
        what = a.parameter
        if what.startswith("send:"):
            to = track_index.get(what[5:])
            what = None if to is None else f"send:{to}"
        if a.points and ti is not None and what is not None:
            out.append((ti, what, a.interpolation == "linear", [(p.tick, float(p.value)) for p in a.points]))
    return out


MAX_IR = 4096  # 엔진의 kMaxIr


def load_ir(src, root, asset_id: str, sample_rate: int):
    """캐비닛 응답 (프레임, 2). 길거나 비었거나 못 읽으면 AudioDecodeError. 잘라 쓰지 않는다."""
    from .service import AudioDecodeError, load_audio_file

    a = src.assets.get(asset_id)
    if a is None or root is None or not (root / a.path).is_file():
        raise AudioDecodeError("audio.problem.asset_missing")
    x = load_audio_file(root / a.path, sample_rate)
    if len(x) > MAX_IR:
        raise AudioDecodeError("audio.problem.ir_too_long")
    if not len(x) or not np.abs(x).max() > 1e-9:
        raise AudioDecodeError("audio.problem.ir_silent")
    return np.ascontiguousarray(np.repeat(x, 2, axis=1) if x.shape[1] == 1 else x)


def compile_clip_events(doc, clip, ti: int, ix: Index | None, tm: TempoMap, note_ids=None, cache: dict | None = None,
                        recompute=None) -> EventArrays:
    """클립 하나의 음표 이벤트. 엔진 트랙 번호 ti. note_ids를 주면 색인 대신 그 목록을 쓴다.
    cache·recompute는 clip_spans 참고. 실시간 재생과 내보내기가 같은 함수를 쓴다."""
    ids = note_ids if note_ids is not None else ix.notes_by_clip.get(clip.id, ())
    spans = clip_spans(doc, clip, tm, ids, cache, recompute)
    ev = spans_to_events(spans, ti)
    keys, moves = articulation_events(doc, clip, ti, tm, ids, spans)
    if keys:
        ev = with_switches(ev, spans, keys, ti)
    if moves:
        ev = ev.concat(EventArrays.from_tuples(moves))
    return ev.concat(EventArrays.from_tuples(control_events(clip, ti))) if clip.controls else ev


def concat_all(parts: list[EventArrays], yield_fn: Callable[[], None] | None = None) -> EventArrays:
    """여러 열 배열을 순서대로 잇는다. yield_fn을 주면 미리 만든 배열에 조각 단위로 복사하며 중간에 양보한다.
    np.concatenate 한 번은 GIL을 잡은 채 수 ms(10만 음표 프로젝트 약 7 ms) 걸려, 재생 중 편집 때 GUI 스레드가
    그만큼 기다렸다(STEP 2 S2-11h). 결과는 두 방식이 같다."""
    import numpy as np

    if not parts:
        return EventArrays([], [], [], [], [], [])
    if len(parts) == 1:
        return parts[0]
    if yield_fn is None:
        return EventArrays(*(np.concatenate(cols) for cols in zip(*(p.cols() for p in parts))))
    n = sum(len(p) for p in parts)
    out = [np.empty(n, dtype=a.dtype) for a in parts[0].cols()]
    pos = copied = 0
    for part in parts:
        m = len(part)
        if m:
            for dst, src in zip(out, part.cols()):
                dst[pos:pos + m] = src
            pos += m
            copied += m
        if copied >= 16 * YIELD_EVERY:
            copied = 0
            yield_fn()
    return EventArrays(*out)


def compile_note_events(doc, track_index: dict[str, int], index: Index | None = None) -> EventArrays:
    """음표 → (tick, 엔진 트랙, on/off, 채널 0, 음높이, velocity) 열 배열. track_index에 없는 트랙은 건너뛴다."""
    ix = index or Index(doc)
    tm = ix.tempo_map()
    parts = [compile_clip_events(doc, c, track_index[c.track_id], ix, tm) for c in doc.clips.values()
             if c.track_id in track_index]
    return concat_all(parts)


def metronome_events(doc, click_track: int, end_tick: int) -> EventArrays:
    """박마다 클릭(채널 0, 강박 key 1, 약박 key 0). 엔진 메트로놈 스위치가 꺼져 있으면 엔진이 보내지 않는다."""
    mm = MeterMap(list(doc.timing.meter), PPQ)
    ticks, types, keys, vels = [], [], [], []
    bar = 1
    while True:
        bs = mm.bar_start_tick(bar)
        if bs > end_tick or bar > 5000:
            break
        p = mm.at(bs)
        tpb = mm.ticks_per_beat(p)
        for k in range(p.numerator):
            tick = bs + k * tpb
            key = 1 if k == 0 else 0
            ticks += (tick, tick + 10)
            types += (3, 0)
            keys += (key, key)
            vels += (100, 0)
        bar += 1
    return EventArrays(ticks, [click_track] * len(ticks), types, [0] * len(ticks), keys, vels)


def count_in_params(doc, start_tick: int, bars: int, sample_rate: int) -> tuple[int, float, int]:
    """(박 수, 박 길이 샘플, 마디당 박 수). 시작 위치의 템포·박자를 쓴다."""
    if bars <= 0:
        return 0, 0.0, 4
    mm = MeterMap(list(doc.timing.meter), PPQ)
    tm = TempoMap(list(doc.timing.tempo), sample_rate, PPQ)
    p = mm.at(start_tick)
    bpm = tm.bpm_at(start_tick)
    beat_samples = 60.0 / bpm * (4.0 / p.denominator) * sample_rate
    return bars * p.numerator, beat_samples, p.numerator


def mix_states(doc) -> dict[str, MixState]:
    """솔로 규칙: 솔로 트랙이 하나라도 있으면 솔로가 아닌 트랙은 뮤트. 뮤트이면서 솔로인 트랙은 뮤트(뮤트가 우선)."""
    # 솔로한 트랙이 지나는 버스와, 솔로한 버스로 소리를 보내는 트랙은 함께 들려야 한다
    keep = {s.track_id for s in doc.mix.values() if s.solo and s.track_id in doc.tracks}
    any_solo = bool(keep)
    to = {t: {x.target_track_id for x in m.sends} | ({m.output} if m.output else set()) for t, m in doc.mix.items()} if keep else {}
    for step in (lambda k: {x for t in k for x in to.get(t, ())}, lambda k: {t for t, v in to.items() if v & k}):
        new = set(keep)
        while new := step(new) - keep:
            keep |= new
    out = {}
    for tid in doc.track_order:
        s = doc.mix.get(tid)
        gain, pan, mute, solo = (s.gain_db, s.pan, s.mute, s.solo) if s else (0.0, 0.0, False, False)
        eff = mute or (any_solo and tid not in keep)
        out[tid] = MixState(gain, pan, eff, mute, solo)
    return out


def audio_regions(doc, track_index: dict[str, int], buffer_ids: dict[str, int],
                  sample_rate: int) -> list[tuple]:
    """(엔진 트랙, start_tick, 길이 샘플, 원본 시작 프레임, 게인 dB, 버퍼 ID). 버퍼가 없는 클립은 건너뛴다.
    길이는 클립 길이(tick)를 템포 맵으로 샘플로 바꾼 값이다."""
    tm = TempoMap(list(doc.timing.tempo), sample_rate, PPQ)
    out = []
    for c in doc.clips.values():
        if c.asset_id is None or c.track_id not in track_index or c.asset_id not in buffer_ids:
            continue
        s0 = tm.tick_to_sample(c.start_tick)
        s1 = tm.tick_to_sample(c.start_tick + c.length_tick)
        out.append((track_index[c.track_id], c.start_tick, max(1, s1 - s0), int(round(c.source_offset_s * sample_rate)),
                    float(c.gain_db), buffer_ids[c.asset_id]))
    return out
