#!/usr/bin/env python3
"""STEP 2 청취 자료(L-01~L-08). 자체 작곡 선율(D 도리안, 96 BPM)을 제품 렌더 경로(sonaria.audio.render)로 만든다.

숫자 검사(유한값·클리핑·길이·위치·차이)는 결과 JSON에 적고, 주관 판단은 사용자 청취 전까지 "미판정"으로 둔다.
출력: artifacts/step2/listening/*.wav(커밋하지 않음), artifacts/step2/results/L-0n.json, artifacts/step2/listening/index.json

  python tools/make_step2_listening.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("OMP_NUM_THREADS", "1")
OUT = ROOT / "artifacts" / "step2" / "listening"
RES = ROOT / "artifacts" / "step2" / "results"
SR = 48000
Q = 960  # 4분음표 tick

# 자체 작곡: D 도리안 8마디 선율(음높이, 시작 박, 길이 박)
MELODY = [(74, 0, 1), (69, 1, 0.5), (72, 1.5, 0.5), (74, 2, 1.5), (76, 3.5, 0.5),
          (77, 4, 1), (76, 5, 0.5), (74, 5.5, 0.5), (72, 6, 2),
          (74, 8, 1), (77, 9, 1), (79, 10, 1.5), (77, 11.5, 0.5),
          (76, 12, 1), (74, 13, 0.5), (72, 13.5, 0.5), (69, 14, 2),
          (71, 16, 1), (72, 17, 0.5), (74, 17.5, 0.5), (76, 18, 1.5), (74, 19.5, 0.5),
          (72, 20, 1), (71, 21, 1), (69, 22, 2),
          (74, 24, 1.5), (72, 25.5, 0.5), (71, 26, 1), (67, 27, 1),
          (69, 28, 1), (71, 29, 0.5), (72, 29.5, 0.5), (74, 30, 2)]
CHORDS = [[50, 57, 62, 65], [48, 55, 60, 64], [46, 53, 58, 62], [45, 52, 57, 60]] * 2  # Dm C B♭ Am


def notes_melody(shift=0, vel=84):
    return [(p + shift, int(b * Q), int(d * Q) - 30, vel - (8 if i % 4 else 0)) for i, (p, b, d) in enumerate(MELODY)]


def notes_piano():
    out = notes_melody(0, 80)
    for bar, ch in enumerate(CHORDS):  # 왼손: 분산 화음
        for k, p in enumerate(ch + [ch[2]]):
            out.append((p - 12 if k == 0 else p, bar * 4 * Q + k * int(0.75 * Q), int(1.4 * Q), 56 + (k * 5) % 14))
    return out


def notes_harp():
    out = []
    for bar, ch in enumerate(CHORDS):
        seq = ch + [ch[1] + 12, ch[2] + 12, ch[3] + 12, ch[2] + 12]
        for k, p in enumerate(seq):
            out.append((p + 12, bar * 4 * Q + k * Q // 2, Q * 2, 62 + (k * 7) % 25))
    return out


def notes_music_box():
    return [(p + 12, s, min(d, Q), v - 10) for p, s, d, v in notes_melody()]


def make_doc(tracks: dict, name: str, bars: int = 8, sample_rate: int = 48000):
    from sonaria.model.document import new_document
    from sonaria.model.entities import ChannelStrip, Clip, Instrument, LatencySettings, Note, Timing, Track, new_id
    from sonaria.model.timebase import MeterPoint, TempoPoint

    doc = new_document(name, timing=Timing(tempo=(TempoPoint(tick=0, bpm=96.0),),
                                           meter=(MeterPoint(tick=0, numerator=4, denominator=4),)))
    for i, (tname, spec) in enumerate(tracks.items()):
        eng, path, prog, notes, gain, pan = spec[:6]
        lat = spec[6] if len(spec) > 6 else LatencySettings(enabled=False)
        iid = new_id()
        doc.instruments[iid] = Instrument(id=iid, name=tname, engine=eng, source_kind="file", source=str(path), program=prog,
                                          latency=lat)
        t = Track(id=new_id(), name=tname, instrument_id=iid)
        doc.insert_track(t, i)
        doc.mix[t.id] = ChannelStrip(track_id=t.id, gain_db=gain, pan=pan)
        c = Clip(id=new_id(), track_id=t.id, start_tick=0, length_tick=bars * 4 * Q)
        doc.put_clip(c)
        for p, s, d, v in notes:
            doc.put_note(Note(id=new_id(), clip_id=c.id, pitch=int(p), start_tick=int(s), length_tick=max(30, int(d)),
                              velocity=int(max(1, min(127, v)))))
    return doc


def checks(path: Path, expect_s: float | None = None) -> dict:
    x, sr = sf.read(str(path), dtype="float32")
    pk = float(np.abs(x).max())
    sound = np.flatnonzero(np.abs(x).max(axis=1) > 10 ** (-60 / 20))
    dur = (sound[-1] - sound[0]) / sr if sound.size else 0.0
    out = {"file": path.name, "seconds": round(len(x) / sr, 2), "sample_rate": sr, "finite": bool(np.isfinite(x).all()),
           "peak_dbfs": round(20 * np.log10(pk), 1) if pk > 0 else -144.0, "clipped_samples": int(np.count_nonzero(np.abs(x) >= 1.0)),
           "sounding_seconds": round(dur, 2), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()[:16]}
    if expect_s is not None:
        out["expected_min_sounding_seconds"] = expect_s
    return out


def record(lid: str, title: str, numeric: dict, ok: bool):
    RES.mkdir(parents=True, exist_ok=True)
    d = {"id": lid, "title": title, "numeric_status": "PASS" if ok else "FAIL", "status": "미판정(청취 전)",
         "subjective": "사용자 청취 전까지 미판정. 숫자 검사와 섞지 않음", "numeric": numeric,
         "environment": {"platform": sys.platform, "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}}
    (RES / f"{lid}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def t10_onsets(x: np.ndarray, starts: list[int], win_ms=(-30, 300)) -> list[float]:
    """음마다 창 안에서 포락선이 창 최대값 대비 -20 dB(t10)에 처음 닿는 시각(ms, 명목 시작 기준)."""
    env = np.abs(x).max(axis=1)
    out = []
    for s in starts:
        a, b = max(0, s + int(win_ms[0] * SR / 1000)), min(len(env), s + int(win_ms[1] * SR / 1000))
        seg = env[a:b]
        if seg.size == 0 or seg.max() <= 0:
            out.append(float("nan"))
            continue
        idx = int(np.argmax(seg >= seg.max() * 0.1))
        out.append((a + idx - s) * 1000 / SR)
    return out


def main() -> int:
    from step2.s2util import real_instruments, synth_instruments

    from sonaria.audio.render import RenderSettings, build_render_engine, render_project
    from sonaria.engine import native as N
    from sonaria.model.entities import LatencySettings

    mod, _ = N.load()
    inst = {**synth_instruments(), **real_instruments()}
    OUT.mkdir(parents=True, exist_ok=True)
    fr3 = inst.get("fluidr3")
    harp = inst.get("vsco_harp")
    flute = inst.get("vsco_flute")
    index = []

    def render(doc, name, **kw):
        p = OUT / name
        r = render_project(mod, doc.snapshot(), None, RenderSettings(path=p, bit_depth=24, tail_max_s=6.0, **kw), search_dirs=[])
        return p, r

    def solo(lid, title, eng, path, prog, notes, fname, gain=-3.0):
        if not path:
            index.append(record(lid, title, {"blocked": "음원 없음"}, False))
            return
        doc = make_doc({title: (eng, path, prog, notes, gain, 0.0)}, title)
        p, r = render(doc, fname)
        c = checks(p, 16.0)
        ok = r.status == "done" and c["finite"] and c["clipped_samples"] == 0 and c["sounding_seconds"] >= 16.0
        index.append(record(lid, title, {**c, "render_status": r.status, "instrument": Path(path).name, "program": prog}, ok))

    solo("L-01", "피아노 독주", "fluidsynth", fr3, 0, notes_piano(), "L-01_piano_solo.wav")
    solo("L-02", "하프 독주", "sfizz", harp, 0, notes_harp(), "L-02_harp_solo.wav")
    solo("L-03", "플루트 독주", "sfizz", flute, 0, notes_melody(-12 + 12), "L-03_flute_solo.wav")
    solo("L-04", "오르골 독주", "fluidsynth", fr3, 10, notes_music_box(), "L-04_music_box_solo.wav")
    # L-05 합주
    if fr3:
        tracks = {"피아노": ("fluidsynth", fr3, 0, [n for n in notes_piano() if n[0] < 62], -8.0, -0.3),
                  "현악": ("fluidsynth", fr3, 48, [(p, bar * 4 * Q, 4 * Q - 40, 60) for bar, ch in enumerate(CHORDS) for p in ch[1:]],
                          -12.0, 0.25),
                  "오르골": ("fluidsynth", fr3, 10, [n for n in notes_music_box()][::2], -14.0, 0.5)}
        if harp:
            tracks["하프"] = ("sfizz", harp, 0, notes_harp(), -9.0, -0.5)
        tracks["플루트"] = ("sfizz", flute, 0, notes_melody(), -5.0, 0.1) if flute else ("fluidsynth", fr3, 73, notes_melody(), -6.0, 0.1)
        doc = make_doc(tracks, "합주")
        p, r = render(doc, "L-05_ensemble.wav", stems=True)
        stems = [sf.read(str(s), dtype="float32")[0] for s in sorted(OUT.glob("L-05_ensemble_*.wav"))]
        master = sf.read(str(p), dtype="float32")[0]
        # 24비트 파일 비교라 양자화 오차(트랙 수 × 1 LSB)를 허용 범위로 본다
        diff = float(np.abs(np.sum(stems, axis=0) - master).max()) if stems else float("inf")
        c = checks(p, 16.0)
        lim = (len(stems) + 1) / 2 ** 23 + 1e-7
        ok = r.status == "done" and c["finite"] and c["clipped_samples"] == 0 and diff <= lim
        index.append(record("L-05", "합주", {**c, "tracks": list(tracks), "stems": len(stems), "stem_sum_max_diff": diff,
                                            "stem_sum_limit_24bit": lim}, ok))
    # L-06 반복 구간 3회(2마디 구간, 엔진 반복 재생을 오프라인으로)
    if fr3:
        doc = make_doc({"피아노": ("fluidsynth", fr3, 0, notes_piano(), -3.0, 0.0)}, "반복")
        rs = RenderSettings(path=OUT / "L-06_loop_x3.wav", sample_rate=SR)
        e, ti, names, _ = build_render_engine(mod, doc.snapshot(), None, rs, search_dirs=[])
        a, b = 4 * 4 * Q, 6 * 4 * Q
        e.set_loop_ticks(a, b, True)
        e.seek_tick(a)
        e.play()
        n = int(e.tick_to_sample(b)) - int(e.tick_to_sample(a))
        x = e.render(3 * n, 512)
        e.set_loop_ticks(0, 0, False)
        e.stop()
        tail = e.render(SR * 3, 512)
        e.shutdown()
        y = np.concatenate([x, tail])
        sf.write(str(OUT / "L-06_loop_x3.wav"), y, SR, subtype="PCM_24")
        # 회차마다 같은 위치에 같은 소리가 시작되는지: 회차별 앞 0.3초의 상관
        seg = int(0.3 * SR)
        corr = [float(np.corrcoef(x[k * n:k * n + seg, 0], x[0:seg, 0])[0, 1]) for k in (1, 2)]
        c = checks(OUT / "L-06_loop_x3.wav")
        ok = c["finite"] and c["clipped_samples"] == 0 and all(v > 0.9 for v in corr)
        index.append(record("L-06", "반복 구간 3회", {**c, "loop_bars": [5, 6], "loop_samples": n, "pass_start_correlation": corr}, ok))
    # L-07 ILC 끄기/켜기(VSCO 플루트, STEP 0.5 측정 표)
    prof_dir = ROOT / "artifacts" / "step0" / "latency"
    if flute and (prof_dir / "vsco_flute_sus_sfizz.json").is_file():
        res = {}
        starts = [int(round(s / Q * 60 / 96 * SR)) for _, s, _, _ in notes_melody()]
        for label, lat in (("off", LatencySettings(enabled=False)),
                           ("on", LatencySettings(enabled=True, metric="t10", profile_ref="vsco_flute_sus_sfizz"))):
            doc = make_doc({"플루트": ("sfizz", flute, 0, notes_melody(), -3.0, 0.0, lat)}, f"ILC {label}")
            p = OUT / f"L-07_ilc_{label}.wav"
            r = render_project(mod, doc.snapshot(), None, RenderSettings(path=p, bit_depth=24, tail_max_s=4.0), search_dirs=[],
                               profile_dirs=[prof_dir])
            x = sf.read(str(p), dtype="float32")[0]
            res[label] = {"t10_ms": [round(v, 1) for v in t10_onsets(x, starts)], **checks(p)}
        d_off, d_on = np.array(res["off"]["t10_ms"]), np.array(res["on"]["t10_ms"])
        table = {"median_abs_off_ms": round(float(np.nanmedian(np.abs(d_off))), 1),
                 "median_abs_on_ms": round(float(np.nanmedian(np.abs(d_on))), 1),
                 "within_20ms_on_ratio": round(float(np.mean(np.abs(d_on) <= 20)), 3)}
        ok = all(res[k]["finite"] and res[k]["clipped_samples"] == 0 for k in res)
        index.append(record("L-07", "ILC 끄기/켜기 비교", {"per_note": res, "summary": table,
                                                          "note": "t10 = 창(-30~+300 ms) 안 포락선이 최대 대비 -20 dB에 처음 닿는 시각(명목 시작 기준). 측정값"},
                            ok))
    # L-08 sfizz 표준/고품질
    if harp:
        doc = make_doc({"하프": ("sfizz", harp, 0, notes_harp(), -3.0, 0.0)}, "품질")
        outs = {}
        for q in ("standard", "high"):
            p = OUT / f"L-08_sfizz_{q}.wav"
            render_project(mod, doc.snapshot(), None, RenderSettings(path=p, bit_depth=32, quality=q, tail_max_s=4.0), search_dirs=[])
            outs[q] = sf.read(str(p), dtype="float32")[0]
        a, b = outs["standard"], outs["high"]
        n = min(len(a), len(b))
        d = a[:n] - b[:n]
        num = {"diff_rms_dbfs": round(20 * np.log10(float(np.sqrt(np.mean(d ** 2))) + 1e-30), 1),
               "diff_max_dbfs": round(20 * np.log10(float(np.abs(d).max()) + 1e-30), 1), "identical": bool(np.array_equal(a, b)),
               "standard": checks(OUT / "L-08_sfizz_standard.wav"), "high": checks(OUT / "L-08_sfizz_high.wav")}
        index.append(record("L-08", "sfizz 표준/고품질 비교", num, num["standard"]["finite"] and num["high"]["finite"]))
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    for d in index:
        print(d["id"], d["title"], d["numeric_status"], d["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
