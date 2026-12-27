"""STEP 4 4-04 템포·박자 지점 화면, 4-05 벨로시티 레인·고스트 노트·스냅·확대."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from sonaria.commands.arrange import SetVelocities
from sonaria.commands.edits import AddClip, AddNotes, AddTrack
from sonaria.model.entities import ChannelStrip, Clip, MeterPoint, Note, TempoPoint, Timing, Track, new_id
from sonaria.model.timebase import TONICS, KeyPoint, MeterMap, TimeMapError
from sonaria.ui.dialogs.timing import TimingDialog, meter_points, parse_position
from sonaria.ui.panels.piano_roll import SCALES, scale_pcs
from tests.step4.test_s4_edit import _code, _doc

pytestmark = pytest.mark.usefixtures("qapp")
T = Timing(tempo=(TempoPoint(tick=0, bpm=100), TempoPoint(tick=3840, bpm=133.33333)),
           meter=(MeterPoint(tick=0, numerator=4, denominator=4), MeterPoint(tick=7680, numerator=3, denominator=4)),
           key=(KeyPoint(tick=0, tonic="C", mode="major"),))


def test_meter_points_and_positions():
    assert [p.tick for p in meter_points([(1, 7, 8), (3, 4, 4), (4, 1, 32)])] == [0, 6720, 10560]
    for rows in ([(2, 4, 4)], [(1, 4, 4), (1, 3, 4)], []):
        with pytest.raises(TimeMapError):
            meter_points(rows)
    mm = MeterMap(list(T.meter))
    assert [parse_position(x, mm) for x in ("1", "3:2", " 3:3:10 ")] == [0, 8640, 9610]
    for bad in ("", "a", "1:5", "3:4", "0", "1:1:960", "1:2:3:4", "1:-1"):
        with pytest.raises(TimeMapError):
            parse_position(bad, mm)


def test_timing_dialog():
    d = TimingDialog(T, at_tick=8000)
    assert d.values() == T                                             # 손대지 않으면 그대로(템포를 반올림하지 않는다)
    d.tables["meter"].cellWidget(0, 1).setValue(5)                     # 4/4 → 5/4: 3마디의 박자 지점이 따라 옮긴다
    v = d.values()
    assert [p.tick for p in v.meter] == [0, 9600] and v.tempo == T.tempo
    d.tables["tempo"].item(1, 0).setText("3:1")                        # 고친 위치는 새 박자표로 읽는다
    assert d.values().tempo[1] == TempoPoint(tick=9600, bpm=133.33333)
    d.add_here("tempo"); d.add_here("meter"); d.add_here("key")
    assert [t.rowCount() for t in d.tables.values()] == [3, 3, 2]
    d.accept()                                                         # 3마디에 박자 지점이 둘이다
    assert d.result_timing is None and d.error.text() and "error." not in d.error.text()
    d.remove("meter")
    d.tables["key"].cellWidget(1, 1).setCurrentText("A")
    d.accept()
    assert not d.error.text() or d.result_timing, d.error.text()
    assert d.result() == QDialog.Accepted and [(k.tick, k.tonic) for k in d.result_timing.key] == [(0, "C"), (8000, "A")]
    for _ in range(4):
        d.tables["tempo"].selectAll()
        d.remove("tempo")
    assert d.tables["tempo"].rowCount() == 1
    d.tables["tempo"].item(0, 0).setText("2")
    d.result_timing = None
    d.accept()
    assert d.result_timing is None                                     # 첫 지점은 처음에 있어야 한다


def test_velocities_and_scales():
    doc, h, c, ids = _doc([(60, 0, 960, 90), (62, 960, 960, 90)])
    st = doc.state_hash()
    h.execute(SetVelocities({ids[0]: 1, ids[1]: 127}))
    assert [doc.notes[i].velocity for i in ids] == [1, 127]
    h.undo()
    assert doc.state_hash() == st and _code(lambda: h.execute(SetVelocities({ids[0]: 0}))) == "error.cmd.velocity"
    assert scale_pcs("C", "major") == scale_pcs("A", "minor") == scale_pcs("D", "dorian") == {0, 2, 4, 5, 7, 9, 11}
    assert scale_pcs("Bb", "major") == scale_pcs("A#", "major") and all(len(scale_pcs(t, m)) == 7 for t in TONICS for m in SCALES)


def _img(w) -> QImage:
    return w.grab().toImage()


def test_window_lane_ghost_zoom_timing(qapp, make_window, tmp_path, monkeypatch):
    _ctx, win = make_window()
    win.resize(1200, 900)
    win.create_project(tmp_path, "x")
    win.show()
    h, doc = win.session.history, win.session.doc
    cs = []
    for k in range(2):
        t = Track(id=new_id(), name=f"t{k}")
        h.execute(AddTrack(t, strip=ChannelStrip(track_id=t.id)))
        cs.append(Clip(id=new_id(), track_id=t.id, start_tick=960 * k, length_tick=3840 * 8))
        h.execute(AddClip(cs[-1]))
    a = [Note(id=new_id(), clip_id=cs[0].id, pitch=60 + k, start_tick=960 * k, length_tick=480, velocity=64) for k in range(4)]
    far = Note(id=new_id(), clip_id=cs[1].id, pitch=70, start_tick=480, length_tick=480, velocity=64)
    h.execute(AddNotes([*a, far]))
    win._on_clip_selected(cs[0].id)
    qapp.processEvents()
    roll, lane, panel = win.piano.canvas, win.piano.lane, win.piano
    # 레인: 첫 음 위를 눌러 셋째 음까지 끈다. 한 번에 기록되고 사이의 음도 바뀐다
    xs = [lane._x(n) for n in a]
    n_undo = len(h.undo_stack)
    QTest.mousePress(lane, Qt.LeftButton, Qt.NoModifier, QPoint(xs[0], 5))
    QTest.mouseMove(lane, QPoint(xs[2], 70))
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    lane.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(xs[2], 70), QPointF(xs[2], 70), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    assert doc.notes[a[0].id].velocity == 64 and lane.pending
    QTest.mouseRelease(lane, Qt.LeftButton, Qt.NoModifier, QPoint(xs[2], 70))
    v = [doc.notes[n.id].velocity for n in a]
    assert v[0] > 120 and v[0] > v[1] > v[2] and v[2] < 8 and v[3] == 64 and len(h.undo_stack) == n_undo + 1 and not lane.pending
    # 고른 음이 있으면 그것만
    roll.selected = {a[3].id}
    QTest.mouseClick(lane, Qt.LeftButton, Qt.NoModifier, QPoint(xs[0], 40))
    assert doc.notes[a[0].id].velocity == v[0]
    # 다른 클립의 음: 켜면 그 자리가 달라지고 끄면 돌아온다. 편집 대상은 아니다
    panel.verticalScrollBar().setValue((127 - 70) * 12 - 100)
    base = _img(panel.viewport())
    panel.toggles["ghost"].setChecked(True)
    assert roll._ghost_notes(cs[0])[1] == [(1440, 1920, 70)] and _img(panel.viewport()) != base
    assert roll._hit(QPoint(roll._x(1500), roll._y(70) + 5)) == (None, None)
    h.undo(); h.redo()
    panel.toggles["ghost"].setChecked(False)
    assert _img(panel.viewport()) == base
    panel.toggles["scale"].setChecked(True)
    assert _img(panel.viewport()) != base
    panel.toggles["scale"].setChecked(False)
    # 확대: 가운데 시각이 제자리에 있고, 좌표와 스냅이 새 배율을 따른다
    w0 = roll.width()
    mid = roll._tick_at(panel.horizontalScrollBar().value() + panel.viewport().width() // 2)
    for _ in range(4):
        panel.zoom_buttons[1].click()
    qapp.processEvents()
    assert roll.width() > w0 * 1.5 and abs(roll._tick_at(panel.horizontalScrollBar().value() + panel.viewport().width() // 2) - mid) < 60
    assert roll._hit(QPoint(roll._x(1000), roll._y(61) + 5))[0].id == a[1].id and lane._x(a[1]) == roll._x(960) - panel.horizontalScrollBar().value()
    panel.snap.setCurrentIndex(panel.snap.findData(320))
    QTest.mouseDClick(roll, Qt.LeftButton, Qt.NoModifier, QPoint(roll._x(700), roll._y(80) + 5))
    assert [n.start_tick for n in doc.notes.values() if n.pitch == 80] == [640]
    for _ in range(60):
        panel.zoom(0.8)
    assert roll.px == 0.0075 and not _img(panel.viewport()).isNull()
    # 템포·박자 지점
    before = _img(win.timeline.canvas)
    monkeypatch.setattr(TimingDialog, "exec", lambda d: (setattr(d, "result_timing", T), QDialog.Accepted)[1])
    st = doc.state_hash()
    win.actions_["edit.timing"].trigger()
    assert doc.timing == T and [m[1] for m in win.timeline.canvas._ruler_marks()] == ["♩=133.33", "3/4"] and _img(win.timeline.canvas) != before
    win.undo()
    assert doc.state_hash() == st
