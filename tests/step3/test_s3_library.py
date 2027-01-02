"""STEP 3 악기 라이브러리. 음원은 시험이 만든 합성 파일만 쓴다(실제 음원 결과가 아니다)."""
from __future__ import annotations

import shutil
import struct
import subprocess
import sys
import time
import wave
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from sonaria.commands.edits import AssignInstrument, RelinkInstrument, SetComposeMode
from sonaria.core.errors import SonariaError
from sonaria.library.index import LibraryIndex
from sonaria.library.knowledge import KnowledgeBase, check_notes
from sonaria.library.preview import preview_keys
from sonaria.library.scan import key_number, scan_file
from sonaria.model.entities import Instrument, new_id
from tests.step2.s2util import ROOT, synth_instruments

pytestmark = pytest.mark.usefixtures("qapp")


def _wav(p: Path, amp: int = 9000) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
        w.writeframes(b"".join(struct.pack("<h", amp if (i // 50) % 2 else -amp) for i in range(24000)))


def _sfz(d: Path, name="첼로 시험.sfz", missing=False) -> Path:
    _wav(d / "샘플 폴더" / "a b.wav")
    if not missing:
        _wav(d / "샘플 폴더" / "hard.wav", 15000)
    p = d / name
    p.write_text("""// 주석 <region> sample=no.wav
#define $LOW c2
<control> default_path=샘플 폴더/ label_cc1=Vibrato label_key25=Pizz
<global> ampeg_release=0.2 sw_lokey=24 sw_hikey=25 sw_default=24
<group> sw_last=24 sw_label=Sustain lokey=$LOW hikey=c5 pitch_keycenter=60
<region> sample=a b.wav hivel=80
<region> sample=hard.wav lovel=81
<group> sw_last=25
<region> sample=a b.wav key=48
""", encoding="utf-8")
    return p


def _wait(qapp, cond, sec=15):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return False


# ---------------------------------------------------------------- 파일 읽기
def test_scan_sfz(tmp_path):
    r = scan_file(_sfz(tmp_path))
    c = r.patches[0]
    assert (c.key_low, c.key_high) == (36, 72)
    assert c.keyswitches == ((24, "Sustain"), (25, "Pizz")) and c.velocity_layers == 2 and c.ccs == (1,)
    assert r.samples == ("샘플 폴더/a b.wav", "샘플 폴더/hard.wav") and not r.missing_samples
    m = scan_file(_sfz(tmp_path / "m", missing=True))
    assert m.missing_samples == ("샘플 폴더/hard.wav",) and "library.warn.missing_samples" in m.warnings
    assert [key_number(x) for x in ("c4", "A#3", "bb3", "c-1", "60", "x")] == [60, 58, 58, 0, 60, None]


def test_scan_sf2_and_damaged(tmp_path):
    sf2 = Path(synth_instruments()["sf2"])
    good = scan_file(sf2)
    assert good.patches and all(p.engine == "fluidsynth" and p.key_low is None for p in good.patches)
    data = sf2.read_bytes()
    for name, blob, key in (("cut.sf2", data[: len(data) // 2], "library.error.truncated"), ("x.sf2", b"hello world!", "library.error.not_soundfont"),
                            ("e.sfz", b"<group> key=60", "library.error.sfz_no_regions"), ("a.txt", b"", "library.error.unsupported")):
        (tmp_path / name).write_bytes(blob)
        with pytest.raises(SonariaError) as e:
            scan_file(tmp_path / name)
        assert e.value.code == key
    (tmp_path / "loop.sfz").write_text('#include "loop.sfz"')
    with pytest.raises(SonariaError):
        scan_file(tmp_path / "loop.sfz")


# ---------------------------------------------------------------- 색인
def test_index_register_search_relink_remove(tmp_path):
    ix = LibraryIndex(tmp_path / "lib" / "index.sqlite")
    src = _sfz(tmp_path / "음원 A")
    fid, new = ix.register(src)
    assert new and ix.register(src) == (fid, False)
    copy = tmp_path / "복사"
    shutil.copytree(src.parent, copy)
    assert ix.register(copy / src.name) == (fid, False)              # 같은 내용은 한 번만 센다
    assert [r["name"] for r in ix.search("첼로 시험", "sfizz", "ready")] == ["첼로 시험"]
    assert ix.search("100%") == [] and ix.search("없는 이름") == [] and ix.search(engine="fluidsynth") == []
    shutil.rmtree(src.parent)
    assert ix.search(state="problem")[0]["state"] == "missing_file"
    bad = tmp_path / "bad.sfz"
    bad.write_text(_sfz(tmp_path / "t").read_text(encoding="utf-8") + "\n// 다름", encoding="utf-8")
    _wav(tmp_path / "샘플 폴더" / "a b.wav")
    with pytest.raises(SonariaError) as e:
        ix.relink(fid, bad)
    assert e.value.code == "library.error.hash_mismatch" and ix.search()[0]["state"] == "missing_file"
    ix.relink(fid, copy / src.name)
    assert ix.search(state="ready")[0]["id"].startswith(fid)
    ix.remove(fid)
    assert ix.search() == [] and (copy / src.name).is_file()        # 음원은 지우지 않는다


def test_same_sfz_text_with_other_samples_is_not_a_duplicate(tmp_path):
    ix = LibraryIndex(tmp_path / "i.sqlite")
    a, b = _sfz(tmp_path / "a"), _sfz(tmp_path / "b")
    with open(b.parent / "샘플 폴더" / "a b.wav", "ab") as f:
        f.write(b"\0" * 64)
    assert ix.register(a)[0] != ix.register(b)[0] and ix.counts()["files"] == 2


def test_folder_cancel_and_damaged_index(tmp_path):
    from sonaria.core.tasks import CancelToken, TaskCancelled

    _sfz(tmp_path / "s")
    (tmp_path / "s" / "broken.sf2").write_bytes(b"RIFF")
    ix = LibraryIndex(tmp_path / "i.sqlite")
    r = ix.register_folder(tmp_path / "s")
    assert len(r["added"]) == 1 and [Path(p).name for p, _ in r["failed"]] == ["broken.sf2"]
    tok = CancelToken(); tok.cancel()
    with pytest.raises(TaskCancelled):
        ix.register_folder(tmp_path / "s", tok)
    (tmp_path / "i.sqlite").write_bytes(b"garbage" * 500)
    again = LibraryIndex(tmp_path / "i.sqlite")
    assert again.recovered is not None and again.recovered.is_file() and again.search() == []


@pytest.mark.parametrize("kind", ["fluidsynth", "sfizz"])
def test_korean_path_makes_sound(tmp_path, native, kind):
    """한글·공백이 든 폴더, 파일, 샘플 이름. Windows CI에서 sfizz가 열지 못한 것을 고쳤다."""
    import numpy as np

    p = _sfz(tmp_path / "한글 음원")
    if kind == "fluidsynth":
        p = p.with_name("시험 음색.sf2")
        shutil.copy(synth_instruments()["sf2"], p)
    prog = scan_file(p).patches[0]
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("t", kind, str(p), prog.bank, prog.program, 16, True, "standard")
    e.set_events([(0, t, "on", 0, 60, 100), (960, t, "off", 0, 60, 0)])
    x = e.render_from(0, 24000, 256)
    assert e.shutdown() and np.abs(x).max() > 1e-3


# ---------------------------------------------------------------- 지식과 모드
def test_knowledge_matches_approved_release():
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "build_instrument_knowledge.py"), "--check"], capture_output=True)
    assert p.returncode == 0                                        # 승인본이 바뀌면 다시 만들어야 한다


def test_modes_and_limits():
    kb = KnowledgeBase(ROOT / "resources").profiles
    cello, harp = kb["profile.cello.modern_acoustic"], kb["profile.harp.concert_pedal"]
    notes = [("a", 30, 0, 10), ("b", 60, 0, 10), ("c", 90, 0, 10), ("d", 25, 0, 10)]
    caps = {"key_low": 36, "key_high": 72, "keyswitches": [[25, "Pizz"]]}
    real = {i.code: i for i in check_notes(notes, caps, cello, "realistic")}
    free = {i.code: i for i in check_notes(notes, caps, cello, "free")}
    assert set(free) == {"patch_range", "keyswitch"} and set(free["patch_range"].note_ids) == {"a", "c", "d"}
    assert set(real) == {"patch_range", "keyswitch", "instrument_low", "instrument_high_unconfirmed"}
    assert real["instrument_high_unconfirmed"].level == "info" and real["instrument_low"].conditions  # 조건을 함께 보인다
    chord = [(str(i), 40 + i, 0, 10) for i in range(9)]
    assert [i.code for i in check_notes(chord, None, harp, "realistic")] == ["polyphony"]
    assert check_notes(chord[:8] + [("n", 60, 10, 20)], None, harp, "realistic") == []   # 끝과 시작이 맞닿으면 겹침이 아니다
    assert check_notes(chord, None, kb["profile.grand_piano.modern_acoustic"], "realistic") == []  # 근거가 없으면 말하지 않는다
    assert check_notes(chord, None, None, "realistic") == []
    assert all(k in range(36, 73) and k != 40 for k in preview_keys({"key_low": 36, "key_high": 72, "keyswitches": [[40, ""]]}))


# ---------------------------------------------------------------- 명령과 저장
def test_commands_undo_and_bytes(tmp_path):
    from sonaria.commands.base import CommandHistory
    from sonaria.model.document import _extensions_json, new_document
    from sonaria.model.entities import ChannelStrip, Track
    from sonaria.commands.edits import AddTrack

    doc = new_document("t")
    h = CommandHistory(doc)
    assert "library" not in str(_extensions_json(doc.extensions))      # 쓰지 않은 프로젝트의 파일은 전과 같다
    t = Track(id=new_id(), name="첼로")
    h.execute(AddTrack(t, strip=ChannelStrip(track_id=t.id)))
    h0 = doc.state_hash()
    i = Instrument(id=new_id(), name="x", engine="sfizz", source="/a/b.sfz", sha256="0" * 64)
    h.execute(AssignInstrument(t.id, i, "profile.cello.modern_acoustic"))
    h.execute(AssignInstrument(t.id, i.model_copy(update={"id": new_id()})))      # 같은 음색을 두 번 넣지 않는다
    assert len(doc.instruments) == 1 and doc.tracks[t.id].instrument_id == i.id
    h.execute(SetComposeMode("free"))
    h.execute(RelinkInstrument(i.id, "/새 위치/b.sfz", "0" * 64))
    assert doc.instruments[i.id].source == "/새 위치/b.sfz"
    h1 = doc.state_hash()
    for _ in range(4):
        h.undo()
    assert doc.state_hash() == h0 and not doc.instruments
    for _ in range(4):
        h.redo()
    assert doc.state_hash() == h1
    with pytest.raises(SonariaError):
        h.execute(SetComposeMode("x"))


# ---------------------------------------------------------------- 화면: 등록 → 배정 → 저장 → 파일 이동 → 다시 연결 → 재생
def test_ui_workflow(qapp, make_window, tmp_path, native, monkeypatch):
    monkeypatch.setenv("SONARIA_AUDIO_DEVICE", "null")
    seen = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: seen.append(a[-1]))
    from sonaria.audio.compile import plan_tracks

    ctx, win = make_window(start_engine=True)
    assert _wait(qapp, lambda: win.audio.service is not None)
    assert win.create_project(tmp_path / "프로젝트", "라이브러리") is not None
    win.add_track()
    tid = win.session.doc.track_order[-1]
    win._on_track_selected(tid)
    ui = win.library_ui
    d = ui.show()
    src = _sfz(tmp_path / "한글 음원")
    ui.register(str(src))
    assert _wait(qapp, lambda: len(d.rows) == 1), d.status.text()
    d.table.selectRow(0)
    assert d.btn_assign.isEnabled() and d.btn_preview.isEnabled() and not d.btn_relink.isEnabled()
    ui.set_profile(d.current(), "profile.cello.modern_acoustic")
    h = ui.preview(d.current())
    assert _wait(qapp, lambda: not h.active) and h.state == "done", (h.state, h.error if hasattr(h, "error") else "")
    from sonaria.core.strings import tr
    assert _wait(qapp, lambda: d.status.text() == tr("library.preview_done"))   # 완료 신호는 상태가 바뀐 뒤에 GUI로 온다
    d.btn_assign.click()
    doc = win.session.doc
    inst = doc.instruments[doc.tracks[tid].instrument_id]
    assert inst.source == str(src.resolve()) and doc.extensions.library.profiles == {inst.id: "profile.cello.modern_acoustic"}
    d.mode.setCurrentIndex(1); d.mode.activated.emit(1)
    assert doc.extensions.library.compose_mode == "free"
    win.save()
    assert _wait(qapp, lambda: not win._saving)
    root, state = win.session.root, doc.state_hash()

    moved = tmp_path / "옮긴 음원"
    shutil.move(str(src.parent), str(moved))
    ui.refresh()
    assert d.rows[0]["state"] == "missing_file"
    win.open_project(str(root))
    assert _wait(qapp, lambda: win.session is not None and not win._loading)
    assert win.session.doc.state_hash() == state  # 저장하고 다시 열어도 배정·프로필·모드가 같다
    win._on_track_selected(tid)
    assert ui.relink_project() == 0                               # 색인도 옛 위치를 가리킨다
    d.table.selectRow(0)
    assert d.btn_relink.isEnabled() and not d.btn_preview.isEnabled()
    ui.relink(d.current(), str(moved / src.name))
    assert _wait(qapp, lambda: d.rows and d.rows[0]["state"] == "ready")
    assert win.session.doc.state_hash() == state                  # 색인만 바뀌고 프로젝트는 그대로
    assert ui.relink_project() == 1
    p = [t for t in plan_tracks(win.session.doc, root).tracks if t.track_id == tid][0]
    assert p.spec is not None and Path(p.spec.path) == (moved / src.name).resolve()
    win.undo()
    assert win.session.doc.state_hash() == state



@pytest.mark.parametrize("padded", [True, False])
def test_sf3_with_an_odd_sample_chunk(tmp_path, padded):
    """MuseScore의 SF3는 홀수 크기 샘플 청크 뒤에 채움 바이트를 넣지 않는다. 표준대로 넣은 파일과 똑같이 등록된다."""
    from sonaria.testtone import make_sf2

    p = tmp_path / "악기.sf3"
    make_sf2(p)
    b = p.read_bytes()
    i, j = b.index(b"sdta") - 8, b.index(b"pdta") - 8
    odd = b"LIST" + struct.pack("<I", j - i - 8 + 1) + b[i + 8:j] + b"\x01" + (b"\0" if padded else b"")
    body = b[8:i] + odd + b[j:]
    p.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    assert [(x.name, x.bank, x.program) for x in scan_file(p).patches] == [("Sine", 0, 0)]
