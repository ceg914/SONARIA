"""STEP 10: 반복 구간, 구간 전환, 층, 메타데이터."""
import json
import struct
import threading

import numpy as np
import pytest
import soundfile as sf

from sonaria.audio.game import GameSettings, exit_at, export_game, sync_points
from sonaria.audio.render import RenderSettings, render_project
from sonaria.commands.edits import AddClip, AddEffect, AddNotes, AddTrack, AssignInstrument, SetChannelStrip
from sonaria.commands.game import SetGame, segments_from_loop
from sonaria.core.errors import SonariaError
from sonaria.model.entities import Clip, EffectInstance, GameLayer, GameMetadata, GameSegment, GameTransition, Instrument, LoopRange, Note, Track
from sonaria.model.timebase import TempoMap
from sonaria.storage.session import ProjectSession

BAR = 3840
SEGS = segments_from_loop(LoopRange(start_tick=BAR, end_tick=3 * BAR), 4 * BAR)


@pytest.fixture
def song(tmp_path):
    s = ProjectSession.create(tmp_path, "게임 곡")
    h = s.history
    for t in "ab":
        h.execute(AddTrack(Track(id=t, name=t)))
        h.execute(AssignInstrument(t, Instrument(id=f"i{t}", name="펄스", engine="testpulse")))
        h.execute(AddClip(Clip(id=f"c{t}", track_id=t, name="", start_tick=0, length_tick=4 * BAR)))
        h.execute(AddNotes([Note(id=f"{t}{k}", clip_id=f"c{t}", pitch=60 + k, start_tick=960 * k + (480 if t == "b" else 0), length_tick=300, velocity=90) for k in range(16)]))
        h.execute(SetChannelStrip(t, gain_db=-18.0))
    h.execute(SetGame(GameMetadata(cue_name="전투", usage="bgm", segments=SEGS, layers=(GameLayer(name="드럼", tracks=("a",)),),
                                   transitions=(GameTransition(source="intro", target="loop", sync="end"), GameTransition(source="loop", target="outro", sync="bar", fade_ms=50)))))
    return s


def echo(s, effect="builtin.delay", **params):
    fx = EffectInstance(instance_id="fx1", type_id=effect, params=params)
    s.history.execute(AddEffect("a", fx))


def run(native, s, out, **kw):
    r = export_game(native, s.doc.snapshot(), s.root, GameSettings(folder=out, bit_depth=32, **kw))
    assert r.status in ("done", "done_with_warnings"), (r.error_key, r.error_detail)
    return r, {x["name"]: x for x in r.meta["segments"]}


def load(out, info):
    return sf.read(str(out / info["file"]), dtype="float32")[0]


def test_lengths_metadata_and_loop_points_are_sample_exact(native, song, tmp_path):
    out = tmp_path / "내보낸 음악"
    r, segs = run(native, song, out, previews=True)
    tm = TempoMap(list(song.doc.timing.tempo), 48000)
    for x in SEGS:
        n = tm.tick_to_sample(x.end_tick) - tm.tick_to_sample(x.start_tick)
        m = segs[x.name]["mix"]
        assert segs[x.name]["length"] == n and len(load(out, m)) == m["frames"]
        assert (m["loop_start"], m["loop_end"], m["frames"]) == (n, 2 * n, 2 * n) if x.loop else m["body"] == n
    raw = (out / segs["loop"]["mix"]["file"]).read_bytes()
    i = raw.index(b"smpl") + 8 + 36
    assert struct.unpack("<6I", raw[i:i + 24])[2:4] == (segs["loop"]["length"], 2 * segs["loop"]["length"] - 1)
    assert struct.unpack("<I", raw[4:8])[0] == len(raw) - 8
    meta = json.loads((out / "전투.json").read_text(encoding="utf-8"))
    assert meta == r.meta and {f.name for f in r.files} == {f.name for f in out.iterdir()}
    assert [t["from"] for t in meta["transitions"]] == ["intro", "loop"] and all((out / t["preview"]["file"]).is_file() for t in meta["transitions"])


def test_loop_is_what_the_engine_plays_with_echo_wrapped(native, song, tmp_path):
    """한 번만 렌더한 곡과 견준다. 첫 바퀴에는 앞의 울림이 없고, 반복 바퀴의 앞에는 앞 바퀴의 울림이 있다."""
    _, a = run(native, song, tmp_path / "dry", layers=False)
    echo(song, time_ms=400.0, feedback=0.3, mix=0.5)
    _, b = run(native, song, tmp_path / "wet", layers=False)
    n = a["loop"]["length"]
    dry, wet = load(tmp_path / "dry", a["loop"]["mix"]), load(tmp_path / "wet", b["loop"]["mix"])
    assert a["loop"]["mix"]["check"]["steady"] and b["loop"]["mix"]["check"]["steady"]
    assert np.abs(dry[:n] - dry[n:]).max() < 1e-4
    assert np.abs(wet[:n] - wet[n:]).max() > 1e-3
    tail = load(tmp_path / "wet", b["loop"]["mix"]["tail"])
    assert np.abs(wet[n:][:4800] - (wet[:4800] + tail[:4800])).max() < 2e-3      # 더해진 것은 울림이다


def test_effect_latency_does_not_leak_the_next_lap(native, song, tmp_path):
    from sonaria.audio.game import _Player, layer_view

    echo(song, "builtin.limiter")
    p = _Player(native, layer_view(song.doc.snapshot(), None), song.root, GameSettings(folder=tmp_path), None, lambda n: None, {})
    try:
        tm = TempoMap(list(song.doc.timing.tempo), 48000)
        a, b = tm.tick_to_sample(BAR), tm.tick_to_sample(3 * BAR)
        first, body, tail, check = p.loop(a, b, (BAR, 3 * BAR))
        assert p.late > 0 and check["steady"] and len(first) == len(body) == b - a
        assert np.abs(first[:2000]).max() > 0.01 and np.abs(tail).max() < 1e-3
    finally:
        p.close()


def test_layers_add_up_to_the_mix_and_rest_is_collected(native, song, tmp_path):
    r, segs = run(native, song, tmp_path / "o")
    assert [y["name"] for y in r.meta["layers"]] == ["드럼", "rest"]
    for x in segs.values():
        got = [load(tmp_path / "o", y) for y in x["layers"]]
        full = load(tmp_path / "o", x["mix"])
        n = min(map(len, (*got, full)))
        assert np.abs(sum(g[:n] for g in got) - full[:n]).max() < 1e-4 and all(np.abs(g).max() > 0.001 for g in got)


def test_exit_points_and_joined_preview(native, song, tmp_path):
    src = song.doc.snapshot()
    tm = TempoMap(list(src.timing.tempo), 48000)
    seg = SEGS[1]
    n = tm.tick_to_sample(seg.end_tick) - tm.tick_to_sample(seg.start_tick)
    bars, beats = sync_points(src, tm, seg, "bar"), sync_points(src, tm, seg, "beat")
    assert (len(bars), len(beats), sync_points(src, tm, seg, "end")) == (2, 8, [n])
    assert exit_at(bars, 1, n, True, False) == n // 2 and exit_at(bars, n + 1, n, True, False) == n + n // 2
    assert exit_at(bars, 5 * n, n, False, False) == n and exit_at(bars, n + 7, n, True, True) == n + 7
    r, segs = run(native, song, tmp_path / "o", previews=True, layers=False)
    for t in r.meta["transitions"]:
        x, at = load(tmp_path / "o", t["preview"]), t["preview"]["switched_at"]
        to = load(tmp_path / "o", segs[t["to"]]["mix"])
        assert at >= t["preview"]["asked_at"] and np.abs(x[at + 4800:at + 40000] - to[4800:40000]).max() < 1e-3


def test_bad_settings_cancel_and_failure_leave_nothing(native, song, tmp_path):
    for bad in (GameMetadata(segments=(SEGS[0], SEGS[0])), GameMetadata(segments=(GameSegment(name="x", start_tick=9, end_tick=9),)),
                GameMetadata(layers=(GameLayer(name="x", tracks=("a",)), GameLayer(name="y", tracks=("a",)))),
                GameMetadata(segments=SEGS, transitions=(GameTransition(source="intro", target="없음"),))):
        with pytest.raises(SonariaError):
            song.history.execute(SetGame(bad))
    stop = threading.Event()
    r = export_game(native, song.doc.snapshot(), song.root, GameSettings(folder=tmp_path / "c"), progress=lambda f: f > 0.2 and stop.set(), cancel=stop)
    f = export_game(native, song.doc.snapshot(), song.root, GameSettings(folder=tmp_path / "없는" / "c"))
    m = export_game(native, song.doc.snapshot(), song.root, GameSettings(folder=tmp_path / "c", format="mp3"))
    assert (r.status, f.error_key, m.error_key) == ("cancelled", "render.error.folder", "render.error.format")
    assert not (tmp_path / "c").exists() and not list(tmp_path.glob(".*.part"))


def test_settings_undo_save_and_match_plain_render(native, song, tmp_path):
    g = song.doc.extensions.game
    song.history.undo()
    assert song.doc.extensions.game == GameMetadata()
    song.history.redo()
    song.save()
    assert ProjectSession.open(song.root).session.doc.extensions.game == g
    _, segs = run(native, song, tmp_path / "o", layers=False)
    r = render_project(native, song.doc.snapshot(), song.root, RenderSettings(path=tmp_path / "p.wav", bit_depth=32, range="selection", start_tick=0, end_tick=BAR))
    n = segs["intro"]["length"]
    assert np.abs(sf.read(str(r.files[0]), dtype="float32")[0][600:n] - load(tmp_path / "o", segs["intro"]["mix"])[600:n]).max() < 1e-3


def test_modulation_is_reported_and_the_seam_is_blended(native, song, tmp_path):
    """바퀴마다 달라지는 소리: 반복 바퀴의 끝이 그 앞에 실제로 이어지던 소리로 끝나 이음매가 튀지 않는다."""
    song.history.execute(AddNotes([Note(id=f"long{k}", clip_id="ca", pitch=48, start_tick=k * BAR + 2000, length_tick=1800, velocity=90) for k in range(4)]))
    echo(song, "builtin.chorus", rate_hz=0.37, mix=1.0)
    r, segs = run(native, song, tmp_path / "o", layers=False)
    m = segs["loop"]["mix"]
    assert r.status == "done_with_warnings" and r.warnings[0][0] == "game.warn.not_steady" and not m["check"]["steady"]
    x, n = load(tmp_path / "o", m), m["loop_start"]
    seam = np.abs(x[n] - x[-1]).max()
    assert seam <= np.abs(np.diff(x[n:], axis=0)).max() * 1.01


def test_soundfont_song_loops_without_a_step(native, song, tmp_path):
    from tests.step2.s2util import real_instruments

    path = real_instruments().get("fluidr3")
    if path is None:
        pytest.skip("실제 사운드폰트가 없음")
    song.history.execute(AssignInstrument("a", Instrument(id="sf", name="현악", engine="fluidsynth", source=str(path), program=48)))
    r, segs = run(native, song, tmp_path / "o", layers=False)
    m = segs["loop"]["mix"]
    x, n = load(tmp_path / "o", m), m["loop_start"]
    assert np.abs(x).max() > 0.01 and np.abs(x[n] - x[-1]).max() <= np.abs(np.diff(x[n:], axis=0)).max() * 1.01
