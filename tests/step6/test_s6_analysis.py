"""STEP 6: 분석 정확도(합성 신호), 캐시·취소·무효화, 변환 명령과 손실, 교환 파일."""
from __future__ import annotations

import json
import sys
import threading
import time

import numpy as np
import pytest
import soundfile as sf

from sonaria.analysis import dsp, engine, poly
from sonaria.analysis.result import AnalysisResult
from sonaria.commands.analysis import ApplyOptions, ImportAudio, PutAnalysis, RemoveAnalysis, build_apply, chord_lines, clean_edits, effective, parse_chord_lines
from sonaria.commands.base import CommandHistory
from sonaria.commands.harmony import chord_name
from sonaria.core.errors import SonariaError
from sonaria.core.tasks import TaskCancelled, TaskManager
from sonaria.interchange.analysis_json import read_exchange, write_exchange
from sonaria.model.document import ProjectDocument, new_document, validate_document
from sonaria.model.entities import AnalysisItem, Asset, new_id
from sonaria.model.timebase import MeterMap, TempoMap
from tests.step6.signals import SR, beat, mix, score

TUNE = [(60, .4), (62, .2), (64, .2), (65, .4), (67, .6), (67, .3), (69, .3), (71, .8), (72, .4), (72, .4), (71, .2), (67, .2), (64, .6), (60, .4)]


def _wav(path, x, sr=SR):
    sf.write(str(path), x, sr, subtype="FLOAT")
    return engine.Request(path, engine.file_sha256(path), path.name)


def _tune(kind="pluck", at=0.3, **kw):
    ev, t = [], at
    for p, d in TUNE:
        ev.append((t, d, p))
        t += d
    return mix(ev, t + 0.3, kind=kind, **kw), [(a, p) for a, _, p in ev]


def _song(bpm=100.0, reps=3, lead=0.3):
    """C-Am-F-G 화음을 박마다 치는 곡."""
    b, ev = 60 / bpm, []
    for i, c in enumerate([(48, 60, 64, 67), (45, 60, 64, 69), (53, 60, 65, 69), (55, 59, 62, 67)] * reps):
        ev += [(lead + (i * 4 + q) * b, b, p) for q in range(4) for p in c]
    x = mix(ev, lead + reps * 16 * b + 0.2, amp=0.06)
    d, _ = beat(bpm, reps * 4, lead=lead)
    n = min(len(x), len(d))
    return x[:n] + 0.15 * d[:n]


@pytest.fixture(scope="module")
def song(tmp_path_factory):
    d = tmp_path_factory.mktemp("song")
    req = _wav(d / "song.wav", _song())
    return req, engine.analyze(req)


# ---------------------------------------------------------------- 추정
@pytest.mark.parametrize("bpm,lead,per_bar", [(72, 0.7, 4), (90, 0.2, 3), (97.3, 0.35, 4), (133, 0.1, 4)])
def test_tempo_and_meter(tmp_path, bpm, lead, per_bar):
    x, times = beat(bpm, 12, per_bar, lead)
    r = engine.analyze(_wav(tmp_path / "b.wav", x))
    assert r.tempo.certainty == "clear" and abs(r.tempo.bpm / bpm - 1) < 0.001
    assert r.meter.numerator == per_bar
    got = np.array(r.tempo.beats)
    assert np.mean([np.abs(got - t).min() < 0.02 for t in times]) > 0.95
    down = got[r.meter.downbeat]
    assert min(abs(down - t) for t in times[::per_bar]) < 0.02
    # 음높이 없는 소리에는 조성·화성·선율을 지어내지 않는다
    assert r.key.certainty == "unknown" and r.key.tonic is None and not r.chords and not r.melody.notes
    assert r.sound.kind == "percussive"


def test_half_or_double_tempo_is_marked_unsure(tmp_path):
    x, _ = beat(174, 12)
    r = engine.analyze(_wav(tmp_path / "b.wav", x))
    assert r.tempo.certainty == "unsure" and any(abs(float(c.value) / 174 - 1) < 0.01 for c in r.tempo.candidates)


def test_drifting_tempo(tmp_path):
    t, times = 0.4, []
    for i in range(64):
        times.append(t)
        t += 60 / (100 + 12 * np.sin(i / 64 * 2 * np.pi))
    x = np.zeros(int((t + 0.5) * SR))
    from tests.step6.signals import drum
    for i, a in enumerate(times):
        y = drum("kick" if i % 4 == 0 else "snare", seed=i)
        x[int(a * SR):int(a * SR) + len(y)] += y
    r = engine.analyze(_wav(tmp_path / "d.wav", x))
    got = np.array(r.tempo.beats)
    assert r.tempo.drift > 0.02 and np.mean([np.abs(got - a).min() < 0.03 for a in times]) > 0.9


@pytest.mark.parametrize("shift,tonic", [(0, "C"), (3, "Eb"), (-5, "G")])
def test_key_and_chords(tmp_path, shift, tonic):
    b, ev = 0.6, []
    for i, c in enumerate([(48, 60, 64, 67), (45, 60, 64, 69), (53, 60, 65, 69), (55, 59, 62, 67)] * 2):
        ev += [(i * 4 * b, 4 * b, p + shift) for p in c]
    r = engine.analyze(_wav(tmp_path / "k.wav", mix(ev, 8 * 4 * b, kind="organ", amp=0.07)))
    assert (r.key.tonic, r.key.mode) == (tonic, "major")
    base = dsp.NAMES.index(tonic)
    want = [dsp.NAMES[(base + k) % 12] + q for k, q in ((0, ""), (9, "m"), (5, ""), (7, ""))] * 2
    assert [c.root + c.quality for c in r.chords] == want
    assert all(abs(c.start_s - i * 4 * b) < 0.15 for i, c in enumerate(r.chords))


def test_minor_key(tmp_path):
    ev = [(i * 1.2, 1.2, p) for i, c in enumerate([(45, 60, 64, 69), (50, 62, 65, 69), (52, 59, 64, 68), (45, 60, 64, 69)] * 2) for p in c]
    r = engine.analyze(_wav(tmp_path / "m.wav", mix(ev, 9.6, kind="organ", amp=0.07)))
    assert (r.key.tonic, r.key.mode, r.key.certainty) == ("A", "minor", "clear")


@pytest.mark.parametrize("kind,vib,sr", [("pluck", 0, 48000), ("organ", 0, 44100), ("organ", 35, 48000), ("swell", 30, 48000), ("pluck", 0, 96000)])
def test_melody(tmp_path, kind, vib, sr):
    ev, t = [], 0.3
    for p, d in TUNE:
        ev.append((t, d, p))
        t += d
    r = engine.analyze(_wav(tmp_path / "t.wav", mix(ev, t + 0.3, sr=sr, kind=kind, vibrato=vib), sr))
    got = [(n.start_s, n.pitch) for n in r.melody.notes]
    assert score([(a, p) for a, _, p in ev], got) >= 0.95 and len(got) == len(TUNE)
    assert r.melody.certainty == "clear" and r.sound.kind == ("decaying" if kind == "pluck" else "sustained")
    if vib:
        assert sum(n.bend_cents > 40 for n in r.melody.notes) > 5


def test_detuned_recording_keeps_pitch_names(tmp_path):
    x, ref = _tune("organ", detune=35)
    r = engine.analyze(_wav(tmp_path / "t.wav", x))
    assert score(ref, [(n.start_s, n.pitch) for n in r.melody.notes]) > 0.95
    assert all(25 < n.cents < 45 for n in r.melody.notes)


def test_no_answer_when_there_is_no_basis(tmp_path):
    rng = np.random.default_rng(3)
    t = np.arange(SR * 6) / SR
    for name, x in (("silence", np.zeros(SR * 6)), ("noise", 0.1 * rng.standard_normal(SR * 6)), ("sine", 0.2 * np.sin(2 * np.pi * 440 * t))):
        r = engine.analyze(_wav(tmp_path / f"{name}.wav", x))
        assert r.tempo.certainty == "unknown" and r.tempo.bpm is None and r.key.certainty == "unknown" and not r.chords, name
        assert len(r.melody.notes) == (1 if name == "sine" else 0), name
    # 좌우가 반대 위상인 음원도 사라지지 않는다
    x, ref = _tune()
    r = engine.analyze(_wav(tmp_path / "anti.wav", np.stack([x, -x], 1)))
    assert score(ref, [(n.start_s, n.pitch) for n in r.melody.notes]) > 0.95


def test_repeats(song):
    s = song[1].sections
    assert len(s) >= 4 and s[0].label == s[2].label == s[4].label and s[1].label == s[3].label != s[0].label


def test_loudness_matches_reference():
    pyln = pytest.importorskip("pyloudnorm")
    rng = np.random.default_rng(1)
    for sr in (44100, 48000):
        x = rng.standard_normal((sr * 6, 2)) * np.repeat([0.02, 0.2, 0.05], sr * 2)[:, None]
        x[:, 1] = np.sin(2 * np.pi * 90 * np.arange(len(x)) / sr) * 0.3
        assert abs(dsp.loudness(x, sr) - pyln.Meter(sr).integrated_loudness(x)) < 0.15


# ---------------------------------------------------------------- 구간, 캐시, 취소, 무효화
def test_range_uses_source_time(tmp_path):
    x, ref = _tune()
    req = _wav(tmp_path / "t.wav", np.concatenate([np.zeros(SR * 2), x]))
    r = engine.analyze(engine.Request(req.path, req.sha256, start_s=2.25, end_s=4.3))
    want = [(a + 2, p) for a, p in ref if a + 2 < 4.2]
    assert (r.start_s, r.end_s) == (2.25, 4.3) and score(want, [(n.start_s, n.pitch) for n in r.melody.notes]) > 0.95
    for bad in ((1.0, 1.2), (500.0, 501.0)):
        with pytest.raises(SonariaError):
            engine.analyze(engine.Request(req.path, req.sha256, start_s=bad[0], end_s=bad[1]))


def test_cache_key_and_invalidation(tmp_path, monkeypatch):
    req = _wav(tmp_path / "t.wav", _tune()[0])
    d = tmp_path / "analysis"
    r1, c1 = engine.run(req, d)
    t = time.perf_counter()
    r2, c2 = engine.run(req, d)
    assert (c1, c2) == (False, True) and r1 == r2 and time.perf_counter() - t < 0.2
    keys = {req.cache_key()}
    P = poly.PolyRuntime("python", "bp-1")
    for o in (dict(start_s=0.5), dict(end_s=3.0), dict(melody="none"), dict(melody="poly", poly=P), dict(melody="poly", poly=poly.PolyRuntime("python", "bp-2"))):
        keys.add(engine.Request(req.path, req.sha256, **o).cache_key())
    keys.add(engine.Request(req.path, "0" * 64).cache_key())
    monkeypatch.setattr(engine, "ALGORITHM", "builtin-next")
    keys.add(req.cache_key())
    assert len(keys) == 8
    monkeypatch.undo()
    # 깨진 캐시는 버리고 다시 계산한다
    f = engine.cache_file(d, req.cache_key())
    f.write_bytes(f.read_bytes()[:100])
    assert engine.load_result(d, req.cache_key()) is None
    assert engine.run(req, d) == (r1, False)
    # 등록한 뒤 음원이 바뀌면 분석하지 않는다
    (d / "keep.txt").write_text("x")
    _wav(req.path, _tune("organ")[0])
    with pytest.raises(SonariaError) as e:
        engine.run(req, tmp_path / "other")
    assert e.value.code == "error.analysis.source_changed" and not (tmp_path / "other").exists()
    assert engine.prune(d, set()) == 1 and (d / "keep.txt").exists()


def test_cancel_leaves_no_cache(tmp_path):
    x, _ = _tune()
    req = _wav(tmp_path / "long.wav", np.tile(x, 25))
    tm = TaskManager(1)
    started = threading.Event()
    h = tm.submit("t", lambda tok, prog: engine.run(req, tmp_path / "analysis", tok.check, lambda v: (started.set(), prog(v, ""))))
    assert started.wait(20)
    t = time.perf_counter()
    tm.cancel(h.id)
    h.future.result(20)
    assert h.state == "cancelled" and time.perf_counter() - t < 1.5
    assert not list((tmp_path / "analysis").glob("*")) if (tmp_path / "analysis").exists() else True
    tm.shutdown()


# ---------------------------------------------------------------- 다성 채보기(하위 프로세스)
def _fake(tmp_path, monkeypatch, body):
    p = tmp_path / "fake_runner.py"
    p.write_text("import sys, json, time\n" + body, encoding="utf-8")
    monkeypatch.setattr(poly, "RUNNER", p)


def test_poly_process_contract(tmp_path, monkeypatch):
    _fake(tmp_path, monkeypatch, """
if sys.argv[1] == '--probe':
    print(json.dumps({'basic_pitch': '0.4.0', 'onnxruntime': '1', 'model': 'a' * 64}))
else:
    open(sys.argv[2], 'w').write(json.dumps([[0.5, 1.0, 60, 0.8], [0.5, 1.0, 64, 0.3], [0.2, 0.2, 60, 0.9]]))
""")
    rt = poly.probe(sys.executable)
    assert rt.version == "basic-pitch-0.4.0-ort-1-" + "a" * 16
    base = _wav(tmp_path / "t.wav", _tune()[0])
    r = engine.analyze(engine.Request(base.path, base.sha256, start_s=1.0, melody="poly", poly=rt))
    assert [(n.start_s, n.pitch, n.certainty) for n in r.melody.notes] == [(1.5, 60, "clear"), (1.5, 64, "unsure")]
    assert rt.version in r.algorithm and r.melody.certainty == "unsure"


def test_poly_failure_and_cancel(tmp_path, monkeypatch):
    for body in ("sys.exit(3)", "print('not json')"):
        _fake(tmp_path, monkeypatch, body)
        with pytest.raises(SonariaError) as e:
            poly.probe(sys.executable)
        assert e.value.code == "error.analysis.poly_failed"
    with pytest.raises(SonariaError):
        poly.probe(str(tmp_path / "no-python"))
    _fake(tmp_path, monkeypatch, f"open({str(tmp_path / 'on')!r}, 'w').close(); time.sleep(30); open({str(tmp_path / 'late')!r}, 'w').close()")
    procs = []
    real = poly.subprocess.Popen
    monkeypatch.setattr(poly.subprocess, "Popen", lambda *a, **k: procs.append(real(*a, **k)) or procs[-1])

    def check():
        if (tmp_path / "on").exists():
            raise TaskCancelled()
    t = time.monotonic()
    with pytest.raises(TaskCancelled):
        poly.probe(sys.executable, check)
    assert time.monotonic() - t < 15 and procs[0].poll() is not None and not (tmp_path / "late").exists()


# ---------------------------------------------------------------- 프로젝트에 적용
def _project(seconds=30.0, start_tick=0):
    doc = new_document("분석")
    h = CommandHistory(doc)
    a = Asset(id=new_id(), path="assets/x.wav", sha256="1" * 64, size=10)
    h.execute(ImportAudio(a, "참고", seconds, start_tick))
    it = AnalysisItem(id=new_id(), asset_id=a.id, kind="reference", params={"cache": "k"})
    h.execute(PutAnalysis(it))
    return doc, h, a, it


def _sec(doc, clip, sec):
    """원본 시각이 프로젝트에서 들리는 시각."""
    return TempoMap(list(doc.timing.tempo)).tick_to_seconds(clip.start_tick) + sec - clip.source_offset_s


def test_apply_aligns_audio_and_notes_and_undoes_once(song):
    r = song[1]
    doc, h, a, it = _project(r.end_s, start_tick=5000)
    st = doc.state_hash()
    cmd, losses = build_apply(doc, it, r, {}, ApplyOptions())
    h.execute(cmd)
    assert not validate_document(doc)
    clip = next(c for c in doc.clips.values() if c.asset_id == a.id)
    tm, mm = TempoMap(list(doc.timing.tempo)), MeterMap(list(doc.timing.meter))
    assert abs(doc.timing.tempo[0].bpm - 100) < 0.05
    # 첫 마디 첫 박이 마디선에 온다
    tick = tm.seconds_to_tick(_sec(doc, clip, r.tempo.beats[r.meter.downbeat]))
    bar, bt, rest = mm.tick_to_bbt(tick + 5)
    assert bt == 1 and rest <= 10
    # 음원이 들리는 길이는 템포가 바뀌어도 같다
    d = tm.tick_to_seconds(clip.start_tick + clip.length_tick) - tm.tick_to_seconds(clip.start_tick)
    assert abs(d - r.end_s) < 0.002
    names = [chord_name(c) for c in doc.extensions.composition.chords]
    assert names[:4] == ["C", "Am", "F", "G"] and all(c.tick % 960 == 0 for c in doc.extensions.composition.chords[:-1])
    assert (doc.timing.key[0].tonic, doc.timing.key[0].mode) == ("C", "major")
    after = doc.state_hash()
    h.undo()
    assert doc.state_hash() == st
    h.redo()
    assert doc.state_hash() == after
    doc2 = ProjectDocument.from_parts(doc.snapshot().to_parts())
    assert doc2.state_hash() == after and doc2.extensions.analysis == (it,)


def test_melody_notes_keep_heard_time(tmp_path):
    x, ref = _tune("organ", vibrato=35, detune=20)
    r = engine.analyze(_wav(tmp_path / "t.wav", x))
    for o in (ApplyOptions(tempo=False), ApplyOptions(tempo=False, cents=True), ApplyOptions(tempo=False, grid=240)):
        doc, h, a, it = _project(r.end_s, start_tick=1000)
        cmd, losses = build_apply(doc, it, r, {}, o)
        keys = {k for k, _ in losses}
        h.execute(cmd)
        assert not validate_document(doc)
        clip = next(c for c in doc.clips.values() if c.asset_id == a.id)
        tm = TempoMap(list(doc.timing.tempo))
        got = sorted((tm.tick_to_seconds(doc.clips[n.clip_id].start_tick + n.start_tick) - _sec(doc, clip, 0), n.pitch) for n in doc.notes.values())
        assert [p for _, p in got] == [p for _, p in ref]
        far = max(abs(g[0] - n.start_s) for g, n in zip(got, r.melody.notes))
        assert far < (0.07 if o.grid else 0.001)
        assert ("analysis.loss.quantized" in keys) == bool(o.grid) and ("analysis.loss.cents" in keys) == (not o.cents)
        assert {"analysis.loss.bend", "analysis.loss.timbre"} <= keys
        assert any(n.tuning_cents for n in doc.notes.values()) == o.cents


def test_follow_drifting_tempo():
    beats = [0.5]
    for i in range(32):
        beats.append(round(beats[-1] + 0.5 + 0.08 * np.sin(i / 5), 4))
    r = AnalysisResult(end_s=18.0, tempo=dict(certainty="clear", bpm=118.0, drift=0.1, beats=tuple(beats)), meter=dict(certainty="clear", numerator=4, downbeat=1),
                       melody=dict(method="mono", notes=tuple(dict(start_s=b, end_s=b + 0.2, pitch=60) for b in beats)))
    doc, h, a, it = _project(18.0)
    cmd, losses = build_apply(doc, it, r, {}, ApplyOptions(follow=True))
    h.execute(cmd)
    assert not validate_document(doc) and len(doc.timing.tempo) > 5
    ns = sorted(doc.clips[n.clip_id].start_tick + n.start_tick for n in doc.notes.values())
    assert all(min(t % 3840, 3840 - t % 3840) <= 3 for t in ns[1::4])
    assert "analysis.loss.drift" in {k for k, _ in build_apply(doc, it, r, {}, ApplyOptions())[1]}


def test_edits_override_estimates_without_changing_them(song):
    r = song[1]
    before = r.model_dump_json()
    ed = {"bpm": "50.00", "downbeat": "0.300", "meter": "3", "key": "A minor", "chords": "0.3 Am\n2.7 F#m7"}
    doc, h, a, it = _project(r.end_s)
    cmd, losses = build_apply(doc, it, r, ed, ApplyOptions(melody=False))
    h.execute(cmd)
    assert doc.timing.tempo[0].bpm == 50 and doc.timing.meter[0].numerator == 3 and doc.timing.key[0].mode == "minor"
    assert [chord_name(c) for c in doc.extensions.composition.chords][:2] == ["Am", "F#m7"]
    assert not {"analysis.loss.tempo_unsure", "analysis.loss.key_unsure", "analysis.loss.chord_unsure"} & {k for k, _ in losses}
    assert r.model_dump_json() == before
    assert effective(r, {"bpm": "abc", "key": "H major", "meter": "0", "downbeat": "nan", "chords": "x"}).edited == frozenset()
    assert clean_edits(ed) == ed
    back, bad = parse_chord_lines(chord_lines(r.chords))
    assert bad is None and [chord_name(c) for _, c in back] == [chord_name(c) for _, c in effective(r, {}).chords]
    assert parse_chord_lines("1 C\n0.5 G")[1] == 2


def test_unknown_results_change_nothing():
    doc, h, a, it = _project()
    cmd, losses = build_apply(doc, it, AnalysisResult(end_s=5.0), {}, ApplyOptions())
    assert cmd is None and {k for k, _ in losses} == {f"analysis.loss.no_{k}" for k in ("tempo", "key", "chords", "melody")}
    h.execute(RemoveAnalysis(it.id))
    assert doc.extensions.analysis == ()


# ---------------------------------------------------------------- 교환 파일
def test_exchange_roundtrip_and_refusal(tmp_path, song):
    r, p = song[1], tmp_path / "a.json"
    ed = {"bpm": "99.50", "key": "G major"}
    write_exchange(p, r.model_copy(update={"source_name": "/home/me/secret/song.wav"}), ed)
    got, losses = read_exchange(p)
    assert losses == [] and got.edits == ed and got.source_name == "song.wav"
    assert got.model_copy(update={"edits": {}, "source_name": r.source_name}) == r
    d = json.loads(p.read_text(encoding="utf-8"))
    # 모르는 필드는 버린 것을 알린다
    d["lyrics"] = [{"text": "라"}]
    for c in d["chords"][:3]:
        c["phoneme"] = "a"
    p.write_text(json.dumps(d), encoding="utf-8")
    got, losses = read_exchange(p)
    assert got.chords == r.chords and dict((v["field"], v["count"]) for _, v in losses) == {"lyrics": 1, "chords.phoneme": 3}
    for change, code in ((dict(format="sonatlas"), "unknown_format"), (dict(version=2), "unknown_version"), (dict(end_s="x"), "bad_field"), (dict(end_s=-1), "bad_field")):
        p.write_text(json.dumps({**d, **change}), encoding="utf-8")
        with pytest.raises(SonariaError) as e:
            read_exchange(p)
        assert e.value.code == f"error.analysis.{code}"
    for raw, code in ((b"\xff\x00", "not_json"), (b"[1]", "unknown_format"), (b'{"notes": []}', "unknown_format")):
        p.write_bytes(raw)
        with pytest.raises(SonariaError) as e:
            read_exchange(p)
        assert e.value.code == f"error.analysis.{code}"
