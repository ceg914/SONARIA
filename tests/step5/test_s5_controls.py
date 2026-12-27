"""STEP 5: 클립의 CC·피치 벤드 레인(TD-84), 페달 값 정리(TD-54), 위치를 옮길 때의 컨트롤러 값."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest

from sonaria.audio import compile as C
from sonaria.commands.arrange import DuplicateClips, JoinClips, MoveClips, SetControl, SplitClip
from sonaria.commands.edits import AssignInstrument, DeleteClip
from sonaria.interchange.midi import ImportSong, export_midi, read_midi
from sonaria.model.document import ProjectDocument, validate_document
from sonaria.model.entities import Instrument, new_id
from tests.step4.test_s4_edit import _code, _doc
from tests.step4.test_s4_patterns import _reopen, win  # noqa: F401

pytestmark = pytest.mark.usefixtures("qapp")
SF2 = Path("/usr/share/sounds/sf2/FluidR3_GM.sf2")
need_sf2 = pytest.mark.skipif(not SF2.is_file(), reason="FluidR3_GM.sf2 없음")


def _state(doc):
    """시각마다의 컨트롤러 값(같은 값의 반복과 넣는 순서는 소리에 영향이 없으므로 뺀다)."""
    evs, cur, out = [], {}, []
    for c in sorted(doc.clips.values(), key=lambda c: c.start_tick):
        evs += C.control_events(c, 0)
    for t, _ti, kind, _ch, num, v, b in sorted(evs, key=lambda e: e[0]):
        k, val = (kind, num), b if kind == "bend" else v
        if cur.get(k, 0) != val:
            cur[k] = val
            out.append((t, k, val))
    return out


def test_lane_commands_and_files():
    doc, h, c, ids = _doc([(60, 0, 960, 90)], start=3840, length=3840 * 2)
    st = doc.state_hash()
    assert b"controls" not in doc.to_parts()["arrangement"]
    h.execute(SetControl(c, "cc64", {0: 10, 480: 64, 960: 127, 1920: 63}))
    h.execute(SetControl(c, "bend", {0: 0, 3000: 8191, 5000: -8192}))
    h.execute(SetControl(c, "cc11", {100: 50}))
    ev = C.control_events(doc.clips[c], 3)
    end = 3840 * 3 - 1
    assert [e[0] - 3840 for e in ev if e[4] == 64] == [0, 480, 1920] and [e[5] for e in ev if e[4] == 64] == [0, 127, 0]   # 64를 경계로 0과 127만
    assert (end, 3, "bend", 0, 0, 0, 0) in ev and (end, 3, "cc", 0, 11, 127, 0) in ev                                   # 클립 끝에서 쉬는 값으로
    full, sound = doc.state_hash(), _state(doc)
    back = ProjectDocument.from_parts(doc.to_parts())
    assert back.state_hash() == full and validate_document(back) == [] and back.clips[c].controls == doc.clips[c].controls
    # 나누고 합쳐도 같은 소리(나눈 자리에서 한 tick 동안 쉬는 값이 되는 것은 뺀다)
    s = SplitClip(c, 3840 + 3840)
    h.execute(s)
    assert doc.clips[s.right_id].controls[0].points[0].model_dump() == {"tick": 0, "value": 8191}
    assert [x for x in _state(doc) if x[0] not in (7679, 7680)] == sound
    h.execute(JoinClips([c, s.right_id]))
    assert _state(doc) == sound
    while doc.state_hash() != full:
        h.undo()
    # 이어지지 않은 클립을 합치면 사이는 쉬는 값
    dup = DuplicateClips([c], 3840 * 4)
    h.execute(dup)
    before = _state(doc)
    assert before[len(sound):] == [(t + 3840 * 4, k, v) for t, k, v in sound]
    h.execute(JoinClips([c, dup.ids[c]]))
    assert [(k, v) for _t, k, v in _state(doc)] == [(k, v) for _t, k, v in before] and all(abs(a[0] - b[0]) <= 1 for a, b in zip(_state(doc), before))
    h.undo(); h.execute(DeleteClip(dup.ids[c])); h.execute(MoveClips([c], 960))
    assert _state(doc) == [(t + 960, k, v) for t, k, v in sound]
    while h.can_undo() and doc.state_hash() != st:
        h.undo()
    assert doc.state_hash() == st
    for target, pts in (("cc1", {0: 128}), ("cc1", {-1: 0}), ("bend", {0: 9000}), ("cc7", {0: 1}), ("cc101", {0: 1}), ("x", {0: 1})):
        assert _code(lambda: h.execute(SetControl(c, target, pts))) == "error.model.controls"
    h.execute(SetControl(c, "cc1", {0: 5}))
    h.execute(SetControl(c, "cc1", {}))
    assert doc.state_hash() == st


def test_midi_round_trip(tmp_path):
    doc, h, c, _ = _doc([(60, 0, 960, 90), (62, 3840, 960, 90)], start=0, length=3840 * 2)
    h.execute(SetControl(c, "cc1", {0: 5, 480: 90}))
    h.execute(SetControl(c, "bend", {240: 8191, 960: -8192, 1920: 1}))
    data, _w = export_midi(doc)
    imp = read_midi(data)
    assert not any("cc" in k or "bend" in k for k, _p in imp.warnings)
    lanes = {x.target: [(p.tick, p.value) for p in x.points] for x in ImportSong(imp, use_timing=False, pedal=False, timing=doc.timing).clips[0].controls}
    assert lanes["bend"][:3] == [(240, 8191), (960, -8192), (1920, 1)] and lanes["cc1"][:2] == [(0, 5), (480, 90)]


# ---------------------------------------------------------------- 소리
def _hz(x, sr=48000):
    x = np.asarray(x, dtype=np.float64).reshape(-1, 2).sum(axis=1)
    f = np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 18))
    lo = int(300 * (1 << 18) / sr)
    return (lo + int(np.argmax(f[lo:int(700 * (1 << 18) / sr)]))) * sr / (1 << 18)


UP = 440 * 2 ** (2 / 12)


@need_sf2
def test_engine_chases_controllers(native):
    e = native.Engine(48000.0, 512, 960)
    e.set_tempo_map([(0, 120.0)])
    t = e.add_track("f", "fluidsynth", str(SF2), 0, 80, 64, True, "standard")
    notes = [ev for k in range(8) for ev in ((960 * k, t, "on", 0, 69, 100, 0), (960 * k + 950, t, "off", 0, 69, 0, 0))]
    bends = [(1920, t, "bend", 0, 0, 0, 8191), (5760, t, "bend", 0, 0, 0, 0)]
    e.set_events_arrays(*C.EventArrays.from_tuples(notes + bends).cols())
    near = lambda got, want: abs(got - want) < 4                 # noqa: E731
    beat = 24000

    def listen(n=1):                                            # n박 가운데 마지막 박의 소리
        e.render(beat * (n - 1) + 4800, 256)
        x = _hz(e.render(14400, 256))
        e.render(beat - 19200, 256)
        return x
    try:
        e.play()
        got = {"start": listen(), "bent": listen(2)}
        e.seek_tick(0); got["back"] = listen()                  # 뒤에서 앞으로: 나중 벤드가 남지 않는다
        e.seek_tick(3840); got["into"] = listen()               # 벤드 구간 한가운데로
        e.stop(); e.render(4800, 256); e.seek_tick(3840); e.play(); got["play"] = listen()
        e.set_loop_ticks(2880, 4800, True); e.seek_tick(2880)   # 루프 시작이 벤드 구간 안이면 두 번째 바퀴도 같다
        got["loop1"] = listen(); listen(); got["loop2"] = listen()
        e.set_loop_ticks(0, 0, False); e.seek_tick(2880); listen()
        e.set_events_arrays(*C.EventArrays.from_tuples(notes).cols())   # 재생 중에 레인을 지운다
        got["removed"] = listen(2)
    finally:
        e.shutdown()
    want = {"start": 440, "bent": UP, "back": 440, "into": UP, "play": UP, "loop1": UP, "loop2": UP, "removed": 440}
    assert all(near(got[k], want[k]) for k in want), " ".join(f"{k}:{got[k]:.0f}" for k in want)


@need_sf2
def test_render_uses_lanes(native, tmp_path):
    from sonaria.audio.render import build_render_engine, RenderSettings

    doc, h, c, _ = _doc([(69, 0, 3840, 100)], start=0, length=3840 * 2)
    tr = doc.clips[c].track_id
    h.execute(AssignInstrument(tr, Instrument(id=new_id(), name="lead", engine="fluidsynth", source=str(SF2), program=80)))

    def hz():
        e, *_ = build_render_engine(native, doc.snapshot(), None, RenderSettings(path=tmp_path / "a.wav"))
        try:
            e.play()
            e.render(24000, 512)
            return _hz(e.render(24000, 512))
        finally:
            e.shutdown()
    assert abs(hz() - 440) < 4
    h.execute(SetControl(c, "bend", {0: 8191}))
    assert abs(hz() - UP) < 4


# ---------------------------------------------------------------- 화면
def test_lane_drawing(win, qapp):  # noqa: F811
    doc, h, lane, roll = win.session.doc, win.session.history, win.piano.lane, win.piano.canvas

    def drag(x0, y0, x1, y1, b=Qt.LeftButton):
        off = win.piano.horizontalScrollBar().value()
        a, z = QPoint(roll._x(x0) - off, y0), QPoint(roll._x(x1) - off, y1)
        QTest.mousePress(lane, b, Qt.NoModifier, a)
        lane.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(z), QPointF(z), Qt.NoButton, b, Qt.NoModifier))
        QTest.mouseRelease(lane, b, Qt.NoModifier, z)
        qapp.processEvents()

    lane.choose.setCurrentIndex(lane.choose.findData("bend"))
    blank, u = lane.grab().toImage(), len(h.undo_stack)
    drag(0, 37, 1920, 4)
    ps = lane.lane_points()
    assert len(h.undo_stack) == u + 1 and ps[0] == 0 and ps[max(ps)] == 8191 and list(ps.values()) == sorted(ps.values()) and lane.grab().toImage() != blank
    drag(960, 40, 1920, 40, Qt.RightButton)
    assert max(lane.lane_points()) < 960
    h.undo(); qapp.processEvents()
    assert lane.lane_points() == ps
    lane.choose.setCurrentIndex(lane.choose.findData("cc64"))
    assert lane.lane_points() == {}
    drag(0, 4, 480, 4)
    assert lane.lane_points() == {0: 127}
    h.execute(SetControl(win.t_clip, "cc74", {0: 30}))
    qapp.processEvents()
    assert lane.choose.findData("cc74") > 0
    _reopen(win, qapp)
    assert {x.target for x in win.session.doc.clips[win.t_clip].controls} == {"bend", "cc64", "cc74"} and lane.lane_points() == {0: 127}
    lane.choose.setCurrentIndex(0)
    lane.grab()
