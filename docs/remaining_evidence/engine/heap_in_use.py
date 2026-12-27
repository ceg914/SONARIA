"""반복 뒤 '사용 중인 힙'(mallinfo2, 전체 아레나)과 RSS를 함께 본다. 사용: heap_in_use.py <모듈 폴더> <사례> <반복>"""
import ctypes, json, os, sys, threading
os.environ.setdefault("OMP_NUM_THREADS", "1"); sys.path.insert(0, sys.argv[1])
import sonaria_native as native
F = [k for k in "arena ordblks smblks hblks hblkhd usmblks fsmblks uordblks fordblks keepcost".split()]
class MI(ctypes.Structure): _fields_ = [(k, ctypes.c_size_t) for k in F]
libc = ctypes.CDLL("libc.so.6"); libc.mallinfo2.restype = MI
def used():
    m = libc.mallinfo2(); return m.uordblks + m.hblkhd
SF2 = "/usr/share/sounds/sf2/FluidR3_GM.sf2"
def once(case):
    e = native.Engine(48000.0, 4096, 960)
    if "workers" in case: e.set_worker_threads(4)
    if "fs" in case: e.add_track("a", "fluidsynth", SF2, 0, 48, 64, False, "standard")
    if "pulse" in case: e.add_track("a", "testpulse", "", 0, 0, 16, True)
    if "device" in case: e.open_device(-1, 48000.0, 256, True); e.start_device()
    if "slow" in case:
        go = threading.Event()
        def r():
            go.set()
            try:
                for i in range(6): e.add_track(f"t{i}", "fluidsynth", SF2, 0, 48, 64, False, "standard")
            except RuntimeError: pass
        th = threading.Thread(target=r); th.start(); go.wait(); assert e.shutdown(5000); th.join()
    assert e.shutdown(5000)
case, n = sys.argv[2], int(sys.argv[3])
for _ in range(5): once(case)
pts = [used()]
for i in range(n):
    once(case)
    if (i + 1) % (n // 4) == 0: pts.append(used())
print(json.dumps({"case": case, "n": n, "heap_used_kb": [round(p / 1024, 1) for p in pts], "bytes_per_iter": round((pts[-1] - pts[0]) / n, 1)}))
