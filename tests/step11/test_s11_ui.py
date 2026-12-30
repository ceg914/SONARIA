"""STEP 11 화면: 악보를 눌러 고르고 고치고, 파일로 주고받는다."""
import re
import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QDialog, QFileDialog, QLabel

from sonaria.commands.edits import AddClip, AddNotes, AddTrack
from sonaria.model.entities import Clip, Note, Track
from sonaria.ui import score_ui

Q = 960


def wait(qapp, ok, seconds=15.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if ok():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def win(qapp, make_window, tmp_path):
    _, w = make_window(start_engine=False)
    w.show()
    h = w.create_project(tmp_path, "악보 곡").history
    h.execute(AddTrack(Track(id="a", name="바이올린", category="strings")))
    h.execute(AddClip(Clip(id="c", track_id="a", name="", start_tick=0, length_tick=8 * Q)))
    h.execute(AddNotes([Note(id="n0", clip_id="c", pitch=72, start_tick=7, length_tick=950, velocity=90), Note(id="n1", clip_id="c", pitch=76, start_tick=2 * Q, length_tick=Q, velocity=90)]))
    w.actions_["view.score"].trigger()
    qapp.processEvents()
    return w


def press(w, note_id, modifier=Qt.NoModifier):
    c = w.score.dlg.canvas
    QTest.mouseClick(c, Qt.LeftButton, modifier, c.center_of(note_id).toPoint())


def test_click_and_keys_edit_the_note_but_never_its_timing(qapp, win):
    c = win.score.dlg.canvas
    press(win, "n0")
    assert c.selection == {"n0"}
    QTest.keyClick(c, Qt.Key_Up)
    QTest.keyClick(c, Qt.Key_Down, Qt.ShiftModifier)
    n = win.session.doc.notes["n0"]
    assert (n.pitch, n.start_tick, n.length_tick) == (61, 7, 950) and c.selection == {"n0"}
    QTest.keyClick(c, Qt.Key_Right)
    assert c.selection == {"n1"}
    press(win, "n0", Qt.ControlModifier)
    assert c.selection == {"n0", "n1"}
    QTest.keyClick(c, Qt.Key_Delete)
    assert not win.session.doc.notes
    for _ in range(3):
        win.session.history.undo()
    assert wait(qapp, lambda: c.center_of("n0") is not None) and win.session.doc.notes["n0"].pitch == 72


def test_insert_lands_where_it_was_clicked(qapp, win):
    d, c = win.score.dlg, win.score.dlg.canvas
    a = c.center_of("n0")
    b = c.center_of("n1")
    d.insert.setChecked(True)
    QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, QPoint(round((a.x() + b.x()) / 2) + 14, round(b.y())))
    new = [n for n in win.session.doc.notes.values() if n.id not in ("n0", "n1")]
    assert len(new) == 1 and new[0].pitch == 76 and new[0].start_tick in (Q, Q + 480) and new[0].length_tick == 480
    got = c.center_of(new[0].id)
    assert a.x() < got.x() < b.x() and abs(got.y() - b.y()) < 1       # 넣은 음은 누른 높이에 보인다


def test_transposition_and_clef_change_only_the_page(qapp, win):
    d, c = win.score.dlg, win.score.dlg.canvas
    before = dict(win.session.doc.notes)
    y = c.center_of("n0").y()
    d.transpose.setValue(-2)
    assert c.center_of("n0").y() == pytest.approx(y - 4) and win.score.score.bars[0].fifths == 2
    d.clef.setCurrentIndex(score_ui.CLEFS.index("grand"))
    assert c.staff_count == 2 and dict(win.session.doc.notes) == before
    win.session.history.undo()
    win.session.history.undo()
    assert wait(qapp, lambda: d.transpose.value() == 0 and c.staff_count == 1)


def test_font_draws_and_the_view_follows_the_document(qapp, win):
    assert "Bravura" in QFontDatabase.families()
    c = win.score.dlg.canvas
    ink = c.pal.text.name()
    img = c.grab().toImage()
    assert sum(img.pixelColor(x, y).name() == ink for x in range(0, img.width(), 2) for y in range(0, img.height(), 2)) > 20
    win.session.history.execute(AddNotes([Note(id="late", clip_id="c", pitch=60, start_tick=5 * Q, length_tick=Q, velocity=90)]))
    assert wait(qapp, lambda: c.center_of("late") is not None)


def test_export_shows_losses_then_import_brings_it_back(qapp, win, tmp_path, monkeypatch):
    out = tmp_path / "내 악보.musicxml"
    seen = []

    def accept(self):
        seen.append(self.losses.toPlainText())
        return QDialog.Accepted
    monkeypatch.setattr(score_ui.MidiDialog, "exec", accept)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(out), ""))
    win.actions_["file.export_score"].trigger()
    assert wait(qapp, out.is_file) and re.search("[0-9]+개", seen[0])      # 7틱 늦은 음이 격자로 옮겨진다
    win.actions_["file.import_score"].trigger()
    assert wait(qapp, lambda: len(win.session.doc.tracks) == 2)
    new = [n for n in win.session.doc.notes.values() if n.clip_id != "c"]
    assert sorted((n.start_tick, n.pitch) for n in new) == [(0, 72), (2 * Q, 76)] and win.session.doc.notes["n0"].start_tick == 7


def test_window_text_is_korean(qapp, win):
    d = win.score.dlg
    texts = [d.windowTitle(), d.canvas.accessibleName(), *(w.text() for k in (QLabel, QAbstractButton) for w in d.findChildren(k))]
    texts += [d.clef.itemText(i) for i in range(d.clef.count())] + [d.length.itemText(i) for i in range(d.length.count())]
    assert not [t for t in texts if re.search("[A-Za-z]", t.replace("Shift", "").replace("Delete", ""))]


def test_large_track_is_laid_out_in_the_background(qapp, win):
    """TD-96: 음 1만 개 트랙. 계산은 작업 스레드에서 하고, 그동안 다른 트랙의 악보를 보이지 않으며, 고치면 새 악보로 바뀐다."""
    h, n = win.session.history, 10_000
    h.execute(AddTrack(Track(id="big", name="큰 트랙", category="strings")))
    h.execute(AddClip(Clip(id="cb", track_id="big", name="", start_tick=0, length_tick=480 * n)))
    h.execute(AddNotes([Note(id=f"b{i}", clip_id="cb", pitch=60 + i % 20, start_tick=480 * i, length_tick=400, velocity=80) for i in range(n)]))
    s, c = win.score, win.score.dlg.canvas
    s.refresh("big")
    assert s.score is None and s._job is not None and c.center_of("n0") is None
    assert wait(qapp, lambda: s._job is None) and s.score.track_id == "big"
    last = c.center_of(f"b{n - 1}")
    assert c.head_at(last) == f"b{n - 1}" and last.y() < c.height()
    c.selection = {"b5"}
    s.edit("pitch", 1)
    assert wait(qapp, lambda: s._job is None) and c.selection == {"b5"}
    assert next(x for b in s.score.bars for v in b.voices.values() for y in v for x in y.heads if x.note_id == "b5").pitch == 66
    t = time.perf_counter()
    for _ in range(5):
        s.refresh()
    assert (time.perf_counter() - t) / 5 < 0.1                         # 닫는 조건: 1만 개에서 100 ms 아래
    s.refresh("a")                                                      # 계산 중에 다른 트랙으로 옮긴다
    time.sleep(0.3)
    qapp.processEvents()
    assert s.score.track_id == "a" and c.center_of("n0") is not None
