"""바인딩 호출 비용과 null 장치 콜백 처리시간. 사용: bench_calls.py <sonaria_native 폴더> [콜백 초] → JSON 한 줄.
호출 비용은 100번 묶음의 평균을 표본 하나로 삼는다(시계 읽는 값 약 50 ns를 1/100로 줄인다)."""
import json, os, sys, threading, time
os.environ.setdefault("OMP_NUM_THREADS", "1")
sys.path.insert(0, sys.argv[1])
import numpy as np
import sonaria_native as native

SEC = float(sys.argv[2]) if len(sys.argv) > 2 else 20.0
SF2 = "/usr/share/sounds/sf2/FluidR3_GM.sf2"

def pct(a, nd=3):
    a = np.asarray(a, dtype=float)
    return {"n": int(a.size), **{k: round(float(np.percentile(a, q)), nd) for k, q in (("p50", 50), ("p95", 95), ("p99", 99))},
            "max": round(float(a.max()), nd)}

def calls(e, t, samples=4000, batch=100):
    out = {}
    for name, f in (("tick_to_sample", lambda: e.tick_to_sample(960)), ("stats", e.stats)):
        for _ in range(5000):
            f()
        r = []
        for _ in range(samples):
            a = time.perf_counter_ns()
            for _ in range(batch):
                f()
            r.append((time.perf_counter_ns() - a) / batch)
        out[name] = pct(r, 1)
    return out

def engine(tracks, threads):
    e = native.Engine(48000.0, 4096, 960)
    ids = [e.add_track(f"t{i}", "fluidsynth", SF2, 0, (0, 48, 19, 40)[i % 4], 128, False, "standard") for i in range(tracks)]
    ev = []
    for t in ids:
        for b in range(32):
            for k in (0, 4):
                key = 48 + (t * 5 + b * 3 + k) % 36
                ev += [(b * 960, t, "on", 0, key, 60 + (b * 7 + t) % 60), (b * 960 + 1920, t, "off", 0, key, 0)]
    e.set_events(ev); e.set_loop_ticks(0, 3840 * 8, True); e.set_worker_threads(threads)
    return e, ids

def callbacks(tracks, threads, poll):
    e, ids = engine(tracks, threads)
    e.open_device(-1, 48000.0, 256, True); e.play(); e.start_device()
    time.sleep(1.0); e.reset_stats()
    skip = len(e.device_durations())
    stop = threading.Event()
    def spin():
        while not stop.is_set():
            for i in ids:
                e.set_track_gain_db(i, -6.0)
            time.sleep(0.0005)
    th = threading.Thread(target=spin) if poll else None
    if th: th.start()
    time.sleep(SEC)
    st = e.device_stats(True); d = np.array(e.device_durations())[skip:]
    stop.set()
    if th: th.join()
    assert e.shutdown()
    return {"us": pct(d, 1), "budget_us": round(256 / 48000 * 1e6, 1), "over_budget": int((d > 256 / 48000 * 1e6).sum()),
            "underrun_flags_incl_warmup": st["underflow_flags"], "deadline_misses_incl_warmup": st["deadline_misses"]}

e = native.Engine(48000.0, 4096, 960)
t = e.add_track("p", "testpulse", "", 0, 0, 16, True)
out = {"calls_ns_idle": calls(e, t)}
stop = threading.Event()
def bg():
    while not stop.is_set():
        e.render_from(0, 48000, 256)
th = threading.Thread(target=bg); th.start()
out["calls_ns_while_rendering"] = calls(e, t, 1000)
stop.set(); th.join(); assert e.shutdown()
if SEC > 0:
    for tr, thr, poll in ((8, 1, False), (16, 4, False), (16, 4, True)):
        out[f"callback_{tr}tr_{thr}th" + ("_poll" if poll else "")] = callbacks(tr, thr, poll)
print(json.dumps(out))
