"""STEP 4 4-09 인스펙터에서 값 편집(TD-86), 옮길 때의 음계 잠금(TD-85), STEP 5 음표 연주 표현."""
from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from sonaria.commands.arrange import SetExpressions, SetNotes
from sonaria.commands.edits import AddNotes, SetTiming
from sonaria.commands.frets import SetStrings, parse_pitch
from sonaria.commands.harmony import MoveInScale
from sonaria.model.entities import Note, NoteExpression, Timing, new_id
from sonaria.model.timebase import KeyPoint
from sonaria.ui.panels.side import parse_length
from tests.step4.test_s4_edit import _code, _doc, _heard
from tests.step4.test_s4_patterns import _reopen, win  # noqa: F401

pytestmark = pytest.mark.usefixtures("qapp")


def test_parsers():
    assert [parse_pitch(x) for x in ("C4", "61", " bb3 ", "C-1", "G9", "0")] == [60, 61, 58, 0, 127, 0]
    assert [parse_pitch(x) for x in ("", "H4", "128", "G#9", "C", "-1", "6 1")] == [None] * 7
    assert [parse_length(x) for x in ("240", "1/8", "3/16", "1/12", " 1 / 4 ")] == [240, 480, 720, 320, 960]
    assert [parse_length(x) for x in ("", "0", "1/0", "1/7", "-3", "a", "1.5")] == [None] * 7


def test_set_notes_and_expressions():
    doc, h, c, ids = _doc([(60, 0, 960, 90), (64, 960, 480, 70)])
    st, heard = doc.state_hash(), _heard(doc)
    h.execute(SetNotes(ids, length_tick=240, velocity=100))
    assert [(n.length_tick, n.velocity, n.pitch) for n in (doc.notes[i] for i in ids)] == [(240, 100, 60), (240, 100, 64)]
    h.undo()
    assert doc.state_hash() == st
    for bad, code in (({"pitch": 128}, "error.cmd.pitch"), ({"velocity": 0}, "error.cmd.velocity"), ({"length_tick": 0}, "error.cmd.length")):
        assert _code(lambda: h.execute(SetNotes(ids, **bad))) == code
    # 표현은 원본 음표를 바꾸지 않는다. 초기화하면 처음과 같은 소리·파일이고, 고른 현은 남는다
    notes = dict(doc.notes)
    h.execute(SetExpressions(ids, {"velocity": 30, "length_scale": 0.5}))
    h.execute(SetExpressions([ids[0]], {"timing_offset_ms": 12.5}))
    assert doc.notes == notes and _heard(doc) != heard and {v for *_, v in _heard(doc)} == {30}
    assert doc.expressions[ids[0]] == NoteExpression(note_id=ids[0], velocity=30, length_scale=0.5, timing_offset_ms=12.5)
    h.execute(SetExpressions(ids, SetExpressions.RESET))
    assert doc.state_hash() == st and _heard(doc) == heard
    h.execute(SetStrings({ids[0]: 2}))
    h.execute(SetExpressions(ids, {"velocity": 1}))
    h.execute(SetExpressions(ids, SetExpressions.RESET))
    assert doc.expressions == {ids[0]: NoteExpression(note_id=ids[0], string=2)}
    for bad in ({"velocity": 200}, {"length_scale": 0.0}, {"timing_offset_ms": 900.0}, {"timing_offset_ms": float("nan")}):
        assert _code(lambda: h.execute(SetExpressions(ids, bad))) == "error.cmd.expression"
    assert _code(lambda: h.execute(SetExpressions(ids, {"length_scale": 1e-9}))) == "error.model.expression_zero_length"


def test_move_in_scale():
    doc, h, c, ids = _doc([(60, 0, 480, 90), (64, 960, 480, 90), (71, 7680, 480, 90)])
    h.execute(SetTiming(doc.timing.model_copy(update={"key": (KeyPoint(tick=0, tonic="C", mode="major"), KeyPoint(tick=3840 + 7680, tonic="D", mode="major"))})))
    st, ps = doc.state_hash(), lambda: [doc.notes[i].pitch for i in ids]
    h.execute(MoveInScale(ids, 0, 1))
    assert ps() == [62, 65, 73]                     # 옮기던 방향의 조성 음. 마지막은 D장조라 C#로 간다
    h.undo()
    assert doc.state_hash() == st
    h.execute(MoveInScale(ids, 0, -1))
    assert ps() == [59, 62, 69]                     # 64-1=63 → 62, 71-1=70 → 69
    h.undo()
    h.redo()
    assert ps() == [59, 62, 69]
    h.undo()
    h.execute(MoveInScale(ids[:1], 240, 0))         # 시간만 옮기면 높이는 그대로
    assert ps() == [60, 64, 71] and _code(lambda: h.execute(MoveInScale(ids, 0, 60))) == "error.cmd.pitch_range"


def test_inspector_in_window(win, qapp):  # noqa: F811
    doc, h, ins, roll = win.session.doc, win.session.history, win.inspector, win.piano.canvas
    ns = [Note(id=new_id(), clip_id=win.t_clip, pitch=60 + 4 * k, start_tick=960 * k, length_tick=480, velocity=80) for k in range(3)]
    h.execute(AddNotes(ns))
    win.docks["inspector"].show()

    def pick(*ks):
        roll.selected = {ns[k].id for k in ks}
        roll.selection_changed.emit(sorted(roll.selected))

    def enter(key, text):
        w = ins.fields[key]
        w.setFocus(); w.selectAll()
        QTest.keyClicks(w, text)
        QTest.keyClick(w, Qt.Key_Return)
        qapp.processEvents()

    pick(0)
    F = ins.fields
    assert ins.note_host.isVisible() and [F[k].text() for k in ("pitch", "position", "length", "velocity", "offset", "scale", "expr_velocity")] == [
        "C4", "2:1:000", "480", "80", "0", "1", ""]
    u = len(h.undo_stack)
    enter("pitch", "D#4"); enter("length", "1/16"); enter("position", "2:2"); enter("velocity", "101"); enter("offset", "-10"); enter("expr_velocity", "64")
    n = doc.notes[ns[0].id]
    assert (n.pitch, n.length_tick, n.start_tick, n.velocity) == (63, 240, 960, 101) and len(h.undo_stack) == u + 6
    assert doc.expressions[n.id] == NoteExpression(note_id=n.id, timing_offset_ms=-10, velocity=64)
    enter("velocity", "101")                                          # 같은 값은 편집으로 남지 않는다
    enter("pitch", "zz"); enter("velocity", "500"); enter("position", "1:1")   # 읽을 수 없거나 클립 밖이면 원래 값으로
    assert [F[k].text() for k in ("pitch", "velocity", "position")] == ["D#4", "101", "2:2:000"] and len(h.undo_stack) == u + 6
    enter("velocity", ""); assert F["velocity"].text() == "101"
    # 여러 음: 같은 값만 보이고, 고치면 함께 바뀐다
    pick(0, 1, 2)
    assert F["pitch"].text() == "" and F["pitch"].placeholderText() and not F["position"].isEnabled() and F["length"].text() == ""
    enter("length", "1/4")
    assert {doc.notes[x.id].length_tick for x in ns} == {960} and F["length"].text() == "960"
    h.undo(); qapp.processEvents()
    assert F["length"].text() == ""
    ins.reset.click()
    assert not doc.expressions and not ins.reset.isEnabled()
    # 음계 잠금을 켜고 화살표로 옮긴다
    pick(1)
    win.piano.toggles["lock"].setChecked(True)
    QTest.keyClick(roll, Qt.Key_Up); QTest.keyClick(roll, Qt.Key_Up)
    assert doc.notes[ns[1].id].pitch == 67                            # E → F → G(조성 C장조)
    pick()
    assert not ins.note_host.isVisible() and ins.form_host.isVisible()
    pick(0); enter("offset", "25")
    _reopen(win, qapp)
    assert win.session.doc.expressions[ns[0].id].timing_offset_ms == 25
