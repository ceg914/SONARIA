"""MIDI 파일 ↔ 프로젝트 변환. 옮기지 못한 것은 (문자열 키, 매개변수) 목록으로 돌려준다.

가져오기 규칙
- 트랙(청크)과 채널의 조합마다 SONARIA 트랙 하나. 형식 0은 채널별로 나뉜다. 음표는 마디 단위 클립 하나에 담는다.
- 같은 음이 겹치면 먼저 켜진 음이 먼저 끝난다(FIFO). 끝이 없는 음은 트랙 끝에서 끝난다. 길이 0은 1 tick으로 올린다.
- 마디 중간의 박자 변경은 그 앞 마디를 짧은 마디로 바꿔 위치를 지킨다. 표현할 수 없으면 버리고 알린다.
- 서스테인 페달(CC64)은 64 이상을 밟은 것으로 본다. 모델에 CC가 없으므로(STEP 5) 고르면 음 길이로 바꾼다.
  엔진마다 문턱이 다른 문제(TD-54)는 CC를 엔진에 보내지 않으므로 여기서는 생기지 않는다.
내보내기 규칙
- 형식 1, 960 PPQ. 트랙마다 청크 하나. expressive면 들리는 대로(연주 표현 적용), 아니면 악보 그대로 쓴다.
"""
from __future__ import annotations

import bisect
import math
import os
from collections import Counter, deque
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from ..audio.compile import Index, articulation_events, clip_spans, control_events
from ..commands.base import Command, Problems
from ..commands.edits import SetTiming
from ..core.strings import tr
from ..model.entities import CONTROL_TARGETS, ChannelStrip, Clip, ControlLane, ControlPoint, Instrument, Marker, Note, Track, new_id
from ..model.timebase import BPM_MAX, BPM_MIN, DENOMINATORS, PPQ, KeyPoint, MeterMap, MeterPoint, TempoPoint
from .smf import SmfError, meta, read_smf, write_smf

MAX_NOTES = 200_000
MAX_TICK = 20_000_000           # 4/4로 약 5,200마디. 잘못된 시간값 하나가 화면 크기를 무너뜨리지 않게 한다
WHOLE = PPQ * 4
MAJOR = ("B", "Gb", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#")   # 조표 -7~7. -7(Cb)은 B로 적는다
MINOR = ("Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#", "G#", "D#", "A#")
SHARPS = {"C": 0, "C#": 7, "Db": -5, "D": 2, "D#": -3, "Eb": -3, "E": 4, "F": -1, "F#": 6, "Gb": -6, "G": 1, "G#": -4, "Ab": -4,
          "A": 3, "A#": -2, "Bb": -2, "B": 5}
MODE_SHIFT = {"major": 0, "lydian": 1, "mixolydian": -1, "dorian": -2, "minor": -3, "aeolian": -3, "phrygian": -4, "locrian": -5}
CATEGORIES = ("keys", "percussion", "keys", "strings", "strings", "strings", "strings", "brass", "woodwinds", "woodwinds",
              "synth", "synth", "synth", "strings", "percussion", "ambience")   # GM 음색 8개 묶음마다
Losses = list[tuple[str, dict]]


# ---------------------------------------------------------------- 가져오기
@dataclass
class ImportedTrack:
    name: str
    channel: int                                   # 0~15
    notes: list[tuple[int, int, int, int, int]]    # (시작, 끝, 페달을 적용한 끝, 음높이, 세기) 절대 tick
    program: int | None = None
    gain_db: float = 0.0
    pan: float = 0.0
    controls: dict[str, dict[int, int]] = field(default_factory=dict)   # 레인 → {절대 tick: 값}

    @property
    def drum(self) -> bool:
        return self.channel == 9


@dataclass
class MidiImport:
    tracks: list[ImportedTrack] = field(default_factory=list)
    tempo: tuple[TempoPoint, ...] = ()
    meter: tuple[MeterPoint, ...] = ()
    key: tuple[KeyPoint, ...] = ()
    markers: list[tuple[int, str]] = field(default_factory=list)
    warnings: Losses = field(default_factory=list)
    has_pedal: bool = False
    end_tick: int = 0

    @property
    def note_count(self) -> int:
        return sum(len(t.notes) for t in self.tracks)


def _text(b: bytes) -> str:
    for enc in ("utf-8", "cp949", "latin-1"):
        try:
            s = b.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return "".join(c for c in s if c.isprintable()).strip()[:128]


def _meter_points(raw: dict[int, tuple[int, int]], lost: Counter) -> tuple[MeterPoint, ...]:
    out = [MeterPoint(tick=0, numerator=4, denominator=4)]
    for t in sorted(raw):
        n, dd = raw[t]
        if not 1 <= n <= 32 or dd > 5:
            lost["meter_range"] += 1
            continue
        p = out[-1]
        rest = (t - p.tick) % (WHOLE // p.denominator * p.numerator)
        if rest:
            short = next((d for d in (p.denominator, *DENOMINATORS) if rest % (WHOLE // d) == 0 and rest // (WHOLE // d) <= 32), None)
            if short is None:
                lost["meter_position"] += 1
                continue
            s = MeterPoint(tick=t - rest, numerator=rest // (WHOLE // short), denominator=short)
            out[-1 if s.tick == p.tick else len(out):] = [s]
            lost["short_bar"] += 1
        new = MeterPoint(tick=t, numerator=n, denominator=1 << dd)
        out[-1 if t == out[-1].tick else len(out):] = [new]
    return tuple(out)


def _pair(events: list[tuple], end: int, lost: Counter) -> tuple[list[tuple], list[tuple]]:
    """한 채널의 이벤트 → 음 (시작, 끝, 끝의 순번, 음높이, 세기)과 페달 구간 (밟음, 뗌). 시각은 (tick, 순번)."""
    held: dict[int, deque] = {}
    notes, pedal, down = [], [], None
    for seq, (t, s, a, b) in enumerate(events):
        op = s >> 4
        if op == 9 and b:
            held.setdefault(a, deque()).append((t, b))
        elif op in (8, 9):
            q = held.get(a)
            if q:
                st, v = q.popleft()
                notes.append((st, t, seq, a, v))
            else:
                lost["stray_off"] += 1
        elif op == 0xB and a == 64:
            if b >= 64 and down is None:
                down = (t, seq)
            elif b < 64 and down is not None:
                pedal.append((down, (t, seq)))
                down = None
    if down is not None:
        pedal.append((down, (end, len(events))))
    for a, q in held.items():
        for st, v in q:
            notes.append((st, max(st, end), len(events), a, v))
            lost["hanging"] += 1
    notes.sort(key=lambda n: (n[0], n[3], n[1]))
    return notes, pedal


def _sustained(notes: list[tuple], pedal: list[tuple]) -> list[int]:
    """페달을 밟은 동안 뗀 음은 페달을 떼거나 같은 음을 다시 칠 때까지 이어진다."""
    downs = [d for d, _ in pedal]
    starts: dict[int, list[int]] = {}
    for n in notes:
        starts.setdefault(n[3], []).append(n[0])
    out = []
    for st, en, seq, p, _v in notes:
        i = bisect.bisect_right(downs, (en, seq)) - 1
        if i >= 0 and (en, seq) < pedal[i][1]:
            up = pedal[i][1][0]
            again = starts[p]
            k = bisect.bisect_left(again, max(en, st + 1))
            en = max(en, min(up, again[k]) if k < len(again) else up)
        out.append(en)
    return out


def read_midi(data: bytes) -> MidiImport:
    f = read_smf(data)
    lost: Counter = Counter()
    imp = MidiImport()
    if f.smpte:                                    # 실제 시간 기준 파일: 120 BPM에서 1초 = 1920 tick
        fps = Fraction(30000, 1001) if f.smpte[0] == 29 else Fraction(f.smpte[0])
        ratio = Fraction(PPQ * 2) / (fps * f.smpte[1])
        imp.warnings.append(("midi.loss.smpte", {}))
    else:
        ratio = Fraction(PPQ, f.division)
    num, den = ratio.numerator, ratio.denominator

    def sc(t: int) -> int:
        return (2 * t * num + den) // (2 * den)

    tempo: dict[int, float] = {}
    meter: dict[int, tuple[int, int]] = {}
    key: dict[int, tuple[str, str]] = {}
    total = 0
    for ti, tk in enumerate(f.tracks):
        name = ""
        chans: dict[int, list] = {}
        made: list[ImportedTrack] = []
        for ev in tk.events:
            t, s, a, b = ev
            if s < 0xF0:
                chans.setdefault(s & 15, []).append(ev)
            elif s == 0xF0:
                lost["sysex"] += 1
            elif a == 3 and not name:
                name = _text(b)
            elif a == 6:
                if m := _text(b):
                    imp.markers.append((sc(t), m))
            elif a == 5:
                lost["lyrics"] += 1
            elif a == 0x51 and len(b) == 3:
                bpm = 60e6 / max(1, int.from_bytes(b, "big"))
                if not BPM_MIN <= bpm <= BPM_MAX:
                    lost["tempo_range"] += 1
                tempo[sc(t)] = min(BPM_MAX, max(BPM_MIN, bpm))
            elif a == 0x58 and len(b) >= 2:
                meter[sc(t)] = (b[0], b[1])
            elif a == 0x59 and len(b) == 2:
                sf = b[0] - 256 if b[0] > 127 else b[0]
                if -7 <= sf <= 7 and b[1] in (0, 1):
                    key[sc(t)] = ((MINOR if b[1] else MAJOR)[sf + 7], "minor" if b[1] else "major")
                else:
                    lost["key"] += 1
        for ch in sorted(chans):
            evs = chans[ch]
            notes, pedal = _pair(evs, tk.end_tick, lost)
            if not notes:
                continue
            first = notes[0][0]
            it = ImportedTrack(name, ch, [])
            for t, s, a, b in evs:
                op = s >> 4
                if op == 0xC:
                    if t <= first or it.program is None:
                        it.program = a
                    elif a != it.program:
                        lost["program"] += 1
                elif op == 0xB and a == 64:
                    imp.has_pedal = imp.has_pedal or b >= 64
                elif op == 0xB and a in (7, 10) and t <= first:      # 첫 음까지의 음량·팬은 믹서로 옮긴다
                    if a == 7:
                        it.gain_db = max(-96.0, 40 * math.log10(b / 127)) if b else -96.0
                    else:
                        it.pan = (b - 64) / (63 if b > 64 else 64)
                elif op == 0xB and f"cc{a}" in CONTROL_TARGETS:
                    it.controls.setdefault(f"cc{a}", {})[sc(t)] = b
                elif op == 0xB and not (a in (0, 32) and not b):
                    lost["cc"] += 1
                elif op == 0xE:
                    it.controls.setdefault("bend", {})[sc(t)] = (b << 7 | a) - 8192
                elif op in (0xA, 0xD):
                    lost["pressure"] += 1
            total += len(notes)
            if total > MAX_NOTES:
                raise SmfError("error.midi.too_many_notes", limit=MAX_NOTES)
            ends = _sustained(notes, pedal) if pedal else [n[1] for n in notes]
            for (st, en, _q, p, v), sus in zip(notes, ends):
                a, b = sc(st), sc(en)
                lost["rounded"] += bool(st * num % den or en * num % den)
                lost["zero_length"] += b <= a
                b = max(b, a + 1)
                it.notes.append((a, b, max(b, sc(sus)), p, v))
                imp.end_tick = max(imp.end_tick, b, sc(sus))
            made.append(it)
        for it in made:
            if not name:
                it.name = tr("midi.track_name", n=ti + 1, channel=it.channel + 1)
            elif len(made) > 1:
                it.name = f"{name[:120]} ({it.channel + 1})"
        imp.tracks += made
    if not total:
        raise SmfError("error.midi.damaged" if f.damaged else "error.midi.no_notes")
    if max(imp.end_tick, *tempo, *meter, *key, 0) > MAX_TICK:
        raise SmfError("error.midi.too_long")
    if f.smpte:
        tempo = {}
    if 0 not in tempo:
        tempo[0] = 120.0
    imp.tempo = tuple(TempoPoint(tick=t, bpm=tempo[t]) for t in sorted(tempo))
    imp.meter = _meter_points(meter, lost)
    key.setdefault(0, ("C", "major"))
    imp.key = tuple(KeyPoint(tick=t, tonic=key[t][0], mode=key[t][1]) for t in sorted(key))
    head: Losses = [("midi.loss.damaged", {"track": t, "at": at}) for t, at in f.damaged[:5]]
    if f.missing_tracks:
        head.append(("midi.loss.missing_tracks", {"count": f.missing_tracks}))
    imp.warnings = head + imp.warnings + [(f"midi.loss.{k}", {"count": n}) for k, n in sorted(lost.items()) if n]
    return imp


class ImportSong(Command):
    """읽은 MIDI를 새 트랙들로 더한다. use_timing이면 프로젝트의 템포·박자·조성을 파일의 것으로 바꾼다."""
    label_key = "cmd.import_midi"

    def __init__(self, imp: MidiImport, *, use_timing: bool, pedal: bool, timing):
        self.timing = timing.model_copy(update={"tempo": imp.tempo, "meter": imp.meter, "key": imp.key}) if use_timing else None
        self.tracks, self.clips, self.notes, self.strips = [], [], [], []
        insts: dict[tuple[int, int], Instrument] = {}
        mm = MeterMap(list((self.timing or timing).meter))
        for it in imp.tracks:
            iid = None
            if it.program is not None or it.drum:
                k = (128 if it.drum else 0, it.program or 0)
                if k not in insts:
                    insts[k] = Instrument(id=new_id(), engine="fluidsynth", source_kind="library", source="fluidr3.gm", bank=k[0], program=k[1],
                                          name=tr("midi.drum_name") if it.drum else tr("midi.instrument_name", program=k[1] + 1))
                iid = insts[k].id
            t = Track(id=new_id(), name=it.name, instrument_id=iid, category="percussion" if it.drum else CATEGORIES[(it.program or 0) // 8])
            s = min(n[0] for n in it.notes)
            e = max(n[2 if pedal else 1] for n in it.notes)
            s -= mm.tick_to_bbt(s)[2] + (mm.tick_to_bbt(s)[1] - 1) * mm.ticks_per_beat(mm.at(s))
            bar, *rest = mm.tick_to_bbt(e)
            e = mm.bar_start_tick(bar + (rest != [1, 0]))
            c = Clip(id=new_id(), track_id=t.id, name=it.name, start_tick=s, length_tick=e - s, controls=_lanes(it.controls, s, e))
            self.tracks.append(t)
            self.strips.append(ChannelStrip(track_id=t.id, gain_db=round(it.gain_db, 3), pan=it.pan))
            self.clips.append(c)
            self.notes += [Note(id=new_id(), clip_id=c.id, pitch=p, start_tick=a - s, length_tick=(sus if pedal else b) - a, velocity=v)
                           for a, b, sus, p, v in it.notes]
        self.instruments = list(insts.values())
        self.markers = [Marker(id=new_id(), tick=t, name=n) for t, n in imp.markers] if use_timing else []

    def label_params(self):
        return {"count": len(self.notes)}

    def validate(self, doc, policy) -> Problems:
        return SetTiming(self.timing).validate(doc, policy) if self.timing is not None else []

    def run(self, doc, tx) -> None:
        if self.timing is not None:
            tx.set_attr("timing", self.timing)
        for attr, xs in (("instruments", self.instruments), ("markers", self.markers)):
            for x in xs:
                tx.put_in(attr, x.id, x)
        at = len(doc.track_order)
        for k, (t, s) in enumerate(zip(self.tracks, self.strips)):
            tx.insert_track(t, at + k)
            tx.put_in("mix", t.id, s)
        for c in self.clips:
            tx.put_clip(c)
        for n in self.notes:
            tx.put_note(n)

    def summary(self):
        return {"type": "ImportSong", "tracks": len(self.tracks), "notes": len(self.notes)}


def _lanes(controls: dict[str, dict[int, int]], start: int, end: int) -> tuple[ControlLane, ...]:
    """절대 tick의 컨트롤러를 클립 레인으로. 클립보다 앞선 값은 클립 처음에 둔다."""
    out = []
    for target, d in sorted(controls.items()):
        ps: dict[int, int] = {}
        for t, v in sorted(d.items()):
            if t < end:
                ps[max(0, t - start)] = v
        if ps:
            out.append(ControlLane(target=target, points=tuple(ControlPoint(tick=t, value=v) for t, v in list(ps.items())[:20000])))
    return tuple(out)


# ---------------------------------------------------------------- 내보내기
def _key_bytes(k: KeyPoint) -> tuple[bytes, bool]:
    sf = SHARPS[k.tonic] + MODE_SHIFT[k.mode]
    sf += 12 if sf < -7 else -12 if sf > 7 else 0
    minor = k.mode in ("minor", "aeolian")
    exact = (MINOR if minor else MAJOR)[sf + 7] == k.tonic and k.mode in ("major", "minor")
    return bytes((sf & 0xFF, minor)), exact


def _overlap_swaps(spans: list[tuple]) -> int:
    """같은 음이 겹쳐 있어서 다시 읽으면 길이가 달라지는 음의 수(MIDI에는 음의 짝 정보가 없다)."""
    by: dict[int, list] = {}
    for s in spans:
        by.setdefault(s[2], []).append(s[:2])
    return sum(sum(a != b for a, b in zip([e for _, e in sorted(v)], sorted(e for _, e in v))) for v in by.values() if len(v) > 1)


def export_midi(src, *, expressive: bool = True) -> tuple[bytes, Losses]:
    """프로젝트나 스냅샷을 형식 1 파일로 만든다. 담지 못한 것의 목록도 함께 준다."""
    ix, lost = Index(src), Counter()
    tm = ix.tempo_map()
    head = [(0, 0, meta(3, src.info.name.encode()))]
    head += [(p.tick, 1, meta(0x51, min(0xFFFFFF, round(60e6 / p.bpm)).to_bytes(3, "big"))) for p in src.timing.tempo]
    head += [(p.tick, 2, meta(0x58, bytes((p.numerator, p.denominator.bit_length() - 1, 24, 8)))) for p in src.timing.meter]
    for k in src.timing.key:
        b, exact = _key_bytes(k)
        lost["key_mode"] += not exact
        head.append((k.tick, 3, meta(0x59, b)))
    head += [(m.tick, 4, meta(6, m.name.encode())) for m in src.markers.values()]
    out = [[(t, m) for t, _o, m in sorted(head, key=lambda x: x[:2])]]
    free = [c for c in range(16) if c != 9]
    melodic = 0
    empty: dict = {}
    for tid in src.track_order:
        t = src.tracks[tid]
        if t.kind != "instrument":
            lost["audio_track"] += t.kind == "audio"
            continue
        inst = src.instruments.get(t.instrument_id) if t.instrument_id else None
        gm = inst is not None and inst.engine == "fluidsynth" and inst.bank in (0, 128)
        drum = gm and inst.bank == 128
        ch = 9 if drum else free[melodic % 15]
        melodic += not drum
        lost["instrument"] += inst is not None and not (gm and inst.source == "fluidr3.gm")
        evs = [(0, meta(3, t.name.encode()))]
        if gm:
            evs.append((0, bytes((0xC0 | ch, inst.program))))
        m = src.mix.get(tid)
        if m is not None:
            lost["gain"] += m.gain_db > 0
            lost["mute"] += m.mute or m.solo
            lost["effects"] += len(m.insert_effects) + len(m.sends)
            vol = min(127, max(0 if m.gain_db <= -84 else 1, round(127 * 10 ** (m.gain_db / 40))))
            evs += [(0, bytes((0xB0 | ch, 7, vol))), (0, bytes((0xB0 | ch, 10, round(64 + m.pan * (63 if m.pan > 0 else 64)))))]
        spans, controls, clips = [], [], ix.clips_by_track.get(tid, [])
        lost["clips"] += max(0, len(clips) - 1)
        for c in sorted(clips, key=lambda c: (c.start_tick, c.id)):
            ids = ix.notes_by_clip.get(c.id, ())
            view = src if expressive else _Plain(src.notes, empty)
            got = clip_spans(view, c, tm, ids)
            controls += control_events(c, 0)
            if expressive:                       # 주법의 피치 움직임은 벤드로 담긴다. 키스위치는 음원마다 달라 담지 않는다
                controls += articulation_events(src, c, 0, tm, ids, got)[1]
            lost["silent"] += sum(s is None for s in got)
            spans += [s for s in got if s]
            for i in ids:
                n, e = src.notes[i], src.expressions.get(i)
                lost["tuning"] += n.tuning_cents != 0
                lost["cut"] += n.start_tick < c.length_tick < n.start_tick + n.length_tick
                if e is not None:
                    lost["articulation"] += e.articulation is not None
                    lost["expression"] += not expressive
                    lost["expression_baked"] += expressive
        spans.sort()                                     # 함께 시작한 같은 음은 짧은 것부터 적어야 다시 읽을 때 짝이 맞는다
        lost["overlap"] += _overlap_swaps(spans)
        ev2 = []
        for t, _ti, kind, _c, num, v, bend in controls:      # 같은 시각이면 음 끄기 다음, 음 켜기 앞
            b = bend + 8192
            ev2.append((t, 0.5, num, bytes((0xE0 | ch, b & 127, b >> 7)) if kind == "bend" else bytes((0xB0 | ch, num, v))))
        for s, e, p, v in spans:
            ev2.append((s, 1, p, bytes((0x90 | ch, p, v))))
            ev2.append((e, 0, p, bytes((0x80 | ch, p, 64))))
        ev2.sort(key=lambda x: x[:3])                    # 같은 tick에서는 끄기가 먼저
        out.append(evs + [(t, b) for t, _o, _p, b in ev2])
    lost["channels"] = max(0, melodic - 15)
    lost["automation"] = len(src.automation)
    lost["effects"] += len(src.master.insert_effects)
    lost["loop"] = src.loop is not None
    return write_smf(out, PPQ), [(f"midi.out.{k}", {"count": int(n)}) for k, n in sorted(lost.items()) if n]


@dataclass
class _Plain:
    notes: dict
    expressions: dict


def save_midi(path: Path, src, *, expressive: bool = True) -> Losses:
    """같은 폴더의 임시 파일에 다 쓴 뒤 이름을 바꾼다. 실패하면 기존 파일은 그대로다."""
    data, losses = export_midi(src, expressive=expressive)
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.part")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return losses
