"""STEP 4 4-06 코드 트랙·음계·패턴, 4-08 이력 메모리 한도와 부분 다시 그리기."""
from __future__ import annotations

import random

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QPainter, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QWidget

from sonaria.commands import base
from sonaria.commands.arrange import SetVelocity
from sonaria.commands.base import CommandHistory
from sonaria.commands.edits import AddNotes, DeleteNotes, MoveNotes, ResizeNotes
from sonaria.commands.harmony import (DeletePattern, FitToScale, SavePattern, SetChords, chord_name, chord_notes, chords_text, make_pattern, parse_chord,
                                      pattern_notes, to_scale, voicing)
from sonaria.model.document import ProjectDocument, validate_document
from sonaria.model.entities import CHORDS, ChordPoint, Note, new_id
from sonaria.model.timebase import TONICS, MeterMap
from sonaria.ui.dialogs.harmony import ChordsDialog, PatternsDialog, parse_chords
from tests.step4.test_s4_edit import _code, _doc
from tests.step4.test_s4_view import T

pytestmark = pytest.mark.usefixtures("qapp")


def test_chord_names_and_voicing():
    for r in TONICS:
        for q in CHORDS:
            c = ChordPoint(tick=5, root=r, quality=q, bass="E")
            assert parse_chord(chord_name(c), 5) == c
            ps = voicing(c, 60)
            assert {p % 12 for p in ps[1:]} == {(voicing(ChordPoint(tick=0, root=r), 60)[0] + d) % 12 for d in CHORDS[q]} and ps == sorted(ps) and ps[0] % 12 == 4
    assert parse_chord("CM7").quality == "maj7" and parse_chord("n.c.").root is None and voicing(ChordPoint(tick=0), 60) == []
    assert all(parse_chord(x) is None for x in ("", "H", "Cfoo", "c", "C/", "C/X", "E#"))
    a = voicing(parse_chord("C"), 60)
    b = voicing(parse_chord("F"), 60, a)
    assert a == [60, 64, 67] and b == [60, 65, 69]                     # 가까운 자리바꿈
    mm = MeterMap(list(T.meter))
    got, err = parse_chords("2:3 G7/B\n\n1 Dm7\n3:2:10 N.C.\n", mm)
    assert not err and [c.tick for c in got] == [0, 5760, 8650] and parse_chords(chords_text(got, mm), mm) == (got, "")
    for bad in ("1", "1 X", "9:9 C", "1 C\n1:1 D"):
        assert parse_chords(bad, mm)[1]


def test_chord_track_and_patterns_round_trip():
    doc, h, c, ids = _doc([(61, 100, 400, 90), (64, 1200, 960, 50)], start=3840, length=7680)
    st, parts = doc.state_hash(), doc.to_parts()
    assert b"composition" not in parts["extensions"]                    # 쓰지 않은 프로젝트의 파일은 전과 같다
    h.execute(SetChords([ChordPoint(tick=0, root="C"), ChordPoint(tick=5760, root="G", quality="7", bass="B"), ChordPoint(tick=7680), ChordPoint(tick=9600, root="A", quality="m")]))
    ns = chord_notes(doc, doc.clips[c])
    assert sorted({(n.start_tick, n.length_tick) for n in ns}) == [(0, 1920), (1920, 1920), (5760, 1920)] and len(ns) == 3 + 5 + 3
    h.execute(AddNotes(ns))
    p = make_pattern(doc, ids, "가")
    assert p.length_tick == 2880 and [(n.start_tick, n.pitch) for n in p.notes] == [(100, 61), (1200, 64)]
    h.execute(SavePattern(p))
    got, lost = pattern_notes(p, doc.clips[c], 960, 3, 12)
    assert [(n.start_tick, n.pitch) for n in got] == [(1060, 73), (2160, 76), (3940, 73), (5040, 76), (6820, 73)] and lost == 1
    assert len(pattern_notes(p, doc.clips[c], 0, 1, 65)[0]) == 1
    h.execute(AddNotes(got))
    h.execute(FitToScale(ids))                                         # C 장조
    assert [doc.notes[i].pitch for i in ids] == [60, 64] and to_scale(66, {0, 7}) == 67
    assert validate_document(doc) == []
    back = ProjectDocument.from_parts(doc.to_parts())
    assert back.extensions == doc.extensions and back.state_hash() == doc.state_hash()
    assert _code(lambda: h.execute(SetChords([ChordPoint(tick=5), ChordPoint(tick=5)]))) == "error.cmd.chords"
    assert _code(lambda: h.execute(DeletePattern("x"))) == "error.cmd.pattern_missing" and _code(lambda: h.execute(SavePattern(p))) == "error.cmd.id_exists"
    h.execute(DeletePattern(p.id))
    while h.can_undo():
        h.undo()
    while h.can_redo():
        h.redo()
    assert not doc.extensions.composition.patterns
    for _ in range(6):
        h.undo()
    assert doc.state_hash() == st


def test_history_byte_limit():
    doc, h, _c, ids = _doc([(60, k * 10, 10, 90) for k in range(300)])
    h2 = CommandHistory(doc, byte_limit=1_000_000)
    for k in range(10):
        h2.execute(MoveNotes(ids, 1))
    assert h2.dropped == 7 and len(h2.undo_stack) == 3 and h2.bytes == sum(d.size for d in h2.undo_stack) <= 1_000_000
    h2.mark_saved()
    for _ in range(3):
        h2.undo()
    assert doc.notes[ids[0]].start_tick == 7 and h2.bytes == 0 and not h2.can_undo()
    for _ in range(3):
        h2.redo()
    assert doc.notes[ids[0]].start_tick == 10
    h3 = CommandHistory(doc, byte_limit=10)                            # 한도보다 큰 편집도 한 번은 되돌릴 수 있다
    h3.execute(MoveNotes(ids, 1)); h3.execute(MoveNotes(ids, 1))
    assert len(h3.undo_stack) == 1 and h3.dropped == 1 and h3.is_modified
    h3.undo()
    assert h3.is_modified                                              # 처음 저장 상태로는 돌아가지 못했다
    h3.mark_saved()
    h3.execute(MoveNotes(ids, 1)); h3.undo()
    assert not h3.is_modified                                          # 저장한 상태가 기록의 바닥이어도 알아본다
    h4 = CommandHistory(doc)                                           # 기본 한도에서 음 하나 편집 1,000번은 줄지 않는다
    for _ in range(1000):
        h4.execute(SetVelocity(ids[:1], delta=1))
    assert len(h4.undo_stack) == 1000 and h4.dropped == 0 and base.ENTRY_BYTES > 0


def _render(w, region=None, img=None) -> QImage:
    img = img or QImage(w.size(), QImage.Format_RGB32)
    p = QPainter(img)
    w.render(p, QPoint(0, 0) if region is None else region.boundingRect().topLeft(), region or QRegion(w.rect()), QWidget.RenderFlag(0))
    p.end()
    return img


@pytest.mark.parametrize("seed", range(6))
def test_partial_repaint_is_pixel_equal(qapp, make_window, tmp_path, monkeypatch, seed):
    _ctx, win = make_window()
    win.create_sample(tmp_path)
    doc, h, roll = win.session.doc, win.session.history, win.piano.canvas
    cid = doc.clips_in_track(doc.track_order[0])[0].id
    win._on_clip_selected(cid)
    win.show()
    for _ in range(10):
        qapp.processEvents()
    win.setFocus()
    img = _render(roll)
    dirty = []
    real = type(roll).update
    monkeypatch.setattr(type(roll), "update", lambda self, *a: (dirty.append(a[0] if a else self.rect()), real(self, *a)))
    rnd, partial = random.Random(seed), 0
    for k in range(60):
        ids = [n.id for n in doc.notes_in_clip(cid)]
        pick = rnd.sample(ids, 2)
        dirty.clear()
        cmd = rnd.choice([lambda: MoveNotes(pick, 240, 1), lambda: ResizeNotes(pick, delta_tick=2000), lambda: DeleteNotes(pick[:1]), lambda: SetVelocity(pick, delta=3),
                          lambda: AddNotes([Note(id=new_id(), clip_id=cid, pitch=rnd.randrange(50, 80), start_tick=rnd.randrange(20000), length_tick=rnd.choice((1, 40, 500)), velocity=9)])])()
        if rnd.random() < 0.3 and h.can_undo():
            h.undo()
        else:
            win.run_command(cmd)
        partial += bool(dirty) and all(r != roll.rect() for r in dirty)
        reg = QRegion()
        for r in dirty:
            reg = reg.united(QRegion(r.intersected(roll.rect())))
        if not reg.isEmpty():
            _render(roll, reg, img)
        assert img == _render(roll), k
        assert roll._notes_by_start(roll.clip())[1] == sorted(doc.notes_in_clip(cid), key=lambda n: (n.start_tick, n.pitch, n.id))
    assert partial > 40


def test_window_chords_patterns(qapp, make_window, tmp_path, monkeypatch):
    _ctx, win = make_window()
    win.create_sample(tmp_path)
    doc, h, roll = win.session.doc, win.session.history, win.piano.canvas
    cid = doc.clips_in_track(doc.track_order[2])[0].id
    win._on_clip_selected(cid)

    def fill(d):
        d.edit.setPlainText("1 Dm\n2 ?")
        d.accept()
        assert d.chords is None and "2" in d.error.text()
        d.edit.setPlainText("1 Dm\n3:2 C/E\n5 N.C.")
        d.accept()
        return QDialog.Accepted
    monkeypatch.setattr(ChordsDialog, "exec", fill)
    win.actions_["edit.chords"].trigger()
    assert [chord_name(c) for c in doc.extensions.composition.chords] == ["Dm", "C/E", "N.C."]
    n0 = len(doc.notes)
    win.actions_["edit.chord_notes"].trigger()
    assert len(doc.notes) == n0 + 7 and len(roll.selected) == 7 == len(win.sel_notes)
    d = PatternsDialog(win.editor)
    d.buttons["save"].click()
    assert d.list.count() == 1 and d.buttons["insert"].isEnabled()
    d.transpose.setValue(12)
    d.buttons["insert"].click()
    assert len(doc.notes) == n0 + 14
    d.buttons["delete"].click()
    assert d.list.count() == 0 and not d.buttons["insert"].isEnabled()
    win.undo()
    # 음계 잠금: D 도리안에서 C# 자리를 두 번 누르면 조성의 음이 들어간다
    win.piano.toggles["lock"].setChecked(True)
    before = set(doc.notes)
    QTest.mouseDClick(roll, Qt.LeftButton, Qt.NoModifier, QPoint(roll._x(100), roll._y(97) + 5))
    (new,) = set(doc.notes) - before
    assert doc.notes[new].pitch == 96
    win.session.save()
    from sonaria.storage.session import ProjectSession

    root, hsh = win.session.root, doc.state_hash()
    win._release_session()
    back = ProjectSession.open(root)
    assert back.session.doc.state_hash() == hsh and len(back.session.doc.extensions.composition.patterns) == 1
    back.session.close()
