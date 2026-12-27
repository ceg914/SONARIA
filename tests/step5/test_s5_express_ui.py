"""STEP 5 화면: 인스펙터의 주법·흩기·스트럼, 초보자 모드, 자동화 레인, 신시사이저 창, AIFF 알림. 저장 뒤 다시 열기까지 본다."""
from __future__ import annotations

import wave

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from sonaria.commands.edits import AddNotes, AssignInstrument
from sonaria.commands.express import lane_of
from sonaria.model.entities import Instrument, Note, new_id
from sonaria.model.synth import PRESETS
from sonaria.ui.panels.timeline import HEADER_W
from tests.step4.test_s4_patterns import _reopen, _wait, win  # noqa: F401

pytestmark = pytest.mark.usefixtures("qapp")


def _notes(win, qapp, ps):
    ns = [Note(id=new_id(), clip_id=win.t_clip, pitch=p, start_tick=t, length_tick=n, velocity=90) for p, t, n in ps]
    assert win.run_command(AddNotes(ns))
    ids = [n.id for n in ns]
    win.piano.canvas.selected = set(ids)
    win.piano.canvas.selection_changed.emit(sorted(ids))
    qapp.processEvents()
    return ids


def _pick(combo, data):
    i = combo.findData(data)
    assert i >= 0, data
    combo.setCurrentIndex(i)
    combo.activated.emit(i)


def test_inspector_expression(win, qapp):
    ids = _notes(win, qapp, [(52, 0, 960), (59, 0, 960), (64, 0, 960)])
    doc, h, ins = win.session.doc, win.session.history, win.inspector
    st, notes = doc.state_hash(), dict(doc.notes)
    _pick(ins.tools.art, "staccato")
    assert {doc.expressions[i].articulation for i in ids} == {"staccato"} and ins.tools.art.currentData() == "staccato"
    QTest.mouseClick(ins.tools.buttons["strum_down"], Qt.LeftButton)
    assert [doc.expressions[i].timing_offset_ms for i in ids] == [0, 15, 30]
    ins.tools.seed.setValue(42)
    QTest.mouseClick(ins.tools.buttons["humanize"], Qt.LeftButton)
    one = doc.state_hash()
    assert {doc.expressions[i].humanize_seed for i in ids} == {42} and {doc.expressions[i].articulation for i in ids} == {"staccato"}
    QTest.mouseClick(ins.tools.buttons["humanize"], Qt.LeftButton)
    assert doc.state_hash() == one
    _reopen(win, qapp)
    assert win.session.doc.state_hash() == one
    doc, h = win.session.doc, win.session.history
    win.piano.canvas.selection_changed.emit(sorted(ids))
    assert ins.tools.seed.value() == 42 and ins.tools.art.currentData() == "staccato"
    QTest.mouseClick(ins.reset, Qt.LeftButton)
    assert doc.state_hash() == st and doc.notes == notes
    h.undo()
    assert doc.state_hash() == one


def test_simple_mode_keeps_values(win, qapp):
    ids = _notes(win, qapp, [(60, 0, 960)])
    doc, ins, act = win.session.doc, win.inspector, win.actions_["view.simple"]
    _pick(ins.tools.art, "vibrato")
    st = doc.state_hash()
    act.trigger()
    assert ins.simple.isVisibleTo(ins) and not ins.note_host.isVisibleTo(ins) and win.ctx.settings.data.simple_mode
    act.trigger()
    act.trigger()
    assert doc.state_hash() == st                              # 모드를 바꾸는 것만으로는 바뀌지 않는다
    s = ins.simple.sliders
    s["strength"].setValue(50)
    s["strength"].sliderReleased.emit()
    s["natural"].setValue(80)
    s["natural"].sliderReleased.emit()
    e = doc.expressions[ids[0]]
    assert e.articulation == "vibrato" and e.humanize_seed == 1 and doc.notes[ids[0]].velocity == 90
    act.trigger()
    assert ins.note_host.isVisibleTo(ins) and ins.fields["offset"].text() == f"{e.timing_offset_ms:g}" and doc.expressions[ids[0]] == e
    win.session.history.undo(), win.session.history.undo()
    assert doc.state_hash() == st


def test_automation_strip(win, qapp):
    doc, strip = win.session.doc, win.automation
    tid = doc.clips[win.t_clip].track_id
    win.timeline.canvas.sel_track = tid
    win._on_track_selected(tid)
    assert not strip.isVisible()
    win.actions_["view.automation"].trigger()
    qapp.processEvents()
    assert strip.isVisible()
    st = doc.state_hash()
    x0, x1 = strip._x(1920), strip._x(3840)
    QTest.mouseClick(strip, Qt.LeftButton, Qt.NoModifier, QPoint(x0, strip._y(-20)))
    QTest.mousePress(strip, Qt.LeftButton, Qt.NoModifier, QPoint(x1, strip._y(-40)))
    QTest.mouseMove(strip, QPoint(x1, strip._y(0)))
    QTest.mouseRelease(strip, Qt.LeftButton, Qt.NoModifier, QPoint(x1, strip._y(0)))
    a = lane_of(doc, tid, "gain_db")
    assert [p.tick for p in a.points] == [1920, 3840] and abs(a.points[0].value + 20) < 1 and a.points[1].value == 0 and a.interpolation == "linear"
    strip.choose.setCurrentIndex(1)
    QTest.mouseClick(strip, Qt.LeftButton, Qt.NoModifier, QPoint(x0, strip._y(0.5)))
    _pick(strip.shape, "step")
    assert lane_of(doc, tid, "pan").interpolation == "step" and lane_of(doc, tid, "gain_db").interpolation == "linear"
    strip.grab()
    full = doc.state_hash()
    _reopen(win, qapp)
    doc = win.session.doc
    assert doc.state_hash() == full and len(doc.automation) == 2
    win.timeline.canvas.sel_track = tid
    win._on_track_selected(tid)
    assert strip.shape.currentData() == "step"
    QTest.mouseClick(strip, Qt.RightButton, Qt.NoModifier, QPoint(strip._x(1920), 40))
    assert lane_of(doc, tid, "pan") is None
    win.session.history.undo()
    assert doc.state_hash() == full != st
    QTest.mouseClick(strip, Qt.LeftButton, Qt.NoModifier, QPoint(HEADER_W - 2, 78))           # 머리 부분은 그림 영역이 아니다
    assert doc.state_hash() == full


def test_synth_dialog(win, qapp):
    doc, tid = win.session.doc, win.session.doc.clips[win.t_clip].track_id
    win._on_track_selected(tid)
    st = doc.state_hash()
    win.actions_["track.synth"].trigger()
    d = win._synth
    assert doc.state_hash() == st and not d.fields["cutoff"].isEnabled()                          # 열기만 하면 바뀌지 않는다
    _pick(d.preset, "bass")
    inst = doc.instruments[doc.tracks[tid].instrument_id]
    assert inst.engine == "synth" and inst.synth == PRESETS["bass"] and d.fields["cutoff"].value() == 350
    d.fields["cutoff"].setValue(800)
    _pick(d.fields["osc1"], 3)
    full = doc.state_hash()
    now = doc.instruments[doc.tracks[tid].instrument_id]
    assert now.id == inst.id and now.synth.cutoff == 800 and now.synth.osc1 == 3
    win.session.history.undo()
    assert d.fields["osc1"].currentData() == PRESETS["bass"].osc1
    win.session.history.redo()
    _reopen(win, qapp)
    assert win.session.doc.state_hash() == full
    for _ in range(3):
        win.session.history.undo()
    # 되돌리기 기록은 다시 열면 비므로 프로젝트는 그대로다
    assert win.session.doc.state_hash() == full


def test_live_issues(win, qapp):
    """음원이 내지 못하는 주법과 운지가 맞지 않는 주법을 화면에서 알린다. 음표는 바꾸지 않는다."""
    ids = _notes(win, qapp, [(45, 0, 480)])
    doc, tid = win.session.doc, win.session.doc.clips[win.t_clip].track_id
    assert win.run_command(AssignInstrument(tid, Instrument(id=new_id(), name="g", engine="fluidsynth", source="/none.sf2", program=25)))
    _pick(win.inspector.tools.art, "hammer_on")
    st = doc.state_hash()
    codes = {i.code for i in win.library_ui.issues(tid)}
    assert codes == {"articulation_approx", "technique_hammer_on"}
    win.library_ui.check_live()
    assert win.piano.canvas.issues[ids[0]][0] == "warning" and win.library_ui.issue_texts(tid) and doc.state_hash() == st


def test_aiff_notice(win, qapp, tmp_path):
    """AIFF를 쓰는 SFZ는 재생을 시작할 때 알린다(TD-34). WAV로 바꾸면 알리지 않는다."""
    (tmp_path / "a.aiff").write_bytes(b"FORM0000AIFF")
    with wave.open(str(tmp_path / "a.wav"), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000), w.writeframes(b"\0\0" * 100)
    p = tmp_path / "x.sfz"
    p.write_text("<region> sample=a.aiff\n")
    _notes(win, qapp, [(60, 0, 480)])
    tid = win.session.doc.clips[win.t_clip].track_id
    assert win.run_command(AssignInstrument(tid, Instrument(id=new_id(), name="x", engine="sfizz", source=str(p))))
    win.library_ui.check_playback()
    assert _wait(qapp, lambda: "AIFF" in win.statusBar().currentMessage())
