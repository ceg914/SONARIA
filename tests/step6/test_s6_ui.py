"""STEP 6 화면: 오디오 불러오기 → 구간 분석 → 고치기 → 적용 → 되돌리기 → 저장 뒤 다시 열기."""
from __future__ import annotations

import hashlib
import time

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from sonaria.analysis import engine
from sonaria.audio.render import RenderSettings, render_project
from sonaria.core.strings import tr
from sonaria.ui import analysis_ui
from tests.step3.test_s3_library import _wait as _wait_qt
from tests.step6.signals import SR
from tests.step6.test_s6_analysis import _song, _tune


def _wait(cond, sec=30):
    return _wait_qt(QApplication.instance(), cond, sec)


@pytest.fixture()
def win(tmp_path, qapp, make_window, monkeypatch):
    said = []
    for k in ("warning", "information"):
        monkeypatch.setattr(QMessageBox, k, staticmethod(lambda _p, _t, text, *a: said.append(text)))
    ctx, w = make_window()
    w.said = said
    w.create_project(tmp_path, "분석 시험")
    yield w
    w.analysis.cancel()


def _import(w, tmp_path, x, name="참고 음원.wav"):
    src = tmp_path / name
    sf.write(str(src), x, SR, subtype="PCM_24")
    n = len(w.session.doc.assets)
    w.analysis.import_audio(src)
    assert _wait(lambda: len(w.session.doc.assets) > n or w.said)
    return src


def _run(w):
    d = w.analysis.dialog
    n = len(w.session.doc.extensions.analysis)
    d.buttons["run"].click()
    assert d.buttons["cancel"].isEnabled() and not d.buttons["run"].isEnabled()
    assert _wait(lambda: w.analysis.task is None)
    return len(w.session.doc.extensions.analysis) - n


def test_import_analyze_edit_apply_reopen(win, tmp_path):
    w = win
    src = _import(w, tmp_path, _song())
    raw = src.read_bytes()
    asset = next(iter(w.session.doc.assets.values()))
    stored = w.session.root / asset.path
    assert stored.read_bytes() == raw and asset.sha256 == hashlib.sha256(raw).hexdigest()
    w.analysis.show()
    d = w.analysis.dialog
    assert d.source.count() == 1 and d.view.seconds > 28
    assert _wait(lambda: len(d.view.peaks) > 100)
    assert _run(w) == 1 and not w.said
    assert abs(d.bpm.value() - 100) < 0.1 and d.key.currentData() == "C major" and "Am" in d.chords.toPlainText()
    assert tr("analysis.loss.timbre") not in d.losses.toPlainText() or d.checks["melody"].isChecked()
    assert _run(w) == 0                                           # 같은 구간은 캐시에서 읽고 기록을 늘리지 않는다
    # 고친 값은 추정과 따로 저장된다
    item = d.item
    before = (w.session.root / item.result_path).read_bytes()
    d.key.setCurrentIndex(d.key.findData("G major"))
    d.meter.setValue(3)
    d.buttons["save"].click()
    assert d.item.params["key"] == "G major" and d.item.params["meter"] == "3" and d.item.id == item.id
    w.undo()
    assert "key" not in d.item.params and d.key.currentData() == "C major"
    w.redo()
    assert d.key.currentData() == "G major"
    d.chords.setPlainText("0.3 엉터리")
    d._preview()
    assert not d.buttons["apply"].isEnabled() and tr("analysis.bad_chord_line", line=1) == d.losses.toPlainText()
    d.chords.setPlainText("0.3 G\n5.1 D7")
    d._preview()
    d.checks["melody"].setChecked(False)
    st = w.session.doc.state_hash()
    d.buttons["apply"].click()
    doc = w.session.doc
    assert doc.timing.meter[0].numerator == 3 and doc.timing.key[0].tonic == "G" and [c.root for c in doc.extensions.composition.chords[:2]] == ["G", "D"]
    after = doc.state_hash()
    w.undo()
    assert doc.state_hash() == st
    w.redo()
    assert doc.state_hash() == after
    assert (w.session.root / item.result_path).read_bytes() == before and stored.read_bytes() == raw and src.read_bytes() == raw
    # 저장하고 다시 열어도, 사본에서도 결과와 고친 값이 남는다
    w.session.save()
    copy = w.session.save_as(tmp_path, "사본")
    copied = copy.doc.extensions
    copy.close()
    root = w.session.root
    w._confirm_discard = lambda: True
    w.close_project()
    assert w.analysis.dialog is None
    for r in (root, copy.root):
        w.open_project(str(r))
        assert _wait(lambda: w.session is not None and w.session.root == r)
        assert w.session.doc.extensions == copied and w.session.doc.timing == copy.doc.timing
        w.analysis.show()
        dd = w.analysis.dialog
        assert dd.res is not None and dd.key.currentData() == "G major" and dd.state.text() == ""
        w.close_project()


def test_range_selection_and_melody_to_track(win, tmp_path, native):
    w = win
    x, _ = _tune("organ")
    _import(w, tmp_path, x)
    w.analysis.show()
    d = w.analysis.dialog
    v = d.view
    v.resize(500, 80)

    def ev(t, sec):
        p = QPointF(sec / v.seconds * v.width(), 20)
        QApplication.sendEvent(v, QMouseEvent(t, p, v.mapToGlobal(p), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    ev(QEvent.MouseButtonPress, 1.6)
    ev(QEvent.MouseMove, 3.8)
    ev(QEvent.MouseButtonRelease, 3.8)
    assert abs(d.start.value() - 1.6) < 0.02 and abs(d.end.value() - 3.8) < 0.02
    assert _run(w) == 1
    assert d.res.start_s > 1.5 and d.res.end_s < 4.05
    d.checks["tempo"].setChecked(False)
    assert tr("analysis.loss.timbre") in d.losses.toPlainText()
    d.buttons["apply"].click()
    doc = w.session.doc
    got = [n.pitch for n in sorted(doc.notes.values(), key=lambda n: n.start_tick)]
    assert got == [67, 67, 69, 71, 72]
    assert doc.tracks[doc.track_order[-1]].name == tr("analysis.melody_track")
    # 불러온 음원은 오디오 트랙에서 실제로 난다
    r = render_project(native, doc.snapshot(), w.session.root, RenderSettings(path=tmp_path / "out.wav")) if native else None
    if r is not None:
        y, sr = sf.read(str(tmp_path / "out.wav"))
        assert np.abs(y[: int(2 * sr)]).max() > 0.05


def test_cancel_stale_missing_and_bad_files(win, tmp_path, monkeypatch):
    w = win
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not audio")
    w.analysis.import_audio(bad)
    assert _wait(lambda: w.said) and w.said.pop() == tr("error.analysis.decode") and not w.session.doc.assets
    assert not list((w.session.root / "assets").glob("*"))
    x, _ = _tune()
    _import(w, tmp_path, np.tile(x, 12))
    w.analysis.show()
    d = w.analysis.dialog
    d.buttons["run"].click()
    assert _wait(lambda: w.analysis.task and w.analysis.task.progress > 0)
    d.buttons["cancel"].click()
    assert _wait(lambda: w.analysis.task is None)
    assert not w.session.doc.extensions.analysis and not list((w.session.root / "analysis").glob("*.json")) and not w.said
    d.start.setValue(0)
    d.end.setValue(6)
    assert _run(w) == 1
    # 분석기가 바뀌면 이전 결과임을 알리고, 다시 분석하면 새 기록이 된다
    monkeypatch.setattr(engine, "ALGORITHM", "builtin-next")
    monkeypatch.setattr(analysis_ui, "ALGORITHM", "builtin-next")
    d.refresh()
    assert d.state.text() == tr("analysis.state_long.old")
    assert _run(w) == 1 and d.state.text() == ""
    # 결과 파일이 사라지면 적용할 수 없고 다시 분석하면 살아난다
    (w.session.root / d.item.result_path).unlink()
    d.refresh()
    assert d.state.text() == tr("analysis.state_long.gone") and not d.buttons["apply"].isEnabled()
    assert _run(w) == 0 and d.res is not None
    # 음원이 바뀌면 분석을 거절한다
    p = w.session.root / next(iter(w.session.doc.assets.values())).path
    b = p.read_bytes()
    p.write_bytes(b[:200000] + bytes(3000) + b[203000:])
    d.end.setValue(5)
    assert _run(w) == 0 and "등록한 때와 다릅니다" in w.said.pop()
    p.write_bytes(p.read_bytes()[:-900])
    d.refresh()
    assert d.state.text() == tr("analysis.state_long.source")
    assert w.analysis.clear_cache() == -1


def test_exchange_and_poly_hint_in_ui(win, tmp_path):
    w = win
    _import(w, tmp_path, _tune()[0])
    w.analysis.show()
    d = w.analysis.dialog
    _run(w)
    out = tmp_path / "결과.json"
    d.bpm.setValue(77)
    d.buttons["save"].click()
    w.analysis.export_file(d.item, out)
    assert _wait(out.exists)
    d.buttons["remove"].click()
    assert d.item is None and not d.box.isEnabled()
    w.analysis.import_file(out)
    assert _wait(lambda: d.item is not None)
    assert d.item.asset_id == d.source.currentData() and d.bpm.value() == 77 and d.res.melody.notes
    (tmp_path / "other.json").write_text('{"notes": []}')
    w.analysis.import_file(tmp_path / "other.json")
    assert _wait(lambda: w.said) and "SONATLAS" in w.said.pop()
    d.method.setCurrentIndex(d.method.findData("poly"))
    d._enable()
    assert d.poly_hint.isVisible()


def test_leaving_project_while_analyzing(win, tmp_path):
    w = win
    _import(w, tmp_path, np.tile(_tune()[0], 8))
    w.analysis.show()
    w.analysis.dialog.buttons["run"].click()
    w._confirm_discard = lambda: True
    w.close_project()
    assert _wait(lambda: w.analysis.task is None or not w.analysis.task.active)
    assert w.session is None and not w.said


def test_controls_stay_busy_until_a_fast_result_is_shown(win, tmp_path, monkeypatch):
    """캐시에서 읽는 분석은 창이 작업을 표시하기 전에 끝날 수 있다. 그래도 결과를 보여 줄 때까지는 다시 실행할 수 없어야 한다."""
    w = win
    _import(w, tmp_path, _song())
    w.analysis.show()
    assert _wait(lambda: len(w.analysis.dialog.view.peaks) > 100)
    assert _run(w) == 1
    submit = w.ctx.tasks.submit

    def finished_first(key, fn, on_done=None):
        h = submit(key, fn, on_done=on_done)
        end = time.monotonic() + 30
        while h.active and time.monotonic() < end:     # 화면 이벤트를 돌리지 않고 작업만 끝낸다
            time.sleep(0.005)
        return h
    monkeypatch.setattr(w.ctx.tasks, "submit", finished_first)
    assert _run(w) == 0
    b = w.analysis.dialog.buttons
    assert b["run"].isEnabled() and not b["cancel"].isEnabled()
