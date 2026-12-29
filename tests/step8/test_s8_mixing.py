"""STEP 8 후속: 문서 자동화(효과·센드·마스터), 캐비닛 응답, 프리즈, 음량 계산. 소리는 렌더와 실시간 엔진 양쪽에서 확인한다."""
from __future__ import annotations

import math
import shutil
import subprocess
import threading

import numpy as np
import pytest

from sonaria.audio import compile as C
from sonaria.audio import freeze as F
from sonaria.audio.loudness import LoudnessMeter, db, true_peak
from sonaria.audio.render import RenderSettings, build_render_engine, render_project
from sonaria.audio.service import AudioEngineService
from sonaria.commands.base import ValidationFailed
from sonaria.commands.edits import (AddEffect, AssignInstrument, DeleteNotes, DeleteTrack, RemoveEffect, ReorderEffect, SetChannelStrip,
                                    SetEffectParam, SetLoop, SetSend)
from sonaria.commands.express import SetAutomation, lane_of
from sonaria.commands.mixing import SetEffectAsset, SetEffects, SetFreeze
from sonaria.model import fx_presets
from sonaria.model.automation import targets
from sonaria.model.entities import Asset, Instrument, LoopRange
from sonaria.storage.session import ProjectSession

from .test_s8_routing import fx, song, wav  # noqa: F401


def service(native, s):
    sv = AudioEngineService(native)
    sv.load_project(s.doc.snapshot(), s.root).result(30)
    return sv


def live(sv, seconds=2.5, start=0):
    e = sv.engine
    e.stop()
    e.render_chunk(48000 * 2, 512, [])      # 앞 재생의 꼬리를 비운다
    e.seek_sample(start)
    e.play()
    x = e.render_chunk(int(48000 * seconds), 512, [])[0]
    e.stop()
    return x[int(e.output_latency):]


# ---------------------------------------------------------------- 자동화
def test_send_automation_matches_fader_curve(native, song, tmp_path):
    """센드 양 자동화는 같은 모양의 음량 자동화와 같은 소리가 나고, 실시간과 내보내기가 같다."""
    h = song.history
    h.execute(SetChannelStrip("b", mute=True))
    dry = wav(native, song, tmp_path)
    h.execute(SetSend("a", "r", -96.0))
    pts = {0: -60.0, 960: 0.0, 1920: -12.0}
    h.execute(SetAutomation("a", "send:r", pts))
    both = wav(native, song, tmp_path)
    wet = both - dry
    # 같은 곡선을 페이더에 건 소리(페이더 -24 dB 대신 곡선 - 24 dB)
    h.execute(SetSend("a", "r", None))
    assert lane_of(song.doc, "a", "send:r") is None     # 센드를 없애면 자동화도 없어진다
    h.execute(SetAutomation("a", "gain_db", {k: v - 24.0 for k, v in pts.items()}))
    want = wav(native, song, tmp_path)
    n = min(len(wet), len(want))
    assert np.abs(want[:n]).max() > 0.001
    assert np.abs(wet[:n] - want[:n]).max() < 2e-4
    h.undo(); h.undo()
    assert lane_of(song.doc, "a", "send:r") is not None
    sv = service(native, song)
    try:
        x = live(sv, 2.0)
        assert np.abs(x[:90000] - both[:90000]).max() < 1e-4
        mid = live(sv, 1.0, 24000)                     # 중간부터 재생해도 그 자리의 값
        assert np.abs(mid[6000:40000] - both[30000:64000]).max() < 1e-4
    finally:
        sv.shutdown()


def test_fx_and_master_lanes_follow_the_instance(native, song, tmp_path):
    h = song.history
    h.execute(AddEffect("a", fx("gain", "g1")))
    h.execute(AddEffect("a", fx("gain", "g2")))
    h.execute(SetAutomation("a", "fx:g1:gain_db", {0: -24.0, 1920: 0.0}))
    h.execute(SetAutomation(None, "gain_db", {0: 0.0, 1920: -12.0}))
    a = wav(native, song, tmp_path)
    h.execute(ReorderEffect("a", "g1", 1))
    assert np.allclose(wav(native, song, tmp_path), a, atol=1e-6)   # 순서를 바꿔도 같은 효과를 따라간다
    song.save()
    again = ProjectSession.open(song.root)
    assert again.session.doc.state_hash() == song.doc.state_hash()
    h.execute(RemoveEffect("a", "g1"))
    assert lane_of(song.doc, "a", "fx:g1:gain_db") is None and lane_of(song.doc, None, "gain_db") is not None
    assert np.abs(wav(native, song, tmp_path) - a).max() > 1e-3
    h.undo()
    assert np.allclose(wav(native, song, tmp_path), a, atol=1e-6)
    h.execute(DeleteTrack("a"))
    h.undo()
    assert lane_of(song.doc, "a", "fx:g1:gain_db") is not None
    for bad in (("a", "fx:none:gain_db"), ("a", "fx:g1:nope"), ("a", "send:r"), (None, "pan"), ("a", "gain")):
        with pytest.raises(ValidationFailed):
            h.execute(SetAutomation(*bad, {0: 0.0}))
    with pytest.raises(ValidationFailed):
        h.execute(SetAutomation("a", "fx:g1:gain_db", {0: 99.0}))
    assert {"gain_db", "pan", "fx:g1:gain_db"} <= set(targets(song.doc, "a"))


def test_automation_survives_instrument_change(native, song):
    """악기를 바꾸면 엔진 트랙이 새로 생긴다. 번호가 같아도 자동화를 다시 보내야 한다."""
    h = song.history
    h.execute(SetAutomation("a", "gain_db", {0: -96.0}))
    h.execute(SetChannelStrip("b", mute=True))
    sv = service(native, song)
    try:
        assert np.abs(live(sv)).max() < 1e-4
        h.execute(AssignInstrument("a", Instrument(id="ix", name="신스", engine="synth")))
        sv.update(song.doc.snapshot()).result(30)
        assert np.abs(live(sv)).max() < 1e-4
        h.execute(SetAutomation("a", "gain_db", {}))
        sv.update(song.doc.snapshot()).result(30)
        assert np.abs(live(sv)).max() > 1e-3
    finally:
        sv.shutdown()


# ---------------------------------------------------------------- 캐비닛 응답
def ir_asset(s, n, name="ir.wav", sr=48000):
    import soundfile as sf

    x = np.zeros((n, 2), dtype="f4")
    x[0] = 0.5
    x[min(n - 1, 100)] = 0.25
    (s.root / "assets").mkdir(exist_ok=True)
    p = s.root / "assets" / name
    sf.write(p, x, sr, subtype="FLOAT")
    return Asset(id=f"as-{name[:-4]}", path=f"assets/{name}", sha256=F._sha(p), size=p.stat().st_size)


def test_cabinet_response(native, song, tmp_path):
    h = song.history
    h.execute(AddEffect("a", fx("cabinet", "c")))
    built = wav(native, song, tmp_path)
    h.execute(SetEffectAsset("a", "c", ir_asset(song, 4096)))
    user = wav(native, song, tmp_path)
    assert np.abs(user - built).max() > 1e-4
    sv = service(native, song)
    try:
        assert sv.problems == [] and np.abs(live(sv, 2.0)[:90000] - user[:90000]).max() < 1e-4
        # 한도를 넘는 응답은 자르지 않고 문제로 알린 뒤 내장 응답으로 소리 낸다
        h.execute(SetEffectAsset("a", "c", ir_asset(song, 4097, "long.wav")))
        sv.update(song.doc.snapshot()).result(30)
        assert [p[1] for p in sv.problems] == ["audio.problem.ir_too_long"]
        assert np.abs(live(sv, 2.0)[:90000] - built[:90000]).max() < 1e-4
        h.undo()
        (song.root / "assets/ir.wav").unlink()
        sv.update(song.doc.snapshot()).result(30)
    finally:
        sv.shutdown()
    r = render_project(native, song.doc.snapshot(), song.root, RenderSettings(path=tmp_path / "m.wav"))
    assert r.status == "done_with_warnings" and r.problems[0][1] == "audio.problem.asset_missing"
    with pytest.raises(ValidationFailed):
        h.execute(AddEffect("b", fx("eq", "q"))) or h.execute(SetEffectAsset("b", "q", ir_asset(song, 10, "z.wav")))


# ---------------------------------------------------------------- 프리즈
def freeze(native, s, tid, **kw):
    a, key, r = F.render_freeze(native, s.doc.snapshot(), tid, s.root, **kw)
    if a is not None:
        s.history.execute(SetFreeze(tid, a, key))
    return a, r


def test_freeze_same_sound_and_restore(native, song, tmp_path):
    """프리즈 앞뒤가 같은 소리다: 지연 있는 효과, 효과 자동화, 센드, 페이더 자동화, 마스터 체인을 모두 켜고 본다."""
    h = song.history
    h.execute(SetEffects("a", (fx("overdrive", "o"), fx("delay", "d", time_ms=900.0, mix=0.5), fx("reverb", "v"))))
    h.execute(SetAutomation("a", "fx:o:level_db", {0: -12.0, 1920: 0.0}))
    h.execute(SetAutomation("a", "gain_db", {0: -30.0, 1920: -18.0}))
    h.execute(SetSend("a", "r", -6.0, True))
    h.execute(AddEffect(None, fx("limiter", "l", drive_db=6.0)))
    want, before = wav(native, song, tmp_path), song.doc.state_hash()
    kept = {k: dict(getattr(song.doc, k)) for k in ("notes", "clips", "instruments", "automation", "mix")}
    a, _ = freeze(native, song, "a")
    assert a is not None and {k: dict(getattr(song.doc, k)) for k in kept} == kept
    got = wav(native, song, tmp_path)
    n = min(len(got), len(want))
    assert len(got) >= len(want) and np.abs(got[:n] - want[:n]).max() < 3e-4
    view = F.frozen_view(song.doc.snapshot(), song.root)[0]
    e, idx, _, _ = build_render_engine(native, view, song.root, RenderSettings(path=tmp_path / "x.wav"))
    try:
        assert e.track_effect_chain(idx["a"]) == []             # 효과가 두 번 걸리지 않는다
    finally:
        e.shutdown()
    song.save()
    again = ProjectSession.open(song.root).session
    assert F.state(again.doc.snapshot(), "a", again.root) == "ok"
    h.execute(SetFreeze("a", None))
    assert np.array_equal(wav(native, song, tmp_path), want)
    h.undo(); h.undo()
    assert song.doc.state_hash() == before


def test_freeze_falls_back_when_stale_or_missing(native, song, tmp_path):
    h = song.history
    h.execute(AddEffect("a", fx("reverb", "v")))
    freeze(native, song, "a")
    sv = service(native, song)
    try:
        assert sv.freeze_states == {"a": "ok"}
        frozen = live(sv, 2.0)
        h.execute(SetChannelStrip("a", gain_db=-30.0))          # 실시간으로 남는 값은 프리즈를 깨지 않는다
        sv.apply_mix(song.doc)
        assert sv.engine.track_effect_chain(sv.track_index["a"]) == []
        assert 0.4 < np.abs(live(sv, 2.0)).max() / np.abs(frozen).max() < 1.0
        h.undo()
        for cmd in (DeleteNotes(["a1"]), SetEffectParam("a", "v", "mix", 0.9)):
            h.execute(cmd)
            sv.update(song.doc.snapshot()).result(30)
            assert sv.freeze_states == {"a": "stale"} and ("a", "audio.problem.freeze_stale", "") in sv.problems
            h.undo()
            sv.update(song.doc.snapshot()).result(30)
            assert sv.freeze_states == {"a": "ok"}
        assert np.allclose(live(sv, 2.0), frozen, atol=1e-6)
        f = song.root / song.doc.assets[song.doc.tracks["a"].freeze.asset_id].path
        f.write_bytes(f.read_bytes()[:-400])
        sv.update(song.doc.snapshot()).result(30)
        assert sv.freeze_states == {"a": "missing"}
        assert np.abs(live(sv, 2.0)[:80000] - frozen[:80000]).max() < 3e-4      # 원본으로 같은 소리
    finally:
        sv.shutdown()


def test_frozen_track_keeps_its_tail_over_the_loop(native, song):
    """반복을 세 번 도는 소리가 프리즈 앞뒤에 같다. 잔향이 반복 끝에서 끊기지 않고, 반복 앞의 울림이 되돌아오지도 않는다."""
    song.history.execute(SetEffects("a", (fx("delay", "d", time_ms=300.0, mix=0.5), fx("reverb", "v", mix=0.6))))

    def looped(sv, start, end):
        song.history.execute(SetLoop(LoopRange(start_tick=start, end_tick=end)))
        sv.update(song.doc.snapshot()).result(30)
        sv.set_loop(start, end, True)
        sv.submit(lambda: None).result(30)
        sec = 3 * (sv.tempo_map().tick_to_sample(end) - sv.tempo_map().tick_to_sample(start)) / 48000
        return live(sv, sec, sv.tempo_map().tick_to_sample(start))

    sv = service(native, song)
    try:
        ranges = ((0, 1920), (960, 2880))
        want = [looped(sv, *r) for r in ranges]
        freeze(native, song, "a")
        for r, w in zip(ranges, want):
            got = looped(sv, *r)
            assert sv.freeze_states == {"a": "loop"} and not [p for p in sv.problems if p[0] == "a"]
            assert np.abs(w).max() > 0.01 and np.abs(got - w).max() < 3e-4
        far = 400 * 960                                          # 소리가 다 사라진 뒤에 끝나는 반복은 프리즈를 그대로 쓴다
        song.history.execute(SetLoop(LoopRange(start_tick=0, end_tick=far)))
        sv.update(song.doc.snapshot()).result(30)
        assert sv.freeze_states == {"a": "ok"}
        looped(sv, 0, 1920)
        assert sv.freeze_states == {"a": "loop"}
        sv.set_loop(0, 0, False)
        sv.submit(lambda: None).result(30)
        assert sv.freeze_states == {"a": "ok"} and sv.engine.track_effect_chain(sv.track_index["a"]) == []
    finally:
        sv.shutdown()


def test_freeze_cancel_leaves_nothing(native, song):
    stop = threading.Event()
    stop.set()
    a, r = freeze(native, song, "a", cancel=stop)
    assert a is None and r.status == "cancelled" and song.doc.tracks["a"].freeze is None
    assert [p.name for p in (song.root / "assets").iterdir()] == []
    with pytest.raises(ValidationFailed):
        song.history.execute(SetFreeze("g", Asset(id="q", path="assets/q.wav", sha256="0" * 64, size=1), "k"))


# ---------------------------------------------------------------- 음량
def tone(level_db, f=997.0, seconds=20.0, sr=48000):
    x = 10 ** (level_db / 20) * np.sin(2 * np.pi * f * np.arange(int(sr * seconds)) / sr)
    return np.stack([x, x], 1).astype("f4")


def engine_meter(native, x):
    e = native.Engine(48000.0, 4096, 960)
    try:
        t = e.add_track("a", "audio")
        e.load_audio_buffer(1, np.ascontiguousarray(x))
        e.set_audio_regions([(t, 0, len(x), 0, 0.0, 1)])
        e.play()
        m = LoudnessMeter()
        for k in range(0, len(x), 24000):
            e.render_chunk(min(24000, len(x) - k), 512, [])
            r = e.meters()
            m.add(r["loudness_blocks"], r["true_peak"])
        return m
    finally:
        e.shutdown()


def test_loudness_reference_signals(native):
    """EBU Tech 3341의 1~3번과 같은 규칙의 자체 신호(공식 파일은 아니다): -23, -33, 그리고 문턱이 걸리는 조합."""
    for lv in (-23.0, -33.0):
        m = engine_meter(native, tone(lv))
        assert abs(m.integrated() - lv) < 0.1 and abs(m.momentary() - lv) < 0.1 and abs(m.short_term() - lv) < 0.1
    m = engine_meter(native, np.concatenate([tone(-36.0, seconds=10), tone(-23.0, seconds=60), tone(-36.0, seconds=10)]))
    assert abs(m.integrated() + 23.0) < 0.1
    m.reset()
    assert m.integrated() is None and m.momentary() is None and m.max_true_peak == 0.0
    m = engine_meter(native, np.zeros((96000, 2), dtype="f4"))
    assert m.integrated() is None and m.momentary() is None


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 없음")
def test_loudness_agrees_with_ffmpeg(native, tmp_path):
    import soundfile as sf

    r = np.random.default_rng(3)
    x = (r.standard_normal((48000 * 12, 2)) * np.linspace(0.01, 0.25, 48000 * 12)[:, None]).astype("f4")
    x[::7001] = 0.99
    sf.write(tmp_path / "n.wav", x, 48000, subtype="FLOAT")
    out = subprocess.run(["ffmpeg", "-nostats", "-i", str(tmp_path / "n.wav"), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    tail = out[out.rindex("Summary"):]
    num = lambda k: float(next(ln for ln in tail.splitlines() if ln.strip().startswith(k)).split()[1])  # noqa: E731
    m = engine_meter(native, x)
    assert abs(m.integrated() - num("I:")) < 0.15
    assert abs(db(m.max_true_peak) - num("Peak:")) < 0.4 and abs(db(true_peak(x)) - db(m.max_true_peak)) < 0.05


def test_true_peak_between_samples():
    x = np.sin(2 * np.pi * 12000 * np.arange(4800) / 48000 + math.pi / 4).astype("f4")
    assert abs(np.abs(x).max() - 0.7071) < 1e-3 and abs(true_peak(x[:, None]) - 1.0) < 0.03


def test_presets_are_valid(song):
    h = song.history
    for k in fx_presets.CHAINS:
        h.execute(SetEffects("a", fx_presets.chain(k)))
        kinds = [f.type_id for f in song.doc.mix["a"].insert_effects]
        assert kinds.count("builtin.amp") == kinds.count("builtin.cabinet") == 1 and kinds.index("builtin.amp") < kinds.index("builtin.cabinet")
    for k, (_, tp, _c) in fx_presets.MASTERS.items():
        h.execute(SetEffects(None, fx_presets.master_chain(k)))
        assert song.doc.master.insert_effects[-1].params["ceiling_db"] == tp
    assert C.automation_specs(song.doc, {}) == []


def test_long_delay_tail_is_not_cut(native, song, tmp_path):
    """메아리 간격(1.8초)이 꼬리 판정 시간(0.5초)보다 길어도 다음 메아리를 자르지 않는다."""
    song.history.execute(AddEffect("a", fx("delay", "d", time_ms=1800.0, feedback=0.5, mix=0.5)))
    r = render_project(native, song.doc.snapshot(), song.root, RenderSettings(path=tmp_path / "t.wav", bit_depth=32, tail_max_s=12.0))
    import soundfile as sf

    x = np.abs(sf.read(str(r.files[0]))[0]).max(axis=1)
    first = np.flatnonzero(x > 1e-4)[0]
    for k in (1, 2, 3, 4):
        at = first + int(1.8 * 48000 * k)
        assert x[at - 200:at + 4000].max() > 1e-5, k


def largest_step(native) -> tuple[float, int]:
    """재생 중 순서와 지연이 바뀌어도 파형이 끊기지 않는다. null 장치의 콜백으로 재고, 원음은 100 Hz 사인이다."""
    import time

    e = native.Engine(48000.0, 4096, 960)
    try:
        ids = [e.add_track(n, "audio") for n in "ab"]
        t = np.arange(48000 * 20) / 48000
        x = (0.25 * np.sin(2 * np.pi * 100 * t)).astype("f4")
        e.load_audio_buffer(1, np.stack([x, x], 1).copy())
        e.set_audio_regions([(i, 0, len(x), 0, 0.0, 1) for i in ids])
        chain = [("builtin.eq", "q"), ("builtin.gain", "g")]
        e.set_track_effect_chain(ids[0], chain)
        e.set_track_effect_param(ids[0], "q", "low_db", 12.0)
        e.set_track_effect_param(ids[0], "g", "gain_db", -12.0)
        e.enable_capture(48000 * 12)
        e.open_device(frames_per_buffer=256, null=True)
        e.start_device()
        e.play()
        time.sleep(0.3)
        for k in range(12):
            extra = [("builtin.limiter", "l")] if k % 3 == 1 else [("builtin.pitch", "p")] if k % 3 == 2 else []
            if k % 3 == 2:
                e.set_track_effect_chain(ids[0], chain + extra)
                e.set_track_effect_param(ids[0], "p", "mix", 0.0)
            else:
                e.set_track_effect_chain(ids[0], chain[::-1] + extra)
            time.sleep(0.12)
        e.stop_device()
        y = e.take_capture()[:, 0]
        e.close_device()
    finally:
        e.shutdown()
    y = y[np.flatnonzero(np.abs(y) > 1e-4)[0]:]
    d = np.abs(np.diff(y[4800:-4800]))
    assert len(d) > 48000 and np.abs(y).max() > 0.3
    # 사인 두 개의 최대 기울기는 샘플당 약 0.0066. 5 ms 전환이 더하는 몫은 0.5/240 = 0.002
    largest_step.y = y[4800:-4800]
    return float(d.max()), int((d > 0.02).sum())


def test_switching_structure_while_playing_has_no_step(native):
    assert largest_step(native)[0] < 0.01  # 고치기 전 0.35, 고친 뒤 0.005
