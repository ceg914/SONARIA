"""이전 엔진(AD-41 이전 빌드)과 지금 엔진의 재생 비용을 같은 자리에서 번갈아 잰다.

S2-07g·h·i의 평균 콜백 시간이 STEP 2 기록(12월 1~2일)보다 늘어, 이번 수정(AD-41·42) 때문인지 가리려고 만들었다.
재기 전에 정한 기준: 세 번 번갈아 잰 중앙값의 차이가 5% 이내면 이번 수정 탓이 아니라고 본다.

  python docs/step2_evidence/ad42_cost_ab.py <이전 모듈 폴더> <지금 모듈 폴더> <결과.json>
"""
import hashlib
import json
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def one(folder):
    sys.path[:0] = [folder, str(ROOT / "tests"), str(ROOT / "src"), str(ROOT / "tools")]
    import sonaria_native as native
    from step2 import test_s2_perf as perf
    out = {}
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("p", "fluidsynth", perf.real_instruments()["fluidr3"], 0, 48, 1024, True, "standard")
    e.set_events([(k % 4, t, "on", k // 88, 21 + k % 88, 100) for k in range(256)])
    e.play()
    e.render(4800, 256)
    us = []
    for _ in range(400):
        t0 = time.perf_counter()
        e.render(256, 256)
        us.append((time.perf_counter() - t0) * 1e6)
    e.shutdown()
    out["FluidSynth 256음 블록(중앙값 µs)"] = round(st.median(us), 1)
    out["섞은 16트랙 재생(평균 µs)"] = perf._realtime(native, 16, 4, seconds=6)["mean_us"]
    everything = perf._patches
    perf._patches = lambda n: [p for p in everything(n) if p[0] == "sfizz"]
    out["sfizz만 16트랙 재생(평균 µs)"] = perf._realtime(native, 16, 4, seconds=6)["mean_us"]
    print("RESULT" + json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        one(sys.argv[1])
        raise SystemExit
    dirs = {"이전": sys.argv[1], "지금": sys.argv[2]}
    runs = {"이전": [], "지금": []}
    for i in range(3):
        for name in (("이전", "지금") if i % 2 == 0 else ("지금", "이전")):
            r = subprocess.run([sys.executable, __file__, dirs[name]], capture_output=True, text=True, check=True)
            runs[name].append(json.loads(next(x for x in r.stdout.splitlines() if x.startswith("RESULT"))[6:]))
    med = {n: {k: st.median(r[k] for r in v) for k in v[0]} for n, v in runs.items()}
    out = {"modules": {n: hashlib.sha256(next(Path(d).glob("sonaria_native*.so")).read_bytes()).hexdigest() for n, d in dirs.items()},
           "criterion": "중앙값 차이 5% 이내면 이번 수정 탓이 아님(재기 전에 정함)", "runs": runs, "median": med,
           "change_percent": {k: round(100 * (med["지금"][k] / med["이전"][k] - 1), 1) for k in med["지금"]}}
    Path(sys.argv[3]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out["median"], ensure_ascii=False), out["change_percent"])
