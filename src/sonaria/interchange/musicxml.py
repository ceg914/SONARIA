"""MusicXML ↔ 프로젝트. 옮기지 못한 것은 MIDI처럼 (문자열 키, 매개변수) 목록으로 돌려준다.

내보내기: partwise 4.0, 4분음표를 960으로 나눈다. 적는 위치는 notation.score가 정하고 문서는 바꾸지 않는다. 세기는 note의 dynamics에 적는다.
가져오기: partwise의 .musicxml, .xml, .mxl. 되돌이표는 펼치지 않는다. 바깥 자료를 부르는 XML(ENTITY)은 거부한다.
"""
from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from fractions import Fraction
from pathlib import Path
from xml.parsers import expat

from ..core.errors import SonariaError
from ..core.strings import tr
from ..model.entities import NotationState, TrackNotation
from ..model.timebase import BPM_MAX, BPM_MIN, DENOMINATORS, PPQ, KeyPoint, TempoPoint
from ..notation.score import STEP_PC, STEPS, diatonic_of, has_pickup, spell, track_score, written_shift
from .keys import MAJOR, MINOR, SHARPS, MODE_SHIFT
from .midi import MAX_NOTES, MAX_TICK, WHOLE, ImportedTrack, ImportSong, Losses, MidiImport, _meter_points

MAX_XML = 64 << 20
CLEFS = {"treble": ("G", 2), "bass": ("F", 4), "alto": ("C", 3), "tenor": ("C", 4), "percussion": ("percussion", None)}
MODES = ("major", "minor", "dorian", "phrygian", "lydian", "mixolydian", "aeolian", "locrian")


# ---------------------------------------------------------------- 내보내기
def _el(parent, tag, text=None, **attrs):
    e = ET.SubElement(parent, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})
    if text is not None:
        e.text = str(text)
    return e


def export_losses(src, scores) -> Losses:
    """악보에 적히지 않거나 달라지는 것. 내보내기 전에 보여 준다."""
    out: Losses = []

    def add(key, count, **p):
        if count:
            out.append((f"score.loss.{key}", {"count": count, **p}))
    shift = max((s.max_shift for s in scores), default=0)
    add("moved", sum(s.moved for s in scores), ticks=shift)
    add("cut", sum(s.cut for s in scores))
    add("merged", sum(s.merged for s in scores))
    ids = {s.track_id for s in scores}
    clips = {c.id for c in src.clips.values() if c.track_id in ids}
    add("tuning", sum(n.tuning_cents != 0 for n in src.notes.values() if n.clip_id in clips))
    add("expression", sum(n in src.notes and src.notes[n].clip_id in clips for n in src.expressions))
    add("controls", sum(len(c.controls) for c in src.clips.values() if c.id in clips))
    add("automation", len(src.automation))
    add("effects", sum(len(m.insert_effects) for m in (*src.mix.values(), src.master)))
    add("audio", sum(t.kind == "audio" for t in src.tracks.values()))
    add("chords", len(src.extensions.composition.chords))
    add("markers", len(src.markers))
    add("key_name", sum((MINOR if k.mode in ("minor", "aeolian") else MAJOR)[_fifths(k) + 7] != k.tonic for k in src.timing.key if k.mode in ("major", "minor")))
    return out


def _fifths(k: KeyPoint) -> int:
    f = SHARPS[k.tonic] + MODE_SHIFT[k.mode]
    return f + 12 if f < -7 else f - 12 if f > 7 else f


def score_tracks(src) -> list[str]:
    """악보에 적을 트랙: 음이 있는 악기 트랙."""
    used = {src.clips[n.clip_id].track_id for n in src.notes.values()}
    return [t for t in src.track_order if t in used]


def make_scores(src, track_ids=None):
    ids = score_tracks(src) if track_ids is None else [t for t in score_tracks(src) if t in set(track_ids)]
    if not ids:
        raise SonariaError("error.score.no_notes")
    last = max(src.clips[n.clip_id].start_tick + min(n.start_tick + n.length_tick, src.clips[n.clip_id].length_tick)
               for n in src.notes.values() if src.clips[n.clip_id].track_id in ids)
    return [track_score(src, t, last) for t in ids]


def export_musicxml(src, track_ids=None) -> tuple[bytes, Losses]:
    scores = make_scores(src, track_ids)
    root = ET.Element("score-partwise", version="4.0")
    _el(_el(root, "work"), "work-title", src.info.name)
    _el(_el(root, "identification"), "encoding").append(_text("software", "SONARIA"))
    plist = _el(root, "part-list")
    pickup = has_pickup(src)
    for i, s in enumerate(scores):
        t = src.tracks[s.track_id]
        pid = f"P{i + 1}"
        sp = _el(plist, "score-part", id=pid)
        _el(sp, "part-name", t.name)
        inst = src.instruments.get(t.instrument_id) if t.instrument_id else None
        drum = s.clefs == ("percussion",)
        pitches = sorted({h.pitch for b in s.bars for v in b.voices.values() for x in v for h in x.heads}) if drum else [None]
        for p in pitches:
            _el(_el(sp, "score-instrument", id=f"{pid}-I{p if drum else 1}"), "instrument-name", inst.name if inst else t.name)
        for p in pitches:
            m = _el(sp, "midi-instrument", id=f"{pid}-I{p if drum else 1}")
            _el(m, "midi-channel", 10 if drum else _channel(i))
            if inst is not None and inst.engine == "fluidsynth":
                _el(m, "midi-program", inst.program + 1)
            if drum:
                _el(m, "midi-unpitched", p + 1)
        part = _el(root, "part", id=pid)
        prev = None
        for bi, b in enumerate(s.bars):
            m = _el(part, "measure", number=b.number)
            if bi == 0 and pickup:
                m.set("implicit", "yes")
            _attributes(m, s, b, prev, src, bi, pickup)
            if i == 0:
                for p in src.timing.tempo:
                    if b.start <= p.tick < b.end:
                        _tempo(m, p, b.start)
            first = True
            for (staff, voice), syms in sorted(b.voices.items()):
                if not first:
                    _el(_el(m, "backup"), "duration", b.end - b.start)
                first = False
                for x in syms:
                    _symbol(m, x, s, b, staff, voice, pid, drum)
            prev = b
    ET.indent(root)
    head = b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n'
    return head + ET.tostring(root, encoding="utf-8") + b"\n", export_losses(src, scores)


def _text(tag, text):
    e = ET.Element(tag)
    e.text = text
    return e


def _channel(i: int) -> int:
    c = i % 15 + 1
    return c + (c >= 10)


def _attributes(m, s, b, prev, src, bi, pickup) -> None:
    key = prev is None or (b.concert_fifths, b.mode) != (prev.concert_fifths, prev.mode)
    # 못갖춘마디에는 다음 마디의 박자표를 적고, 다음 마디에는 다시 적지 않는다
    meter = src.timing.meter[1] if bi == 0 and pickup else b.meter
    was = None if prev is None else src.timing.meter[1] if bi == 1 and pickup else prev.meter
    time = was is None or (was.numerator, was.denominator) != (meter.numerator, meter.denominator)
    if not (key or time):
        return
    a = _el(m, "attributes")
    if prev is None:
        _el(a, "divisions", PPQ)
    if key:
        k = _el(a, "key")
        _el(k, "fifths", b.fifths)
        _el(k, "mode", b.mode)
    if time:
        t = _el(a, "time")
        _el(t, "beats", meter.numerator)
        _el(t, "beat-type", meter.denominator)
    if prev is None:
        if len(s.clefs) > 1:
            _el(a, "staves", len(s.clefs))
        for i, c in enumerate(s.clefs):
            e = _el(a, "clef", **({"number": i + 1} if len(s.clefs) > 1 else {}))
            sign, line = CLEFS[c]
            _el(e, "sign", sign)
            if line:
                _el(e, "line", line)
        if s.transpose:
            t = _el(a, "transpose")
            _el(t, "diatonic", diatonic_of(s.transpose))
            _el(t, "chromatic", s.transpose)


def _tempo(m, p: TempoPoint, start: int) -> None:
    bpm = f"{p.bpm:.6f}".rstrip("0").rstrip(".")
    d = _el(m, "direction", placement="above")
    x = _el(_el(d, "direction-type"), "metronome")
    _el(x, "beat-unit", "quarter")
    _el(x, "per-minute", bpm)
    if p.tick > start:
        _el(d, "offset", p.tick - start, sound="yes")
    _el(d, "sound", tempo=bpm)


def _symbol(m, x, s, b, staff, voice, pid, drum) -> None:
    for k, h in enumerate(x.heads or [None]):
        n = _el(m, "note")
        if h is not None:
            n.set("dynamics", f"{h.velocity / 0.9:.2f}")
        if k:
            _el(n, "chord")
        if h is None:
            r = _el(n, "rest")
            if x.full_bar:
                r.set("measure", "yes")
        elif drum:
            step, _, octave = spell(h.pitch, 0)
            u = _el(n, "unpitched")
            _el(u, "display-step", step)
            _el(u, "display-octave", octave + 1)
        else:
            step, alter, octave = spell(h.pitch - s.transpose, b.fifths, b.mode)
            p = _el(n, "pitch")
            _el(p, "step", step)
            if alter:
                _el(p, "alter", alter)
            _el(p, "octave", octave)
        _el(n, "duration", x.ticks)
        if h is not None:
            if h.tie_from:
                _el(n, "tie", type="stop")
            if h.tie_to:
                _el(n, "tie", type="start")
            if drum:
                _el(n, "instrument", id=f"{pid}-I{h.pitch}")
        _el(n, "voice", staff * 4 + voice + 1)
        if not x.full_bar:
            _el(n, "type", x.kind)
            for _ in range(x.dots):
                _el(n, "dot")
        if x.tuplet:
            t = _el(n, "time-modification")
            _el(t, "actual-notes", 3)
            _el(t, "normal-notes", 2)
        if len(s.clefs) > 1:
            _el(n, "staff", staff + 1)
        marks = [("tied", "stop")] * (h is not None and h.tie_from) + [("tied", "start")] * (h is not None and h.tie_to)
        if k == 0:
            marks += [("tuplet", "start")] * x.tuplet_start + [("tuplet", "stop")] * x.tuplet_stop
        if marks:
            nt = _el(n, "notations")
            for tag, kind in marks:
                _el(nt, tag, type=kind)


def save_musicxml(path: Path, src, track_ids=None) -> Losses:
    """확장자가 .mxl이면 압축해 쓴다. 다 쓴 뒤 이름을 바꾸므로 실패하면 기존 파일이 남는다."""
    from ..core.fsutil import atomic_write_bytes

    data, losses = export_musicxml(src, track_ids)
    path = Path(path)
    if path.suffix.lower() == ".mxl":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("META-INF/container.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<container><rootfiles><rootfile full-path="score.musicxml" '
                                                 'media-type="application/vnd.recordare.musicxml+xml"/></rootfiles></container>\n')
            z.writestr("score.musicxml", data)
        data = buf.getvalue()
    atomic_write_bytes(path, data)
    return losses


# ---------------------------------------------------------------- 가져오기
def _unzip(data: bytes) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            c = _parse(_member(z, "META-INF/container.xml"))
            name = next(r.get("full-path") for r in c.iter() if r.tag == "rootfile")
            return _member(z, name)
    except (zipfile.BadZipFile, KeyError, StopIteration, NotImplementedError, RuntimeError, OSError) as e:
        raise SonariaError("error.score.damaged") from e


def _member(z, name) -> bytes:
    with z.open(name) as f:
        data = f.read(MAX_XML + 1)      # 압축을 푼 크기를 헤더 말고 실제로 센다
    if len(data) > MAX_XML:
        raise SonariaError("error.score.too_big")
    return data


def _parse(data: bytes):
    tree = ET.TreeBuilder()
    p = expat.ParserCreate(namespace_separator="}")

    def refuse(*_a):
        raise SonariaError("error.score.entity")
    p.EntityDeclHandler = refuse
    p.StartElementHandler = lambda tag, attrs: tree.start(tag.rsplit("}", 1)[-1], attrs)     # 이름 공간을 붙여 쓰는 프로그램이 있다
    p.EndElementHandler = lambda tag: tree.end(tag.rsplit("}", 1)[-1])
    p.CharacterDataHandler = tree.data
    try:
        p.Parse(data, True)
        return tree.close()
    except (expat.ExpatError, ValueError, LookupError, AssertionError) as e:
        raise SonariaError("error.score.damaged") from e


def _num(e, tag, default=None, kind=int):
    x = e.findtext(tag)
    if x is None or not x.strip():
        return default
    try:
        v = Fraction(x.strip())
    except (ValueError, ZeroDivisionError) as err:
        raise SonariaError("error.score.damaged") from err
    return kind(v)


def _duration(e, div) -> Fraction:
    d = _num(e, "duration", Fraction(0), Fraction)
    if d < 0 or d * PPQ / div > MAX_TICK:
        raise SonariaError("error.score.damaged")
    return d * PPQ / div


IGNORED = {"lyric": "lyrics", "slur": "slurs", "articulations": "marks", "ornaments": "marks", "technical": "marks", "fermata": "marks", "arpeggiate": "marks",
           "dynamics": "dynamics", "wedge": "dynamics", "words": "words", "rehearsal": "words", "pedal": "marks", "harmony": "harmony", "repeat": "repeats",
           "ending": "repeats", "segno": "repeats", "coda": "repeats"}


def read_musicxml(data: bytes) -> tuple[MidiImport, NotationState]:
    """(가져올 것, 적는 방법). 적는 방법의 track_id는 imp.tracks의 순번이고 ImportScore가 실제 ID로 바꾼다."""
    if len(data) > MAX_XML:
        raise SonariaError("error.score.too_big")
    if data[:4] == b"PK\x03\x04":
        data = _unzip(data)
    root = _parse(data)
    if root.tag != "score-partwise":
        raise SonariaError("error.score.timewise" if root.tag == "score-timewise" else "error.score.not_score")
    lost: Counter = Counter()
    for e in root.iter():
        if e.tag in IGNORED:
            lost[IGNORED[e.tag]] += 1
    parts = root.findall("part")
    if not parts:
        raise SonariaError("error.score.no_notes")
    starts, raw_meter, pickup = _measures(parts, lost)
    imp, notation = MidiImport(), []
    tempo, keys = {}, {}
    names = {p.get("id"): p for p in root.iter("score-part")}
    for part in parts:
        info = names.get(part.get("id"))
        it, transpose, clef = _part(part, info, starts, tempo, keys, lost)
        if not it.notes:
            lost["empty_part"] += 1
            continue
        if transpose or clef != "auto":
            notation.append(TrackNotation(track_id=str(len(imp.tracks)), transpose=transpose, clef=clef))
        imp.tracks.append(it)
        if imp.note_count > MAX_NOTES:
            raise SonariaError("error.midi.too_many_notes", limit=MAX_NOTES)
    if not imp.tracks:
        raise SonariaError("error.score.no_notes")
    imp.end_tick = max(n[1] for t in imp.tracks for n in t.notes)
    if imp.end_tick > MAX_TICK:
        raise SonariaError("error.midi.too_long")
    tempo.setdefault(0, 120.0)
    keys.setdefault(0, ("C", "major"))
    imp.tempo = tuple(TempoPoint(tick=t, bpm=tempo[t]) for t in sorted(tempo))
    imp.key = tuple(KeyPoint(tick=t, tonic=keys[t][0], mode=keys[t][1]) for t in sorted(keys))
    short = Counter()
    imp.meter = _meter_points(raw_meter, short)
    lost["meter"] += sum(short.values())
    imp.warnings = [(f"score.lost.{k}", {"count": n}) for k, n in sorted(lost.items()) if n]
    return imp, NotationState(pickup=pickup, tracks=tuple(notation))


def _measures(parts, lost) -> tuple[list[int], dict, bool]:
    """마디의 시작 tick(끝 하나 더), 박자표, 못갖춘마디 여부. 마디 길이는 모든 파트의 가장 긴 것이다."""
    n = max(len(p.findall("measure")) for p in parts)
    real, nominal, implicit = [Fraction(0)] * n, [None] * n, [False] * n
    for p in parts:
        div = Fraction(1)
        for i, m in enumerate(p.findall("measure")):
            pos = top = Fraction(0)
            for e in m:
                if e.tag == "attributes":
                    div = _num(e, "divisions", div, Fraction)
                    if div <= 0:
                        raise SonariaError("error.score.damaged")
                    t = e.find("time")
                    if t is not None and nominal[i] is None and t.find("beats") is not None:
                        try:
                            num, den = sum(int(x) for x in t.findtext("beats").split("+")), int(t.findtext("beat-type"))
                        except (ValueError, TypeError, AttributeError) as err:
                            raise SonariaError("error.score.damaged") from err
                        if 1 <= num <= 32 and den in DENOMINATORS:
                            nominal[i] = (num, den)
                        else:
                            lost["meter"] += 1
                elif e.tag == "note" and e.find("chord") is None and e.find("grace") is None or e.tag == "forward":
                    pos += _duration(e, div)
                elif e.tag == "backup":
                    pos = max(Fraction(0), pos - _duration(e, div))
                top = max(top, pos)
            real[i] = max(real[i], top)
            implicit[i] |= m.get("implicit") == "yes" or (i == 0 and m.get("number") == "0")
    starts, raw, cur, at, shown = [0], {}, (4, 4), 0, None
    for i in range(n):
        cur = nominal[i] or cur
        full = WHOLE // cur[1] * cur[0]
        size = round(real[i])
        meter = cur
        if size == 0 or (size < full and not implicit[i]):
            size = full
        if size != full:
            d = next((d for d in (cur[1], *DENOMINATORS) if size % (WHOLE // d) == 0 and size // (WHOLE // d) <= 32), None)
            if d is None:               # 박자표로 적을 수 없는 길이는 채운다
                lost["meter"] += 1
                size = max(full, -(-size // full) * full)
            else:
                meter = (size // (WHOLE // d), d)
                lost["meter"] += i > 0 or size > full
        if meter != shown:
            raw[at] = (meter[0], meter[1].bit_length() - 1)
            shown = meter
        at += size
        starts.append(at)
    return starts, raw, n > 1 and implicit[0] and starts[1] < WHOLE // cur[1] * cur[0] and len(raw) > 1


def _part(part, info, starts, tempo, keys, lost):
    name = (info.findtext("part-name") if info is not None else "") or ""
    midi = info.find("midi-instrument") if info is not None else None
    drums = {m.get("id"): _num(m, "midi-unpitched", 1) - 1 for m in (info.findall("midi-instrument") if info is not None else [])
             if m.find("midi-unpitched") is not None}
    program = _num(midi, "midi-program") if midi is not None else None
    channel = _num(midi, "midi-channel", 1) if midi is not None else 1
    it = ImportedTrack((name.strip() or tr("score.part_name"))[:128], 9 if channel == 10 or drums else 0, [],
                       program=min(127, max(0, program - 1)) if program is not None else None)
    div, transpose, transpose_now, clefs = Fraction(1), 0, 0, {}
    open_: dict[int, list] = {}
    for i, m in enumerate(part.findall("measure")):
        base, pos, onset = starts[i], Fraction(0), Fraction(0)
        for e in m:
            if e.tag == "attributes":
                div = _num(e, "divisions", div, Fraction)
                t = e.find("transpose")
                if t is not None:
                    new = max(-36, min(36, _num(t, "chromatic", 0) + 12 * _num(t, "octave-change", 0)))
                    if it.notes and new != transpose:
                        lost["transpose"] += 1      # 곡 중간의 악기 바꿈. 소리는 맞고 적는 방법은 처음 것이다
                    transpose_now = new
                    if not it.notes:
                        transpose = new
                for c in e.findall("clef"):
                    clefs.setdefault(c.get("number", "1"), (c.findtext("sign"), _num(c, "line", 0)))
                k = e.find("key")
                if k is not None and k.find("fifths") is not None and it.channel != 9:
                    f = _num(k, "fifths", 0) - written_shift(transpose_now)
                    f += 12 if f < -7 else -12 if f > 7 else 0
                    mode = (k.findtext("mode") or "major").strip()
                    keys.setdefault(base + round(pos), _key(max(-7, min(7, f)), mode if mode in MODES else "major"))
            elif e.tag in ("direction", "sound"):
                s = e if e.tag == "sound" else e.find("sound")
                off = _num(e, "offset", Fraction(0), Fraction) * PPQ / div
                if s is not None and s.get("tempo"):
                    try:
                        bpm = float(s.get("tempo"))
                    except ValueError:
                        continue
                    if BPM_MIN <= bpm <= BPM_MAX:
                        tempo.setdefault(max(0, base + round(pos + off)), bpm)
                    else:
                        lost["tempo"] += 1
            elif e.tag == "backup":
                pos = max(Fraction(0), pos - _duration(e, div))
            elif e.tag == "forward":
                pos += _duration(e, div)
            elif e.tag == "note":
                if e.find("grace") is not None:
                    lost["grace"] += 1
                    continue
                d = _duration(e, div)
                if e.find("chord") is None:
                    onset = pos
                    pos += d
                if e.find("rest") is not None or e.find("cue") is not None:
                    continue
                pitch = _pitch(e, drums, transpose_now)
                if pitch is None or not 0 <= pitch <= 127:
                    lost["pitch"] += 1
                    continue
                a, b = base + round(onset), base + round(onset + d)
                lost["rounded"] += onset.denominator != 1 or d.denominator != 1
                ties = {t.get("type") for t in e.findall("tie")}
                held = next((h for h in open_.get(pitch, []) if h[1] == a), None) if "stop" in ties else None
                if held is not None:
                    held[1] = max(b, a + 1)
                    if "start" not in ties:
                        open_[pitch].remove(held)
                    continue
                try:
                    vel = max(1, min(127, round(float(e.get("dynamics", "88.89")) * 0.9)))
                except ValueError:
                    vel = 80
                nt = [a, max(b, a + 1), 0, pitch, vel]
                it.notes.append(nt)
                if "start" in ties:
                    open_.setdefault(pitch, []).append(nt)
    it.notes = sorted((a, b, b, p, v) for a, b, _, p, v in it.notes)
    return it, 0 if it.drum else transpose, _clef(clefs)


def _pitch(e, drums, transpose):
    p = e.find("pitch")
    if p is not None:
        step = (p.findtext("step") or "").strip()
        if step not in STEPS or not step:
            return None
        alter = _num(p, "alter", Fraction(0), Fraction)
        return round(STEP_PC[STEPS.index(step)] + alter) + 12 * (_num(p, "octave", 4) + 1) + transpose
    i = e.find("instrument")
    return drums.get(i.get("id")) if i is not None else next(iter(drums.values()), None) if len(drums) == 1 else None


def _clef(clefs) -> str:
    if len(clefs) > 1:
        return "grand"
    got = next(iter(clefs.values()), None)
    return next((k for k, v in CLEFS.items() if v == got and k != "percussion"), "auto")


def _key(fifths: int, mode: str) -> tuple[str, str]:
    f = fifths - MODE_SHIFT[mode]
    if mode in ("minor", "aeolian"):
        return MINOR[fifths + 7], mode
    f += 12 if f < -7 else -12 if f > 7 else 0
    return MAJOR[f + 7], mode


class ImportScore(ImportSong):
    """읽은 악보를 새 트랙들로 더하고, 이조와 음자리표를 함께 적어 둔다."""
    label_key = "cmd.import_score"

    def __init__(self, imp: MidiImport, notation: NotationState, *, use_timing: bool, timing):
        super().__init__(imp, use_timing=use_timing, pedal=False, timing=timing)
        self.use_timing = use_timing
        self.pickup = notation.pickup
        self.notation = tuple(n.model_copy(update={"track_id": self.tracks[int(n.track_id)].id}) for n in notation.tracks)

    def run(self, doc, tx) -> None:
        super().run(doc, tx)
        old = doc.extensions.notation
        new = NotationState(pickup=self.pickup if self.use_timing else old.pickup, tracks=(*old.tracks, *self.notation))
        if new != old:
            tx.set_attr("extensions", doc.extensions.model_copy(update={"notation": new}))
