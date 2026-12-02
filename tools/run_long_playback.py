#!/usr/bin/env python3
"""연속 재생 시험: S2-05i(Linux null 장치 10분) + S2-09h(장시간 메모리 증가). Windows 실기기 판은 tools/windows/step2_device_test.py.

실제 음원 8트랙(FluidR3·MuseScore SF3·VSCO, 있는 것만), 블록 256, 처리 스레드 4, 반복 구간 재생.
판정(docs/STEP_2_TEST_PLAN.md): 늦은 콜백 ≤ 0.2%, 남은 음 0, 1분 이후 RSS 증가 ≤ 10 MB, 파이썬 객체 수 증가 ≤ 1%.

  python tools/run_long_playback.py [--minutes 10] [--device null|default]
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("OMP_NUM_THREADS", "1")

from bench_step1 import current_rss_mb  # noqa: E402


def build_doc():
    import random

    from step2.s2util import real_instruments, synth_instruments

    from sonaria.model.document import new_document
    from sonaria.model.entities import ChannelStrip, Clip, Instrument, Note, Track, new_id

    inst = {**synth_instruments(), **real_instruments()}
    patches = []
    if "fluidr3" in inst:
        patches += [("피아노", "fluidsynth", inst["fluidr3"], 0), ("현악", "fluidsynth", inst["fluidr3"], 48),
                    ("오르간", "fluidsynth", inst["fluidr3"], 19), ("오르골", "fluidsynth", inst["fluidr3"], 10)]
    if "musescore_sf3" in inst:
        patches.append(("현악 SF3", "fluidsynth", inst["musescore_sf3"], 48))
    if "vsco_harp" in inst:
        patches.append(("하프", "sfizz", inst["vsco_harp"], 0))
    if "vsco_flute" in inst:
        patches.append(("플루트", "sfizz", inst["vsco_flute"], 0))
    if not patches:
        patches = [("사인", "fluidsynth", inst["sf2"], 0), ("사인 SFZ", "sfizz", inst["sfz"], 0)]
    rng = random.Random(11)
    doc = new_document("연속 재생")
    for i in range(8):
        name, eng, path, prog = patches[i % len(patches)]
        iid = new_id()
        doc.instruments[iid] = Instrument(id=iid, name=name, engine=eng, source_kind="file", source=path, program=prog)
        t = Track(id=new_id(), name=f"{name} {i + 1}", instrument_id=iid)
        doc.insert_track(t, i)
        doc.mix[t.id] = ChannelStrip(track_id=t.id, gain_db=-12.0, pan=-0.6 + 0.17 * i)
        c = Clip(id=new_id(), track_id=t.id, start_tick=0, length_tick=3840 * 8)
        doc.put_clip(c)
        for b in range(32):  # 8마디 동안 박마다 화음 2음(밀도 2)
            for k in (0, 7):
                p = 48 + (i * 5 + b * 2 + k + rng.randrange(3)) % 30
                doc.put_note(Note(id=new_id(), clip_id=c.id, pitch=p, start_tick=b * 960, length_tick=1500,
                                  velocity=60 + (b * 7 + i) % 50))
    return doc, patches


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=10.0)
    ap.add_argument("--device", default="null")
    ap.add_argument("--out", default=str(ROOT / "artifacts" / "step2" / "results"))
    a = ap.parse_args()
    from sonaria.audio.service import AudioEngineService, DeviceSettings
    from sonaria.engine import native as N
    from sonaria.model.entities import LoopRange

    mod, _ = N.load()
    doc, patches = build_doc()
    doc.loop = LoopRange(start_tick=0, end_tick=3840 * 8)
    svc = AudioEngineService(mod, worker_threads=4, search_dirs=[])
    svc.load_project(doc.snapshot(), None).result()
    svc.open_device(DeviceSettings(device_name="" if a.device == "default" else "null", buffer_frames=256)).result()
    svc.set_loop(0, 3840 * 8, True)
    svc.play()
    t_start = time.monotonic()
    samples = []
    rss_1min = objs_1min = None
    while time.monotonic() - t_start < a.minutes * 60:
        time.sleep(5.0)
        el = time.monotonic() - t_start
        st = svc.engine.device_stats(False)
        rss = current_rss_mb()
        if rss_1min is None and el >= 60:
            gc.collect()
            rss_1min, objs_1min = rss, len(gc.get_objects())
        samples.append({"t": round(el, 1), "rss_mb": round(rss, 1), "callbacks": st["callbacks"], "late": st["underflow_flags"],
                        "misses": st["deadline_misses"], "voices": sum(t["active_voices"] for t in svc.engine.tracks())})
    final = svc.engine.device_stats(True)
    gc.collect()
    rss_end, objs_end = current_rss_mb(), len(gc.get_objects())
    svc.set_loop(0, 0, False)
    svc.pause()
    time.sleep(4.0)
    held = svc.engine.stats()["held_notes"]
    voices = sum(t["active_voices"] for t in svc.engine.tracks())
    tracks = svc.engine.tracks()
    svc.shutdown()
    late_ratio = final["underflow_flags"] / max(1, final["callbacks"])
    rss_growth = (rss_end - rss_1min) if rss_1min is not None else None
    obj_growth = (objs_end - objs_1min) / objs_1min if objs_1min else None
    s05i = late_ratio <= 0.002 and held == 0 and voices == 0 and rss_growth is not None and rss_growth <= 10.0
    s09h = rss_growth is not None and rss_growth <= 10.0 and obj_growth is not None and obj_growth <= 0.01
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    env = {"platform": sys.platform, "cpu_count": os.cpu_count(), "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    common = {"minutes": a.minutes, "device": final["device_name"], "buffer": 256, "worker_threads": 4,
              "patches": [(n, e, Path(p).name, pr) for n, e, p, pr in patches], "tracks": len(tracks)}
    s05 = {"id": "S2-05i", "status": "PASS" if s05i else "FAIL", "environment": env, **common,
           "callbacks": final["callbacks"], "late_callbacks": final["underflow_flags"], "late_ratio": round(late_ratio, 5),
           "deadline_misses": final["deadline_misses"], "p99_callback_us": round(final["p99_callback_us"]),
           "max_callback_us": round(final["max_callback_us"]), "budget_us": round(final["budget_us"]),
           "held_notes_after_stop": held, "active_voices_after_stop": voices,
           "criterion": "늦은 콜백 ≤ 0.2%, 남은 음 0, 1분 이후 RSS 증가 ≤ 10 MB(S2-05h를 대신하지 않음)"}
    s09 = {"id": "S2-09h", "status": "PASS" if s09h else "FAIL", "environment": env, **common,
           "rss_1min_mb": round(rss_1min, 1) if rss_1min else None, "rss_end_mb": round(rss_end, 1),
           "rss_growth_mb": round(rss_growth, 1) if rss_growth is not None else None,
           "python_objects_1min": objs_1min, "python_objects_end": objs_end,
           "python_object_growth": round(obj_growth, 4) if obj_growth is not None else None, "samples": samples,
           "criterion": "1분 이후 RSS 증가 ≤ 10 MB, 파이썬 객체 수 증가 ≤ 1%"}
    (out / "S2-05i.json").write_text(json.dumps(s05, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "S2-09h.json").write_text(json.dumps(s09, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"S2-05i": s05["status"], "late_ratio": s05["late_ratio"], "S2-09h": s09["status"],
                      "rss_growth_mb": s09["rss_growth_mb"], "obj_growth": s09["python_object_growth"]}, ensure_ascii=False))
    return 0 if (s05i and s09h) else 1


if __name__ == "__main__":
    sys.exit(main())
