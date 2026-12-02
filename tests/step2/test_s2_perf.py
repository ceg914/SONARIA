"""S2-07g·h·i 성능(null 장치 실시간·오프라인 측정). 기준: docs/STEP_2_TEST_PLAN.md 5장.
실제 음원이 있으면 STEP 0.5 벤치마크와 같은 순환 패치, 없으면 합성 사인 악기. 이 VM 결과이며 Windows 실기기 결과가 아니다."""
from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np
import pytest

from .s2util import SR, real_instruments, record, synth_instruments

SECONDS = float(os.environ.get("SONARIA_PERF_SECONDS", "30"))


def _patches(native):
    inst = {**synth_instruments(), **real_instruments()}
    out = []
    if "fluidr3" in inst:
        out += [("fluidsynth", inst["fluidr3"], 0), ("fluidsynth", inst["fluidr3"], 48), ("fluidsynth", inst["fluidr3"], 19)]
    if "musescore_sf3" in inst:
        out.append(("fluidsynth", inst["musescore_sf3"], 48))
    for key in ("vsco_harp", "vsco_flute"):
        if key in inst and "sfizz" in native.available_backends():
            out.append(("sfizz", inst[key], 0))
        if key in inst and "liquidsfz" in native.available_backends():
            out.append(("liquidsfz", inst[key], 0))
    return out or [("fluidsynth", inst["sf2"], 0), ("sfizz", inst["sfz"], 0)]


def _engine(native, tracks, threads, density=2, polyphony=256):
    patches = _patches(native)
    e = native.Engine(48000.0, 4096, 960)
    ids = [e.add_track(f"t{i}", patches[i % len(patches)][0], patches[i % len(patches)][1], 0, patches[i % len(patches)][2],
                       polyphony, False, "standard") for i in range(tracks)]
    ev = []
    for t in ids:
        for b in range(32):
            for k in range(density):
                key = 48 + (t * 5 + b * 3 + k * 4) % 36
                ev += [(b * 960, t, "on", 0, key, 60 + (b * 7 + t) % 60), (b * 960 + 1920, t, "off", 0, key, 0)]
    e.set_events(ev)
    e.set_loop_ticks(0, 3840 * 8, True)
    if threads > 1:
        e.set_worker_threads(threads)
    return e, patches


def _realtime(native, tracks, threads, block=256, seconds=SECONDS):
    e, patches = _engine(native, tracks, threads)
    e.open_device(-1, 48000.0, block, True)
    e.play()
    e.start_device()
    time.sleep(seconds)
    st = e.device_stats(True)
    voices = sum(t["active_voices"] for t in e.tracks())
    e.shutdown()
    return {"tracks": tracks, "threads": threads, "block": block, "callbacks": st["callbacks"], "late": st["underflow_flags"],
            "late_ratio": round(st["underflow_flags"] / max(1, st["callbacks"]), 5), "deadline_misses": st["deadline_misses"],
            "mean_us": round(st["mean_callback_us"]), "p99_us": round(st["p99_callback_us"]), "max_us": round(st["max_callback_us"]),
            "budget_us": round(st["budget_us"]), "voices_end": voices}


@pytest.mark.bench
def test_s2_07g_tracks(native):
    rows = [_realtime(native, n, th) for n in (8, 16, 32, 64) for th in (1, 4)]
    judged = [r for r in rows if r["threads"] == 4 and r["tracks"] in (8, 16, 32)]
    ok = all(r["late_ratio"] <= 0.005 for r in judged)
    record("S2-07g", "PASS" if ok else "FAIL", {"rows": rows, "seconds": SECONDS, "patches": [Path(p).name + f"#{pr}" for _, p, pr in _patches(native)],
                                                "criterion": "스레드 4에서 8·16·32트랙 늦은 콜백 ≤ 0.5%. 64트랙과 스레드 1은 측정",
                                                "note": "null 장치(벽시계 구동) 기준 늦은 콜백 = 콜백 완료가 다음 마감을 넘긴 횟수"})
    assert ok, judged


@pytest.mark.bench
def test_s2_07h_polyphony(native):
    inst = {**synth_instruments(), **real_instruments()}
    path = inst.get("fluidr3", inst["sf2"])
    rows = []
    for voices in (64, 128, 256, 512):
        e = native.Engine(48000.0, 4096, 960)
        t = e.add_track("p", "fluidsynth", path, 0, 48, 1024, True, "standard")
        keys = [21 + (k % 88) for k in range(voices)]
        ev = []
        for k in range(voices):  # 같은 음 겹침이 생기지 않도록 채널을 나눈다
            ev += [(k % 4, t, "on", k // 88, keys[k], 100)]
        e.set_events(ev)
        e.play()
        e.render(4800, 256)
        n = sum(x["active_voices"] for x in e.tracks())
        times = []
        for _ in range(200):
            t0 = time.perf_counter()
            x = e.render(256, 256)
            times.append((time.perf_counter() - t0) * 1e6)
        finite = bool(np.isfinite(x).all())
        e.shutdown()
        rows.append({"requested": voices, "active": n, "finite": finite, "block_us_median": round(float(np.median(times)), 1),
                     "block_us_p99": round(float(np.percentile(times, 99)), 1), "budget_us": round(256 / 48000 * 1e6)})
    ok = all(r["active"] >= min(r["requested"], 1024) * 0.95 and r["finite"] for r in rows)
    record("S2-07h", "PASS" if ok else "FAIL", {"rows": rows, "instrument": Path(path).name + " #48(현악)",
                                                "criterion": "활성 발음이 요청 수까지 올라가고 출력 유한값. 블록 처리 시간은 측정",
                                                "note": "FluidSynth 폴리포니 한도 1024로 설정. 한 음이 여러 보이스(레이어)를 쓰면 활성 수가 요청보다 클 수 있다"})
    assert ok, rows


@pytest.mark.bench
def test_s2_07i_buffer_sizes(native):
    rows = [_realtime(native, 16, 4, block=b, seconds=min(SECONDS, 15.0)) for b in (64, 128, 256, 512, 1024, 2048)]
    record("S2-07i", "측정", {"rows": rows, "tracks": 16, "threads": 4})
