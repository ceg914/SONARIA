"""STEP 4 4-03 MIDI 가져오기·내보내기. Mido는 독립 구현으로 서로 대조하는 데만 쓴다."""
from __future__ import annotations

import io
import random

import mido
import pytest
from PySide6.QtWidgets import QDialog, QMessageBox

from sonaria.commands.base import CommandHistory
from sonaria.commands.edits import AddClip, AddNotes, AddTrack, AssignInstrument, SetExpression
from sonaria.core.errors import SonariaError
from sonaria.interchange import midi as M
from sonaria.interchange.smf import read_smf, write_smf
from sonaria.model.document import new_document, validate_document
from sonaria.model.entities import ChannelStrip, Clip, Instrument, KeyPoint, Marker, MeterPoint, Note, NoteExpression, TempoPoint, Timing, Track, new_id
from tests.step3.test_s3_library import _wait
from tests.step4.test_s4_edit import _heard

pytestmark = pytest.mark.usefixtures("qapp")
Msg, Meta = mido.Message, mido.MetaMessage


def _file(*tracks, div=480, type_=1) -> bytes:
    """tracks: (절대 tick, 메시지) 목록들."""
    f = mido.MidiFile(type=type_, ticks_per_beat=div, charset="utf-8")
    for evs in tracks:
        t, last = mido.MidiTrack(), 0
        for tick, m in evs:
            t.append(m.copy(time=tick - last))
            last = tick
        f.tracks.append(t)
    b = io.BytesIO()
    f.save(file=b)
    return b.getvalue()


def _on(p, v=80, ch=0):
    return Msg("note_on", note=p, velocity=v, channel=ch)


def _off(p, ch=0):
    return Msg("note_off", note=p, channel=ch)


def _warn(imp):
    return {k.rsplit(".", 1)[1]: p.get("count", True) for k, p in imp.warnings}


def _load(data, use_timing=True, pedal=True):
    doc = new_document("t")
    h = CommandHistory(doc)
    h.execute(M.ImportSong(M.read_midi(data), use_timing=use_timing, pedal=pedal, timing=doc.timing))
    assert validate_document(doc) == []
    return doc, h


def test_import_basics():
    data = _file([(0, Meta("track_name", name="머리")), (0, Meta("set_tempo", tempo=500000)), (0, Meta("time_signature", numerator=3, denominator=4)),
                  (0, Meta("key_signature", key="F#m")), (1440, Meta("set_tempo", tempo=750000)), (1440, Meta("marker", text="둘째")),
                  (2880, Meta("time_signature", numerator=6, denominator=8))],
                 [(0, Meta("track_name", name="현악")), (0, Msg("program_change", program=48, channel=2)), (0, Msg("control_change", control=7, value=64, channel=2)),
                  (0, Msg("control_change", control=10, value=127, channel=2)), (1440, _on(60, 90, 2)), (1680, _on(64, 70, 2)), (1920, _off(60, 2)),
                  (1920, _on(64, 0, 2))],
                 [(0, _on(36, 100, 9)), (120, _off(36, 9))])
    imp = M.read_midi(data)
    assert imp.warnings == [] and [t.bpm for t in imp.tempo] == [120, 80] and [t.tick for t in imp.tempo] == [0, 2880]
    assert [(p.tick, p.numerator, p.denominator) for p in imp.meter] == [(0, 3, 4), (5760, 6, 8)] and (imp.key[0].tonic, imp.key[0].mode) == ("F#", "minor")
    doc, h = _load(data)
    a, d = (doc.tracks[i] for i in doc.track_order)
    assert (a.name, a.category, d.category) == ("현악", "strings", "percussion")
    assert (doc.instruments[a.instrument_id].bank, doc.instruments[a.instrument_id].program, doc.instruments[d.instrument_id].bank) == (0, 48, 128)
    assert -12 < doc.mix[a.id].gain_db < -11.8 and doc.mix[a.id].pan == 1
    assert _heard(doc) == [(0, 240, 36, 100), (2880, 3840, 60, 90), (3360, 3840, 64, 70)]
    c = doc.clips_in_track(a.id)[0]
    assert (c.start_tick, c.length_tick) == (2880, 2880) and [m.name for m in doc.markers.values()] == ["둘째"]
    st = doc.state_hash()
    h.undo()
    assert not (doc.tracks or doc.clips or doc.notes or doc.instruments or doc.markers or doc.mix) and doc.timing == Timing()
    h.redo()
    assert doc.state_hash() == st
    doc2, _ = _load(data, use_timing=False)
    assert doc2.timing == Timing() and not doc2.markers and _heard(doc2) == _heard(doc)


def test_overlap_edges_and_hanging():
    imp = M.read_midi(_file([(0, _on(60, 1)), (100, _on(60, 2)), (200, _off(60)), (300, _off(60)),       # 겹침: 먼저 켜진 음이 먼저 끝난다
                             (400, _on(62)), (400, _off(62)),                                            # 길이 0
                             (500, _on(64)), (600, _on(64)), (600, _off(64)), (700, _off(64)),           # 끄기보다 켜기가 먼저 온 경계
                             (800, _off(65)), (900, _on(127)), (1000, Meta("lyrics", text="가"))], div=960))
    assert [n[:2] + n[3:] for n in imp.tracks[0].notes] == [(0, 200, 60, 1), (100, 300, 60, 2), (400, 401, 62, 80), (500, 600, 64, 80), (600, 700, 64, 80),
                                                           (900, 1000, 127, 80)]
    assert _warn(imp) == {"zero_length": 1, "stray_off": 1, "hanging": 1, "lyrics": 1}
    imp = M.read_midi(_file([(0, _on(60)), (1, _off(60)), (7, _on(60)), (14, _off(60))], div=7))
    assert _warn(imp) == {"rounded": 1} and [n[:2] for n in imp.tracks[0].notes] == [(0, 137), (960, 1920)]


def test_format0_and_smpte():
    data = _file([(0, Meta("track_name", name="합주")), (0, _on(60, ch=0)), (0, _on(50, ch=1)), (480, _off(60, 0)), (480, _off(50, 1))], type_=0)
    assert [(t.name, t.channel) for t in M.read_midi(data).tracks] == [("합주 (1)", 0), ("합주 (2)", 1)]
    raw = bytearray(_file([(0, Meta("set_tempo", tempo=1000000)), (0, _on(60)), (1000, _off(60))]))
    raw[12:14] = bytes((256 - 25, 40))                       # 25 fps × 40 = 1 tick이 1 ms
    imp = M.read_midi(bytes(raw))
    assert imp.tracks[0].notes[0][:2] == (0, 1920) and imp.tempo == (TempoPoint(tick=0, bpm=120),) and "smpte" in _warn(imp)


def test_meter_and_tempo_limits():
    ts = lambda n, d: Meta("time_signature", numerator=n, denominator=d)
    imp = M.read_midi(_file([(0, _on(60)), (0, ts(4, 4)), (960, _off(60)), (480 * 6, ts(7, 8)), (480 * 6 + 1, ts(3, 4)), (480 * 6 + 840, ts(64, 4)),
                             (5000, Meta("set_tempo", tempo=5_000_000))]))
    assert [(p.tick, p.numerator, p.denominator) for p in imp.meter] == [(0, 4, 4), (3840, 2, 4), (5760, 7, 8)]   # 둘째 마디가 2/4가 된다
    assert _warn(imp) == {"meter_position": 1, "meter_range": 1, "short_bar": 1, "tempo_range": 1} and imp.tempo[-1].bpm == 20
    with pytest.raises(SonariaError) as e:
        M.read_midi(_file([(0, _on(60)), (0x0FFFFFFF, _off(60))]))
    assert e.value.code == "error.midi.too_long"


def test_pedal():
    cc = lambda v: Msg("control_change", control=64, value=v)
    data = _file([(0, cc(63)), (0, _on(60)), (100, _off(60)), (200, cc(64)), (210, cc(127)), (300, _on(62)), (400, _off(62)), (500, _on(62)), (600, _off(62)),
                  (650, _on(64)), (700, cc(1)), (800, _off(64)), (900, cc(100)), (950, _on(65)), (960, _off(65)), (1200, cc(100))], div=960)
    imp = M.read_midi(data)
    assert imp.has_pedal and imp.warnings == []
    # 64 아래는 떼인 것, 64부터 밟은 것(TD-54). 다시 친 자리에서 끊고, 뗀 자리에서 끝난다. 밟은 채 끝나면 트랙 끝까지
    assert [(n[3], n[1], n[2]) for n in imp.tracks[0].notes] == [(60, 100, 100), (62, 400, 500), (62, 600, 700), (64, 800, 800), (65, 960, 1200)]
    assert [s[1] for s in _heard(_load(data)[0])] == [100, 500, 700, 800, 1200] and [s[1] for s in _heard(_load(data, pedal=False)[0])] == [100, 400, 600, 800, 960]


def _codes(data):
    try:
        return M.read_midi(data)
    except SonariaError as e:
        assert e.message != e.code
        return e.code


def test_damaged_files():
    good = _file([(0, _on(60)), (480, _off(60)), (480, _on(62)), (960, _off(62))], [(0, _on(50)), (480, _off(50))])
    for bad, code in ((b"", "not_midi"), (b"RIFF1234WAVE", "not_midi"), (good[:10], "header"), (good[:14], "no_notes"), (good[:12] + b"\0\0" + good[14:], "header"),
                      (good[:9] + b"\2" + good[10:], "format2"), (good[:9] + b"\3" + good[10:], "header")):
        assert _codes(bad) == f"error.midi.{code}"
    assert _warn(_codes(good[:-20]))["missing_tracks"] == 1
    cut = _codes(good[:-6])
    assert _warn(cut)["damaged"] and cut.note_count == 3
    assert _codes(b"RIFF\0\0\0\0RMIDdata\0\0\0\0" + good).note_count == 3
    rnd = random.Random(4)
    seen = set()
    for k in range(3000):                                    # 어떤 바이트가 와도 정해진 오류나 유효한 문서만 나온다
        b = bytearray(good)
        for _ in range(rnd.randint(1, 4)):
            b[rnd.randrange(len(b))] = rnd.randrange(256)
        r = _codes(bytes(b[:rnd.randint(1, len(b))] if k % 3 == 0 else b))
        seen.add(r if isinstance(r, str) else "ok")
        if not isinstance(r, str):
            doc = new_document("t")
            CommandHistory(doc).execute(M.ImportSong(r, use_timing=True, pedal=True, timing=doc.timing))
            assert validate_document(doc) == []
    assert "ok" in seen and len(seen) >= 4


def _song(rnd):
    doc = new_document("왕복")
    doc.set_timing(Timing(tempo=tuple(TempoPoint(tick=t * 700, bpm=rnd.choice((60.5, 97.3, 133, 400))) for t in range(5)),
                          meter=(MeterPoint(tick=0, numerator=7, denominator=8), MeterPoint(tick=3360 * 2, numerator=5, denominator=4)),
                          key=(KeyPoint(tick=0, tonic="Eb", mode="minor"), KeyPoint(tick=960, tonic="B", mode="major"))))
    h = CommandHistory(doc)
    for i in range(18):
        t = Track(id=new_id(), name=f"트랙 {i}")
        h.execute(AddTrack(t, strip=ChannelStrip(track_id=t.id, gain_db=-6, pan=-0.5)))
        if i < 3:
            h.execute(AssignInstrument(t.id, Instrument(id=new_id(), name="g", engine="fluidsynth", source_kind="library", source="fluidr3.gm",
                                                        bank=128 if i == 2 else 0, program=[40, 73, 0][i])))
        for start in (0, 6720):
            c = Clip(id=new_id(), track_id=t.id, start_tick=start, length_tick=6720)
            h.execute(AddClip(c))
            h.execute(AddNotes([Note(id=new_id(), clip_id=c.id, pitch=p, start_tick=k * 600 + rnd.randrange(300), length_tick=rnd.randint(1, 300),
                                     velocity=rnd.randint(1, 127)) for k in range(8) for p in rnd.sample(range(128), 3)]))
    return doc, h


def test_round_trip_and_mido_agree():
    doc, h = _song(random.Random(1))
    m = Marker(id=new_id(), tick=960, name="가")
    doc.markers[m.id] = m
    data, losses = M.export_midi(doc)
    assert dict(losses) == {"midi.out.channels": {"count": 2}, "midi.out.clips": {"count": 18}}
    back, _ = _load(data)
    assert _heard(back) == _heard(doc)
    assert [back.tracks[i].name for i in back.track_order] == [doc.tracks[i].name for i in doc.track_order]
    assert back.timing.meter == doc.timing.meter and back.timing.key == doc.timing.key and [x.name for x in back.markers.values()] == ["가"]
    assert all(a.tick == b.tick and abs(a.bpm - b.bpm) < 0.001 for a, b in zip(back.timing.tempo, doc.timing.tempo, strict=True))
    assert all(abs(s.gain_db + 6) < 0.1 and abs(s.pan + 0.5) < 0.01 for s in back.mix.values())
    assert sorted((i.bank, i.program) for i in back.instruments.values()) == [(0, 40), (0, 73), (128, 0)]
    assert M.read_midi(M.export_midi(back.snapshot())[0]).tracks == M.read_midi(data).tracks
    f = mido.MidiFile(file=io.BytesIO(data), charset="utf-8")       # 독립 구현이 같은 음을 읽는다
    got = []
    for tk in f.tracks:
        t, on = 0, {}
        for msg in tk:
            t += msg.time
            if msg.type == "note_on":
                on.setdefault(msg.note, []).append((t, msg.velocity))
            elif msg.type == "note_off":
                s, v = on[msg.note].pop(0)
                got.append((s, t, msg.note, v))
    assert sorted(got) == _heard(doc) and f.type == 1 and f.ticks_per_beat == 960
    assert {m.channel for m in f.tracks[3] if m.type == "note_on"} == {9}


def test_export_losses():
    doc = new_document("t")
    h = CommandHistory(doc)
    t = Track(id=new_id(), name="a")
    h.execute(AddTrack(t, strip=ChannelStrip(track_id=t.id, gain_db=6, mute=True)))
    h.execute(AddTrack(Track(id=new_id(), name="소리", kind="audio")))
    c = Clip(id=new_id(), track_id=t.id, start_tick=960, length_tick=1920)
    h.execute(AddClip(c))
    n = [Note(id=new_id(), clip_id=c.id, pitch=60, start_tick=s, length_tick=ln, velocity=80, tuning_cents=x)
         for s, ln, x in ((0, 960, 0), (240, 240, 0), (1800, 960, 10))]
    h.execute(AddNotes(n))
    h.execute(SetExpression(n[1].id, NoteExpression(note_id=n[1].id, velocity=33, length_scale=2, articulation="staccato")))
    played, lp = M.export_midi(doc)
    written, lw = M.export_midi(doc, expressive=False)
    lp, lw = ({k[9:]: p["count"] for k, p in x} for x in (lp, lw))
    assert lp == {"articulation": 1, "audio_track": 1, "cut": 1, "expression_baked": 1, "gain": 1, "mute": 1, "overlap": 2, "tuning": 1}
    assert lw["expression"] == 1 and "expression_baked" not in lw and lw["overlap"] == 2
    assert [s[2:] for s in _heard(_load(written)[0])] == [(60, 80)] * 3
    assert [s for s in _heard(_load(written)[0])] == [(960, 1440, 60, 80), (1200, 1920, 60, 80), (2760, 2880, 60, 80)]    # 겹친 음의 끝이 서로 바뀐다(알림)
    assert (33 in [s[3] for s in _heard(_load(played)[0])]) and doc.notes[n[0].id] == n[0]


def test_every_key_round_trips():
    from sonaria.model.timebase import MODES, TONICS

    for tonic in TONICS:
        for mode in MODES:
            b, exact = M._key_bytes(KeyPoint(tick=0, tonic=tonic, mode=mode))
            sf = b[0] - 256 if b[0] > 127 else b[0]
            assert -7 <= sf <= 7
            assert exact == (((M.MINOR if b[1] else M.MAJOR)[sf + 7], "minor" if b[1] else "major") == (tonic, mode))


def test_smf_writer_vlq():
    f = read_smf(write_smf([[(t, bytes((0x90, 60, 1))) for t in (0, 127, 128, 16384, 2097152, 0x0FFFFFFF)]], 960))
    assert [e[0] for e in f.tracks[0].events] == [0, 127, 128, 16384, 2097152, 0x0FFFFFFF] and not f.damaged


def test_window_import_export(qapp, make_window, tmp_path, monkeypatch):
    _ctx, w = make_window()
    assert not w.actions_["file.import_midi"].isEnabled()
    w.create_project(tmp_path, "한글 곡")
    assert w.actions_["file.import_midi"].isEnabled() and w.actions_["file.export_midi"].isEnabled()
    src = tmp_path / "원본 파일.mid"
    cc = Msg("control_change", control=64, value=127)
    src.write_bytes(_file([(0, Meta("set_tempo", tempo=600000)), (0, cc), (0, _on(60)), (240, _off(60)), (1920, _on(64)), (2400, _off(64))]))
    shown, seen = [], []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    from sonaria.ui.midi_ui import MidiDialog

    monkeypatch.setattr(MidiDialog, "exec", lambda d: seen.append(d) or QDialog.Accepted)
    before = w.session.doc.state_hash()
    w.midi.import_file(src)
    _wait(qapp, lambda: w.session.doc.notes)
    doc = w.session.doc
    assert seen[0].value("timing") and seen[0].value("pedal") and doc.timing.tempo[0].bpm == 100 and w.bpm.value() == 100
    assert _heard(doc) == [(0, 4800, 60, 80), (3840, 4800, 64, 80)] and w.sel_clip in doc.clips
    dst = tmp_path / "나간 파일"
    w.midi.export_file(dst, True)
    out = tmp_path / "나간 파일.mid"
    _wait(qapp, lambda: shown)
    assert out.name in shown[0] and _heard(_load(out.read_bytes())[0]) == _heard(doc)
    w.undo()
    assert doc.state_hash() == before
    bad = tmp_path / "bad.mid"
    bad.write_bytes(b"MThd")
    w.midi.import_file(bad)
    _wait(qapp, lambda: len(shown) == 2)
    assert doc.state_hash() == before and "MIDI" in shown[1]
    # 쓰기에 실패하면 이미 있던 파일이 그대로고 임시 파일도 남지 않는다
    kept, names = out.read_bytes(), sorted(p.name for p in tmp_path.iterdir())
    monkeypatch.setattr(M.os, "replace", lambda *a: (_ for _ in ()).throw(PermissionError()))
    w.midi.export_file(out, True)
    _wait(qapp, lambda: len(shown) == 3)
    assert out.read_bytes() == kept and sorted(p.name for p in tmp_path.iterdir()) == names
