"""S2-11 GUI, S2-06g·h·i(재생 헤드·미리 듣기·가상 건반). 기준: docs/STEP_2_TEST_PLAN.md 4·9장.
offscreen + 가상(null) 장치. 악기는 testpulse로 바꿔 음원 없이도 같은 결과가 나오게 한다(S2-11h는 실제 음원)."""
from __future__ import annotations

import random
import re
import statistics
import time
from pathlib import Path

import numpy as np
import pytest

from .s2util import ROOT, SR, record, wait_until


def _testpulse_doc(name="GUI 시험", notes_per_bar=4, bars=8):
    from sonaria.model.entities import Instrument
    from sonaria.model.factory import sample_project

    doc = sample_project(name)
    for iid, inst in list(doc.instruments.items()):
        doc.instruments[iid] = Instrument(id=iid, name=inst.name, engine="testpulse")
    return doc


def _window(make_window, qapp, tmp_path, doc=None):
    ctx, win = make_window(start_engine=True)
    win.resize(1400, 900)
    win.show()
    assert wait_until(qapp, lambda: win.audio.active, 20), "재생 서비스가 시작되지 않음"
    s = win.create_project(tmp_path, "GUI", doc=doc or _testpulse_doc())
    assert s is not None
    assert wait_until(qapp, lambda: bool(win.audio.last_sync) and win.audio.service.track_index, 30)
    assert wait_until(qapp, lambda: (win.audio.service.stats().get("device") or {}).get("running"), 10)
    return ctx, win


def _held(win) -> int:
    return int(win.audio.service.engine.stats()["held_notes"])


# ---------------------------------------------------------------- S2-11a
def test_s2_11a_transport_controls(qapp, make_window, tmp_path):
    ids = ("transport.play", "transport.stop", "transport.rewind", "transport.loop", "transport.metronome", "transport.panic",
           "file.export_audio")
    ctx0, w0 = make_window(start_engine=False)
    no_engine = {a: w0.actions_[a].isEnabled() for a in ids}
    no_engine_tip = w0.actions_["transport.play"].toolTip()
    ctx, win = make_window(start_engine=True)
    win.show()
    wait_until(qapp, lambda: win.audio.active, 20)
    no_project = {a: win.actions_[a].isEnabled() for a in ids}
    s = win.create_project(tmp_path, "GUI", doc=_testpulse_doc())
    wait_until(qapp, lambda: bool(win.audio.last_sync), 30)
    with_project = {a: win.actions_[a].isEnabled() for a in ids}
    t0 = time.perf_counter()
    win.actions_["transport.play"].trigger()
    started = wait_until(qapp, lambda: win.audio.service.is_playing(), 1.0)
    play_ms = (time.perf_counter() - t0) * 1000
    time.sleep(0.3)
    t1 = time.perf_counter()
    win.actions_["transport.stop"].trigger()
    stopped = wait_until(qapp, lambda: not win.audio.service.is_playing(), 1.0)
    stop_ms = (time.perf_counter() - t1) * 1000
    ok = (not any(no_engine.values()) and bool(no_engine_tip) and not any(no_project.values()) and all(with_project.values())
          and started and stopped and play_ms <= 100 and stop_ms <= 100)
    record("S2-11a", "PASS" if ok else "FAIL", {"no_engine_enabled": no_engine, "no_engine_tooltip": no_engine_tip,
                                                "no_project_enabled": no_project, "with_project_enabled": with_project,
                                                "play_reaction_ms": round(play_ms, 1), "stop_reaction_ms": round(stop_ms, 1),
                                                "criterion": "프로젝트·엔진이 있으면 활성이고 100 ms 안에 엔진 상태가 바뀜, 엔진이 없으면 비활성 + 이유"})
    assert ok


# ---------------------------------------------------------------- S2-11b
def test_s2_11b_audio_settings_dialog(qapp, make_window, tmp_path):
    from sonaria.audio.service import DeviceSettings

    ctx, win = _window(make_window, qapp, tmp_path)
    win.audio.show_settings()
    wait_until(qapp, lambda: win.audio.settings_dialog is not None, 2)
    dlg = win.audio.settings_dialog
    qapp.processEvents()
    devices = [dlg.device.itemText(i) for i in range(dlg.device.count())]
    rows = dlg.formats.rowCount()
    actual0 = dlg.actual.text()
    dlg.device.setCurrentIndex(dlg.device.count() - 1)  # 가상 장치
    dlg.buffer.setCurrentIndex(dlg.buffer.findData(512))
    dlg._apply()
    applied = wait_until(qapp, lambda: (win.audio.service.stats().get("device") or {}).get("requested_frames") == 512, 5)
    wait_until(qapp, lambda: "512" in dlg.actual.text(), 2)
    actual1 = dlg.actual.text()
    dlg.apply_requested.emit(DeviceSettings(device_name="null", buffer_frames=300))
    qapp.processEvents()
    err = dlg.error.text()
    dlg.reject()
    st = win.audio.service.stats()["device"]
    ok = (len(devices) >= 2 and rows == 3 and applied and "512" in actual1 and str(int(st["actual_sample_rate"])) in actual1
          and bool(err) and re.search(r"[가-힣]", err) is not None and st["requested_frames"] == 512)
    record("S2-11b", "PASS" if ok else "FAIL", {"devices": devices, "format_rows": rows, "actual_before": actual0, "actual_after": actual1,
                                                "rejection_message": err, "device_after_rejection": st["requested_frames"],
                                                "criterion": "장치·샘플레이트·버퍼 선택과 적용, 실제 값·지원 형식 표시, 지원하지 않는 값 거부 메시지"})
    assert ok


# ---------------------------------------------------------------- S2-11c / S2-06g
def test_s2_11c_06g_playhead(qapp, make_window, tmp_path):
    ctx, win = _window(make_window, qapp, tmp_path)
    svc = win.audio.service
    win.audio.play_pause()
    xs, diffs = [], []
    end = time.monotonic() + 1.5
    tm = svc.tempo_map()
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.01)
        ph = win.timeline.canvas.playhead
        if ph is None:
            continue
        xs.append(win.timeline.canvas._x(ph))
        diffs.append(abs(svc.position_samples() - tm.tick_to_sample(ph)) / SR * 1000)
    increasing = len(xs) > 10 and xs[-1] > xs[0] and all(b >= a for a, b in zip(xs, xs[1:]))
    win.audio.stop()
    wait_until(qapp, lambda: win.timeline.canvas.playhead == 0, 2)
    back = win.timeline.canvas.playhead
    c_ok = increasing and back == 0
    record("S2-11c", "PASS" if c_ok else "FAIL", {"x_first": xs[:1], "x_last": xs[-1:], "samples": len(xs), "after_stop_tick": back,
                                                  "criterion": "재생 중 x 증가, 정지하면 시작 위치로"})
    p95 = float(np.percentile(diffs, 95)) if diffs else None
    g_ok = bool(diffs) and max(diffs) <= 50.0
    record("S2-06g", "PASS" if g_ok else "FAIL", {"max_diff_ms": round(max(diffs), 1) if diffs else None, "p95_diff_ms": round(p95, 1) if p95 else None,
                                                  "samples": len(diffs),
                                                  "criterion": "재생 헤드가 가리키는 샘플과 같은 순간 엔진 위치의 차 ≤ 50 ms"})
    assert c_ok and g_ok


# ---------------------------------------------------------------- S2-06h
def test_s2_06h_preview(qapp, make_window, tmp_path):
    ctx, win = _window(make_window, qapp, tmp_path)
    rng = random.Random(8)
    sent = 0
    for k in range(200):
        win._preview_note(rng.randrange(40, 90), rng.randrange(40, 127))
        sent += 1
        if k % 10 == 0:
            qapp.processEvents()
        time.sleep(0.003)
    held_during = _held(win)
    time.sleep(0.8)
    qapp.processEvents()
    held_after = _held(win)
    st = win.audio.service.engine.stats()
    ok = held_after == 0 and st["note_ons_sent"] >= 1
    record("S2-06h", "PASS" if ok else "FAIL", {"previews": sent, "held_during": held_during, "held_after_800ms": held_after,
                                                "note_ons_sent": st["note_ons_sent"], "preview_ms": 300,
                                                "criterion": "미리 듣기 길이(≤500 ms) 뒤 note off, 200회 뒤 보유 음 0"})
    assert ok


# ---------------------------------------------------------------- S2-06i
def test_s2_06i_virtual_keyboard(qapp, make_window, tmp_path):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication

    from sonaria.ui.panels.keyboard import QWERTY

    ctx, win = _window(make_window, qapp, tmp_path)
    win.docks["keyboard"].raise_()
    kb = win.keyboard.keys
    kb.setFocus()
    qapp.processEvents()
    rng = random.Random(5)
    keys = list(QWERTY)
    down: set = set()
    ops = 0
    for k in range(200):
        key = rng.choice(keys)
        r = rng.random()
        if r < 0.05:
            win.timeline.canvas.setFocus()  # 초점 잃음: 모두 떼야 한다
            qapp.processEvents()
            kb.setFocus()
            down.clear()
        elif key in down or r < 0.25:
            QApplication.sendEvent(kb, QKeyEvent(QEvent.KeyRelease, key, Qt.NoModifier, autorep=r < 0.1))
            down.discard(key)
        else:
            QApplication.sendEvent(kb, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, autorep=r > 0.9))
            if r <= 0.9:
                down.add(key)
        ops += 1
        if k % 5 == 0:
            qapp.processEvents()
            time.sleep(0.002)
    # 마우스 누른 채 옮기기·떼기
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QMouseEvent

    for x in (10, 60, 120, 200):
        pos = QPointF(x, kb.height() - 5)
        QApplication.sendEvent(kb, QMouseEvent(QEvent.MouseButtonPress, pos, pos, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
        QApplication.sendEvent(kb, QMouseEvent(QEvent.MouseMove, QPointF(x + 30, kb.height() - 5), QPointF(x + 30, kb.height() - 5),
                                               Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
        QApplication.sendEvent(kb, QMouseEvent(QEvent.MouseButtonRelease, pos, pos, Qt.LeftButton, Qt.NoButton, Qt.NoModifier))
    win.timeline.canvas.setFocus()  # 마지막으로 초점을 옮겨 남은 키를 모두 뗀다
    qapp.processEvents()
    time.sleep(0.1)
    qapp.processEvents()
    held = _held(win)
    st = win.audio.service.engine.stats()
    ok = held == 0 and not kb.down and st["note_ons_sent"] > 20
    record("S2-06i", "PASS" if ok else "FAIL", {"operations": ops, "held_end": held, "widget_down_end": sorted(kb.down),
                                                "note_ons_sent": st["note_ons_sent"], "note_offs_sent": st["note_offs_sent"],
                                                "criterion": "무작위 누름·뗌 200회(빠른 반복·자동 반복·초점 잃음) 뒤 보유 음 0, 초점을 잃으면 모두 뗌"})
    assert ok


# ---------------------------------------------------------------- S2-11d
def test_s2_11d_mixer(qapp, make_window, tmp_path):
    from sonaria.core.strings import tr

    ctx, win = _window(make_window, qapp, tmp_path)
    doc = win.session.doc
    svc = win.audio.service
    tids = list(doc.track_order)
    strips = win.mixer.strips
    s0 = strips[tids[0]]
    s0.gain.setValue(-120)  # -12.0 dB(키보드·휠처럼 즉시 확정)
    qapp.processEvents()
    time.sleep(0.05)
    eng = {t["name"]: t for t in svc.engine.tracks()}
    gain_ok = doc.mix[tids[0]].gain_db == -12.0 and abs(eng[doc.tracks[tids[0]].name]["gain_db"] + 12.0) < 1e-4
    s0.mute.click()
    qapp.processEvents()
    eng = {t["name"]: t for t in svc.engine.tracks()}
    mute_ok = doc.mix[tids[0]].mute and eng[doc.tracks[tids[0]].name]["mute"]
    s0.mute.click()
    strips[tids[1]].solo.click()
    qapp.processEvents()
    eng = {t["name"]: t for t in svc.engine.tracks()}
    solo_ok = (eng[doc.tracks[tids[0]].name]["mute"] and not eng[doc.tracks[tids[1]].name]["mute"]
               and eng[doc.tracks[tids[2]].name]["mute"])
    strips[tids[1]].solo.click()
    qapp.processEvents()
    win.audio.play_pause()
    levels = []
    end = time.monotonic() + 2.0
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.02)
        levels.append(max(win.mixer.master.meter.db))
    playing_max = max(levels)
    win.audio.stop()
    end = time.monotonic() + 3.0
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.02)
    quiet = max(win.mixer.master.meter.db)
    planned = any(tr("planned.panel", what=tr("mixer.advanced"), step=8) == lb.text()
                  for lb in win.mixer.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel))
    ok = gain_ok and mute_ok and solo_ok and playing_max > -60 and quiet < -60 and planned
    record("S2-11d", "PASS" if ok else "FAIL", {"gain_ok": gain_ok, "mute_ok": mute_ok, "solo_ok": solo_ok,
                                                "meter_max_while_playing_db": round(playing_max, 1), "meter_after_stop_db": round(quiet, 1),
                                                "advanced_planned_label": planned,
                                                "criterion": "컨트롤 값 = 엔진 상태, 재생 중 미터 > -60 dBFS, 끝나면 아래로, 고급 믹싱 '개발 예정(STEP 8)'"})
    assert ok


# ---------------------------------------------------------------- S2-11e
def test_s2_11e_render_dialog(qapp, make_window, tmp_path):
    ctx, win = _window(make_window, qapp, tmp_path)
    win.audio.export_audio()
    dlg = win.audio.render_dialog
    out = tmp_path / "내보내기.wav"
    dlg.path.setText(str(out))
    dlg.stems.setChecked(True)
    prog = []
    win.audio.render_progress.connect(prog.append)
    dlg._start()
    done = wait_until(qapp, lambda: not dlg.running, 120)
    text_done = dlg.status.text()
    files = sorted(p.name for p in tmp_path.glob("내보내기*.wav"))
    dlg.reject()
    win.audio.export_audio()
    dlg2 = win.audio.render_dialog
    dlg2.path.setText(str(tmp_path / "취소.wav"))
    dlg2._start()
    dlg2.cancel_event.set()
    wait_until(qapp, lambda: not dlg2.running, 60)
    text_cancel = dlg2.status.text()
    left = [p.name for p in tmp_path.iterdir() if p.name.startswith("취소") or p.name.startswith(".취소")]
    dlg2.reject()
    ok = done and "완료" in text_done and len(files) == 4 and bool(prog) and "취소" in text_cancel and not left
    record("S2-11e", "PASS" if ok else "FAIL", {"done_text": text_done, "files": files, "progress_updates": len(prog),
                                                "cancel_text": text_cancel, "files_after_cancel": left,
                                                "criterion": "형식·범위·품질·stem·꼬리 설정, 진행률, 취소, 완료·실패 메시지"})
    assert ok


# ---------------------------------------------------------------- S2-11f
def test_s2_11f_error_and_perf_display(qapp, make_window, tmp_path):
    from sonaria.core.strings import tr

    ctx, win = _window(make_window, qapp, tmp_path)
    msgs = []
    win.statusBar().messageChanged.connect(msgs.append)
    svc = win.audio.service
    svc.engine.inject_device_fault("error")
    wait_until(qapp, lambda: len(svc.recoveries) >= 1, 5)
    wait_until(qapp, lambda: any("다시 열었습니다" in m for m in msgs), 3)
    # 다시 연 장치에 처리 지연을 넣어 마감 초과가 상태 표시줄 숫자와 같은지 본다(장치를 다시 열면 통계는 0부터)
    svc.engine.inject_device_fault("slow", 9000, 4)
    wait_until(qapp, lambda: svc.engine.device_stats(False)["deadline_misses"] >= 4, 3)
    time.sleep(0.2)
    win.audio._status()
    st = svc.stats()
    perf = win.lbl_buffer.text()
    dev = win.lbl_device.text()
    lost = any(tr("audio.notice.device_lost", reason="finished").split("(")[0] in m for m in msgs)
    recovered = any("다시 열었습니다" in m for m in msgs)
    misses_shown = f"마감 초과 {st['device']['deadline_misses']}" in perf and st["device"]["deadline_misses"] >= 4
    ok = lost and recovered and misses_shown and "Hz" in dev
    record("S2-11f", "PASS" if ok else "FAIL", {"status_messages": msgs[-5:], "perf_label": perf, "device_label": dev,
                                                "device_stats_misses": st["device"]["deadline_misses"],
                                                "criterion": "장치 오류 시 한국어 알림, 상태 표시줄에 부하·끊김·마감 초과 수"})
    assert ok


# ---------------------------------------------------------------- S2-11g
def test_s2_11g_korean_ui(qapp, make_window, tmp_path):
    import importlib

    G = importlib.import_module("step1.test_gui")
    ctx, win = _window(make_window, qapp, tmp_path)
    texts = [("main", t) for t in G._collect_texts(win)]
    win.audio.show_settings()
    qapp.processEvents()
    texts += [("audio_settings", t) for t in G._collect_texts(win.audio.settings_dialog)]
    win.audio.settings_dialog.reject()
    win.audio.export_audio()
    texts += [("render", t) for t in G._collect_texts(win.audio.render_dialog)]
    win.audio.render_dialog.reject()
    # 장치 이름(장치 목록·실제 값)은 시스템이 주는 고유 이름이라 검사에서 뺀다
    viol = sorted({(w, k, t) for w, (k, t) in texts if G._violates(t) and "null(" not in t})
    ui = ROOT / "src" / "sonaria" / "ui"
    lits = {str(p.relative_to(ROOT)): G._hangul_literals(p) for p in ui.rglob("*.py")}
    lits = {k: v for k, v in lits.items() if v}
    ok = not viol and not lits
    record("S2-11g", "PASS" if ok else "FAIL", {"texts_checked": len(texts), "violations": [list(v) for v in viol][:30],
                                                "hangul_literals_in_ui": lits,
                                                "criterion": "STEP 1 S1-10a·b 규칙을 새 화면(트랜스포트·믹서·가상 건반·오디오 설정·렌더)에도 적용해 위반 0"})
    assert ok, viol[:10]


# ---------------------------------------------------------------- S2-11h
@pytest.mark.bench
def test_s2_11h_responsiveness_during_playback(qapp, make_window, tmp_path, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    # 오프스크린에서 모달 대화 상자가 이벤트 루프를 막지 않게 한다(첫 시도는 다시 열기 전 "저장하지 않은 변경" 확인에서 멈췄다).
    dialogs = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: dialogs.append("question") or QMessageBox.Discard))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: dialogs.append("warning") or QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: dialogs.append("information") or QMessageBox.Ok))

    from sonaria.commands.edits import MoveNotes
    from sonaria.model.factory import large_project
    from sonaria.storage.session import ProjectSession

    from .s2util import real_instruments

    real = bool(real_instruments())
    ctx, win = make_window(start_engine=True)
    win.resize(1400, 900)
    win.show()
    assert wait_until(qapp, lambda: win.audio.active, 20)
    s = ProjectSession.create(tmp_path / "p", "대형", doc=large_project(100_000))  # 악기 없는 트랙 = 기본 악기(FluidR3, 있으면)
    s.close()
    win.open_project(str(s.root))
    assert wait_until(qapp, lambda: win.session is not None and not win._loading, 120)
    assert wait_until(qapp, lambda: win.audio.last_sync.get("tracks", 0) > 0, 120)
    win.audio.play_pause()
    qapp.processEvents()

    def measure(op, done, seconds_min=1.0):
        stamps = []
        t = QTimer()
        t.setInterval(10)
        t.timeout.connect(lambda: stamps.append(time.perf_counter()))
        t.start()
        t0 = time.perf_counter()
        op()
        wait_until(qapp, done, 180)
        while time.perf_counter() - t0 < seconds_min:
            qapp.processEvents()
            time.sleep(0.003)
        t.stop()
        g = sorted((b - a) * 1000 for a, b in zip(stamps, stamps[1:]))
        return {"samples": len(g), "p95_ms": round(g[int(0.95 * (len(g) - 1))], 1), "max_ms": round(g[-1], 1),
                "median_ms": round(statistics.median(g), 1), "duration_s": round(time.perf_counter() - t0, 2)}

    ids = list(win.session.doc.notes)
    rng = random.Random(3)

    def edits():
        for k in range(20):
            win.run_command(MoveNotes([rng.choice(ids)], 0, 1))
            end = time.perf_counter() + 0.05
            while time.perf_counter() < end:
                qapp.processEvents()
                time.sleep(0.003)
    res = {"edit_100k": measure(edits, lambda: True, 1.5)}
    from sonaria.audio.render import RenderSettings, render_project

    holder = {}

    def start_render():
        snap = win.session.doc.snapshot()
        rs = RenderSettings(path=tmp_path / "bg.wav", range="selection", start_tick=0, end_tick=3840 * 8, tail_max_s=1.0)
        holder["h"] = ctx.tasks.submit("task.render", lambda tok, pr: render_project(win.audio.module, snap, None, rs,
                                                                                    search_dirs=win.audio.service.search_dirs))
    res["background_render"] = measure(start_render, lambda: holder.get("h") is not None and holder["h"].state in ("done", "failed"), 1.0)
    root = str(win.session.root)

    win.session.history.mark_saved()  # 편집 20회는 버린다(다시 열기 측정이 목적)

    def reopen():
        win.close_project()
        win.open_project(root)
    res["open_100k"] = measure(reopen, lambda: win.session is not None and not win._loading, 1.0)
    playing = win.audio.service.is_playing()
    ok = all(v["p95_ms"] <= 30 and v["max_ms"] <= 250 for v in res.values())
    record("S2-11h", "PASS" if ok else "FAIL", {"results": res, "real_default_instrument": real, "dialogs": dialogs,
                                                "tracks_loaded": win.audio.last_sync.get("tracks"),
                                                "criterion": "실제 음원 다중 트랙 재생 중 (1) 100,000음표 편집 반영 (2) 백그라운드 렌더 (3) 100,000음표 열기: "
                                                             "10 ms 타이머 간격 p95 ≤ 30 ms, 최대 ≤ 250 ms"})
    assert ok, res


# ---------------------------------------------------------------- S2-04e
def test_s2_04e_gui_thread_separation(qapp, make_window, tmp_path, monkeypatch):
    """재생·편집 시나리오 동안 오래 걸릴 수 있는 엔진 작업(악기 불러오기·이벤트 컴파일·템포 맵·장치 열기·렌더)이
    GUI 스레드에서 0회인지 본다. 서비스는 이런 작업을 할 때마다 (동작, 스레드 ID)를 heavy_calls에 남긴다."""
    import threading

    from sonaria.audio import render as R
    from sonaria.commands.edits import MoveNotes, SetTiming
    from sonaria.model.timebase import TempoPoint
    from sonaria.ui import audio_ui

    gui_tid = threading.get_ident()
    render_threads = []
    real_render = R.render_project

    def spy_render(*a, **k):
        render_threads.append(threading.get_ident())
        return real_render(*a, **k)

    monkeypatch.setattr(audio_ui, "render_project", spy_render)
    ctx, win = _window(make_window, qapp, tmp_path)
    svc = win.audio.service
    win.audio.play_pause()
    assert wait_until(qapp, lambda: svc.is_playing(), 2)
    doc = win.session.doc
    ids = list(doc.notes)
    rng = random.Random(5)
    for _ in range(5):
        win.run_command(MoveNotes([rng.choice(ids)], 0, 1))
        qapp.processEvents()
    tm = doc.timing
    win.run_command(SetTiming(tm.model_copy(update={"tempo": (TempoPoint(tick=0, bpm=100.0),)})))
    win.audio.set_loop(True)
    win.audio.seek(960 * 4)
    win.audio.set_loop(False)
    n_before = len(svc.heavy_calls)
    wait_until(qapp, lambda: len(svc.heavy_calls) > n_before, 10)
    win.audio.show_settings()
    dlg = win.audio.settings_dialog
    dlg.device.setCurrentIndex(dlg.device.count() - 1)
    dlg.buffer.setCurrentIndex(dlg.buffer.findData(512))
    dlg._apply()
    reopened = wait_until(qapp, lambda: (svc.stats().get("device") or {}).get("requested_frames") == 512, 10)
    dlg.reject()
    win.audio.export_audio()
    rd = win.audio.render_dialog
    rd.path.setText(str(tmp_path / "분리.wav"))
    rd._start()
    rendered = wait_until(qapp, lambda: not rd.running, 120)
    rd.reject()
    win.audio.play_pause()
    calls = list(svc.heavy_calls)
    kinds = sorted({k for k, _ in calls})
    on_gui = [k for k, tid in calls if tid == gui_tid]
    render_on_gui = sum(1 for t in render_threads if t == gui_tid)
    ok = (bool(calls) and {"sync", "open_device"} <= set(kinds) and ("sync_light" in kinds or kinds.count("sync") >= 1)
          and not on_gui and reopened and rendered and len(render_threads) == 1 and render_on_gui == 0)
    record("S2-04e", "PASS" if ok else "FAIL", {"heavy_call_kinds": kinds, "heavy_calls": len(calls), "on_gui_thread": on_gui,
                                                "control_threads": len({tid for _, tid in calls}),
                                                "render_calls": len(render_threads), "render_on_gui_thread": render_on_gui,
                                                "scenario": "재생 → 음표 이동 5회 → 템포 변경 → 반복 켜기·탐색·끄기 → 버퍼 512로 장치 다시 열기 → 내보내기 → 정지",
                                                "criterion": "악기 불러오기·이벤트 컴파일·템포 맵·장치 열기·렌더가 GUI 스레드에서 0회"})
    assert ok


# ---------------------------------------------------------------- S2-05c
def test_s2_05c_actual_settings_display(qapp, make_window, tmp_path):
    """열린 장치의 실제 값(장치 통계)이 상태 표시줄과 오디오 환경 설정 대화 상자에 같은 값으로 나오는지 본다.
    이 환경에는 실제 장치가 없어 가상(null) 장치로 확인한다. 실제 장치 값은 Windows 실기기 도구가 기록한다(S2-05h)."""
    ctx, win = _window(make_window, qapp, tmp_path)
    svc = win.audio.service
    win.audio._status()
    st = svc.stats()["device"]
    name = str(st.get("device_name", ""))
    rate = int(st.get("actual_sample_rate", 0))
    buf = int(st.get("requested_frames", 0))
    host = st.get("host_api", "") or "-"
    host = "-" if host == "none" else host
    lat = f"{1000.0 * st.get('reported_output_latency', 0.0):.1f}"
    bar = win.lbl_device.text()
    tip = win.lbl_device.toolTip()
    win.audio.show_settings()
    dlg = win.audio.settings_dialog
    wait_until(qapp, lambda: dlg.actual.text() != "", 2)
    qapp.processEvents()
    actual = dlg.actual.text()
    rows = [(dlg.formats.item(i, 0).text(), dlg.formats.item(i, 1).text()) for i in range(dlg.formats.rowCount())]
    dlg.reject()
    ok = (rate > 0 and buf > 0 and name and all(str(x) in bar for x in (name, rate, buf)) and host in tip and lat in tip
          and all(str(x) in actual for x in (name, rate, buf, lat)) and host in actual and len(rows) == 3
          and all(re.search(r"[가-힣]", r[1]) for r in rows))
    record("S2-05c", "PASS" if ok else "FAIL", {"device_stats": {"device_name": name, "actual_sample_rate": rate, "buffer": buf,
                                                                 "host_api": host, "reported_latency_ms": lat},
                                                "status_bar": bar, "status_tooltip": tip, "dialog_actual": actual, "format_table": rows,
                                                "device_kind": "가상(null) 장치",
                                                "criterion": "실제 샘플레이트·버퍼·보고 지연·호스트 API가 대화 상자·상태 표시에 장치 통계와 같은 값, "
                                                             "샘플레이트별 지원 여부 표"})
    assert ok
