"""STEP 8: 그룹·센드·지연 보정이 문서에서 소리까지 이어지는지. 소리는 모두 render_project로 확인한다."""
from __future__ import annotations

import numpy as np
import pytest

from sonaria.audio.render import RenderSettings, render_project
from sonaria.commands.base import ValidationFailed
from sonaria.commands.edits import AddClip, AddEffect, AddNotes, AddTrack, AssignInstrument, DeleteTrack, SetChannelStrip, SetEffectEnabled, SetOutput, SetSend
from sonaria.model.effects_registry import default_params
from sonaria.model.entities import Clip, EffectInstance, Instrument, Note, Track
from sonaria.storage.session import ProjectSession


@pytest.fixture
def song(tmp_path):
    s = ProjectSession.create(tmp_path, "곡 하나")
    h = s.history
    for t in ("a", "b"):
        h.execute(AddTrack(Track(id=t, name=t)))
        h.execute(AssignInstrument(t, Instrument(id=f"i{t}", name="펄스", engine="testpulse")))
        h.execute(AddClip(Clip(id=f"c{t}", track_id=t, name="", start_tick=0, length_tick=3840)))
        h.execute(AddNotes([Note(id=f"{t}{k}", clip_id=f"c{t}", pitch=60 + k, start_tick=480 * k + 240, length_tick=200, velocity=90) for k in range(4)]))
        h.execute(SetChannelStrip(t, gain_db=-24.0))
    h.execute(AddTrack(Track(id="g", name="그룹", kind="group")))
    h.execute(AddTrack(Track(id="r", name="리턴", kind="return")))
    return s


def wav(native, s, tmp_path, stems=False, name="out"):
    import soundfile as sf

    r = render_project(native, s.doc.snapshot(), s.root, RenderSettings(path=tmp_path / f"{name}.wav", bit_depth=32, stems=stems, tail_max_s=1))
    assert r.status == "done", (r.error_key, r.error_detail, r.warnings)
    xs = [sf.read(str(f), dtype="float32")[0] for f in r.files]
    assert len({len(x) for x in xs}) == 1 and len(xs[0]) == r.frames
    return xs if stems else xs[0]


def fx(kind, i="f", **p):
    return EffectInstance(instance_id=i, type_id=f"builtin.{kind}", params={**default_params(f"builtin.{kind}"), **p})


def test_group_send_and_history(native, song, tmp_path):
    h = song.history
    plain = wav(native, song, tmp_path)
    assert np.abs(plain).max() > 0.005
    h.execute(SetOutput("a", "g"))
    assert np.allclose(wav(native, song, tmp_path), plain, atol=1e-6)      # 그룹을 거쳐도 같은 소리
    h.execute(SetChannelStrip("g", mute=True))
    only_b = wav(native, song, tmp_path)
    assert np.allclose(only_b * 2, plain, atol=1e-5)
    h.undo()
    h.execute(SetSend("b", "r", 0.0))
    assert np.allclose(wav(native, song, tmp_path), plain * 1.5, atol=1e-5)
    before = song.doc.state_hash()
    song.save()
    again = ProjectSession.open(song.root)
    assert again.session.doc.state_hash() == before
    h.execute(DeleteTrack("g"))
    h.execute(DeleteTrack("r"))
    assert song.doc.mix["a"].output is None and not song.doc.mix["b"].sends
    assert np.allclose(wav(native, song, tmp_path), plain, atol=1e-6)
    h.undo()
    h.undo()
    assert song.doc.state_hash() == before


def test_cycles_and_targets_rejected(song):
    h = song.history
    h.execute(AddTrack(Track(id="g2", name="그룹 2", kind="group")))
    h.execute(SetOutput("g", "g2"))
    h.execute(SetSend("g2", "r", -6))
    before = song.doc.state_hash()
    for cmd in (SetOutput("g2", "g"), SetOutput("g", "g"), SetOutput("r", "g"), SetSend("r", "r", 0), SetOutput("a", "b"), SetOutput("a", "r"), SetSend("a", "g", 0)):
        with pytest.raises(ValidationFailed):
            h.execute(cmd)
    assert song.doc.state_hash() == before


def test_latency_compensation_and_stems(native, song, tmp_path):
    h = song.history
    plain = wav(native, song, tmp_path)
    h.execute(SetOutput("a", "g"))
    h.execute(AddEffect("a", fx("limiter", ceiling_db=0.0)))               # 작은 소리라 줄이지 않고 늦추기만 한다
    h.execute(AddEffect("g", fx("overdrive")))
    h.execute(SetEffectEnabled("g", "f", False))
    h.execute(AddEffect(None, fx("limiter", ceiling_db=0.0)))
    mixed = wav(native, song, tmp_path)
    n = min(len(plain), len(mixed))
    assert np.allclose(mixed[:n], plain[:n], atol=1e-4)                    # 한 샘플도 어긋나지 않는다
    h.undo()
    m, a, b, g, r = wav(native, song, tmp_path, stems=True)
    assert np.allclose(b + g + r, m, atol=1e-5) and np.allclose(a, g, atol=1e-5)
    assert np.allclose(m[:n], plain[:n], atol=1e-4)


def test_solo_keeps_the_path(native, song, tmp_path):
    h = song.history
    h.execute(SetOutput("a", "g"))
    half = wav(native, song, tmp_path) / 2
    for t in ("a", "g"):                                                    # 트랙을 솔로해도, 그룹을 솔로해도 들린다
        h.execute(SetChannelStrip(t, solo=True))
        assert np.allclose(wav(native, song, tmp_path), half, atol=1e-5)
        h.undo()


def test_realtime_service_follows_edits(native, song):
    import time

    from sonaria.audio.service import AudioEngineService

    sv = AudioEngineService(native)
    try:
        sv.load_project(song.doc.snapshot(), song.root).result(20)
        song.history.execute(SetSend("a", "r", -3.0))
        song.history.execute(AddEffect("r", fx("limiter")))
        sv.apply_mix(song.doc)
        time.sleep(0.05)
        assert sv.engine.output_latency == 248 and len(sv.meters()["rms"]) == 4
        song.history.execute(SetSend("a", "r", -9.0))
        sv.apply_mix(song.doc)
        assert sv._routes_cache[0][2][0][1] == -9.0
        song.history.execute(DeleteTrack("r"))
        sv.load_project(song.doc.snapshot(), song.root).result(20)
        assert sv.engine.output_latency == 0
    finally:
        sv.shutdown()
