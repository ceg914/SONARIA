"""STEP 3: 편집하는 동안의 검사, 연주법 지원 표시, 재생 때 빠진 샘플 알림. 음원은 합성 파일이다."""
from __future__ import annotations

import time

import pytest

from sonaria.commands.edits import AssignInstrument, SetComposeMode
from sonaria.core.strings import tr
from sonaria.library.knowledge import check_articulations
from sonaria.model.entities import Instrument, new_id
from sonaria.ui import library_ui

from .test_s3_library import _sfz, _wait

pytestmark = pytest.mark.usefixtures("qapp")


def test_articulations():
    caps = {"key_low": 36, "key_high": 72, "keyswitches": [[24, "Sustain"], [25, "Pizz"]]}
    r = check_articulations({"a": "pizz", "b": "tremolo", "c": "tremolo"}, caps)
    assert [(i.code, i.level, i.note_ids) for i in r] == [("articulation", "warning", ("b", "c"))]
    unnamed = {**caps, "keyswitches": [[24, "Sustain"], [25, ""]]}
    assert [i.code for i in check_articulations({"a": "tremolo"}, unnamed)] == ["articulation_unknown"]
    assert [i.code for i in check_articulations({"a": "tremolo"}, None)] == ["articulation_unknown"]
    assert check_articulations({}, caps) == []


def test_live_check_and_playback_notice(qapp, make_window, tmp_path, native, monkeypatch):
    monkeypatch.setenv("SONARIA_AUDIO_DEVICE", "null")
    ctx, win = make_window(start_engine=True)
    assert _wait(qapp, lambda: win.audio.service is not None)
    win.create_project(tmp_path / "p", "검사")
    win.add_track()
    doc, ui, canvas = win.session.doc, win.library_ui, win.piano.canvas
    tid = doc.track_order[-1]
    win._on_track_selected(tid)
    src = _sfz(tmp_path / "음원")
    ui.index.register(src)
    row = ui.index.search()[0]
    ui.index.set_profile(row["id"], "profile.cello.modern_acoustic")
    ui.show()
    assert ui.assign(ui.index.search()[0])
    if not doc.clips_by_track.get(tid):
        win.add_clip() if hasattr(win, "add_clip") else pytest.fail("클립을 만들 수 없음")
    cid = next(iter(doc.clips_by_track[tid]))
    win._on_clip_selected(cid)
    before = set(doc.notes)
    canvas.edit_requested.emit("add", (60, 0, 960))
    canvas.edit_requested.emit("add", (30, 960, 960))                 # 음원과 첼로 음역 모두 밖
    ok, bad = (next(n.id for i, n in doc.notes.items() if i not in before and n.pitch == p) for p in (60, 30))
    assert canvas.issues == {}                                       # 편집하는 순간에는 검사하지 않는다
    assert _wait(qapp, lambda: canvas.issues)
    assert set(canvas.issues) == {bad} and canvas.issues[bad][0] == "warning" and canvas.issues[bad][1].count("\n") == 1
    assert win.lbl_issues.text() == tr("library.live.summary", count=1) and "C2" in win.lbl_issues.toolTip()
    state = doc.state_hash()
    win.run_command(SetComposeMode("free"))
    assert _wait(qapp, lambda: "\n" not in canvas.issues.get(bad, ("", "\n"))[1])   # 악기 음역 경고는 사라지고 음원 문제는 남는다
    win.undo()
    assert doc.state_hash() == state                                 # 검사는 프로젝트를 고치지 않는다
    canvas.edit_requested.emit("move", ([bad], 0, 20))
    assert _wait(qapp, lambda: not canvas.issues) and win.lbl_issues.text() == ""
    canvas.grab()

    monkeypatch.setattr(library_ui, "LIVE_LIMIT", 1)
    ui.check_live()
    assert win.lbl_issues.text() == tr("library.live.too_many", limit=1)
    monkeypatch.undo()

    # 샘플이 하나 빠진 SFZ: 재생은 시작되고 상태 막대에 알린다
    broken = _sfz(tmp_path / "빠진 음원", missing=True)
    win.run_command(AssignInstrument(tid, Instrument(id=new_id(), name="빠짐", engine="sfizz", source=str(broken))))
    seen = []
    win.statusBar().messageChanged.connect(seen.append)
    win.audio.play_pause()
    assert _wait(qapp, lambda: any("hard.wav" in m for m in seen)), seen
    win.audio.stop()


def test_live_check_cost(qapp, make_window, tmp_path):
    """한도에 찬 트랙(음표 5,000개)의 검사가 화면을 멈추지 않는다."""
    from sonaria.library.knowledge import KnowledgeBase, check_notes
    from tests.step2.s2util import ROOT

    p = KnowledgeBase(ROOT / "resources").profiles["profile.cello.modern_acoustic"]
    notes = [(str(i), i % 128, i * 120, i * 120 + 480) for i in range(library_ui.LIVE_LIMIT)]
    t = min(_time(lambda: check_notes(notes, {"key_low": 36, "key_high": 72, "keyswitches": [[25, ""]]}, p, "realistic")) for _ in range(5))
    assert t < 0.05, t


def _time(fn):
    t0 = time.perf_counter()
    fn()
    return time.perf_counter() - t0
