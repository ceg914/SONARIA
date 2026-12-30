"""STEP 10 화면: 게임 음악 창의 단추와 칸이 문서, 재생, 파일에 닿는지 본다."""
import json
import re
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractButton, QFileDialog, QLabel, QMessageBox

from sonaria.commands.edits import AddClip, AddNotes, AddTrack, AssignInstrument, SetChannelStrip, SetLoop
from sonaria.model.entities import Clip, Instrument, LoopRange, Note, Track

BAR = 3840


def wait(qapp, ok, seconds=20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if ok():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def win(qapp, make_window, tmp_path):
    _, w = make_window(start_engine=True)
    w.show()
    assert wait(qapp, lambda: w.audio.active)
    s = w.create_project(tmp_path, "게임 곡")
    h = s.history
    for t in "ab":
        h.execute(AddTrack(Track(id=t, name=f"트랙 {t}")))
        h.execute(AssignInstrument(t, Instrument(id=f"i{t}", name="펄스", engine="testpulse")))
        h.execute(AddClip(Clip(id=f"c{t}", track_id=t, name="", start_tick=0, length_tick=4 * BAR)))
        h.execute(AddNotes([Note(id=f"{t}{k}", clip_id=f"c{t}", pitch=60, start_tick=960 * k, length_tick=300, velocity=90) for k in range(16)]))
    h.execute(SetChannelStrip("b", gain_db=6.0))
    h.execute(SetLoop(LoopRange(start_tick=BAR, end_tick=3 * BAR)))
    w.actions_["tools.game"].trigger()
    return w


def click(qapp, w, name):
    b = w.game.dlg.buttons[name]
    assert b.isEnabled(), name
    b.click()
    qapp.processEvents()


def cell(qapp, table, r, c, text):
    table.item(r, c).setText(text)
    qapp.processEvents()


def test_segments_layers_and_rules_reach_the_document(qapp, win):
    d, game = win.game.dlg, lambda: win.session.doc.extensions.game
    click(qapp, win, "from_loop")
    assert [(s.start_tick, s.end_tick, s.loop) for s in game().segments] == [(0, BAR, False), (BAR, 3 * BAR, True), (3 * BAR, 4 * BAR, False)]
    d.segs.setCurrentCell(0, 0)
    click(qapp, win, "rule_add")
    d.rules.cellWidget(0, 2).setCurrentIndex(3)
    qapp.processEvents()
    d.rules.cellWidget(0, 3).setValue(200)
    qapp.processEvents()
    cell(qapp, d.segs, 0, 0, "도입")                    # 이름을 바꾸면 전환도 따라간다
    r = game().transitions[0]
    assert (r.source, r.sync, r.fade_ms) == ("도입", "end", 200) and r.target == game().segments[1].name
    cell(qapp, d.segs, 0, 2, "1:3")
    assert game().segments[0].end_tick == 1920
    d.segs.item(0, 3).setCheckState(Qt.Checked)
    qapp.processEvents()
    assert game().segments[0].loop
    cell(qapp, d.layers, 0, 1, "드럼")
    d.cue.setText("전투")
    d.cue.editingFinished.emit()
    qapp.processEvents()
    assert game().layers[0].tracks == ("a",) and game().cue_name == "전투"
    before = game()
    for r_, c, bad in ((0, 1, "엉뚱"), (0, 2, "1"), (0, 0, ""), (0, 0, game().segments[1].name)):
        cell(qapp, d.segs, r_, c, bad)
        assert d.status.text() and game() == before and d.segs.item(r_, c).text() != bad
    click(qapp, win, "seg_remove")                      # 없는 구간을 가리키는 전환은 함께 지운다
    assert len(game().segments) == 2 and not game().transitions
    win.session.history.undo()
    qapp.processEvents()
    assert game() == before and d.segs.rowCount() == 3 and d.rules.rowCount() == 1
    click(qapp, win, "seg_add")
    assert game().segments[-1].start_tick == 4 * BAR


def test_audition_repeats_the_segment_and_passes_the_seam(qapp, win):
    d, sv = win.game.dlg, win.audio.service
    assert wait(qapp, lambda: bool(win.audio.last_sync))
    click(qapp, win, "from_loop")
    d.segs.setCurrentCell(0, 0)
    click(qapp, win, "audition")
    assert win.session.doc.loop == LoopRange(start_tick=0, end_tick=BAR) and win.audio.loop_enabled
    assert wait(qapp, sv.is_playing, 3)
    seen = []

    def wrapped():
        seen.append(sv.position_tick())
        return len(seen) > 1 and seen[-1] < seen[-2]
    assert wait(qapp, wrapped, 8) and max(seen) <= BAR
    sv.stop()


def test_export_button_writes_a_folder_and_asks_before_overwriting(qapp, win, tmp_path, monkeypatch):
    out = tmp_path / "출력 자리"
    out.mkdir()
    asked = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(out))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a) or QMessageBox.No)
    g = win.game
    click(qapp, win, "export")
    assert g.dlg.status.text() and not list(out.iterdir())          # 구간이 없으면 이유를 말한다
    click(qapp, win, "from_loop")
    click(qapp, win, "export")
    assert g.running and not g.dlg.buttons["export"].isEnabled()
    assert wait(qapp, lambda: not g.running) and g.result.status == "done_with_warnings"
    assert "{" not in g.dlg.status.text() and re.search(r"\d+개", g.dlg.status.text().split("\n")[1])      # b가 0 dB를 넘는다
    d = out / "게임 곡"
    meta = json.loads((d / "게임 곡.json").read_text(encoding="utf-8"))
    assert [s["loop"] for s in meta["segments"]] == [False, True, False] and str(d) in g.dlg.status.text()
    click(qapp, win, "export")
    assert asked and not g.running
    g.export(out / "취소")
    click(qapp, win, "cancel")
    assert wait(qapp, lambda: not g.running) and g.result.status == "cancelled" and not (out / "취소").exists()


def test_window_text_is_korean(qapp, win):
    click(qapp, win, "from_loop")
    click(qapp, win, "rule_add")
    d = win.game.dlg
    texts = [d.windowTitle(), *(d.tabs.tabText(i) for i in range(d.tabs.count())), *(w.text() for k in (QLabel, QAbstractButton) for w in d.findChildren(k))]
    texts += [t.horizontalHeaderItem(c).text() for t in (d.segs, d.layers, d.rules) for c in range(t.columnCount())]
    assert not [t for t in texts if "game." in t]
    assert not [t for t in texts if re.search("[A-Za-z]", t.replace("JSON", "").replace("rest", ""))]
