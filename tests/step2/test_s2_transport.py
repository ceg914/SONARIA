"""S2-06 트랜스포트·스케줄러. 기준: docs/STEP_2_TEST_PLAN.md 4장.

위치 확인은 testpulse(임펄스, 지연 0)로 샘플 단위로 한다. 실제 음원(FluidSynth·sfizz·liquidsfz)은 남은 음·중복 음 행렬에서 쓴다.
"""
from __future__ import annotations

import random
import subprocess

import numpy as np
import pytest

from .s2util import BEAT, SR, build_dir, db, pulses, onsets, real_instruments, record, synth_instruments, tail_peak_db

QUIET_DB = -90.0


def engine(native, tracks=("testpulse",), threads=1):
    e = native.Engine(48000.0, 4096, 960)
    ids = [e.add_track(f"t{i}", k, p, 0, 0, 256, True, "standard") if isinstance(k, str) else None
           for i, (k, p) in enumerate((t if isinstance(t, tuple) else (t, "")) for t in tracks)]
    if threads > 1:
        e.set_worker_threads(threads)
    return e, ids


def held(e, t) -> int:
    return [x for x in e.tracks() if x["id"] == t][0]["active_voices"]


# ---------------------------------------------------------------- S2-06a
def test_s2_06a_pause_stop(native):
    ev_ticks = [i * 480 for i in range(16)]

    def setup():
        e, (t,) = engine(native)
        e.set_events([(k, t, "on", 0, 60 + i % 5, 100) for i, k in enumerate(ev_ticks)]
                     + [(k + 300, t, "off", 0, 60 + i % 5, 0) for i, k in enumerate(ev_ticks)])
        return e, t

    e, t = setup()
    e.play()
    ref = e.render(8 * BEAT, 256)
    e.shutdown()
    e, t = setup()
    e.play()
    a = e.render(int(1.3 * BEAT), 256)
    e.stop()  # 일시정지
    paused = e.render(SR // 2, 256)
    held_after_pause = held(e, t)
    pos_after_pause = int(e.position)
    e.play()
    b = e.render(8 * BEAT - a.shape[0], 256)
    e.shutdown()
    joined = np.concatenate([a, b])
    same = pulses(joined) == pulses(ref)
    silent_pause = float(np.abs(paused).max()) == 0.0
    # 정지 = 재생을 시작한 위치로(서비스 동작)
    from sonaria.audio.service import AudioEngineService
    from sonaria.model.factory import sample_project

    svc = AudioEngineService(native, default_spec=None, search_dirs=[], worker_threads=1)
    svc.load_project(sample_project().snapshot(), None).result()
    svc.seek_tick(1920)
    svc.engine.render(256, 256)
    svc.play()
    svc.engine.render(SR // 2, 256)
    svc.stop()
    svc.engine.render(256, 256)
    back = svc.position_tick()
    svc.shutdown()
    res = {"pause_resume_identical": same, "pause_output_silent": silent_pause, "held_after_pause": held_after_pause,
           "position_kept_at_pause": pos_after_pause, "expected_pause_position": int(1.3 * BEAT),
           "stop_returns_to_start_tick": back == 1920, "stop_position_tick": back}
    ok = same and silent_pause and held_after_pause == 0 and pos_after_pause == int(1.3 * BEAT) and back == 1920
    record("S2-06a", "PASS" if ok else "FAIL", {"results": res,
                                                "criterion": "일시정지 뒤 이어서 재생한 출력 = 끊지 않은 출력(차 0샘플), 정지 = 시작 위치로, 보유 음 0"})
    assert ok, res


# ---------------------------------------------------------------- S2-06b
def test_s2_06b_seek(native):
    rng = random.Random(6)
    tempo = [(0, 120.0), (3840 * 2, 97.5), (3840 * 5, 141.25), (3840 * 9, 72.0)]
    fails = []
    for k in range(50):
        target = rng.randrange(0, 3840 * 12)
        note = target + rng.randrange(0, 960)
        e, (t,) = engine(native)
        e.set_tempo_map(tempo)
        e.set_events([(note, t, "on", 0, 64, 100), (note + 120, t, "off", 0, 64, 0)])
        e.play()
        e.render(rng.randrange(64, 4096), 256)
        e.seek_tick(target)
        x = e.render(SR, 256)
        want = int(e.tick_to_sample(note)) - int(e.tick_to_sample(target))
        got = pulses(x)
        if got[:1] != [want]:
            fails.append({"target": target, "note": note, "want": want, "got": got[:3]})
        e.shutdown()
    # FluidSynth(합성 사인 SF2): 시작 위치 오차 ≤ 63샘플
    inst = synth_instruments()
    fl = []
    for k in range(10):
        target = rng.randrange(0, 3840 * 8)
        note = target + rng.randrange(100, 960)
        e = native.Engine(48000.0, 4096, 960)
        t = e.add_track("f", "fluidsynth", inst["sf2"], 0, 0, 64, True, "standard")
        e.set_tempo_map(tempo)
        e.set_events([(note, t, "on", 0, 69, 110), (note + 480, t, "off", 0, 69, 0)])
        e.play()
        e.render(3000, 256)
        e.seek_tick(target)
        x = e.render(SR, 256)
        want = int(e.tick_to_sample(note)) - int(e.tick_to_sample(target))
        o = onsets(x)
        err = (o[0] - want) if o else None
        fl.append(err)
        e.shutdown()
    fl_ok = all(v is not None and 0 <= v <= 63 for v in fl)
    ok = not fails and fl_ok
    record("S2-06b", "PASS" if ok else "FAIL", {"testpulse_cases": 50, "testpulse_failures": fails,
                                                "fluidsynth_onset_error_samples": fl,
                                                "criterion": "탐색 뒤 첫 음 위치 = tick_to_sample 기준(testpulse ±0, FluidSynth 0~63)"})
    assert ok, (fails, fl)


# ---------------------------------------------------------------- S2-06c
def test_s2_06c_loop(native):
    e, (t,) = engine(native)
    # 반복 [1마디, 3마디): 안쪽 음 4개 + 경계를 넘는 음 1개
    notes = [(3840 + 240, 60), (3840 + 1200, 62), (3840 * 2, 64), (3840 * 2 + 2000, 65)]
    ev = []
    for tick, key in notes:
        ev += [(tick, t, "on", 0, key, 100), (tick + 200, t, "off", 0, key, 0)]
    ev += [(3840 * 3 - 480, t, "on", 0, 70, 100), (3840 * 4, t, "off", 0, 70, 0)]  # 경계(3마디)를 넘음
    e.set_events(ev)
    e.set_loop_ticks(3840, 3840 * 3, True)
    e.seek_tick(3840)
    e.play()
    loop_len = int(e.tick_to_sample(3840 * 3)) - int(e.tick_to_sample(3840))
    x = e.render(loop_len * 20, 300)
    base = [int(e.tick_to_sample(k)) - int(e.tick_to_sample(3840)) for k, _ in notes] + \
           [int(e.tick_to_sample(3840 * 3 - 480)) - int(e.tick_to_sample(3840))]
    want = sorted(p + n * loop_len for n in range(20) for p in base)
    got = pulses(x)
    st = e.stats()
    e.set_loop_ticks(0, 0, False)
    e.render(4800, 256)
    e.stop()
    e.render(4800, 256)
    h = held(e, t)
    e.shutdown()
    ok = got == want and h == 0 and st["releases_sent"] >= 20
    record("S2-06c", "PASS" if ok else "FAIL", {"passes": 20, "pulses_match": got == want, "pulse_count": len(got),
                                                "releases_at_boundary": st["releases_sent"], "held_after": h,
                                                "criterion": "매 회차 위치 일치(±0), 경계를 넘는 음은 경계에서 해제, 끝에 보유 0"})
    assert ok, (len(got), len(want), h, st["releases_sent"])


# ---------------------------------------------------------------- S2-06d
def _peak_hz(seg: np.ndarray) -> float:
    w = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    return float(np.argmax(w) * SR / len(seg))


def test_s2_06d_metronome(native):
    from sonaria.audio import compile as C
    from sonaria.model.document import new_document
    from sonaria.model.entities import Timing
    from sonaria.model.timebase import MeterMap, MeterPoint, TempoPoint

    timing = Timing(tempo=(TempoPoint(tick=0, bpm=120.0), TempoPoint(tick=3840 * 2, bpm=90.0)),
                    meter=(MeterPoint(tick=0, numerator=4, denominator=4), MeterPoint(tick=3840 * 2, numerator=3, denominator=4),
                           MeterPoint(tick=3840 * 2 + 2880 * 2, numerator=6, denominator=8)))
    doc = new_document("메트로놈", timing=timing)
    e = native.Engine(48000.0, 4096, 960)
    click = e.add_track("click", "click")
    e.set_tempo_map([(p.tick, p.bpm) for p in timing.tempo])
    end = 3840 * 2 + 2880 * 2 + 2880 * 2
    ev = C.metronome_events(doc, click, end)
    e.set_events_arrays(*ev.cols())
    e.set_metronome(click, True)
    e.play()
    x = e.render(int(e.tick_to_sample(end)) + SR, 256)
    mm = MeterMap(list(timing.meter))
    want, accents = [], []
    bar = 1
    while mm.bar_start_tick(bar) <= end:
        bs = mm.bar_start_tick(bar)
        p = mm.at(bs)
        for k in range(p.numerator):
            want.append(int(e.tick_to_sample(bs + k * mm.ticks_per_beat(p))))
            accents.append(k == 0)
        bar += 1
    # 렌더 끝 근처(마지막 박의 클릭이 잘리는 곳)는 비교에서 뺀다
    keep = [i for i, w in enumerate(want) if w < x.shape[0] - 600]
    want = [want[i] for i in keep]
    accents = [accents[i] for i in keep]
    got = [o for o in onsets(x) if o < x.shape[0] - 600]
    freqs = [_peak_hz(x[o:o + 512, 0]) for o in got]
    accent_ok = all((f > 1550) == a for f, a in zip(freqs, accents))
    e.shutdown()
    # 내보내기 기본값에는 메트로놈이 없다
    from sonaria.audio.render import RenderSettings

    default_has_click = RenderSettings(path=__import__("pathlib").Path("x.wav")).include_metronome
    ok = got == want and accent_ok and not default_has_click
    record("S2-06d", "PASS" if ok else "FAIL", {"clicks": len(got), "positions_match": got == want, "accent_ok": accent_ok,
                                                "export_default_includes_metronome": default_has_click,
                                                "first_mismatch": next(((a, b) for a, b in zip(got, want) if a != b), None),
                                                "criterion": "템포·박자 변화가 있는 곡에서 클릭 시작 = 박 위치(±0), 강박 음, 내보내기 기본 제외"})
    assert ok


# ---------------------------------------------------------------- S2-06e
def test_s2_06e_count_in(native):
    res = {}
    ok = True
    for bars in (1, 2):
        e = native.Engine(48000.0, 4096, 960)
        click = e.add_track("click", "click")
        t = e.add_track("p", "testpulse")
        e.set_events([(0, t, "on", 0, 60, 100), (480, t, "off", 0, 60, 0)])
        beats = 4 * bars
        e.play(beats, float(BEAT), 4, click)
        m1, st1 = e.render_chunk(BEAT // 2, 256, [click, t])
        negative = int(e.position) < 0
        m2, st2 = e.render_chunk(beats * BEAT + BEAT, 256, [click, t])
        clicks = np.concatenate([st1[0], st2[0]])
        pulse = np.concatenate([st1[1], st2[1]])
        got_c = onsets(clicks)
        got_p = pulses(pulse)
        want_c = [k * BEAT for k in range(beats)]
        r = {"clicks": got_c == want_c, "first_note_at": got_p[:1], "want_first_note": beats * BEAT,
             "position_negative_during_count_in": negative}
        res[f"{bars}bar"] = r
        ok &= got_c == want_c and got_p[:1] == [beats * BEAT] and negative
        e.shutdown()
    record("S2-06e", "PASS" if ok else "FAIL", {"results": res,
                                                "criterion": "카운트인 클릭 위치 ±0, 첫 음 = 카운트인 끝(±0), 카운트인 중 위치 음수"})
    assert ok, res


# ---------------------------------------------------------------- S2-06f
def test_s2_06f_tempo_change_during_play(native):
    e, (t,) = engine(native)
    ticks = [i * 480 for i in range(32)]
    e.set_events([(k, t, "on", 0, 60 + i % 7, 100) for i, k in enumerate(ticks)]
                 + [(k + 240, t, "off", 0, 60 + i % 7, 0) for i, k in enumerate(ticks)])
    e.play()
    a = e.render(4 * BEAT, 256)  # tick 3840(템포 120)
    e.set_tempo_map([(0, 120.0), (5760, 75.0)])
    b = e.render(20 * SR, 256)
    x = np.concatenate([a, b])
    # 바뀐 뒤 위치: tick 3840 이후는 새 맵 기준, 출력 시각 = 4박 + (새 맵 샘플 - 새 맵에서 tick 3840의 샘플)
    new0 = int(e.tick_to_sample(3840))
    want = [int(round(k / 960 * BEAT)) for k in ticks if k < 3840] + \
           [4 * BEAT + int(e.tick_to_sample(k)) - new0 for k in ticks if k >= 3840]
    got = pulses(x)
    st = e.stats()
    h = held(e, t)
    e.shutdown()
    ok = got == want and h == 0 and st["note_ons_sent"] == len(ticks)
    record("S2-06f", "PASS" if ok else "FAIL", {"positions_match": got == want, "note_ons_sent": st["note_ons_sent"],
                                                "expected_note_ons": len(ticks), "held_after": h,
                                                "criterion": "변경 뒤 음 위치가 새 맵 기준, 남은 음 0, 중복 음 0"})
    assert ok, (got[:20], want[:20])


# ---------------------------------------------------------------- S2-06j(엔진 수준 결정적 경우 + 무작위)
def test_s2_06j_edit_during_playback(native):
    from sonaria.audio.compile import EventArrays

    cases = {}
    # (1) 울리는 음 삭제 → 예약 해제로 끝남
    e, (t,) = engine(native)
    e.set_events([(0, t, "on", 0, 60, 100), (1920, t, "off", 0, 60, 0)])
    e.play()
    e.render(12000, 256)
    e.set_events([])
    e.render(SR, 256)
    cases["delete_sounding"] = {"held": held(e, t), "note_offs": e.stats()["note_offs_sent"]}
    e.shutdown()
    # (2) 같은 이벤트로 200번 교체(보정 켜고 끔) → 중복 0
    for ilc in (False, True):
        e, (t,) = engine(native)
        ev = []
        for i in range(24):
            ev += [(i * 480, t, "on", 0, 60 + i % 5, 90), (i * 480 + 400, t, "off", 0, 60 + i % 5, 0)]
        e.set_events(ev)
        if ilc:
            e.set_track_compensation(t, [2400] * 1024, True, -1)
        e.play()
        x = []
        for k in range(200):
            x.append(e.render(271, 271))
            e.set_events(ev)
        x.append(e.render(6 * SR, 256))
        st = e.stats()
        cases[f"identical_swaps_ilc_{ilc}"] = {"note_ons": st["note_ons_sent"], "want": 24, "held": held(e, t),
                                              "pulses": len(pulses(np.concatenate(x)))}
        e.shutdown()
    # (3) 지난 위치에 추가한 음은 울리지 않고, 앞에 추가한 음은 울린다
    e, (t,) = engine(native)
    e.set_events([(0, t, "on", 0, 60, 100), (240, t, "off", 0, 60, 0)])
    e.play()
    a = e.render(BEAT, 256)
    e.set_events([(0, t, "on", 0, 60, 100), (240, t, "off", 0, 60, 0), (480, t, "on", 0, 61, 100), (720, t, "off", 0, 61, 0),
                  (1920, t, "on", 0, 62, 100), (2400, t, "off", 0, 62, 0)])
    b = e.render(3 * BEAT, 256)
    cases["add_past_future"] = {"pulses": pulses(np.concatenate([a, b])), "want": [0, 2 * BEAT], "held": held(e, t)}
    e.shutdown()
    # (4) 무작위 편집 200회(울리는 음 포함, 반복 구간 재생 중) → 마지막에 남은 음 0
    rng = random.Random(42)
    e, (t,) = engine(native)
    notes = {i: (rng.randrange(0, 3840 * 4), rng.randrange(48, 72), rng.randrange(60, 2000)) for i in range(80)}

    def arrays():
        ev = []
        for start, key, ln in notes.values():
            ev += [(start, t, "on", 0, key, 100), (start + ln, t, "off", 0, key, 0)]
        return EventArrays.from_tuples(ev)

    e.set_events_arrays(*arrays().cols())
    e.set_loop_ticks(0, 3840 * 4, True)
    e.play()
    nid = 1000
    for k in range(200):
        e.render(rng.choice([128, 256, 333, 512]), 256)
        op = rng.choice(["add", "del", "move", "resize"])
        if op == "add" or not notes:
            notes[nid] = (rng.randrange(0, 3840 * 4), rng.randrange(48, 72), rng.randrange(60, 2000))
            nid += 1
        else:
            i = rng.choice(list(notes))
            s, kk, ln = notes[i]
            if op == "del":
                del notes[i]
            elif op == "move":
                notes[i] = (max(0, s + rng.randrange(-480, 480)), kk, ln)
            else:
                notes[i] = (s, kk, max(30, ln + rng.randrange(-500, 500)))
        e.set_events_arrays(*arrays().cols())
    e.set_loop_ticks(0, 0, False)
    e.set_events([])  # 모든 음 삭제: 예약 해제만 남음
    e.render(4 * SR, 256)
    st = e.stats()
    cases["random_200"] = {"held": held(e, t), "held_notes_stat": st["held_notes"], "swaps": st["timeline_swaps_playing"],
                           "skipped_past": st["skipped_past_events"], "pending_overflow": st["pending_overflow"]}
    e.shutdown()
    ok = (cases["delete_sounding"]["held"] == 0 and cases["delete_sounding"]["note_offs"] == 1
          and all(cases[f"identical_swaps_ilc_{b}"]["note_ons"] == 24 and cases[f"identical_swaps_ilc_{b}"]["held"] == 0
                  and cases[f"identical_swaps_ilc_{b}"]["pulses"] == 24 for b in (False, True))
          and cases["add_past_future"]["pulses"] == [0, 2 * BEAT] and cases["add_past_future"]["held"] == 0
          and cases["random_200"]["held"] == 0 and cases["random_200"]["held_notes_stat"] == 0
          and cases["random_200"]["pending_overflow"] == 0)
    record("S2-06j", "PASS" if ok else "FAIL", {"cases": cases,
                                                "method": "testpulse 엔진 수준. 중복 = note on 수·임펄스 수가 기대보다 많음, 남은 음 = 보유 수",
                                                "criterion": "남은 음 0, 중복 음 0, 지난 위치 추가 음은 무음, 앞 위치 추가 음은 울림"})
    assert ok, cases


# ---------------------------------------------------------------- S2-06k
def test_s2_06k_panic(native):
    res = {}
    e, (t,) = engine(native)
    e.set_events([(0, t, "on", 0, 60, 100), (0, t, "on", 0, 64, 100), (7680, t, "off", 0, 60, 0), (7680, t, "off", 0, 64, 0),
                  (3840, t, "on", 0, 67, 100), (3900, t, "off", 0, 67, 0)])
    e.play()
    e.render(BEAT, 256)
    before = held(e, t)
    e.panic()
    e.render(256, 256)
    res["testpulse"] = {"held_before": before, "held_after_one_block": held(e, t)}
    later = e.render(4 * BEAT, 256)
    res["testpulse"]["continues_after_panic"] = bool(pulses(later))
    e.shutdown()
    inst = {**synth_instruments(), **real_instruments()}
    for label, kind, path in (("fluidsynth", "fluidsynth", inst.get("fluidr3", inst["sf2"])),
                              ("sfizz", "sfizz", inst.get("vsco_harp", inst["sfz"]))):
        if kind not in native.available_backends():
            continue
        e = native.Engine(48000.0, 4096, 960)
        t = e.add_track("x", kind, path, 0, 0, 256, True, "standard")
        e.set_events([(0, t, "cc", 0, 64, 127)] + [(0, t, "on", 0, k, 100) for k in (60, 64, 67, 72)])
        e.play()
        e.render(BEAT, 256)
        v0 = held(e, t)
        e.panic()
        x = e.render(4800, 256)
        res[label] = {"voices_before": v0, "voices_after_100ms": held(e, t), "peak_last_ms_db": round(db(float(np.abs(x[-48:]).max())), 1)}
        e.shutdown()
    ok = (res["testpulse"]["held_before"] == 2 and res["testpulse"]["held_after_one_block"] == 0
          and res["testpulse"]["continues_after_panic"]
          and all(v["voices_after_100ms"] == 0 for k, v in res.items() if k != "testpulse"))
    record("S2-06k", "PASS" if ok else "FAIL", {"results": res,
                                                "criterion": "다음 블록 보유 0(testpulse), 실제 음원 100 ms 안 활성 발음 0, 이후 재생 계속"})
    assert ok, res


# ---------------------------------------------------------------- S2-06l
def test_s2_06l_ilc_regression(native):
    p = subprocess.run(["ctest", "--test-dir", str(build_dir()), "-R", "compensation|step2_engine", "--output-on-failure"],
                       capture_output=True, text=True, timeout=600)
    import json

    from .s2util import ROOT

    t21 = ROOT / "artifacts" / "step0" / "results" / "T21.json"  # T21-R1 시험이 기록하는 ID
    t21_status = json.loads(t21.read_text(encoding="utf-8"))["status"] if t21.is_file() else "없음(STEP 0 시험을 먼저 실행)"
    ok = p.returncode == 0 and t21_status == "PASS"
    blocked = p.returncode == 0 and not t21.is_file()
    record("S2-06l", "PASS" if ok else ("BLOCKED" if blocked else "FAIL"),
           {"ctest_returncode": p.returncode, "ctest_tail": p.stdout.strip().splitlines()[-6:], "T21_status": t21_status,
            "criterion": "STEP 0.5 T21-R1 PASS 유지, CTest compensation·step2_engine 통과"})
    if blocked:  # T21-R1은 VSCO 음원이 있어야 돈다(CI). BLOCKED로 기록하고 pytest 실패로 세지 않는다
        pytest.skip("T21-R1 결과 없음(음원 없음): S2-06l BLOCKED")
    assert ok, (p.stdout[-800:], t21_status)


# ---------------------------------------------------------------- S2-06m
def _scenario(native, kind, path, prog, events, actions, total_s, tail_s=4.0):
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("x", kind, path, 0, prog, 256, True, "standard")
    e.set_events([(tick, t, *rest) for tick, *rest in events])
    e.play()
    done = 0
    parts = []
    for at, name, *args in actions:
        n = int(at * SR) - done
        if n > 0:
            parts.append(e.render(n, 333))
            done += n
        getattr(e, name)(*args)
    n = int(total_s * SR) - done
    if n > 0:
        parts.append(e.render(n, 333))
    tail = e.render(int(tail_s * SR), 333)
    voices = held(e, t)
    st = e.stats()
    e.shutdown()
    return {"voices_end": voices, "tail_db": round(tail_peak_db(tail), 1), "note_ons": st["note_ons_sent"],
            "stuck": bool(voices != 0 or tail_peak_db(tail) >= QUIET_DB)}


def test_s2_06m_stuck_duplicate_matrix(native):
    sec = lambda s: int(round(s * 1920))  # 120 BPM: 1초 = 1920 tick
    inst = {**synth_instruments(), **real_instruments()}
    patches = [("testpulse", "testpulse", "", 0), ("fluidsynth_test_sine", "fluidsynth", inst["sf2"], 0),
               ("sfizz_test_sine", "sfizz", inst["sfz"], 0)]
    if "liquidsfz" in native.available_backends():
        patches.append(("liquidsfz_test_sine", "liquidsfz", inst["sfz"], 0))
    if "fluidr3" in inst:
        patches.append(("fluidsynth_fluidr3_piano", "fluidsynth", inst["fluidr3"], 0))
    blocked = []
    for eng in ("sfizz", "liquidsfz"):
        if "vsco_flute" in inst and eng in native.available_backends():
            patches.append((f"{eng}_vsco_flute", eng, inst["vsco_flute"], 0))
        else:
            blocked.append(f"{eng}_vsco_flute")
    held = [(0, "cc", 0, 64, 127), (sec(0.1), "on", 0, 60, 100), (sec(0.1), "on", 0, 64, 100)]
    res = {}
    for label, kind, path, prog in patches:
        r = {}
        r["pause"] = _scenario(native, kind, path, prog, held + [(sec(5.0), "off", 0, 60, 0), (sec(5.0), "off", 0, 64, 0)],
                               [(1.0, "stop")], 1.5)
        r["seek"] = _scenario(native, kind, path, prog, [(sec(0.2), "on", 0, 62, 100), (sec(6.0), "off", 0, 62, 0)],
                              [(0.8, "seek_tick", sec(4.0)), (1.2, "stop")], 1.5)
        r["loop"] = _scenario(native, kind, path, prog, [(sec(0.5), "on", 0, 72, 100), (sec(3.0), "off", 0, 72, 0)],
                              [(0.0, "set_loop_ticks", 0, sec(1.0), True), (3.2, "set_loop_ticks", 0, 0, False), (3.3, "stop")], 3.5)
        ov = [(sec(0.1), "on", 0, 65, 100), (sec(0.3), "on", 0, 65, 90), (sec(0.6), "off", 0, 65, 0), (sec(0.9), "off", 0, 65, 0),
              (sec(1.0), "on", 0, 67, 100), (sec(1.25), "off", 0, 67, 0), (sec(1.25), "on", 0, 67, 100), (sec(1.5), "off", 0, 67, 0)]
        r["overlap"] = _scenario(native, kind, path, prog, ov, [], 2.0)
        # 중복: 겹침 시나리오의 note on = 4(재발음 포함 백엔드에 보낸 수), 반복 시나리오 = 반복 회차 수(0.5~1초 음 3회)
        r["duplicates"] = {"overlap_note_ons": r["overlap"]["note_ons"], "overlap_want": 4,
                           "loop_note_ons": r["loop"]["note_ons"], "loop_want": 3}
        res[label] = r
    stuck = {k: [s for s in ("pause", "seek", "loop", "overlap") if v[s]["stuck"]] for k, v in res.items()}
    dup = {k: v["duplicates"] for k, v in res.items()
           if v["duplicates"]["overlap_note_ons"] != 4 or v["duplicates"]["loop_note_ons"] != 3}
    ok = not any(stuck.values()) and not dup
    status = "PASS" if ok else "FAIL"
    record("S2-06m", status, {"results": res, "stuck": stuck, "duplicates_mismatch": dup, "blocked_cells": blocked,
                              "criterion": "모든 칸 남은 음 0, 중복 음 0(VSCO 없으면 해당 칸 BLOCKED)",
                              "note": "중복 기대값: 겹침 시나리오 note on 4(같은 음 재발음 포함), 반복 시나리오 3(0~1초 반복을 3.2초 재생: 0.5·1.5·2.5초. 3.2초에 해제한 뒤 3.3초 정지 전에는 곡 위치 0.3초까지만 감)"})
    assert ok, (stuck, dup)
