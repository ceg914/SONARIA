"""STEP 5: 연주법(5-05), 휴머나이즈(5-06), 자동화(5-07), 신시사이저(5-08), 현악기 주법(5-09), AIFF 알림(5-11)의 데이터와 소리."""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

import numpy as np
import pytest

from sonaria.audio import compile as C
from sonaria.audio.render import RenderSettings, build_render_engine
from sonaria.audio.service import AudioEngineService
from sonaria.commands.arrange import SetControl, SetExpressions
from sonaria.commands.edits import AssignInstrument, SetTiming
from sonaria.commands.express import HumanizeNotes, SetAutomation, SetSynth, StrumNotes, lane_of
from sonaria.commands.frets import technique_issues
from sonaria.library.knowledge import check_articulations, check_gestures
from sonaria.library.scan import scan_file
from sonaria.model.articulation import ARTICULATIONS, find_switch, support
from sonaria.model.document import ProjectDocument, validate_document
from sonaria.model.entities import Instrument, KeySwitch, Timing, new_id
from sonaria.model.synth import PRESETS, SynthPatch, bounds
from tests.step4.test_s4_edit import _doc as _tempo_doc

SR = 48000
SF2 = Path("/usr/share/sounds/sf2/FluidR3_GM.sf2")


def _doc(notes, **kw):
    """템포가 바뀌지 않는 문서. 초로 재는 시험이 쉬워진다."""
    doc, h, c, ids = _tempo_doc(notes, **kw)
    h.execute(SetTiming(Timing()))
    return doc, h, c, ids


def _track(doc, c):
    return doc.clips[c].track_id


def _events(doc):
    return sorted(C.compile_note_events(doc, {t: i for i, t in enumerate(doc.track_order)}).to_tuples())


def _offline(native, doc, seconds: float, block: int = 512, root=None):
    e, ix, _names, problems = build_render_engine(native, doc.snapshot(), root, RenderSettings(path=Path("x.wav"), sample_rate=SR))[:4]
    assert not problems, problems
    e.play()
    x = np.asarray(e.render(int(SR * seconds), block)).reshape(-1, 2)
    assert e.shutdown()
    return x


def _live(native, doc, seconds: float, block: int, then=None, start: int = 0):
    """재생 서비스에 프로젝트를 올리고 장치 대신 직접 블록을 꺼낸다."""
    s = AudioEngineService(native, sample_rate=SR, worker_threads=2)
    try:
        s.load_project(doc.snapshot(), None).result(30)
        assert not s.problems, s.problems
        if then is not None:
            then(s)
        e = s.engine
        e.seek_tick(start)
        e.play()
        return np.asarray(e.render(int(SR * seconds), block)).reshape(-1, 2)
    finally:
        assert s.shutdown()


def _freq(x) -> float:
    """가장 센 성분의 주파수."""
    x = x * np.hanning(len(x))
    m = np.abs(np.fft.rfft(x, 1 << 18))
    return float(np.argmax(m)) * SR / (1 << 18)


def _sfz(tmp_path: Path) -> Path:
    """건반 24·25가 주법 스위치인 음원. 기본(sustain)은 440 Hz, staccato 구역은 880 Hz로 들린다."""
    for name, f in (("a", 440), ("b", 880)):
        with wave.open(str(tmp_path / f"{name}.wav"), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
            w.writeframes(b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * f * i / SR))) for i in range(SR)))
    p = tmp_path / "ks.sfz"
    p.write_text("<global> sw_lokey=24 sw_hikey=25 sw_default=24 pitch_keycenter=69 lokey=60 hikey=80\n"
                 "<region> sample=a.wav sw_last=24 sw_label=Sustain Non-Vibrato\n<region> sample=b.wav sw_last=25 sw_label=Staccato\n")
    return p


# ---------------------------------------------------------------- 5-05 연주법
def test_articulation_names():
    sw = ((24, "C1 Sustain Non-Vibrato"), (25, "Sustain Vibrato"), (26, "Pizz"), (27, "Flz"))
    assert find_switch("vibrato", sw) == 25 and find_switch("pizzicato", sw) == 26 and find_switch("Flz", sw) == 27 and find_switch("slap", sw) is None
    assert [support(a, sw) for a in ("vibrato", "staccato", "palm_mute", "slap", "Flz", "없는 이름")] == ["source", "shape", "approx", "none", "source", "none"]
    caps = {"keyswitches": sw, "key_low": 30}
    r = check_articulations({"a": "slap", "b": "staccato", "c": "palm_mute", "d": "vibrato"}, caps)
    assert [(i.code, i.note_ids) for i in r] == [("articulation_approx", ("c",)), ("articulation", ("a",))]
    # 벤드로 만드는 주법: 겹친 음과 벤드 레인
    ns = [("a", 60, 0, 100), ("b", 64, 50, 150), ("c", 60, 200, 300), ("d", 60, 400, 500)]
    got = check_gestures(ns, {"a": "bend", "c": "slide", "d": "vibrato"}, None, {"d"})
    assert [(i.code, i.note_ids) for i in got] == [("gesture_lane", ("d",)), ("gesture_overlap", ("a",))]


def test_shapes_change_only_the_sound():
    doc, h, c, ids = _doc([(60, 0, 960, 80), (62, 960, 960, 80), (64, 1920, 960, 80), (65, 2880, 960, 80)])
    before, notes = doc.state_hash(), dict(doc.notes)
    h.execute(SetExpressions([ids[0]], {"articulation": "staccato"}))
    h.execute(SetExpressions([ids[1]], {"articulation": "accent"}))
    h.execute(SetExpressions([ids[2]], {"articulation": "bend"}))
    h.execute(SetExpressions([ids[3]], {"articulation": "slap"}))          # 음원이 없는 주법은 기본 소리
    ev = _events(doc)
    ons = sorted(e for e in ev if e[2] == "on")
    offs = {e[4]: e[0] for e in ev if e[2] == "off"}
    s0 = ons[0][0]
    assert offs[60] - s0 == 480 and [e[5] for e in ons] == [80, 100, 80, 80] and offs[65] - ons[3][0] == 960
    bend = [e for e in C.compile_note_events(doc, {doc.track_order[0]: 0}).cols()[6]]
    assert min(bend) == -8192 and doc.notes == notes
    back = ProjectDocument.from_parts(doc.to_parts())
    assert back.state_hash() == doc.state_hash() and _events(back) == ev and validate_document(back) == []
    h.execute(SetExpressions(ids, SetExpressions.RESET))
    assert doc.state_hash() == before
    for _ in range(5):
        h.undo()
    assert doc.state_hash() == before and not doc.expressions


def test_gesture_curves():
    for kind in ("bend", "slide", "vibrato"):
        for sec in (0.01, 0.05, 0.4, 3.0):
            pts = C.gesture_curve(kind, sec)
            assert pts[-1][1] == 0 and all(a[0] <= b[0] for a, b in zip(pts, pts[1:])) and all(0 <= t <= sec and -8192 <= v <= 8191 for t, v in pts)


def test_keyswitch_sound(native, tmp_path):
    """음마다 자기 주법의 구역으로 소리 나고, 중간부터 재생해도 같다. 한 화음 안에서 주법이 달라도 된다."""
    p = _sfz(tmp_path)
    info = scan_file(p).patches[0]
    assert dict(info.keyswitches) == {24: "Sustain Non-Vibrato", 25: "Staccato"} and info.keyswitch_default == 24
    doc, h, c, ids = _doc([(69, 0, 900, 100), (69, 960, 900, 100), (69, 1920, 900, 100)], start=0)
    inst = Instrument(id=new_id(), name="ks", engine="sfizz", source=str(p),
                      keyswitches=tuple(KeySwitch(key=k, name=n, default=k == 24) for k, n in info.keyswitches))
    h.execute(AssignInstrument(_track(doc, c), inst))
    h.execute(SetExpressions([ids[1]], {"articulation": "staccato"}))
    assert [e[4] for e in _events(doc) if e[2] == "on" and e[4] < 60] == [24, 25, 24]          # 음마다 스위치를 누르고
    assert [e[0] for e in _events(doc) if e[2] == "off" and e[4] == 69] == [900, 1860, 2820]   # 음원이 내는 주법이라 길이는 줄이지 않는다
    at = lambda x, tick: _freq(x[int(tick / 1920 * SR) + 2000:int(tick / 1920 * SR) + 14000, 0])
    x = _offline(native, doc, 1.6)
    assert [round(at(x, t)) for t in (0, 960, 1920)] == [440, 880, 440]
    y = _live(native, doc, 1.0, 480, start=1920)                                             # 스태카토 음 뒤에서 시작
    assert round(at(y, 0)) == 440


# ---------------------------------------------------------------- 5-06 휴머나이즈·스트럼
def test_humanize_is_reproducible():
    doc, h, c, ids = _doc([(60 + i % 12, i * 240, 240, 80) for i in range(30)], start=0)
    st, notes = doc.state_hash(), dict(doc.notes)
    h.execute(HumanizeNotes(ids, 7, 1.0))
    a = doc.state_hash()
    e = doc.expressions
    ms = [e[i].timing_offset_ms for i in ids]
    assert all(-20 <= m <= 20 for m in ms) and len(set(ms)) > 20 and ms[0] >= 0 and all(abs(e[i].velocity - 80) <= 16 for i in ids)
    assert doc.notes == notes and all(e[i].humanize_seed == 7 for i in ids)
    h.execute(HumanizeNotes(list(reversed(ids)), 7, 1.0))
    assert doc.state_hash() == a                      # 다시 해도 쌓이지 않는다
    h.execute(HumanizeNotes(ids, 8, 1.0))
    assert doc.state_hash() != a
    h.undo(), h.undo(), h.undo()
    assert doc.state_hash() == st
    one = HumanizeNotes([ids[5]], 7, 1.0)              # 하나만 골라도 같은 값
    h.execute(one)
    alone = doc.expressions[ids[5]]
    h.execute(HumanizeNotes(ids, 7, 1.0))
    assert doc.expressions[ids[5]] == alone
    back = ProjectDocument.from_parts(doc.to_parts())
    assert _events(back) == _events(doc) and validate_document(back) == []
    assert HumanizeNotes(ids, 7, 0.0).validate(doc, h.policy if hasattr(h, "policy") else None)


def test_strum():
    doc, h, c, ids = _doc([(40, 0, 960, 90), (47, 0, 960, 90), (52, 0, 960, 90), (40, 1920, 960, 90), (47, 1920, 960, 90)], start=0)
    h.execute(StrumNotes(ids, 20.0))
    off = [doc.expressions[i].timing_offset_ms if i in doc.expressions else 0.0 for i in ids]
    assert off == [0, 20, 40, 0, 20]
    h.execute(StrumNotes(ids, 20.0, down=False))
    assert [doc.expressions[i].timing_offset_ms if i in doc.expressions else 0.0 for i in ids] == [40, 20, 0, 20, 0]
    h.execute(StrumNotes(ids, 0))
    assert not doc.expressions


# ---------------------------------------------------------------- 5-07 자동화
def _auto_doc(patch=PRESETS["organ"]):
    doc, h, c, ids = _doc([(69, 0, 3840 * 2, 100)], start=0, length=3840 * 2)
    t = _track(doc, c)
    h.execute(SetSynth(t, patch, "s"))
    return doc, h, t


def test_automation_edit_and_files():
    doc, h, t = _auto_doc()
    st = doc.state_hash()
    h.execute(SetAutomation(t, "gain_db", {0: -24.0, 3840: 0.0}))
    h.execute(SetAutomation(t, "pan", {0: -1.0}, linear=False))
    lid = lane_of(doc, t, "gain_db").id
    h.execute(SetAutomation(t, "gain_db", {0: -12.0, 1920: 0.0}))
    assert lane_of(doc, t, "gain_db").id == lid and len(doc.automation) == 2 and validate_document(doc) == []
    back = ProjectDocument.from_parts(doc.to_parts())
    assert back.state_hash() == doc.state_hash() and back.automation == doc.automation
    for bad in ({0: 13.0}, {-1: 0.0}):
        assert SetAutomation(t, "gain_db", bad).validate(doc, None)
    h.undo(), h.undo(), h.undo()
    assert doc.state_hash() == st and not doc.automation


def test_automation_sound(native):
    doc, h, t = _auto_doc(PRESETS["organ"].model_copy(update={"lfo_amp": 0.0}))
    flat = _offline(native, doc, 4.0)
    h.execute(SetAutomation(t, "gain_db", {1920: -24.0, 5760: 0.0}))            # 1초부터 3초까지 -24 → 0 dB
    h.execute(SetAutomation(t, "pan", {0: 0.0, 5760: 1.0}, linear=False))
    x = _offline(native, doc, 4.0)

    def db(sig, ref, sec, ch=1):
        a, b = int((sec - 0.05) * SR), int((sec + 0.05) * SR)
        return 20 * math.log10(np.sqrt(np.mean(sig[a:b, ch] ** 2)) / np.sqrt(np.mean(ref[a:b, ch] ** 2)))
    assert [round(db(x, flat, s), 1) for s in (0.5, 1.5, 2.0, 2.5, 3.5)] == pytest.approx([-24, -18, -12, -6, 0], abs=0.25)
    assert np.abs(x[int(3.1 * SR):, 0]).max() < 1e-4                               # 오른쪽 끝으로 옮긴 뒤 왼쪽은 무음
    # 실시간(블록 480, 스레드 2)과 내보내기(블록 512)가 같다
    assert np.array_equal(_live(native, doc, 4.0, 480), x)
    # 중간부터 재생해도 그 자리의 값이다
    y = _live(native, doc, 0.5, 256, start=3840)
    ref = _live(native, _auto_doc(PRESETS["organ"].model_copy(update={"lfo_amp": 0.0}))[0], 0.5, 256, start=3840)
    if np.abs(ref).max() > 0:
        assert db(y, ref, 0.1) == pytest.approx(-10.8, abs=0.4)


def test_automation_edit_while_loaded(native):
    """올려 둔 뒤 편집하고 되돌려도 처음부터 올린 것과 같은 소리다."""
    doc, h, t = _auto_doc()
    plain = _offline(native, doc, 1.0)

    def edit(s):
        h.execute(SetAutomation(t, "gain_db", {0: -20.0}))
        s.update(doc.snapshot(), None).result(30)
        assert s._automation_cache
        h.undo()
        s.update(doc.snapshot(), None).result(30)
    assert np.array_equal(_live(native, doc, 1.0, 480, edit), plain)


# ---------------------------------------------------------------- 5-08 신시사이저
def test_synth_patch_files_and_sharing():
    doc, h, t = _auto_doc()
    old = doc.tracks[t].instrument_id
    h.execute(SetSynth(t, SynthPatch(cutoff=500), "이름"))
    assert doc.tracks[t].instrument_id == old and doc.instruments[old].synth.cutoff == 500      # 같은 악기를 고친다
    back = ProjectDocument.from_parts(doc.to_parts())
    assert back.instruments == doc.instruments and validate_document(back) == []
    h.undo()
    assert doc.instruments[old].synth == PRESETS["organ"]
    plain = Instrument(id="a", name="b", engine="fluidsynth").model_dump()
    assert "synth" not in plain and "keyswitches" not in plain                                      # 쓰지 않으면 파일이 이전과 같다
    assert all(bounds(k)[0] <= getattr(p, k) <= bounds(k)[1] for p in PRESETS.values() for k in SynthPatch.model_fields)


def test_synth_sound(native):
    for name, p in PRESETS.items():
        doc, h, t = _auto_doc(p)
        x = _offline(native, doc, 1.0)
        assert 0.01 < np.abs(x).max() < 1.0 and np.isfinite(x).all(), name
        assert np.array_equal(_live(native, doc, 1.0, 480), x), name
        if name in ("lead", "organ", "strings", "bell"):
            assert _freq(x[12000:36000, 0]) == pytest.approx(440, abs=4), name
    doc, h, t = _auto_doc()
    c = next(iter(doc.clips))
    h.execute(SetControl(c, "bend", {0: 8191}))
    assert _freq(_offline(native, doc, 1.0)[12000:36000, 0]) == pytest.approx(493.9, abs=2)


def _tone(native, patch: SynthPatch, key: int, n: int = 1 << 16):
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("s", "synth", patch.spec(), 0, 0, 32, True, "standard")
    e.live_note(t, key, 127, True, 0)
    x = np.asarray(e.render(SR // 2 + n, 512)).reshape(-1, 2)[SR // 2:, 0]
    assert e.shutdown()
    return x


@pytest.mark.parametrize("wave_", [2, 3])
def test_synth_aliasing(native, wave_):
    """배음이 아닌 자리의 성분. 필터를 열고 높은 음을 냈을 때 가장 센 배음보다 60 dB 이상 작아야 한다(20 kHz 아래)."""
    base = SynthPatch(osc1=wave_, mix=0, sustain=1, cutoff=20000, resonance=0, key_track=0, env_amount=0, level=0)
    for key in (84, 96, 105):
        x = _tone(native, base, key)
        m = 20 * np.log10(np.abs(np.fft.rfft(x * np.blackman(len(x)))) + 1e-12)
        f = np.arange(len(m)) * SR / len(x)
        f0 = 440 * 2 ** ((key - 69) / 12)
        near = np.abs(f - np.round(f / f0) * f0) < 8
        alias = m[(~near) & (f > 40) & (f < 20000)].max() - m.max()
        assert alias < -60, (key, alias)


def test_synth_notes_end_and_pedal(native):
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("s", "synth", SynthPatch(release=50).spec(), 0, 0, 32, True, "standard")
    for k in range(50, 90):                             # 32음보다 많이 눌러도 넘치지 않는다
        e.live_note(t, k, 100, True, 0)
    x = np.asarray(e.render(4800, 256))
    assert np.isfinite(x).all()
    for k in range(50, 90):
        e.live_note(t, k, 0, False, 0)
    e.render(48000, 256)
    assert np.abs(np.asarray(e.render(4800, 256))).max() == 0 and e.shutdown()
    with pytest.raises(ValueError):
        native.Engine(48000.0, 4096, 960).add_track("s", "synth", "cutoff=nan", 0, 0, 32, True, "standard")


# ---------------------------------------------------------------- 5-09 현악기 주법과 드럼
def test_fret_techniques():
    # E2 기타: 한 현에서 5→7 해머온, 7→5 풀오프는 맞고, 앞 음이 없거나 방향이 반대면 알린다
    doc, h, c, ids = _doc([(45, 0, 480, 90), (47, 480, 480, 90), (45, 960, 480, 90), (47, 1440, 480, 90), (40, 2400, 480, 90), (47, 3360, 240, 90)], start=0)
    from sonaria.commands.frets import SetStrings
    h.execute(SetStrings({i: 6 for i in ids}))
    names = ["", "hammer_on", "pull_off", "pull_off", "bend", "hammer_on"]
    for i, a in zip(ids, names):
        if a:
            h.execute(SetExpressions([i], {"articulation": a}))
    assert technique_issues(doc, c) == {"pull_off": [ids[3]], "open_bend": [ids[4]], "hammer_on": [ids[5]]}


@pytest.mark.skipif(not SF2.is_file(), reason="FluidR3_GM.sf2 없음")
def test_hihat_choke(native):
    """FluidR3의 열린 하이햇(46)은 닫힌 하이햇(42)이 울리면 끊긴다."""
    def tail(choke: bool) -> float:
        e = native.Engine(48000.0, 4096, 960)
        t = e.add_track("d", "fluidsynth", str(SF2), 128, 0, 64, True, "standard")
        e.live_note(t, 46, 110, True, 0)
        e.render(4800, 480)
        if choke:
            e.live_note(t, 42, 1, True, 0)
        e.render(9600, 480)
        x = np.asarray(e.render(4800, 480))
        assert e.shutdown()
        return float(np.sqrt(np.mean(x ** 2)))
    assert tail(True) < tail(False) * 0.1


def test_round_robin(native, tmp_path):
    _sfz(tmp_path)
    p = tmp_path / "rr.sfz"
    p.write_text("<group> pitch_keycenter=60 key=60 seq_length=2\n<region> sample=a.wav seq_position=1\n<region> sample=b.wav seq_position=2\n")
    doc, h, c, ids = _doc([(60, i * 960, 900, 100) for i in range(4)], start=0)
    h.execute(AssignInstrument(_track(doc, c), Instrument(id=new_id(), name="rr", engine="sfizz", source=str(p))))
    x = _offline(native, doc, 2.0)
    assert [round(_freq(x[i * 24000 + 2000:i * 24000 + 14000, 0])) for i in range(4)] == [440, 880, 440, 880]


def test_vocabulary():
    assert {"palm_mute", "slide", "bend", "vibrato", "hammer_on", "pull_off", "harmonic", "pick", "slap", "pop", "ghost"} <= set(ARTICULATIONS)
