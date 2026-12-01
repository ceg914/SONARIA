"""ILC 엔진 시험(Python 경로): 보정 후 들리는 시점 = 원래 음표 위치, 실시간(null 장치) = 오프라인,
원본 음표 불변, 실시간 연주는 보정하지 않음. 지연을 흉내 내는 testpulse만 쓰므로 음원 없이 실행된다."""
import time

import numpy as np

import step0_common as C

SIM = "latency=700;per_key=4;per_vel=3"


def sim_latency(key, vel):
    return max(0, 700 + 4 * (key - 60) + 3 * (127 - vel))


BAND_VEL = [16, 32, 48, 64, 80, 96, 112, 127]


def table():
    return [sim_latency(k, BAND_VEL[b]) for k in range(128) for b in range(8)]


def pulses(x):
    return np.nonzero(x[:, 0] > 0)[0].tolist()


def build(fc, comp=True):
    e = fc.Engine(48000.0, 4096, 960)
    t = e.add_track("sim", "testpulse", SIM)
    ev = []
    for i in range(32):
        tick = i * 120 + (i * 7) % 11
        key, vel = 36 + (i * 5) % 48, BAND_VEL[i % 8]
        ev += [(tick, t, "on", 0, key, vel), (tick + 100, t, "off", 0, key, 0)]
    e.set_events(ev)
    if comp:
        e.set_track_compensation(t, table(), True, -1)
    return e, t, ev


def test_ilc_engine_paths(fc):
    res = {}
    e, t, ev = build(fc)
    want = [e.tick_to_sample(i * 120 + (i * 7) % 11) for i in range(32)]
    pre = e.preroll_samples
    off = e.render_from(0, 48000 * 3, 256)
    res["offline_pulses_equal_nominal"] = pulses(off) == want
    res["original_events_unchanged"] = [tuple(x[:6]) for x in e.events()] == [tuple(x) for x in ev]
    res["preroll_samples"] = pre
    e.shutdown()

    # 실시간(null 장치) 캡처: 재생 시작 후 첫 pre 샘플은 pre-roll
    e, t, _ = build(fc)
    n = pre + 48000 * 3
    e.enable_capture(n)
    e.play()
    e.open_device(-1, 48000.0, 256, True)
    e.start_device()
    time.sleep(n / 48000 + 0.6)
    e.stop_device()
    cap = e.take_capture()
    e.close_device()
    st = e.stats()
    e.shutdown()
    rt = cap[pre:pre + 48000 * 3]
    res["realtime_capture_frames"] = int(len(cap))
    res["realtime_pulses_equal_nominal"] = pulses(rt) == want
    res["realtime_equals_offline"] = bool(np.array_equal(rt, off[:len(rt)]))
    res["late_dispatches_realtime"] = st["late_dispatches"]

    # 실시간 연주(live_note)는 보정하지 않는다: 지연만큼 늦게 들림
    e, t, _ = build(fc)
    e.live_note(t, 60, 127, True)
    x = e.render(4800, 256)
    res["live_note_pulse"] = pulses(x)
    res["live_note_expected_uncompensated"] = [sim_latency(60, 127)]
    e.shutdown()

    # 보정 끔: 지연만큼 늦게 들림(기준선)
    e, t, _ = build(fc, comp=False)
    raw = pulses(e.render_from(0, 48000 * 3, 256))
    res["without_compensation_late_by_latency"] = raw == [w + sim_latency(36 + (i * 5) % 48, BAND_VEL[i % 8]) for i, w in enumerate(want)]
    e.shutdown()

    ok = (res["offline_pulses_equal_nominal"] and res["original_events_unchanged"] and res["realtime_pulses_equal_nominal"]
          and res["realtime_equals_offline"] and res["live_note_pulse"] == res["live_note_expected_uncompensated"]
          and res["without_compensation_late_by_latency"])
    C.record("T_ILC_engine", "PASS" if ok else "FAIL", {
        "results": res, "simulated_latency": SIM,
        "policy": {"scheduled": "보정량만큼 앞당겨 디스패치, 시작·탐색 시 최대 보정량만큼 pre-roll",
                   "live": "보정하지 않음(누른 순간 즉시 발음)", "note_off": "짝 note on과 같은 보정량(길이 보존)",
                   "controllers": "트랙 보정 표의 중앙값만큼 앞당김"},
        "command": "pytest tests/step0/test_t21_r1_compensation.py"})
    assert ok, res
