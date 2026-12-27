"""엔진 반복 생성·종료의 RSS·스레드·종료 지연. 사용: lifecycle.py <모듈 폴더> <반복>  → JSON.
cases: 정상 종료, 종료 시간 초과 뒤 재시도(렌더 중 shutdown(0)), 느린 음원 로딩(별도 스레드) 중 종료."""
import ctypes, json, os, sys, threading, time
os.environ.setdefault("OMP_NUM_THREADS", "1")
sys.path.insert(0, sys.argv[1])
import numpy as np
import sonaria_native as native

N = int(sys.argv[2]); SF2 = "/usr/share/sounds/sf2/FluidR3_GM.sf2"
def status(key):
    for ln in open("/proc/self/status"):
        if ln.startswith(key):
            return int(ln.split()[1])
rss = lambda: status("VmRSS") / 1024
trim = lambda: ctypes.CDLL("libc.so.6").malloc_trim(0)

def eng():
    e = native.Engine(48000.0, 4096, 960)
    e.set_worker_threads(4)
    return e
def load(e, n=2):
    return [e.add_track(f"t{i}", "fluidsynth", SF2, 0, 48, 64, False, "standard") for i in range(n)]
def normal():
    e = eng(); t = load(e)[0]
    e.set_events([(0, t, "on", 0, 60, 90), (960, t, "off", 0, 60, 0)])
    e.open_device(-1, 48000.0, 256, True); e.play(); e.start_device(); time.sleep(0.02)
    a = time.perf_counter(); assert e.shutdown(5000); return time.perf_counter() - a
def retry():
    e = eng(); load(e); go = threading.Event()
    def r():
        go.set()
        try: e.render_from(0, 48000 * 600, 256)
        except RuntimeError: pass
    th = threading.Thread(target=r); th.start(); go.wait(); time.sleep(0.01)
    a = time.perf_counter(); first = e.shutdown(0); ok = e.shutdown(5000); d = time.perf_counter() - a
    th.join(); assert ok; retry.first_false += (not first); return d
retry.first_false = 0
def slow_load():
    e = eng(); go = threading.Event()
    def r():
        go.set()
        try: load(e, 6)
        except RuntimeError: pass
    th = threading.Thread(target=r); th.start(); go.wait(); time.sleep(0.005)
    a = time.perf_counter(); ok = e.shutdown(5000); d = time.perf_counter() - a
    th.join(); assert ok; return d

out = {}
for f in (normal, retry, slow_load):
    for _ in range(3): f()
    trim(); r0, th0 = rss(), status("Threads"); lat = []; curve = []
    for i in range(N):
        lat.append(f() * 1000)
        if (i + 1) % max(1, N // 5) == 0: trim(); curve.append(round(rss(), 1))
    out[f.__name__] = {"n": N, "rss_start_mb": round(r0, 1), "rss_curve_mb": curve, "rss_delta_mb": round(curve[-1] - r0, 1),
                       "threads_start": th0, "threads_end": status("Threads"),
                       "shutdown_ms": {k: round(float(np.percentile(lat, q)), 2) for k, q in (("p50", 50), ("p95", 95), ("max", 100))}}
out["retry"]["first_returned_false"] = retry.first_false
print(json.dumps(out))
