"""S2-04 엔진 통합, S2-07 다중 트랙. 기준: docs/STEP_2_TEST_PLAN.md 2장·5장."""
from __future__ import annotations

import importlib.util
import os
import random
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from .s2util import BEAT, ROOT, SR, build_dir, db, pulses, real_instruments, record, synth_instruments


def _rss_mb() -> float:
    sys.path.insert(0, str(ROOT / "tools"))
    from bench_step1 import current_rss_mb

    return current_rss_mb()


def _threads() -> int | None:
    t = Path("/proc/self/task")
    return len(os.listdir(t)) if t.is_dir() else None


# ---------------------------------------------------------------- S2-04a
def test_s2_04a_modules_same_source(native):
    d = build_dir()
    f = next((p for p in d.iterdir() if p.name.startswith("sonaria_poc.") and p.suffix in (".so", ".pyd")), None)
    poc_info = None
    if f is not None:
        spec = importlib.util.spec_from_file_location("sonaria_poc", f)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        poc_info = m.build_info()
    nat = native.build_info()
    ok = poc_info is not None and poc_info["source_hash"] == nat["source_hash"] and nat["module"] == "sonaria_native" \
        and poc_info["module"] == "sonaria_poc"
    record("S2-04a", "PASS" if ok else "FAIL", {"sonaria_native": nat, "sonaria_poc": poc_info,
                                                "criterion": "두 모듈의 build_info()가 같은 소스 해시"})
    assert ok


# ---------------------------------------------------------------- S2-04b
def test_s2_04b_lifecycle_100(native):
    inst = synth_instruments()
    t0, r0 = _threads(), _rss_mb()
    rss = []
    for i in range(100):
        e = native.Engine(48000.0, 4096, 960)
        a = e.add_track("p", "testpulse")
        b = e.add_track("f", "fluidsynth", inst["sf2"], 0, 0, 64, False, "standard")
        e.set_events([(0, a, "on", 0, 60, 100), (0, b, "on", 0, 69, 100), (480, a, "off", 0, 60, 0), (480, b, "off", 0, 69, 0)])
        if i % 2:
            e.set_worker_threads(2)
        e.open_device(-1, 48000.0, 256, True)
        e.start_device()
        e.play()
        time.sleep(0.03)
        e.stop()
        assert e.shutdown(2000)
        if i in (9, 49, 99):
            rss.append(round(_rss_mb(), 1))
    time.sleep(0.2)
    t1, r1 = _threads(), _rss_mb()
    grow = r1 - r0
    threads_ok = t0 is None or t1 == t0
    ok = threads_ok and grow <= 30.0
    record("S2-04b", "PASS" if ok else "FAIL", {"cycles": 100, "threads_before": t0, "threads_after": t1,
                                                "rss_before_mb": round(r0, 1), "rss_after_mb": round(r1, 1),
                                                "rss_increase_mb": round(grow, 1), "rss_checkpoints_mb": rss,
                                                "thread_count_method": "/proc/self/task" if t0 is not None else "측정 불가(Linux 전용)",
                                                "criterion": "충돌 0, 스레드 수 복귀, RSS 증가 ≤ 30 MB"})
    assert ok


# ---------------------------------------------------------------- S2-04c / S2-04d
def _reference_events(doc, track_index):
    """기준 변환(compile과 독립적으로 단순하게 다시 쓴 것): (tick, track, on/off, 0, pitch, vel)."""
    tm = doc.tempo_map
    out = []
    for c in doc.clips.values():
        if c.track_id not in track_index:
            continue
        for nid in doc.notes_by_clip.get(c.id, ()):
            n = doc.notes[nid]
            s = c.start_tick + n.start_tick
            ln, vel = n.length_tick, n.velocity
            e = doc.expressions.get(nid)
            if e is not None:
                vel = e.velocity or vel
                ln = max(1, int(round(ln * e.length_scale)))
                if e.timing_offset_ms:
                    s = max(0, tm.seconds_to_tick(tm.tick_to_seconds(s) + e.timing_offset_ms / 1000.0))
            end = min(s + ln, c.start_tick + c.length_tick)
            if s < c.start_tick + c.length_tick and end > s:
                out += [(s, track_index[c.track_id], "on", 0, n.pitch, vel), (end, track_index[c.track_id], "off", 0, n.pitch, 0)]
    return sorted(out)


def _engine_note_events(svc):
    return sorted(e for e in svc.engine.events() if e[2] in ("on", "off") and e[1] != svc._click and True)


def test_s2_04c_d_snapshot_and_edits(native):
    from sonaria.audio.service import AudioEngineService
    from sonaria.commands.base import CommandHistory
    from sonaria.commands.edits import (AddClip, AddNotes, DeleteClip, DeleteNotes, DeleteTrack, MoveNotes, ResizeNotes,
                                        SetTiming)
    from sonaria.model.entities import Clip, Note, new_id
    from sonaria.model.factory import large_project, sample_project
    from sonaria.model.timebase import TempoPoint

    def norm(evs):
        return sorted((int(a), int(b), c, int(d), int(e), int(f)) for a, b, c, d, e, f, *_ in evs)

    res_c = {}
    for name, doc in (("sample", sample_project()), ("10k", large_project(10_000, 8))):
        svc = AudioEngineService(native, default_spec=__import__("sonaria.audio.compile", fromlist=["BackendSpec"]).BackendSpec("testpulse"),
                                 search_dirs=[], worker_threads=1)
        # 예제의 VSCO·FluidR3 악기 대신 testpulse로 바꿔 음원 없이 비교한다(변환 규칙만 본다)
        from sonaria.model.entities import Instrument

        for iid, inst in list(doc.instruments.items()):
            doc.instruments[iid] = Instrument(id=iid, name=inst.name, engine="testpulse")
        svc.load_project(doc.snapshot(), None).result()
        got = norm(e for e in svc.engine.events() if e[1] != svc._click)
        want = norm(_reference_events(doc, svc.track_index))
        res_c[name] = {"events": len(got), "mismatch": 0 if got == want else sum(1 for a, b in zip(got, want) if a != b) + abs(len(got) - len(want))}
        svc.shutdown()
    ok_c = all(v["mismatch"] == 0 for v in res_c.values())
    record("S2-04c", "PASS" if ok_c else "FAIL", {"results": res_c, "criterion": "엔진 이벤트 = 파이썬 기준 변환(불일치 0)"})

    # S2-04d: 명령 종류마다 적용·실행 취소·다시 실행 뒤 엔진 이벤트 = 기준 변환
    from sonaria.model.entities import Instrument

    doc = sample_project()
    for iid, inst in list(doc.instruments.items()):
        doc.instruments[iid] = Instrument(id=iid, name=inst.name, engine="testpulse")
    svc = AudioEngineService(native, search_dirs=[], worker_threads=1)
    svc.load_project(doc.snapshot(), None).result()
    h = CommandHistory(doc)
    t0 = doc.track_order[0]
    c0 = doc.clips_in_track(t0)[0]
    n_ids = sorted(doc.notes_by_clip[c0.id])
    new_clip = Clip(id=new_id(), track_id=t0, name="새 클립", start_tick=3840 * 9, length_tick=3840)
    cmds = {
        "add_notes": AddNotes([Note(id=new_id(), clip_id=c0.id, pitch=80, start_tick=960, length_tick=480, velocity=90)]),
        "delete_notes": DeleteNotes(n_ids[:3]),
        "move_notes": MoveNotes(n_ids[3:6], 240, 2),
        "resize_notes": ResizeNotes(n_ids[6:9], delta_tick=-120),
        "add_clip": AddClip(new_clip),
        # 예제의 플루트 트랙에는 보호된 음표가 있어 삭제 명령이 거부된다(STEP 1 규칙). 피아노·하프로 시험한다.
        "delete_clip": DeleteClip(doc.clips_in_track(doc.track_order[2])[0].id),
        "delete_track": DeleteTrack(doc.track_order[0]),
        "set_timing_tempo": SetTiming(doc.timing.model_copy(update={"tempo": (TempoPoint(tick=0, bpm=101.0),)})),
    }
    res_d = {}
    for name, cmd in cmds.items():
        steps = {}
        for step, fn in (("apply", lambda: h.execute(cmd)), ("undo", h.undo), ("redo", h.redo), ("undo2", h.undo)):
            changes = []
            doc.listeners.append(changes.append)
            fn()
            doc.listeners.remove(changes.append)
            cs = None
            if changes:
                from sonaria.model.document import ChangeSet

                cs = ChangeSet()
                for c in changes:
                    cs.merge(c)
            clip_notes = None
            if cs is not None and not (cs.timing or cs.tracks or cs.other):
                dirty = set(cs.clips) | {doc.notes[n].clip_id for n in cs.notes if n in doc.notes}
                clip_notes = {cid: list(doc.notes_by_clip.get(cid, ())) for cid in dirty}
            f = svc.update(doc.snapshot(), cs, clip_notes)
            if f is not None:
                f.result()
            svc._ctl.submit(lambda: None).result()
            got = norm(e for e in svc.engine.events() if e[1] != svc._click)
            want = norm(_reference_events(doc, svc.track_index))
            tempo_ok = [tuple(x) for x in svc._tempo_cache] == [(p.tick, p.bpm) for p in doc.timing.tempo]
            steps[step] = got == want and tempo_ok
        res_d[name] = steps
    svc.shutdown()
    ok_d = all(all(v.values()) for v in res_d.values())
    record("S2-04d", "PASS" if ok_d else "FAIL", {"results": res_d,
                                                  "criterion": "명령마다 적용·취소·다시 실행 뒤 엔진 이벤트 = 기준 변환(불일치 0)"})
    assert ok_c and ok_d, (res_c, res_d)


# ---------------------------------------------------------------- S2-04f
def test_s2_04f_commands_not_blocked(native):
    from sonaria.audio.compile import EventArrays

    e = native.Engine(48000.0, 4096, 960)
    ids = [e.add_track(f"t{i}", "testpulse") for i in range(8)]
    rng = random.Random(1)
    n = 100_000
    ticks = np.array([rng.randrange(0, 3840 * 500) for _ in range(n)], dtype=np.int64)
    ev = EventArrays(np.concatenate([ticks, ticks + 200]), np.array([ids[i % 8] for i in range(n)] * 2, dtype=np.int32),
                     np.array([3] * n + [0] * n, dtype=np.int8), np.zeros(2 * n, np.uint8),
                     np.array([48 + i % 36 for i in range(n)] * 2, np.uint8), np.array([90] * n + [0] * n, np.uint8))
    e.open_device(-1, 48000.0, 256, True)
    e.start_device()
    stop = threading.Event()
    compile_s = []

    def heavy():
        while not stop.is_set():
            t = time.perf_counter()
            e.set_events_arrays(*ev.cols())
            compile_s.append(time.perf_counter() - t)

    th = threading.Thread(target=heavy)
    th.start()
    time.sleep(0.05)
    calls = {"play": [], "stop": [], "seek": [], "live_note": [], "gain": [], "pan": [], "mute": []}
    end = time.monotonic() + 4.0
    k = 0
    while time.monotonic() < end:
        for name, fn in (("play", e.play), ("stop", e.stop), ("seek", lambda: e.seek_tick(k * 37 % 50000)),
                         ("live_note", lambda: e.live_note(ids[0], 60, 100, k % 2 == 0, 0)),
                         ("gain", lambda: e.set_track_gain_db(ids[1], -3.0)), ("pan", lambda: e.set_track_pan(ids[2], 0.2)),
                         ("mute", lambda: e.set_track_mute(ids[3], k % 2 == 1))):
            t = time.perf_counter()
            fn()
            calls[name].append((time.perf_counter() - t) * 1000)
        k += 1
        time.sleep(0.002)
    stop.set()
    th.join()
    e.shutdown()
    p99 = {k: round(float(np.percentile(v, 99)), 3) for k, v in calls.items()}
    ok = all(v <= 5.0 for v in p99.values()) and len(compile_s) >= 2
    record("S2-04f", "PASS" if ok else "FAIL", {"p99_ms": p99, "calls_each": len(calls["play"]),
                                                "compile_publish_s": [round(x, 3) for x in compile_s[:10]],
                                                "criterion": "100,000음표 컴파일·게시 중 명령 호출 p99 ≤ 5 ms"})
    assert ok, p99


# ---------------------------------------------------------------- S2-04g
def test_s2_04g_project_switch_while_playing(native):
    from sonaria.audio.service import AudioEngineService, DeviceSettings
    from sonaria.model.entities import Instrument
    from sonaria.model.factory import large_project, sample_project

    def prep(doc):
        for iid, inst in list(doc.instruments.items()):
            doc.instruments[iid] = Instrument(id=iid, name=inst.name, engine="testpulse")
        return doc

    from sonaria.audio.compile import BackendSpec

    svc = AudioEngineService(native, default_spec=BackendSpec("testpulse"), search_dirs=[], worker_threads=2)
    svc.open_device(DeviceSettings(device_name="null")).result()
    docs = [prep(sample_project()), prep(large_project(2000, 4))]
    bad = []
    for k in range(20):
        doc = docs[k % 2]
        svc.load_project(doc.snapshot(), None).result()
        svc.play()
        time.sleep(0.15)
        names = sorted(t["name"] for t in svc.engine.tracks() if t["name"] != "click")
        want = sorted(doc.tracks[t].name for t in doc.track_order)
        if names != want:
            bad.append((k, names, want))
    svc.pause()
    svc.close_project().result()
    time.sleep(0.2)
    st = svc.engine.stats()
    svc.shutdown()
    ok = not bad and st["held_notes"] == 0
    record("S2-04g", "PASS" if ok else "FAIL", {"switches": 20, "mismatch": bad[:3], "held_notes_end": st["held_notes"],
                                                "criterion": "전환 20회 충돌 0, 엔진 트랙 = 새 프로젝트, 이전 프로젝트 남은 음 0"})
    assert ok, (bad, st)


# ---------------------------------------------------------------- S2-07a
def test_s2_07a_track_state_isolation(native):
    inst = synth_instruments()
    res = {}
    for kind, path in (("fluidsynth", inst["sf2"]), ("sfizz", inst["sfz"])):
        def run(with_a: bool):
            e = native.Engine(48000.0, 4096, 960)
            a = e.add_track("a", kind, path, 0, 0, 64, True, "standard")
            b = e.add_track("b", kind, path, 0, 0, 64, True, "standard")
            ev = [(0, b, "on", 0, 69, 100), (1920, b, "off", 0, 69, 0)]
            if with_a:
                ev += [(0, a, "cc", 0, 64, 127), (100, a, "bend", 0, 0, 0, 6000), (200, a, "on", 0, 60, 100),
                       (1800, a, "off", 0, 60, 0)]
            e.set_events(ev)
            e.play()
            m, st = e.render_chunk(SR, 256, [b])
            e.shutdown()
            return st[0]
        x, y = run(False), run(True)
        res[kind] = {"identical": bool(np.array_equal(x, y)), "peak": round(float(np.abs(x).max()), 4)}
    ok = all(v["identical"] for v in res.values())
    record("S2-07a", "PASS" if ok else "FAIL", {"results": res, "criterion": "A에 벤드·CC64를 보내도 B 출력 비트 동일"})
    assert ok, res


# ---------------------------------------------------------------- S2-07b
def test_s2_07b_gain_pan_mute_solo(native):
    from sonaria.audio.compile import mix_states
    from sonaria.model.document import new_document
    from sonaria.model.entities import ChannelStrip, Track, new_id

    amp = 0.5
    sine = (amp * np.sin(2 * np.pi * 1000 * np.arange(SR) / SR)).astype(np.float32)
    res = {}

    def clip_engine(gain_db=0.0, pan=0.0, mute=False):
        e = native.Engine(48000.0, 4096, 960)
        t = e.add_track("a", "audio")
        e.load_audio_buffer(1, sine)
        e.set_audio_regions([(t, 0, SR, 0, 0.0, 1)])
        e.set_track_gain_db(t, gain_db)
        e.set_track_pan(t, pan)
        e.set_track_mute(t, mute)
        e.play()
        e.render(256, 256)  # 램프가 끝나도록 한 블록 버림
        x = e.render(SR // 2, 256)
        e.shutdown()
        return x

    for g in (-6.0, -12.0, 3.0):
        x = clip_engine(g)
        got = db(float(np.abs(x[:, 0]).max())) - db(amp)
        res[f"gain_{g}"] = round(got, 3)
    pans = {}
    for p in (-1.0, 0.0, 1.0):
        x = clip_engine(0.0, p)
        pans[p] = (round(float(np.abs(x[:, 0]).max()), 4), round(float(np.abs(x[:, 1]).max()), 4))
    res["pan"] = {str(k): v for k, v in pans.items()}
    mute = float(np.abs(clip_engine(0.0, 0.0, True)).max())
    res["mute_peak"] = mute
    # 솔로 진리표(compile.mix_states)
    doc = new_document("솔로")
    tids = []
    for i in range(4):
        t = Track(id=new_id(), name=f"t{i}")
        doc.insert_track(t, i)
        tids.append(t.id)
    table = []
    ok_solo = True
    for solo_set, mute_set in (((), ()), ((0,), ()), ((0, 2), ()), ((), (1,)), ((0,), (0,)), ((1,), (3,))):
        doc.mix = {t: ChannelStrip(track_id=t, solo=i in solo_set, mute=i in mute_set) for i, t in enumerate(tids)}
        st = mix_states(doc)
        eff = [st[t].mute for t in tids]
        want = [(i in mute_set) or (bool(solo_set) and i not in solo_set) for i in range(4)]
        table.append({"solo": solo_set, "mute": mute_set, "effective_mute": eff, "ok": eff == want})
        ok_solo &= eff == want
    res["solo_table"] = table
    # 램프: 렌더 중 게인을 -0 → -20 dB로 바꾼 블록의 인접 샘플 차 vs 즉시 바꾼 경우의 계단
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("a", "audio")
    dc = np.full(SR, 0.5, dtype=np.float32)
    e.load_audio_buffer(1, dc)
    e.set_audio_regions([(t, 0, SR, 0, 0.0, 1)])
    e.play()
    a = e.render(1024, 256)
    e.set_track_gain_db(t, -20.0)
    b = e.render(1024, 256)
    e.shutdown()
    y = np.concatenate([a, b])[:, 0]
    max_step = float(np.abs(np.diff(y)).max())
    instant_step = 0.5 - 0.5 * 10 ** (-20 / 20)
    res["ramp_max_adjacent_diff"] = round(max_step, 5)
    res["instant_step"] = round(instant_step, 5)
    ok = (all(abs(res[f"gain_{g}"] - g) <= 0.1 for g in (-6.0, -12.0, 3.0))
          and pans[-1.0][1] == 0.0 and pans[1.0][0] == 0.0 and abs(pans[0.0][0] - pans[0.0][1]) < 1e-6
          and abs(pans[-1.0][0] - amp) < 1e-3 and mute == 0.0 and ok_solo and max_step < instant_step)
    record("S2-07b", "PASS" if ok else "FAIL", {"results": res, "pan_law": "왼쪽 = g·min(1, 1-p), 오른쪽 = g·min(1, 1+p)",
                                                "criterion": "게인 ±0.1 dB, 팬 규칙 일치, 뮤트 0, 솔로 진리표 일치, 램프가 계단보다 작음"})
    assert ok, res


# ---------------------------------------------------------------- S2-07c
def test_s2_07c_meters(native):
    amp = 10 ** (-6 / 20)
    sine = (amp * np.sin(2 * np.pi * 1000 * np.arange(SR) / SR)).astype(np.float32)
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("a", "audio")
    e.load_audio_buffer(1, sine)
    e.set_audio_regions([(t, 0, SR, 0, 0.0, 1)])
    e.play()
    e.meters()
    e.render(SR // 2, 256)
    m = e.meters()
    tl, tr = (db(v) for v in m["tracks"][t])
    ml, mr = (db(v) for v in m["master"])
    e.render(SR, 256)
    e.meters()
    e.render(4800, 256)
    q = e.meters()
    e.shutdown()
    quiet = db(max(q["master"]))
    ok = all(abs(v + 6.0) <= 0.1 for v in (tl, tr, ml, mr)) and quiet < -60
    record("S2-07c", "PASS" if ok else "FAIL", {"track_db": [round(tl, 3), round(tr, 3)], "master_db": [round(ml, 3), round(mr, 3)],
                                                "after_silence_db": round(quiet, 1),
                                                "criterion": "-6 dBFS 사인에서 트랙·마스터 미터 -6.0 ± 0.1 dB, 소리가 끝나면 -60 dB 아래"})
    assert ok


# ---------------------------------------------------------------- S2-07d
def test_s2_07d_audio_clip(native, tmp_path):
    import soundfile as sf

    from sonaria.audio.render import RenderSettings, render_project
    from sonaria.model.document import new_document
    from sonaria.model.entities import Asset, Clip, Track, new_id
    from sonaria.core.fsutil import sha256_file

    frames = SR
    src = np.stack([np.arange(1, frames + 1) / 65536.0, -np.arange(1, frames + 1) / 65536.0], axis=1).astype(np.float32)
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("a", "audio")
    e.load_audio_buffer(7, src)
    e.set_audio_regions([(t, 960, frames, 0, 0.0, 7)])
    e.play()
    x = e.render(3 * BEAT, 333)
    want = np.zeros_like(x)
    want[BEAT:BEAT + frames] = src[: 3 * BEAT - BEAT]
    start_exact = bool(np.array_equal(x, want))
    e.stop()
    e.seek_tick(1440)
    e.play()
    s2 = e.render(100, 64)
    seek_exact = bool(np.array_equal(s2, src[12000:12100]))
    e.stop()
    e.seek_tick(0)
    e.set_loop_ticks(0, 1920, True)
    e.play()
    lp = e.render(2 * SR, 500)
    loop_ok = bool(np.array_equal(lp[SR - 1], src[BEAT - 1]) and not lp[SR].any() and np.array_equal(lp[SR + BEAT], src[0]))
    e.shutdown()
    # 제품 경로: 프로젝트의 오디오 트랙·클립·자산 → 내보내기(float WAV) = 원본
    proj = tmp_path / "proj"
    (proj / "assets").mkdir(parents=True)
    wav = proj / "assets" / "clip.wav"
    sf.write(str(wav), src, SR, subtype="FLOAT")
    doc = new_document("오디오 클립")
    tr = Track(id=new_id(), name="오디오", kind="audio", category="source_audio")
    doc.insert_track(tr, 0)
    aid = new_id()
    doc.assets[aid] = Asset(id=aid, path="assets/clip.wav", kind="audio", sha256=sha256_file(wav), size=wav.stat().st_size)
    doc.put_clip(Clip(id=new_id(), track_id=tr.id, start_tick=960 * 2, length_tick=1920, asset_id=aid))
    out = tmp_path / "out.wav"
    r = render_project(native, doc.snapshot(), proj, RenderSettings(path=out, format="wav", bit_depth=32, tail_max_s=0.5,
                                                                    range="project"), search_dirs=[])
    y, _ = sf.read(str(out), dtype="float32") if out.is_file() else (np.zeros((0, 2)), 0)
    off = 2 * BEAT
    product_exact = bool(r.status == "done" and np.array_equal(y[off:off + frames], src) and not y[:off].any())
    ok = start_exact and seek_exact and loop_ok and product_exact
    record("S2-07d", "PASS" if ok else "FAIL", {"start_exact": start_exact, "seek_exact": seek_exact, "loop_cut_exact": loop_ok,
                                                "product_render_exact": product_exact, "render_status": r.status,
                                                "criterion": "시작·탐색 위치 ±0, 반복 경계 잘림, 0 dB 출력 = 원본(비트 동일)"})
    assert ok


# ---------------------------------------------------------------- S2-07e
def test_s2_07e_deterministic_mix(native):
    inst = {**synth_instruments(), **real_instruments()}
    patches = []
    if "fluidr3" in inst:
        patches += [("fluidsynth", inst["fluidr3"], p) for p in (0, 40, 48, 73, 10)]
    if "vsco_harp" in inst and "sfizz" in native.available_backends():
        patches += [("sfizz", inst["vsco_harp"], 0)]
    if "vsco_flute" in inst and "sfizz" in native.available_backends():
        patches += [("sfizz", inst["vsco_flute"], 0)]
    real = bool(patches)
    if not patches:
        patches = [("fluidsynth", inst["sf2"], 0), ("sfizz", inst["sfz"], 0)]

    def run(threads):
        e = native.Engine(48000.0, 4096, 960)
        ids = [e.add_track(f"t{i}", *patches[i % len(patches)][:2], 0, patches[i % len(patches)][2], 128, True, "standard")
               for i in range(32)]
        ev = []
        for t in ids:
            for b in range(16):
                for k in (0, 4, 7):
                    key = 48 + (t * 5 + b * 2 + k) % 36
                    ev += [(b * 960 + t * 3, t, "on", 0, key, 60 + (b * 7 + t) % 60), (b * 960 + 1700, t, "off", 0, key, 0)]
        e.set_events(ev)
        for t in ids:
            e.set_track_pan(t, -1.0 + (t % 9) * 0.25)
        e.set_worker_threads(threads)
        e.play()
        x = e.render(SR * 6, 256)
        e.shutdown()
        return x

    outs = {n: run(n) for n in (1, 2, 4)}
    same = {f"{a}_vs_1": bool(np.array_equal(outs[a], outs[1])) for a in (2, 4)}
    ok = all(same.values()) and float(np.abs(outs[1]).max()) > 0
    record("S2-07e", "PASS" if ok else "FAIL", {"identical": same, "tracks": 32, "real_instruments": real,
                                                "patches": [(k, Path(p).name, pr) for k, p, pr in patches],
                                                "criterion": "32트랙, 처리 스레드 1·2·4 오프라인 출력 비트 동일"})
    assert ok, same


# ---------------------------------------------------------------- S2-07f (C++ 시험 결과)
def test_s2_07f_deadline_policy():
    exe = build_dir() / ("test_step2_engine.exe" if os.name == "nt" else "test_step2_engine")
    p = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
    out = p.stdout
    m1 = re.search(r"deadline: rt=\d misses=(\d+) dropped=(\d+) worst=([\d.]+) ms worst_late_block=([\d.]+) ms audio_thread_slow=(\d+)", out)
    m2 = re.search(r"stuck workers: rt=\d worst callback ([\d.]+) ms, worst_late_block=([\d.]+) ms, misses=(\d+), shutdown clean=(\d) in (\d+) ms", out)
    res = {"returncode": p.returncode, "summary": out.strip().splitlines()[-1] if out.strip() else "",
           "audio_thread_realtime_priority": [ln.split("rt=")[1][:1] == "1" for ln in out.splitlines() if "rt=" in ln]}
    budget = 256 / 48000 * 1000
    if m1:
        res["injected_50ms_x20"] = {"worker_deadline_misses": int(m1.group(1)), "track_blocks_dropped": int(m1.group(2)),
                                    "worst_callback_all_blocks_ms": float(m1.group(3)),
                                    "worst_callback_late_blocks_ms": float(m1.group(4)),
                                    "callbacks_over_40ms": int(m1.group(5)), "budget_ms": round(budget, 2)}
    if m2:
        res["stuck_worker_3s"] = {"worst_callback_all_blocks_ms": float(m2.group(1)),
                                  "worst_callback_late_blocks_ms": float(m2.group(2)), "misses": int(m2.group(3)),
                                  "shutdown_clean": m2.group(4) == "1", "shutdown_ms": int(m2.group(5))}
    ok = (p.returncode == 0 and m1 is not None and m2 is not None and int(m1.group(1)) >= 20 and int(m1.group(5)) == 0
          and float(m1.group(4)) <= budget and float(m2.group(2)) <= budget and int(m2.group(5)) < 1000)
    record("S2-07f", "PASS" if ok else "FAIL", {"results": res, "method": "C++ test_step2_engine 13·14번(실시간처럼 블록 길이마다 처리, "
                                                                        "느린 트랙이 작업 스레드에 걸리도록 오디오 스레드 렌더 끔). "
                                                                        "판정은 마감 초과가 생긴 블록의 콜백 시간(계획의 기준), 전체 블록 최대는 참고",
                                                "criterion": "멈춤·충돌 0, 늦은 트랙만 빠지고 콜백은 예산 안, 정상화 뒤 남은 음 0, 응답 없는 작업 스레드가 있어도 종료 1초 안"})
    assert ok, res


def test_light_sync_span_cache_random_edits(native):
    """S2-11h 조사 뒤 넣은 음표별 span 캐시(재생 중 편집 때 바뀐 음표만 다시 계산)가 전체 변환과 같은 이벤트를 내는지 본다.
    음표 이동·길이·추가·삭제, 연주 표현 바꾸기·지우기, 클립 옮기기, 실행 취소·다시 실행을 무작위로 섞는다.
    판정 기록은 S2-04d가 하고, 이 시험은 회귀 방지용이다."""
    from sonaria.audio.compile import BackendSpec
    from sonaria.audio.service import AudioEngineService
    from sonaria.commands.base import Command, CommandHistory
    from sonaria.commands.edits import AddNotes, DeleteNotes, MoveNotes, ResizeNotes, SetExpression
    from sonaria.model.document import ChangeSet
    from sonaria.model.entities import Note, NoteExpression, new_id
    from sonaria.model.factory import large_project

    class ShiftClip(Command):  # 시험용: 클립 시작 위치만 옮긴다
        def __init__(self, cid, dt):
            self.cid, self.dt = cid, dt

        def run(self, doc, tx):
            c = doc.clips[self.cid]
            tx.put_clip(c.model_copy(update={"start_tick": max(0, c.start_tick + self.dt)}))

    def norm(evs):
        return sorted((int(a), int(b), c, int(d), int(e), int(f)) for a, b, c, d, e, f, *_ in evs)

    rng = random.Random(11)
    doc = large_project(3000, 4)
    svc = AudioEngineService(native, default_spec=BackendSpec("testpulse"), search_dirs=[], worker_threads=1)
    svc.load_project(doc.snapshot(), None).result()
    h = CommandHistory(doc)
    mismatches, light = [], 0
    for step in range(80):
        ids = list(doc.notes)
        kind = rng.choice(["move", "resize", "add", "delete", "expr", "expr_clear", "clip", "undo", "redo"])
        changes = []
        doc.listeners.append(changes.append)
        try:
            if kind == "move":
                h.execute(MoveNotes(rng.sample(ids, 3), rng.choice([-240, 120, 480]), rng.choice([-2, 0, 3])))
            elif kind == "resize":
                h.execute(ResizeNotes(rng.sample(ids, 2), delta_tick=rng.choice([-60, 240])))
            elif kind == "add":
                cid = rng.choice(list(doc.clips))
                h.execute(AddNotes([Note(id=new_id(), clip_id=cid, pitch=rng.randrange(40, 90), start_tick=rng.randrange(0, 20000),
                                         length_tick=rng.choice([120, 480]), velocity=rng.randrange(20, 120))]))
            elif kind == "delete":
                h.execute(DeleteNotes(rng.sample(ids, 2)))
            elif kind == "expr":
                nid = rng.choice(ids)
                h.execute(SetExpression(nid, NoteExpression(note_id=nid, timing_offset_ms=rng.uniform(0, 30),
                                                            length_scale=rng.choice([0.5, 1.5]), velocity=rng.choice([None, 33]))))
            elif kind == "expr_clear" and doc.expressions:
                h.execute(SetExpression(rng.choice(list(doc.expressions)), None))
            elif kind == "clip":
                h.execute(ShiftClip(rng.choice(list(doc.clips)), rng.choice([-960, 1920])))
            elif kind == "undo":
                h.undo()
            elif kind == "redo":
                h.redo()
        finally:
            doc.listeners.remove(changes.append)
        if not changes:
            continue
        cs = ChangeSet()
        for c in changes:
            cs.merge(c)
        clip_notes = None
        if not (cs.timing or cs.tracks or cs.other):
            dirty = set(cs.clips) | {doc.notes[n].clip_id for n in cs.notes if n in doc.notes}
            clip_notes = {cid: list(doc.notes_by_clip.get(cid, ())) for cid in dirty}
        n_light = sum(1 for k, _ in svc.heavy_calls if k == "sync_light")
        f = svc.update(doc.snapshot(), cs, clip_notes)
        if f is not None:
            f.result()
        svc._ctl.submit(lambda: None).result()
        light += sum(1 for k, _ in svc.heavy_calls if k == "sync_light") - n_light
        got = norm(e for e in svc.engine.events() if e[1] != svc._click)
        want = norm(_reference_events(doc, svc.track_index))
        if got != want:
            mismatches.append((step, kind))
    svc.shutdown()
    assert not mismatches, mismatches
    assert light >= 20, light  # 대부분 가벼운 동기화(캐시) 경로를 지났는지
