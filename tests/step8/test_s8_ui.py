"""STEP 8 화면: 버스, 출력·센드, 이펙터 랙, 응답 파일, 프리즈, 자동화 레인, 미터, 마스터링. 화면을 눌러 문서와 엔진을 확인한다."""
from __future__ import annotations

import time

import numpy as np
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from sonaria.audio import mastering as M
from sonaria.audio.render import RenderSettings, render_project
from sonaria.audio.service import DeviceSettings
from sonaria.commands.edits import AddClip, AddNotes, AddTrack, AssignInstrument, SetChannelStrip, SetEffectParam
from sonaria.commands.express import lane_of
from sonaria.model.entities import Clip, Instrument, Note, Track


def wait(qapp, ok, seconds=20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if ok():
            return True
        time.sleep(0.01)
    return False


def pick(combo, data):
    i = combo.findData(data)
    assert i >= 0, data
    combo.setCurrentIndex(i)
    combo.activated.emit(i)


@pytest.fixture
def win(make_window, qapp, native, tmp_path):
    ctx, w = make_window(start_engine=False)
    w.audio.attach(native)
    w.audio.open_device(DeviceSettings(device_name="null"))
    s = w.create_project(tmp_path, "믹스 하나")
    h = s.history
    for t in ("a", "b"):
        h.execute(AddTrack(Track(id=t, name=t)))
        h.execute(AssignInstrument(t, Instrument(id=f"i{t}", name="펄스", engine="testpulse")))
        h.execute(AddClip(Clip(id=f"c{t}", track_id=t, name="", start_tick=0, length_tick=3840)))
        h.execute(AddNotes([Note(id=f"{t}{k}", clip_id=f"c{t}", pitch=60 + k, start_tick=480 * k + 240, length_tick=200, velocity=90) for k in range(6)]))
        h.execute(SetChannelStrip(t, gain_db=-12.0))
    w.resize(1280, 800)
    w.show()
    w.docks["mixer"].raise_()
    assert wait(qapp, lambda: set(w.audio.service.track_index) == {"a", "b"})
    return w


def synced(w, qapp):
    """화면의 편집이 엔진까지 갔는가."""
    wait(qapp, lambda: not w.audio.sync_timer.isActive(), 5)
    w.audio.service.submit(lambda: None).result(20)
    qapp.processEvents()


def test_busses_sends_and_routing_from_screen(win, qapp):
    mx, ch, d = win.mixer, win.mixer.channel, win.session.doc
    mx.add_group.click(), mx.add_return.click()
    g, r = (next(t.id for t in d.tracks.values() if t.kind == k) for k in ("group", "return"))
    assert mx.selected == r and set(mx.strips) == {"a", "b", g, r} and mx.strips[g].kind.text() != mx.strips["a"].kind.text()
    QTest.mouseClick(mx.strips["a"].name, Qt.LeftButton)
    assert mx.selected == "a" == win.sel_track
    pick(ch.output, g)
    ch.send_add.click()
    level, pre, off = ch.sends[r]
    level.setValue(-3.0)
    assert ch.sends[r][0] is level                    # 값을 고치는 동안 칸이 바뀌지 않는다
    pre.click()
    s = d.mix["a"]
    assert s.output == g and (s.sends[0].level_db, s.sends[0].pre_fader) == (-3.0, True)
    synced(win, qapp)
    sv = win.audio.service
    assert sv._routes_cache == [(sv.track_index["a"], sv.track_index[g], [(sv.track_index[r], -3.0, True)])]
    # 되돌아오는 곳은 목록에 나오지 않는다: 리턴은 자기 자신과, 자기에게 보내는 그룹으로 갈 수 없다
    mx.pick(g)
    ch.send_add.click()
    mx.pick(r)
    assert ch.output.findData(g) < 0 and ch.send_target.findData(r) < 0
    mx.pick("a")
    ch.sends[r][2].click()
    assert d.mix["a"].sends == () and not ch.sends
    win.undo()
    assert ch.sends and d.mix["a"].sends[0].pre_fader
    mx.pick(r)
    ch.delete_btn.click()
    assert r not in d.tracks and d.mix["a"].sends == () and mx.selected is None and r not in mx.strips
    win.undo()
    assert d.mix["a"].sends[0].target_track_id == r


def test_fx_rack_and_automation_lane(win, qapp):
    mx, ch, d = win.mixer, win.mixer.channel, win.session.doc
    mx.pick("a")
    for k in ("builtin.compressor", "builtin.eq"):
        ch.kind.setCurrentIndex(ch.kind.findData(k))
        ch.add.click()
    kinds = lambda: [f.type_id for f in d.mix["a"].insert_effects]  # noqa: E731
    assert kinds() == ["builtin.compressor", "builtin.eq"] and ch.list.count() == 2 and ch.list.currentRow() == 1
    ch.up.click()
    assert kinds() == ["builtin.eq", "builtin.compressor"] and ch.current().type_id == "builtin.eq"
    ch.params["low_db"].setValue(6.0)
    ch.enabled.click()
    fx = d.mix["a"].insert_effects[0]
    assert fx.params["low_db"] == 6.0 and not fx.enabled
    synced(win, qapp)
    sv = win.audio.service
    e, i = sv.engine, sv.track_index["a"]
    assert [x[0] if isinstance(x, tuple) else x["type_id"] for x in e.track_effect_chain(i)] == kinds()
    assert e.track_effect_param(i, fx.instance_id, "low_db") == 6.0 and not e.track_effect_enabled(i, fx.instance_id)
    # 자동화 레인: 효과 파라미터와 마스터 음량
    strip = win.automation
    win.actions_["view.automation"].trigger()
    qapp.processEvents()
    for want in (("a", f"fx:{fx.instance_id}:low_db"), (None, "gain_db")):
        k = next(n for n, (t, _) in enumerate(strip._targets) if t == want)
        strip.choose.setCurrentIndex(k)
        QTest.mouseClick(strip, Qt.LeftButton, Qt.NoModifier, QPoint(strip._x(960), strip._y(-6.0)))
        assert abs(lane_of(d, *want).points[0].value + 6.0) < 1.0
    strip.grab()
    synced(win, qapp)
    assert {x[0] for x in sv._automation_cache} == {i, -1}
    ch.remove.click()
    assert lane_of(d, "a", f"fx:{fx.instance_id}:low_db") is None and lane_of(d, None, "gain_db") is not None
    ch.preset.setCurrentIndex(ch.preset.findData("bass_drive"))
    ch.preset_btn.click()
    assert kinds()[2:4] == ["builtin.amp", "builtin.cabinet"]
    win.undo()
    assert kinds() == ["builtin.compressor"]


def test_cabinet_file(win, qapp, tmp_path, monkeypatch):
    import soundfile as sf

    mx, ch, d = win.mixer, win.mixer.channel, win.session.doc
    mx.pick("a")
    ch.kind.setCurrentIndex(ch.kind.findData("builtin.cabinet"))
    ch.add.click()
    inst = ch.current().instance_id
    assert ch.ir_pick.isVisibleTo(ch) and "4096" in ch.ir_label.text()
    x = np.random.default_rng(1).standard_normal(6000).astype("f4") * np.exp(-np.arange(6000) / 900, dtype="f4")
    long, short, quiet = tmp_path / "긴 응답.wav", tmp_path / "s.wav", tmp_path / "q.wav"
    sf.write(long, x, 48000, subtype="FLOAT")
    sf.write(short, x[:1000], 48000, subtype="FLOAT")
    sf.write(quiet, x[:1000] * 0, 48000, subtype="FLOAT")
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: asked.append(a[2]) or QMessageBox.No)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: asked.append(a[2]))
    assert not win.mixing.set_ir("a", inst, long) and "6000" in asked[0] and ch.current().asset_id is None
    assert not win.mixing.set_ir("a", inst, quiet) and not win.mixing.set_ir("a", inst, tmp_path / "none.wav") and len(asked) == 3
    assert win.mixing.set_ir("a", inst, short) and "1000" in ch.ir_label.text()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    assert win.mixing.set_ir("a", inst, long) and "4096" in ch.ir_label.text()
    synced(win, qapp)
    assert win.audio.service.problems == []
    ch.ir_clear.click()
    assert ch.current().asset_id is None


def test_freeze_from_screen(win, qapp):
    mx, ch, d = win.mixer, win.mixer.channel, win.session.doc
    mx.pick("a")
    ch.kind.setCurrentIndex(ch.kind.findData("builtin.reverb"))
    ch.add.click()
    inst = ch.current().instance_id
    ch.freeze_btn.click()
    assert wait(qapp, lambda: d.tracks["a"].freeze is not None)
    synced(win, qapp)
    assert win.audio.service.freeze_states == {"a": "ok"} and mx.strips["a"].kind.text() != mx.strips["b"].kind.text()
    win.run_command(SetEffectParam("a", inst, "mix", 0.8))
    synced(win, qapp)
    assert win.mixing.freeze_state("a") == "stale" and wait(qapp, lambda: ch.freeze_note.text() != "", 5)
    ch.freeze_btn.click()
    assert d.tracks["a"].freeze is None
    ch.freeze_btn.click()
    ch.freeze_btn.click()                              # 하는 중에 누르면 취소
    assert wait(qapp, lambda: not win.mixing.freezing) and d.tracks["a"].freeze is None


def test_meters_and_mastering(win, qapp, native, tmp_path):
    mx, d = win.mixer, win.session.doc
    mx.pick(mx.MASTER)
    mx.mastering.click()
    dlg = win.mixing.dialog
    dlg.preset.setCurrentIndex(dlg.preset.findData("battle"))
    dlg.auto.click()
    assert win.mixing.busy is None                     # 프리셋이 없으면 시작하지 않는다
    dlg.apply_btn.click()
    assert d.master.loudness_target_lufs == -14.0 and len(d.master.insert_effects) == 4
    dlg.keep.setChecked(False)
    dlg.auto.click()
    assert wait(qapp, lambda: win.mixing.busy is None, 60)
    gain = d.master.insert_effects[0].params["gain_db"]
    m = M.measure(native, d.snapshot(), win.session.root)
    assert gain != 0.0 and (abs(m.integrated + 14.0) < 1.0 or gain == 24.0 or m.reduction_db > 6), (gain, m)
    assert m.true_peak_db <= -0.9 and dlg.text.text()
    before = d.state_hash()
    out = tmp_path / "x.wav"
    ref = render_project(native, d.snapshot(), win.session.root, RenderSettings(path=out)) and out.read_bytes()
    dlg.ab.click()
    assert wait(qapp, lambda: win.mixing.busy is None, 60)
    sv = win.audio.service
    off = M.measure(native, M.bypassed(d.snapshot()), win.session.root).integrated
    assert sv.master_ab == pytest.approx(max(-40.0, min(24.0, m.integrated - off)), abs=0.05)
    assert not any(sv.engine.master_effect_enabled(f.instance_id) for f in d.master.insert_effects)
    render_project(native, d.snapshot(), win.session.root, RenderSettings(path=out))
    assert out.read_bytes() == ref and d.state_hash() == before        # 듣기만 바뀌고 내보내기와 문서는 그대로
    dlg.ab.click()
    assert sv.master_ab is None and all(sv.engine.master_effect_enabled(f.instance_id) for f in d.master.insert_effects)
    # 미터: 재생하면 움직이고, 초기화하면 비고, 멈추면 통합 값이 남는다
    win.audio.play_pause()
    assert wait(qapp, lambda: win.audio.loudness.integrated() is not None and all(any(c.isdigit() for c in w.text()) for w in (mx.loud, mx.strips["a"].rms)), 10)
    win.audio.stop()
    assert any(c.isdigit() for c in mx.loud.text())
    time.sleep(0.3)
    qapp.processEvents()
    mx.reset.click()
    assert win.audio.loudness.integrated() is None


def test_ab_reports_when_loudness_is_unknown(win, qapp, monkeypatch):
    def fail(*a, **k):
        raise M.MeasureFailed("render.error.no_tracks")
    monkeypatch.setattr(M, "measure", fail)
    win.mixer.mastering.click()
    dlg = win.mixing.dialog
    dlg.apply_btn.click()
    dlg.ab.click()
    from sonaria.core.strings import tr

    assert wait(qapp, lambda: win.mixing.busy is None)
    assert win.audio.service.master_ab == 0.0 and dlg.text.text() == tr("mastering.ab_unmatched")
    dlg.close()
    assert win.audio.service.master_ab is None


def test_narrow_window_keyboard_and_switch(win, qapp, tmp_path):
    mx, ch = win.mixer, win.mixer.channel
    mx.pick("a")
    win.resize(900, 600)
    qapp.processEvents()
    assert mx.split.sizes()[0] > 0 and mx.split.sizes()[1] > 0 and mx.scroll.viewport().width() > 60
    s = mx.strips["b"]
    s.name.setFocus()
    QTest.keyClick(s.name, Qt.Key_Return)
    assert mx.selected == "b"
    old = win.session.doc.mix["b"].pan
    s.pan.setFocus()
    QTest.keyClick(s.pan, Qt.Key_Right)                # 키보드로 바꾼 팬도 기록된다
    assert win.session.doc.mix["b"].pan > old
    win.session.history.mark_saved()
    win.create_project(tmp_path, "다른 곡")
    qapp.processEvents()
    assert mx.selected is None and not ch.body.isVisibleTo(ch) and not mx.strips
    win.grab()
