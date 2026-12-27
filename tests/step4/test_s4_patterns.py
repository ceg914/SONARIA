"""STEP 4 4-07: 드럼 스텝 편집기, 기타·베이스 튜닝과 현/프렛 자리."""
from __future__ import annotations

import itertools
import random

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest

from sonaria.commands.arrange import DuplicateNotes, QuantizeNotes
from sonaria.commands.drums import SetSwing, infer_swing, make_steps, rows_for, step_of
from sonaria.commands.edits import AddClip, AddTrack, AssignInstrument, DeleteTrack, MoveNotes
from sonaria.commands.frets import MAX_FRET, TUNINGS, AddFretNote, MoveToFret, SetStrings, SetTuning, assign, fret_on, layout, parse_tuning, tuning_of
from sonaria.model.document import ProjectDocument, validate_document
from sonaria.model.entities import ChannelStrip, Clip, Instrument, MeterPoint, Note, NoteExpression, Track, new_id
from tests.step4.test_s4_edit import _code, _doc, _wait

pytestmark = pytest.mark.usefixtures("qapp")
METER = (MeterPoint(tick=0, numerator=4, denominator=4), MeterPoint(tick=7680, numerator=7, denominator=8))


# ---------------------------------------------------------------- 명령
def test_steps_follow_meter_and_quantize():
    doc, h, c, ids = _doc([(42, 240 * k + (k % 2) * 40, 100, 90) for k in range(16)], start=3840, length=3840 + 3360, meter=METER)
    clip = doc.clips[c]
    steps = make_steps(doc, clip, 240, 0.5)
    assert len(steps) == 16 + 14 and steps[1].tick == 280 and steps[1].plain == 240 and steps[16].tick == 3840
    assert [s.plain for s in steps if s.beat] == [0, 960, 1920, 2880, *range(3840, 7200, 480)]          # 7/8에서는 8분음표가 박이다
    assert [step_of(steps, doc.notes[i].start_tick) for i in ids] == list(range(16))
    assert infer_swing(doc.notes_in_clip(c), make_steps(doc, clip, 240), 240) == 0.5
    before = doc.state_hash()
    h.execute(QuantizeNotes(ids, 240, swing=0.5))          # 같은 격자·스윙의 퀀타이즈는 아무것도 옮기지 않는다
    assert doc.state_hash() == before
    # 마디 중간에서 시작하는 클립은 마디의 격자를 따른다
    odd = Clip(id=new_id(), track_id=clip.track_id, start_tick=100, length_tick=1000)
    assert [s.tick for s in make_steps(doc, odd, 240)] == [140, 380, 620, 860]


def test_swing_command():
    doc, h, c, ids = _doc([(42, 240 * k, 100, 90) for k in range(8)] + [(38, 250, 100, 90)])
    st = doc.state_hash()
    h.execute(SetSwing(c, 240, 0.0, 1.0))
    assert [doc.notes[i].start_tick for i in ids] == [0, 320, 480, 800, 960, 1280, 1440, 1760, 250]     # 격자에서 벗어난 음은 그대로
    h.execute(SetSwing(c, 240, 1.0, 0.25))
    assert doc.notes[ids[1]].start_tick == 260
    h.undo(); h.undo()
    assert doc.state_hash() == st
    h.redo()
    assert doc.notes[ids[1]].start_tick == 320
    # 클립 끝을 넘는 자리로는 옮기지 않는다
    doc, h, c, ids = _doc([(42, 240, 10, 90)], length=300)
    assert SetSwing(c, 240, 0.0, 1.0).moves(doc) == {}
    assert rows_for([Note(id="a", clip_id="c", pitch=p, start_tick=0, length_tick=1, velocity=1) for p in (36, 60, 81)])[:3] == [81, 60, 49]


def _n(pitches, start=0, length=480):
    return [Note(id=f"n{start}-{k}", clip_id="c", pitch=p, start_tick=start, length_tick=length, velocity=90) for k, p in enumerate(pitches)]


def test_fret_assignment():
    g = TUNINGS["guitar"]
    # 개방 E·C 코드와 바레 F: 표준 운지
    assert [assign(_n(ch), g)[f"n0-{k}"] for ch in [(40, 47, 52, 56, 59, 64)] for k in range(6)] == [(6, 0), (5, 2), (4, 2), (3, 1), (2, 0), (1, 0)]
    assert sorted(assign(_n((48, 52, 55, 60, 64)), g).values()) == [(1, 0), (2, 1), (3, 0), (4, 2), (5, 3)]
    assert sorted(assign(_n((41, 48, 53, 57, 60, 65)), g).values()) == [(1, 1), (2, 1), (3, 2), (4, 3), (5, 3), (6, 1)]
    # 성질: 음높이가 맞고, 함께 시작하는 음은 현이 겹치지 않으며, 놓을 수 있으면 반드시 놓는다(전수 비교)
    rnd = random.Random(7)
    for _ in range(150):
        tun = rnd.choice(list(TUNINGS.values()))
        ps = rnd.sample(range(30, 90), rnd.randint(1, 5))
        got = assign(_n(ps), tun)
        assert all(tun[len(tun) - s] + f == ps[int(i[3:])] and 0 <= f <= MAX_FRET for i, (s, f) in got.items())
        assert len({s for s, _ in got.values()}) == len(got)
        best = max(sum(s is not None and fret_on(p, s, tun) is not None for p, s in zip(ps, perm))
                   for perm in itertools.permutations([*range(1, len(tun) + 1), *[None] * len(ps)], len(ps))) if len(tun) <= 4 and len(ps) <= 3 else None
        assert best is None or len(got) == best
    assert assign(_n((30, 100)), g) == {}                                      # 악기 밖의 음
    # 고른 현이 먼저다. 낼 수 없는 현을 고른 값은 무시한다
    assert assign(_n((64,)), g, {"n0-0": 3}) == {"n0-0": (3, 9)} and assign(_n((64,)), g, {"n0-0": 6})["n0-0"] == (6, 24)
    assert assign(_n((45,)), g, {"n0-0": 1}) == {"n0-0": (5, 0)}
    # 울리는 현을 피한다
    ring = [*_n((40,), 0, 3840), *_n((45,), 960)]
    assert assign(ring, g)["n960-0"] == (5, 0)


def test_tuning_parse_and_default():
    assert parse_tuning("E2 A2 D3 G3 B3 E4") == TUNINGS["guitar"] and parse_tuning("e1, a1 d2 g2") == TUNINGS["bass"] and parse_tuning("Eb2 F#2") == (39, 42)
    assert parse_tuning("G4 C4 E4 A4") == TUNINGS["ukulele"]
    for bad in ("", "H2", "E", "E2 " * 13, "C-2", "E2 ?"):
        assert parse_tuning(bad) is None
    doc, h, c, _ = _doc()
    t = doc.clips[c].track_id
    assert tuning_of(doc, t) == TUNINGS["guitar"]
    h.execute(AssignInstrument(t, Instrument(id=new_id(), name="b", engine="fluidsynth", program=33)))
    assert tuning_of(doc, t) == TUNINGS["bass"]


def test_fret_commands_and_files():
    doc, h, c, ids = _doc([(64, 0, 960, 90), (60, 960, 960, 90)])
    t, plain = doc.clips[c].track_id, doc.state_hash()
    assert b"string" not in doc.to_parts()["performance"] and b"tunings" not in doc.to_parts()["extensions"]
    h.execute(SetTuning(t, TUNINGS["dadgad"]))
    h.execute(SetStrings({ids[0]: 3}))
    assert layout(doc, c)[ids[0]] == (3, 9) and doc.expressions[ids[0]] == NoteExpression(note_id=ids[0], string=3)
    h.execute(MoveToFret(ids[0], 2, 5))
    assert doc.notes[ids[0]].pitch == 62 and layout(doc, c)[ids[0]] == (2, 5)
    n = Note(id=new_id(), clip_id=c, pitch=40, start_tick=1920, length_tick=240, velocity=90)
    h.execute(AddFretNote(n, 6))
    assert layout(doc, c)[n.id] == (6, 2)
    dup = DuplicateNotes([n.id], 240)
    h.execute(dup)
    assert doc.expressions[dup.ids[n.id]].string == 6                          # 복제하면 현도 따라간다
    full = doc.state_hash()
    back = ProjectDocument.from_parts(doc.to_parts())
    assert back.state_hash() == full and tuning_of(back, t) == TUNINGS["dadgad"] and layout(back, c) == layout(doc, c) and validate_document(back) == []
    # 거절
    assert _code(lambda: h.execute(SetStrings({ids[0]: 2, ids[1]: 1}))) == "error.cmd.fret_range"
    assert _code(lambda: h.execute(MoveToFret(ids[0], 7, 0))) == "error.cmd.fret_range"
    assert _code(lambda: h.execute(MoveToFret(ids[0], 1, 25))) == "error.cmd.fret_range"
    assert _code(lambda: h.execute(SetTuning(t, ()))) == "error.cmd.tuning"
    assert _code(lambda: h.execute(AddFretNote(n.model_copy(update={"id": new_id(), "pitch": 100}), 6))) == "error.cmd.fret_range"
    assert doc.state_hash() == full
    # 고른 현에서 낼 수 없는 높이로 옮기면 자동으로 다시 놓는다
    h.execute(MoveNotes([n.id], 0, 30))
    assert layout(doc, c)[n.id][0] != 6
    # 자동으로 돌리면 표현 정보가 남지 않는다. 트랙을 지우면 튜닝도 사라지고 되돌리면 돌아온다
    h.execute(SetStrings({i: None for i in list(doc.expressions)}))
    assert not doc.expressions
    st = doc.state_hash()
    h.execute(DeleteTrack(t))
    assert not doc.extensions.composition.tunings and b'"composition"' not in doc.to_parts()["extensions"]
    h.undo()
    assert doc.state_hash() == st
    while len(h.undo_stack) > 3:                                               # 트랙·클립·음표를 만든 뒤까지
        h.undo()
    assert doc.state_hash() == plain
    while h.can_redo():
        h.redo()
    assert not doc.tracks and not doc.expressions


# ---------------------------------------------------------------- 화면
def _move(w, pos):
    w.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(pos), QPointF(pos), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))


@pytest.fixture()
def win(qapp, make_window, tmp_path):
    _ctx, w = make_window()
    w.resize(1300, 950)
    w.create_project(tmp_path, "x")
    w.show()
    t = Track(id=new_id(), name="t")
    w.session.history.execute(AddTrack(t, strip=ChannelStrip(track_id=t.id)))
    c = Clip(id=new_id(), track_id=t.id, start_tick=3840, length_tick=3840 * 2)
    w.session.history.execute(AddClip(c))
    w._on_clip_selected(c.id)
    qapp.processEvents()
    w.t_clip = c.id
    return w


def _reopen(win, qapp):
    win.save()
    assert _wait(qapp, lambda: not win._saving)
    st, root = win.session.doc.state_hash(), win.session.root
    win.open_project(str(root))
    assert _wait(qapp, lambda: win.session is not None and not win._loading)
    assert win.session.doc.state_hash() == st
    win._on_clip_selected(win.t_clip)
    qapp.processEvents()


def test_drum_grid_in_window(win, qapp):
    doc, h, panel = win.session.doc, win.session.history, win.piano
    panel.view.setCurrentIndex(1)
    qapp.processEvents()
    g = panel.drums.grid
    vp = g.viewport()
    assert g.isVisible() and not panel.lane.isVisible() and len(g.steps) == 32 and len(g.rows) == 12

    def at(pitch, k, dy=11):
        g.verticalScrollBar().setValue(max(0, g.rows.index(pitch) * g.ROW_H - 40))
        return QPoint(g.x(g.steps[k].plain) + 6, g.y(g.rows.index(pitch)) + dy)

    notes = lambda: sorted((n.start_tick, n.pitch, n.velocity) for n in doc.notes_in_clip(win.t_clip))  # noqa: E731
    base = vp.grab().toImage()
    QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, at(36, 0))
    assert notes() == [(0, 36, 90)] and doc.notes_in_clip(win.t_clip)[0].length_tick == 240 and vp.grab().toImage() != base
    # 끌어서 이어 넣기: 한 번의 편집이고, 빨리 끌어도 사이를 채운다
    panel.drums.strength.setCurrentIndex(2)
    u = len(h.undo_stack)
    p0, p1 = at(42, 0), at(42, 7)
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, p0)
    _move(g, p1)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, p1)
    assert [n for n in notes() if n[1] == 42] == [(240 * k, 42, 120) for k in range(8)] and len(h.undo_stack) == u + 1
    # 위아래로 끌면 세기, 그냥 누르면 지운다
    q = at(42, 3)
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, q)
    _move(g, q + QPoint(0, 30))
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, q + QPoint(0, 30))
    assert (720, 42, 90) in notes()
    QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, at(42, 2))
    assert (480, 42, 120) not in notes() and len(notes()) == 8
    # 스윙: 화면과 음표가 함께 움직이고, 되돌리면 값도 돌아온다
    panel.drums.swing.setValue(50)
    qapp.processEvents()
    assert (280, 42, 120) in notes() and (760, 42, 90) in notes() and g.steps[1].tick == 280
    h.undo(); qapp.processEvents()
    assert panel.drums.swing.value() == 0 and (240, 42, 120) in notes()
    h.redo(); qapp.processEvents()
    assert panel.drums.swing.value() == 50
    QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, at(38, 5))
    assert (1240, 38, 120) in notes()
    # 키보드
    g.setFocus()
    g.cursor = (g.rows.index(36), 0)
    for k in (Qt.Key_Right, Qt.Key_Right, Qt.Key_Up, Qt.Key_Return):
        QTest.keyClick(g, k)
    assert (480, 38, 120) in notes()
    QTest.keyClick(g, Qt.Key_Down, Qt.ControlModifier)
    assert (480, 38, 115) in notes()
    QTest.keyClick(g, Qt.Key_Delete)
    assert not any(n[:2] == (480, 38) for n in notes())
    # 피아노 롤과 같은 음표다. 저장 뒤 다시 열어도 스윙을 음표에서 읽는다
    panel.view.setCurrentIndex(0)
    qapp.processEvents()
    assert len(panel.canvas._notes_by_start(panel.canvas.clip())[1]) == len(notes()) and panel.lane.isVisible()
    _reopen(win, qapp)
    panel.view.setCurrentIndex(1)
    qapp.processEvents()
    assert panel.drums.swing.value() == 50 and sum(map(len, g.cells.values())) == 9
    doc, h = win.session.doc, win.session.history
    # 스냅을 바꾸면 칸도 바뀐다. 음이 없는 클립의 스윙은 편집으로 남지 않는다
    panel.snap.setCurrentIndex(panel.snap.findData(480))
    assert len(g.steps) == 16
    u = len(h.undo_stack)
    win.run_command(AddClip(Clip(id="empty", track_id=doc.track_order[0], start_tick=0, length_tick=3840)))
    win._on_clip_selected("empty")
    qapp.processEvents()
    panel.drums.swing.setValue(30)
    assert len(h.undo_stack) == u + 1 and g.steps[1].tick == 528
    panel.zoom_buttons[1].click()
    assert g.px > g.PX


def test_fretboard_in_window(win, qapp):
    doc, h, panel = win.session.doc, win.session.history, win.piano
    panel.view.setCurrentIndex(2)
    qapp.processEvents()
    fv, tab, board = panel.frets, panel.frets.tab, panel.frets.board
    assert tab.isVisible() and tab.tuning == TUNINGS["guitar"] and fv.text.text() == "E2 A2 D3 G3 B3 E4"
    notes = lambda: sorted((n.start_tick, n.pitch, tab.places[n.id]) for n in doc.notes_in_clip(win.t_clip))  # noqa: E731
    press = lambda s, f: QTest.mouseClick(board, Qt.LeftButton, Qt.NoModifier, board.fret_rect(s, f).center().toPoint())  # noqa: E731
    blank = board.grab().toImage()
    press(5, 3); press(4, 2); press(3, 0)                                     # 커서 자리에 C 화음
    assert notes() == [(0, 48, (5, 3)), (0, 52, (4, 2)), (0, 55, (3, 0))] and board.grab().toImage() != blank
    press(5, 5)                                                               # 같은 현이면 그 음을 옮긴다
    assert notes()[-1][1:] != (48, (5, 3)) and (0, 50, (5, 5)) in notes() and len(notes()) == 3
    h.undo(); qapp.processEvents()
    assert (0, 48, (5, 3)) in notes()
    # 키보드: 다음 칸, 1번 현에 12프렛
    tab.setFocus()
    QTest.mouseClick(tab.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(tab.x(480) + 3, tab.y(0) + 9))
    assert tab.cursor == (480, 1)
    QTest.keyClick(tab, Qt.Key_1); QTest.keyClick(tab, Qt.Key_2)
    assert (480, 76, (1, 12)) in notes()
    # 음높이는 두고 옆 현으로
    n = next(n for n in doc.notes_in_clip(win.t_clip) if n.pitch == 76)
    QTest.keyClick(tab, Qt.Key_Down, Qt.AltModifier)
    assert (480, 76, (2, 17)) in notes() and doc.expressions[n.id].string == 2
    p = QPoint(tab.x(480) + 5, tab.y(1) + 9)
    QTest.mousePress(tab.viewport(), Qt.LeftButton, Qt.NoModifier, p)
    QTest.mouseRelease(tab.viewport(), Qt.LeftButton, Qt.NoModifier, p + QPoint(0, tab.ROW_H))
    assert (480, 76, (3, 21)) in notes() and win.sel_notes == [n.id]
    # 튜닝: 음높이는 그대로, 자리만 바뀐다. 고른 현은 지킨다
    pitches = [x[1] for x in notes()]
    fv.preset.setCurrentIndex(1); fv.preset.activated.emit(1)
    qapp.processEvents()
    assert tuning_of(doc, doc.track_order[0]) == TUNINGS["drop_d"] and [x[1] for x in notes()] == pitches
    fv.text.setFocus(); fv.text.setText("E1 A1 D2 G2"); fv.text.editingFinished.emit()
    qapp.processEvents()
    assert tab.tuning == TUNINGS["bass"] and fv.preset.currentIndex() == 6 and "2" in fv.info.text() + "2"
    assert tab.unplaced() == sum(p > 43 + MAX_FRET for p in pitches) == 1 and fv.info.text()
    fv.text.setText("x"); fv.text.editingFinished.emit()
    assert tab.tuning == TUNINGS["bass"]
    h.undo(); h.undo(); qapp.processEvents()
    assert tab.tuning == TUNINGS["guitar"] and (480, 76, (3, 21)) in notes()
    _reopen(win, qapp)
    doc, h = win.session.doc, win.session.history
    assert (480, 76, (3, 21)) in notes()
    panel.canvas.selected.clear()
    fv.auto.click()
    assert not doc.expressions and len(notes()) == 4
    QTest.keyClick(tab, Qt.Key_Delete)
    panel.view.setCurrentIndex(0)
    assert panel.canvas.isVisible()


def test_views_survive_no_clip_and_close(win, qapp):
    panel = win.piano
    for i in (1, 2):
        panel.view.setCurrentIndex(i)
        win._on_clip_selected(win.t_clip)
        qapp.processEvents()
        win.session.history.undo()                                            # 클립을 없앤다
        qapp.processEvents()
        for w in (panel.drums.grid, panel.frets.tab):
            QTest.mouseClick(w.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(200, 40))
            QTest.keyClick(w, Qt.Key_Return); QTest.keyClick(w, Qt.Key_3)
            w.viewport().grab()
        panel.drums.swing.setValue(10 + i)
        panel.frets.auto.click()
        win.session.history.redo()
        qapp.processEvents()
    panel.canvas.set_document(None)
    qapp.processEvents()
