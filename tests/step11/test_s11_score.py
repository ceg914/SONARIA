"""STEP 11: 악보 계산과 MusicXML 왕복."""
import io
import random
import zipfile

import pytest

from sonaria.commands.edits import AddClip, AddNotes, AddTrack, AssignInstrument, SetTiming
from sonaria.core.errors import SonariaError
from sonaria.interchange.musicxml import ImportScore, export_musicxml, read_musicxml, save_musicxml
from sonaria.model.entities import Clip, Instrument, Note, NotationState, Track, TrackNotation
from sonaria.model.timebase import KeyPoint, MeterPoint, TempoPoint
from sonaria.notation.score import diatonic_of, spell, track_score, written_shift
from sonaria.storage.session import ProjectSession

Q = 960


def song(tmp_path, tracks, name="곡", *, meter=((0, 4, 4),), key=((0, "C", "major"),), tempo=((0, 120.0),), pickup=False, notation=()):
    """tracks: {ID: (분류, [(시작, 길이, 음높이, 세기)])}"""
    s = ProjectSession.create(tmp_path, name)
    h = s.history
    t = s.doc.timing.model_copy(update={"meter": tuple(MeterPoint(tick=a, numerator=n, denominator=d) for a, n, d in meter),
                                        "key": tuple(KeyPoint(tick=a, tonic=x, mode=m) for a, x, m in key),
                                        "tempo": tuple(TempoPoint(tick=a, bpm=b) for a, b in tempo)})
    h.execute(SetTiming(t))
    for tid, (cat, notes) in tracks.items():
        h.execute(AddTrack(Track(id=tid, name=f"트랙 {tid}", category=cat)))
        h.execute(AssignInstrument(tid, Instrument(id=f"i{tid}", name="악기", engine="fluidsynth", source_kind="library", source="fluidr3.gm", program=40)))
        h.execute(AddClip(Clip(id=f"c{tid}", track_id=tid, name="", start_tick=0, length_tick=max(a + n for a, n, *_ in notes) + 4 * Q)))
        h.execute(AddNotes([Note(id=f"{tid}{i}", clip_id=f"c{tid}", start_tick=a, length_tick=n, pitch=p, velocity=v) for i, (a, n, p, v) in enumerate(notes)]))
    s.doc.extensions = s.doc.extensions.model_copy(update={"notation": NotationState(pickup=pickup, tracks=tuple(notation))})
    return s


def sounding(doc, tid):
    return sorted((doc.clips[n.clip_id].start_tick + n.start_tick, n.length_tick, n.pitch, n.velocity) for n in doc.notes.values() if doc.clips[n.clip_id].track_id == tid)


def round_trip(s, tmp_path):
    data, losses = export_musicxml(s.doc.snapshot())
    imp, notation = read_musicxml(data)
    b = ProjectSession.create(tmp_path, "돌아온 곡")
    b.history.execute(ImportScore(imp, notation, use_timing=True, timing=b.doc.timing))
    return b, losses, imp


CHORDS = [(0, 2 * Q, p, 90) for p in (60, 64, 67)] + [(2 * Q, Q, 62, 70), (3 * Q + 480, 480 + 2 * Q, 65, 100), (8 * Q, 6 * Q, 72, 40)]
TRIPLETS = [(k * 320, 320, 60 + k, 80) for k in range(6)] + [(2 * Q, 640, 70, 80), (2 * Q + 640, 320, 71, 80), (3 * Q, 160, 72, 80), (3 * Q + 160, 160, 73, 80), (3 * Q + 320, 640, 74, 80)]
CASES = {
    "chords_rests_ties": dict(tracks={"a": ("strings", CHORDS)}),
    "triplets": dict(tracks={"a": ("strings", TRIPLETS)}),
    "voices": dict(tracks={"a": ("strings", [(0, 4 * Q, 60, 80), (0, Q, 72, 80), (Q, Q, 74, 80), (Q + 480, 2 * Q, 67, 80), (3 * Q, Q, 76, 80)])}),
    "piano": dict(tracks={"a": ("keys", [(0, Q, 72, 80), (0, 2 * Q, 40, 80), (Q, Q, 76, 80), (0, 4 * Q, 36, 80)])}),
    "transposing": dict(tracks={"a": ("woodwinds", CHORDS), "b": ("brass", TRIPLETS)}, key=((0, "Eb", "major"), (4 * Q, "F#", "minor")),
                        notation=(TrackNotation(track_id="a", transpose=-2), TrackNotation(track_id="b", transpose=-7, clef="treble"))),
    "meters": dict(tracks={"a": ("strings", [(k * 480, 480, 60 + k % 12, 80) for k in range(40)])}, meter=((0, 4, 4), (4 * Q, 6, 8), (10 * Q, 5, 8), (12 * Q + 480, 3, 4)),
                   tempo=((0, 97.5), (5 * Q + 100, 141.25))),
    "pickup": dict(tracks={"a": ("strings", [(0, Q, 67, 80), (Q, 2 * Q, 72, 80), (3 * Q, 2 * Q, 71, 80), (5 * Q, 4 * Q, 72, 80)])}, meter=((0, 1, 4), (Q, 4, 4)), pickup=True),
    "drums": dict(tracks={"a": ("percussion", [(0, 480, 36, 100), (480, 480, 42, 60), (Q, 480, 38, 100), (Q, 480, 42, 60)])}),
}


@pytest.mark.parametrize("name", CASES)
def test_round_trip_keeps_every_note_and_the_timing(tmp_path, name):
    (tmp_path / "a").mkdir()
    a = song(tmp_path / "a", **CASES[name])
    b, losses, imp = round_trip(a, tmp_path)
    assert not losses and not imp.warnings
    for x, y in zip(a.doc.track_order, b.doc.track_order, strict=True):
        assert sounding(a.doc, x) == sounding(b.doc, y)
    ta, tb = a.doc.timing, b.doc.timing
    assert (ta.meter, ta.key, ta.tempo) == (tb.meter, tb.key, tb.tempo)
    na, nb = a.doc.extensions.notation, b.doc.extensions.notation
    assert na.pickup == nb.pickup and [t.transpose for t in na.tracks] == [t.transpose for t in nb.tracks if t.transpose]
    assert export_musicxml(b.doc.snapshot())[0].count(b"<note") == export_musicxml(a.doc.snapshot())[0].count(b"<note")


def test_bars_are_full_and_symbols_are_writable(tmp_path):
    """무작위 연주도 마디가 빈틈없이 채워지고, 적을 수 있는 길이만 쓴다. 문서는 그대로다."""
    values = {"breve": 7680, "whole": 3840, "half": 1920, "quarter": 960, "eighth": 480, "16th": 240, "32nd": 120}
    for seed in range(40):
        r = random.Random(seed)
        meter = r.choice([((0, 4, 4),), ((0, 3, 4), (3 * Q, 7, 8)), ((0, 6, 8),), ((0, 2, 2), (4 * Q, 5, 4)), ((0, 3, 32), (360, 4, 4))])
        notes = [(r.randrange(12 * Q), r.randrange(20, 3 * Q), r.randrange(30, 90), 80) for _ in range(40)]
        (d := tmp_path / str(seed)).mkdir()
        s = song(d, {"a": (r.choice(["keys", "strings"]), notes)}, meter=meter)
        snap = s.doc.snapshot()
        before = snap.to_parts()
        t = track_score(snap, "a")
        ids = set()
        for b in t.bars:
            for v in b.voices.values():
                assert v[0].tick == b.start and v[-1].tick + v[-1].ticks == b.end
                assert all(x.tick + x.ticks == y.tick for x, y in zip(v, v[1:]))
                for x in v:
                    ids |= {h.note_id for h in x.heads}
                    if not x.full_bar:
                        base = values[x.kind]
                        assert x.ticks == (base * 2 // 3 if x.tuplet else base * 3 // 2 if x.dots else base)
        assert len(ids) + t.merged >= len(notes) - t.cut and max(k[1] for b in t.bars for k in b.voices) < 4
        assert snap.to_parts() == before
        read_musicxml(export_musicxml(snap)[0])


def test_human_timing_is_written_cleanly_but_kept(tmp_path):
    clean = [(k * 480, 480, 60 + k % 5, 80) for k in range(16)] + [(8 * Q + k * 320, 320, 70, 80) for k in range(6)] + [(10 * Q + k * 240, 240, 65, 80) for k in range(8)]
    for seed in range(30):
        r = random.Random(seed)
        played = [(max(0, a + r.randint(-25, 25)), n - r.randint(30, 60), p, v) for a, n, p, v in clean]
        (d := tmp_path / str(seed)).mkdir()
        s = song(d, {"a": ("strings", played)})
        before = sounding(s.doc, "a")
        data, losses = export_musicxml(s.doc.snapshot())
        imp, _ = read_musicxml(data)
        assert [n[0] for n in imp.tracks[0].notes] == [n[0] for n in clean]
        assert sounding(s.doc, "a") == before and dict(losses)["score.loss.moved"]["ticks"] <= 25


def test_names_follow_the_key_and_the_transposition():
    assert [spell(61, f)[:2] for f in (0, 2, -3, 7)] == [("C", 1), ("C", 1), ("D", -1), ("C", 1)]
    assert spell(64, -3) == ("E", 0, 4) and spell(68, 0) == ("A", -1, 4) and spell(68, 0, "minor") == ("G", 1, 4) and spell(71, -3, "minor") == ("B", 0, 4)
    assert spell(60, 7) == ("B", 1, 3) and spell(59, -7) == ("C", -1, 4)
    assert [(written_shift(t), diatonic_of(t)) for t in (-2, -3, -7, -9, -12, 12, -14, 0)] == [(2, -1), (-3, -2), (1, -4), (3, -5), (0, -7), (0, 7), (2, -8), (0, 0)]


def test_what_is_lost_is_told(tmp_path):
    s = song(tmp_path, {"a": ("strings", [(0, Q, 60, 80), (0, Q, 60, 90), (55, Q, 64, 80)])})
    s.history.execute(AddTrack(Track(id="x", name="소리", kind="audio")))
    keys = {k for k, _ in export_musicxml(s.doc.snapshot())[1]}
    assert keys == {"score.loss.moved", "score.loss.merged", "score.loss.audio"}


def xml(body, head=""):
    return f'<?xml version="1.0"?>{head}<score-partwise><part-list><score-part id="P1"><part-name>A</part-name></score-part></part-list><part id="P1">{body}</part></score-partwise>'.encode()


NOTE = "<note><pitch><step>C</step><octave>4</octave></pitch><duration>{d}</duration>{x}</note>"
ATTR = "<attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time></attributes>"


def test_foreign_elements_are_counted_and_the_rest_is_read():
    body = (f"<measure number='1'>{ATTR}<direction><direction-type><words>빠르게</words></direction-type><sound tempo='140'/></direction>"
            + "<note><grace/><pitch><step>D</step><octave>4</octave></pitch></note>" + NOTE.format(d=2, x="<lyric><text>가</text></lyric><notations><slur type='start'/></notations>")
            + NOTE.format(d=6, x="") + "<barline><repeat direction='backward'/></barline></measure>"
            + f"<measure number='2'>{NOTE.format(d=2, x='')}</measure><measure number='3'>{NOTE.format(d=8, x='')}</measure>")
    imp, _ = read_musicxml(xml(body))
    assert [n[:2] for n in imp.tracks[0].notes] == [(0, Q), (Q, 4 * Q), (4 * Q, 5 * Q), (8 * Q, 12 * Q)] and imp.tempo[0].bpm == 140
    assert {k.split(".")[-1] for k, _ in imp.warnings} == {"words", "grace", "lyrics", "slurs", "repeats"}


def test_hostile_and_broken_files_are_refused(tmp_path):
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/container.xml", "<container><rootfiles><rootfile full-path='a'/></rootfiles></container>")
        z.writestr("a", b" " * (65 << 20))
    one = f"<measure>{ATTR}{NOTE.format(d='{d}', x='')}</measure>"
    cases = {
        "error.score.entity": xml(one.format(d=1), '<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]>'),
        "error.score.too_big": bomb.getvalue(),
        "error.score.timewise": b"<score-timewise/>",
        "error.score.not_score": b"<html/>",
        "error.score.no_notes": xml("<measure/>"),
    }
    for key, data in cases.items():
        with pytest.raises(SonariaError) as e:
            read_musicxml(data)
        assert e.value.code == key
    for data in (b"", b"PK\x03\x04junk", b"<a", xml(one.format(d="x")), xml(one.format(d=-1)), xml(one.format(d="1/0")), xml(one.format(d="99999999999")),
                 xml(one.format(d=1).replace("<divisions>2", "<divisions>0"))):
        with pytest.raises(SonariaError) as e:
            read_musicxml(data)
        assert e.value.code == "error.score.damaged"


def test_compressed_file_and_undo(tmp_path):
    s = song(tmp_path, **CASES["transposing"])
    out = tmp_path / "악보 파일.mxl"
    save_musicxml(out, s.doc.snapshot())
    imp, notation = read_musicxml(out.read_bytes())
    (tmp_path / "b").mkdir()
    b = ProjectSession.create(tmp_path / "b", "곡")
    b.history.execute(ImportScore(imp, notation, use_timing=False, timing=b.doc.timing))
    assert len(b.doc.tracks) == 2 and b.doc.timing.key[0].tonic == "C" and b.doc.extensions.notation.tracks
    first = b.doc.extensions.notation
    b.save()
    assert ProjectSession.open(b.root).session.doc.extensions.notation == first
    b.history.undo()
    assert not b.doc.tracks and b.doc.extensions.notation == NotationState()
    b.history.redo()
    assert b.doc.extensions.notation == first
