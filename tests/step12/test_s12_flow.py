"""STEP 12: 한 프로젝트로 처음부터 끝까지, 트랙 사이의 오염, 바쁠 때 닫기. AI 경로는 tests/step7이 모의 서버로 따로 본다."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtWidgets import QMessageBox

from sonaria.audio.render import RenderSettings, render_project
from sonaria.commands.edits import AddClip, AddEffect, AddNotes, AddTrack, AssignInstrument, MoveNotes, SetChannelStrip, SetEffectParam, SetLoop
from sonaria.commands.express import HumanizeNotes, SetAutomation
from sonaria.interchange.musicxml import read_musicxml
from sonaria.model.document import new_document
from sonaria.model.entities import ChannelStrip, Clip, EffectInstance, Instrument, LoopRange, Note, Track
from sonaria.storage.session import ProjectSession
from tests.step2.s2util import synth_instruments

BAR = 3840


def wait(qapp, ok, seconds=30.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        qapp.processEvents()
        if ok():
            return True
        time.sleep(0.005)
    return False


def audio(p: Path) -> np.ndarray:
    return sf.read(p, dtype="float32")[0]


def test_one_project_from_instrument_to_export(qapp, make_window, tmp_path, native, monkeypatch):
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    ctx, w = make_window(start_engine=True)
    w.show()
    assert wait(qapp, lambda: w.audio.active)
    idle = lambda: ctx.tasks.manager.active_count() == 0  # noqa: E731
    s = w.create_project(tmp_path, "첫 곡")
    h, doc = s.history, s.doc

    # 악기 등록과 배정
    for t, name in (("mel", "선율"), ("bas", "베이스")):
        h.execute(AddTrack(Track(id=t, name=name, category="strings")))
    lib = w.library_ui
    d = lib.show()
    lib.register(str(synth_instruments()["sf2"]))
    assert wait(qapp, lambda: len(d.rows) >= 1), d.status.text()
    for t in ("mel", "bas"):
        w._on_track_selected(t)
        assert lib.assign(d.rows[0])
    d.close()

    # 음표, 편집, 표현, 자동화
    for t, base in (("mel", 72), ("bas", 48)):
        h.execute(AddClip(Clip(id=f"c{t}", track_id=t, name="구절", start_tick=0, length_tick=4 * BAR)))
        h.execute(AddNotes([Note(id=f"{t}{i}", clip_id=f"c{t}", pitch=base + i % 5, start_tick=960 * i, length_tick=900, velocity=90) for i in range(16)]))
    assert w.run_command(MoveNotes(["mel3"], delta_pitch=2)) and w.run_command(HumanizeNotes([f"mel{i}" for i in range(16)], seed=7))
    assert w.run_command(SetAutomation("mel", "gain_db", {0: -12.0, 4 * BAR: -3.0}))

    # 믹싱
    h.execute(SetChannelStrip("bas", gain_db=-9.0, pan=-0.3))
    h.execute(AddEffect("mel", EffectInstance(instance_id="rv", type_id="builtin.reverb")))
    h.execute(SetEffectParam("mel", "rv", "mix", 0.3))
    h.execute(SetLoop(LoopRange(start_tick=BAR, end_tick=3 * BAR)))
    dirs = {"search_dirs": w.audio.service.search_dirs, "profile_dirs": w.audio.service.profile_dirs}

    def render(name, src=None, **kw):
        r = render_project(native, (src or doc).snapshot(), s.root, RenderSettings(path=tmp_path / name, quality="high", **kw), **dirs)
        assert r.status == "done" and not r.problems, (r.status, r.error_key, r.warnings, r.problems)
        return r

    whole = audio(render("전체.wav").files[0])
    assert np.abs(whole).max() > 0.01

    # 프리즈와 해제: 소리와 문서가 돌아온다
    unfrozen = (doc.tracks["mel"], dict(doc.notes), dict(doc.mix))
    w.mixing.freeze("mel")
    assert wait(qapp, lambda: doc.tracks["mel"].freeze is not None and idle())
    assert w.mixing.freeze_state("mel") == "ok"
    draft = render_project(native, doc.snapshot(), s.root, RenderSettings(path=tmp_path / "초안.wav", quality="standard", bit_depth=32), **dirs)
    full = render_project(native, doc.snapshot(), s.root, RenderSettings(path=tmp_path / "원본.wav", quality="standard", bit_depth=32, use_freeze=False), **dirs)
    a, b = audio(draft.files[0]), audio(full.files[0])
    n = min(len(a), len(b))
    assert np.abs(a[:n] - b[:n]).max() < 1e-4                      # 프리즈한 소리는 원본과 같다
    w.mixer.channel.unfreeze_requested.emit("mel")
    assert (doc.tracks["mel"], doc.notes, doc.mix) == unfrozen           # 프리즈한 파일만 자산 목록에 남는다(되돌리기용)
    assert np.array_equal(audio(render("전체2.wav").files[0]), whole)

    # OST 작업 공간에 넣고 다시 연다
    from sonaria.storage.workspace import WorkspaceStore

    w.save()
    assert wait(qapp, lambda: not w._saving)
    state, root = doc.state_hash(), s.root
    ws = WorkspaceStore.create(tmp_path, "첫 OST")
    e = ws.add(root)
    w.close_project()
    song = WorkspaceStore.open(ws.root)
    assert [x.name for x in song.songs()] == ["첫 곡"]
    w.open_project(str(song.path_of(song.entry(e.id if hasattr(e, "id") else e.project_id))))
    assert wait(qapp, lambda: w.session is not None and not w._loading)
    s, doc = w.session, w.session.doc
    assert doc.state_hash() == state and s.root == root
    assert np.array_equal(audio(render("다시.wav").files[0]), whole)

    # 루프, 스템, 악보
    loop = render("루프.wav", range="loop")
    assert loop.range_frames == round(2 * BAR / 960 * 60 / doc.timing.tempo[0].bpm * 48000)
    st = render("스템.wav", stems=True, bit_depth=32)
    stems = [audio(f) for f in st.files if f.name != "스템.wav"]
    assert len(stems) >= 2
    w.actions_["view.score"].trigger()
    out = tmp_path / "악보.musicxml"
    w.score.export_file(out, doc.snapshot())
    assert wait(qapp, lambda: out.exists() and idle())
    imp, _ = read_musicxml(out.read_bytes())
    assert imp.note_count == 32
    # 처음으로 되돌렸다가 다시 하면 같은 문서다(다시 연 뒤의 편집)
    assert w.run_command(MoveNotes(["bas0"], delta_pitch=1))
    after = doc.state_hash()
    s.history.undo()
    assert doc.state_hash() == state
    s.history.redo()
    assert doc.state_hash() == after
    s.history.undo()
    assert doc.state_hash() == state


def test_tracks_do_not_leak_into_each_other(native, tmp_path):
    """32트랙 곡의 트랙별 소리는 그 트랙만 있는 곡과 같다. 음량·팬·효과·자동화가 옆 트랙에 묻지 않는다."""
    path = str(synth_instruments()["sf2"])

    def song(only=None):
        doc = new_document("서른둘")
        for i in range(32):
            if only is not None and i != only:
                continue
            doc.instruments[f"i{i}"] = Instrument(id=f"i{i}", name="사인", engine="fluidsynth" if i % 2 else "testpulse", source_kind="file", source=path if i % 2 else "")
            doc.insert_track(Track(id=f"t{i}", name=f"{i:02d}", instrument_id=f"i{i}"), len(doc.track_order))
            fx = (EffectInstance(instance_id=f"r{i}", type_id="builtin.reverb"),) if i % 5 == 0 else ()
            doc.mix[f"t{i}"] = ChannelStrip(track_id=f"t{i}", gain_db=-6.0 - i / 4, pan=(i - 16) / 20, insert_effects=fx)
            doc.put_clip(Clip(id=f"c{i}", track_id=f"t{i}", start_tick=0, length_tick=BAR))
            for k in range(4):
                doc.put_note(Note(id=f"n{i}_{k}", clip_id=f"c{i}", pitch=40 + i + k, start_tick=960 * k + i * 10, length_tick=500, velocity=60 + i))
        return doc.snapshot()

    def stems(snap, name):
        r = render_project(native, snap, None, RenderSettings(path=tmp_path / name / "x.wav", stems=True, bit_depth=32, tail_max_s=1.0, tail_threshold_db=-144.0))
        assert r.status in ("done", "done_with_warnings"), (r.error_key, r.error_detail)
        return {f.name: audio(f) for f in r.files}

    (tmp_path / "all").mkdir()
    everything = stems(song(), "all")
    for i in (0, 1, 5, 16, 31):
        (tmp_path / str(i)).mkdir()
        one = stems(song(i), str(i))
        name = next(n for n in one if f"{i:02d}" in n)
        twin = next(n for n in everything if f"_{i:02d}" in n or f" {i:02d}" in n or f"{i:02d}." in n)
        a, b = one[name], everything[twin]
        n = min(len(a), len(b), 48000 * 2)
        assert np.abs(a[:n]).max() > 1e-4 and np.array_equal(a[:n], b[:n]), (i, name, twin, float(np.abs(a[:n] - b[:n]).max()))


@pytest.mark.parametrize("delay", [0, 40, 400])
def test_closing_a_busy_app_loses_nothing(tmp_path, delay):
    """재생·스템 내보내기·프리즈·저장이 겹친 채로 창을 닫는다. 정상 종료하고, 프로젝트가 온전하며, 쓰다 만 파일이 없다."""
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "SONARIA_AUDIO_DEVICE": "null"}
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("busy_app.py")), str(tmp_path), str(delay)], capture_output=True, text=True, encoding="utf-8", env=env, timeout=90)
    assert r.returncode == 0, r.stderr[-1500:]
    got = json.loads(r.stdout.strip().splitlines()[-1])
    o = ProjectSession.open(Path(got["root"]))
    assert not o.crash_detected and not o.report.skipped and not o.missing
    doc = o.session.doc
    frozen = doc.tracks["a"].freeze is not None
    assert doc.state_hash() == got["state"] or frozen
    o.session.close()
    left = [p for p in tmp_path.rglob("*") if p.is_file() and (".tmp" in p.name or p.suffix == ".part")]
    assert not left, left
    for f in tmp_path.glob("out*.wav"):                              # 끝까지 쓴 파일만 남는다
        assert len(audio(f)) > 48000 * 100
    assert got["seconds"] < 15
