"""STEP 7 화면: 요청 → 검증 → 차이 보기 → A/B → 골라서 적용 → 되돌리기 → 저장 뒤 다시 열기. 서버는 모의 서버다(TD-07)."""
from __future__ import annotations

import json
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QInputDialog

from sonaria.ai import transport
from sonaria.commands.edits import AddClip, AddNotes, AddTrack, MoveNotes
from sonaria.core.strings import tr
from sonaria.model.entities import Clip, Note, Track
from sonaria.storage.session import ProjectSession
from sonaria.ui.dialogs.simple import HistoryDialog
from tests.step3.test_s3_library import _wait as _wait_qt
from tests.step7.mock_ai import KEY, MockAI, events, expr, payload_of, suggestion


def _wait(cond, sec=30):
    return _wait_qt(QApplication.instance(), cond, sec)


class NoRing:
    def get_password(self, *a):
        return None

    def set_password(self, *a):
        raise OSError

    delete_password = set_password


@pytest.fixture()
def st(tmp_path, qapp, make_window, monkeypatch):
    for p in ("OPENAI", "ANTHROPIC", "GEMINI"):
        monkeypatch.delenv(f"SONARIA_{p}_API_KEY", raising=False)
    ctx, w = make_window()
    w.create_project(tmp_path, "AI 시험")
    h = w.session.history
    h.execute(AddTrack(Track(id="mel", name="선율")))
    h.execute(AddClip(Clip(id="cm", track_id="mel", name="구절", start_tick=0, length_tick=7680)))
    h.execute(AddNotes([Note(id=f"m{i}", clip_id="cm", pitch=60 + 2 * i, start_tick=960 * i, length_tick=900, velocity=80) for i in range(8)]))
    w.sel_track, w.sel_clip = "mel", "cm"
    s = MockAI()
    w.ai_ui.endpoints = dict.fromkeys(w.ai_ui.endpoints, s.url)
    w.ai_ui.limits = transport.Limits(connect_s=2, idle_s=5, total_s=10, backoff_s=0.01)
    w.ai_ui.keys._backend = NoRing()
    w.server = s
    yield w
    w.ai_ui.cancel()
    s.close()


def _open(w, mode="arranger", key=True, provider="openai"):
    if key:
        w.ai_ui.keys.set(provider, KEY, False)
    w.actions_["tools.ai"].trigger()
    d = w.ai_ui.dialog
    d.mode.setCurrentIndex(d.mode.findData(mode))
    d.provider.setCurrentIndex(d.provider.findData(provider))
    d.model.setEditText("model-x")
    d.instruction.setPlainText("반주를 붙여 줘")
    return d


def _ask(w, d, make):
    w.server.reply = make if callable(make) else lambda p, b: make
    d.b["send"].click()
    assert w.ai_ui.task is not None and d.b["cancel"].isEnabled() and not d.b["send"].isEnabled()
    assert _wait(lambda: w.ai_ui.task is None)


def _ops(p, body):
    data = payload_of(p, body)
    return json.dumps(suggestion(data, {"op": "add_track", "ref": "x1", "name": "베이스", "category": "strings"}, {"op": "set_program", "track": "x1", "program": 32},
                                 {"op": "add_clip", "ref": "x2", "track": "x1", "name": "반주", "start_tick": 0, "length_tick": 7680},
                                 {"op": "add_note", "clip": "x2", "pitch": 40, "start_tick": 0, "length_tick": 3840, "velocity": 90}, expr("n1", velocity=50),
                                 {"op": "delete_note", "note": "n8"}, warnings=["낮은 음이 겹칠 수 있음"]), ensure_ascii=False)


@pytest.mark.parametrize("provider", ["openai", "anthropic", "gemini"])
def test_ask_review_partial_apply_undo_reopen(st, provider, tmp_path):
    w = st
    doc = w.session.doc
    d = _open(w, provider=provider)
    assert w.server.requests == [] and "음표 8개" in d.outgoing.text()          # 누르기 전에는 접속하지 않는다
    before, tracks = doc.state_hash(), len(doc.tracks)
    _ask(w, d, _ops)
    assert doc.state_hash() == before and d.tabs.currentIndex() == 1 and d.changes.count() == 6
    assert "⚠ 낮은 음" in d.reason.toPlainText() and "세기 80 → " in d.changes.item(4).text() and any(b and a is None for b, a in d.diff.rows)
    d.grab()
    d.changes.item(0).setCheckState(Qt.Unchecked)                              # 트랙을 빼면 그 안의 클립·음표도 빠진다
    assert d.chosen() == {4, 5}
    d.changes.item(3).setCheckState(Qt.Checked)
    assert d.chosen() == {0, 2, 3, 4, 5}
    d.changes.item(5).setCheckState(Qt.Unchecked)
    d.b["apply"].click()
    assert len(doc.tracks) == tracks + 1 and any(t.name == "베이스" for t in doc.tracks.values()) and "m7" in doc.notes and doc.expressions["m0"].velocity == 50
    after = doc.state_hash()
    p = w.ai_ui.proposals[0]
    assert w.ai_ui.state(p) == "applied" and not d.b["apply"].isEnabled()
    d.b["undo"].click()
    assert doc.state_hash() == before and w.ai_ui.state(p) == "open" and d.b["apply"].isEnabled()
    w.redo()
    assert doc.state_hash() == after
    w.session.save()
    root = w.session.root
    r = ProjectSession.open(root, force=True).session
    assert r.doc.state_hash() == after
    assert KEY.encode() not in b"".join(f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())


def test_bad_replies_change_nothing(st):
    w = st
    d = _open(w)
    before, n = w.session.doc.state_hash(), len(w.session.history.undo_stack)
    good = lambda p, b: json.loads(_ops(p, b))
    for make in ("고쳤습니다", lambda p, b: json.dumps({**good(p, b), "base_revision": "r0"}), lambda p, b: json.dumps({**good(p, b), "mode": "director"}),
                 lambda p, b: _ops(p, b)[:-9], lambda p, b: events(p, _ops(p, b), "max_output_tokens"),
                 lambda p, b: json.dumps(suggestion(payload_of(p, b), {"op": "delete_note", "note": "n99"}))):
        _ask(w, d, make)
        assert d.message.text().startswith("⚠") and w.ai_ui.proposals == []
        assert w.session.doc.state_hash() == before and len(w.session.history.undo_stack) == n
    w.server.status = [(401, {}, {"error": {"message": KEY}})]
    _ask(w, d, "")
    assert "401" in d.message.text() and KEY not in d.message.text()


def test_teacher_streams_text_and_cancel(st):
    w = st
    d = _open(w, "teacher")
    before = w.session.doc.state_hash()
    _ask(w, d, "이 구간은 온음계로 올라갑니다. " * 5)
    assert _wait(lambda: d.output.toPlainText().count("온음계") == 5) and w.ai_ui.proposals[0].suggestion is None
    # 교사가 편집처럼 보이는 글을 보내도 편집으로 읽지 않는다
    _ask(w, d, _ops)
    assert w.ai_ui.proposals[0].suggestion is None and w.session.doc.state_hash() == before
    w.server.gate.clear()
    w.server.reply = lambda p, b: _ops(p, b)
    d.mode.setCurrentIndex(d.mode.findData("arranger"))
    d.b["send"].click()
    assert _wait(lambda: len(w.server.requests) == 3)
    t = time.monotonic()
    d.b["cancel"].click()
    assert _wait(lambda: w.ai_ui.task is None) and time.monotonic() - t < 2
    assert d.message.text() == tr("ai.cancelled") and len(w.ai_ui.proposals) == 2 and w.session.doc.state_hash() == before


def test_reply_after_project_switch_is_dropped(st, tmp_path):
    w = st
    d = _open(w)
    w.server.gate.clear()
    w.server.reply = _ops
    d.b["send"].click()
    assert _wait(lambda: w.server.requests)
    w.session.save()
    w.create_project(tmp_path, "다른 곡")
    before = w.session.doc.state_hash()
    w.server.gate.set()
    _wait(lambda: False, 0.5)
    assert w.ai_ui.proposals == [] and w.session.doc.state_hash() == before and w.ai_ui.dialog is None


def test_stale_recheck_reject_and_reload(st):
    w = st
    d = _open(w)
    _ask(w, d, _ops)
    w.run_command(MoveNotes(["m7"], 0, 1))
    p = w.ai_ui.proposals[0]
    before = w.session.doc.state_hash()
    assert w.ai_ui.state(p) == "stale" and not d.b["apply"].isEnabled() and not w.ai_ui.apply(p, {4}) and w.session.doc.state_hash() == before
    d.b["recheck"].click()
    assert d.changes.count() == 5 and d.b["apply"].isEnabled() and len(d.chosen()) == 5
    d.b["apply"].click()
    assert w.ai_ui.state(p) == "applied" and "m7" in w.session.doc.notes
    w.undo()
    d.b["reject"].click()
    assert w.ai_ui.state(p) == "rejected" and w.session.doc.state_hash() == before
    w.ai_ui.on_session()                                                       # 창을 닫았다 열면 파일에서 다시 읽는다
    w.actions_["tools.ai"].trigger()
    assert [w.ai_ui.state(x) for x in w.ai_ui.proposals] == ["rejected"]
    w.ai_ui.dialog.b["delete"].click()
    assert w.ai_ui.proposals == [] and w.ai_ui.store.load() == []


def test_ab_and_loudness_match(st, native):
    w = st
    d = _open(w)
    _ask(w, d, _ops)
    doc = w.session.doc
    before = doc.state_hash()
    sent = []
    if w.audio.service is not None:
        real = w.audio.service.update
        w.audio.service.update = lambda snap, *a: (sent.append(snap), real(snap, *a))[1]
    d.b["b"].click()
    assert w.ai_ui.branch and d.ab.text() == tr("ai.hearing_b") and doc.state_hash() == before
    assert len(w.audio.branch.notes) == 8 and len(w.audio.branch.tracks) == len(doc.tracks) + 1
    d.b["a"].click()
    assert w.audio.branch is None and d.ab.text() == tr("ai.hearing_a")
    if sent:
        assert _wait(lambda: len(sent) >= 2 and len(sent[-1].tracks) == len(doc.tracks))
    d.b["b"].click()
    w.run_command(MoveNotes(["m0"], 0, 1))                                    # 편집하면 원본으로 돌아온다
    assert w.audio.branch is None
    w.undo()
    if w.audio.module is None:
        pytest.skip("네이티브 엔진 없음")
    d.match.setChecked(True)
    d.b["b"].click()
    assert _wait(lambda: w.audio.branch is not None, 60)
    print("음량 비교:", d.message.text())
    if "LUFS" in d.message.text():
        assert abs(w.audio.branch.master.gain_db - doc.master.gain_db) > 0.01
    assert doc.state_hash() == before
    d.close()
    assert w.audio.branch is None


def test_large_project_stays_responsive(st):
    """음표 10만 개에서 창을 열어 두고 편집할 때 한 번의 편집이 화면을 붙잡는 시간."""
    w = st
    h = w.session.history
    h.execute(AddClip(Clip(id="big", track_id="mel", name="", start_tick=7680, length_tick=960 * 50100)))
    h.execute(AddNotes([Note(id=f"g{i}", clip_id="big", pitch=40 + i % 48, start_tick=480 * i, length_tick=400, velocity=80) for i in range(100_000)]))
    d = _open(w)
    _ask(w, d, _ops)
    took = []
    for i in range(6):
        t = time.perf_counter()
        w.ai_ui.on_doc_changed()
        took.append(time.perf_counter() - t)
    w.sel_track, w.sel_clip = "mel", None
    d.take_selection()
    assert "음표가 100008개" in d.outgoing.text()
    t = time.perf_counter()
    w.ai_ui.on_doc_changed()
    whole = time.perf_counter() - t
    print(f"편집마다 {max(took) * 1000:.1f} ms, 곡 전체를 고르면 {whole * 1000:.1f} ms")
    assert max(took) < 0.1 and whole < 0.3


def test_works_without_ai(st, monkeypatch):
    """키도 인터넷도 없을 때: 아무 데도 접속하지 않고, 편집·되돌리기·저장이 된다."""
    import socket

    w = st
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: (_ for _ in ()).throw(AssertionError("접속함")))
    d = _open(w, key=False)
    d.b["send"].click()
    d.b["models"].click()
    assert w.ai_ui.task is None and "키가 없습니다" in d.message.text()
    assert w.run_command(MoveNotes(["m0"], 0, 12))
    w.undo()
    w.redo()
    w.session.save()
    assert w.session.doc.notes["m0"].pitch == 72 and w.server.requests == []


def test_memory_key_models_and_history(st, monkeypatch):
    w = st
    d = _open(w, key=False)
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a: (KEY, True)))
    d.b["key"].click()
    assert d.key_state.text() == tr("ai.key_present") and KEY not in d.message.text()
    w.server.reply = lambda *a: {"data": [{"id": "m-1"}, {"id": "m-2"}]}
    d.b["models"].click()
    assert _wait(lambda: d.model.count() == 2)
    d.mem["summary"].setPlainText("밤의 성")
    d.mem["constraints"].setPlainText("금관 쓰지 않기\n\n느리게")
    d.b["memory_save"].click()
    m = w.session.doc.extensions.memory
    assert (m.summary, m.constraints) == ("밤의 성", ("금관 쓰지 않기", "느리게"))
    w.session.save()
    w.undo()
    assert d.mem["summary"].toPlainText() == ""
    s = w.session
    fresh = [e for e in s.history.entries if e.seq > s.history.logged_seq]
    h = HistoryDialog(fresh, w, s.edit_log.read())
    texts = [h.list.item(i).text() for i in range(h.list.count())]
    assert tr("cmd.set_memory") in texts[0] and tr("history.action.undo") in texts[0] and len(texts) == len(fresh) + len(s.edit_log.read()) and len(fresh) == 1
    r = ProjectSession.open(s.root, force=True).session
    assert r.doc.extensions.memory == m
