#!/usr/bin/env python3
"""악기 발음 지연 측정(Instrument Latency Compensation용). 악기·음높이·velocity별.

방법: 엔진에 패치를 올리고, 렌더 블록 시작 지점에서 실시간 note on(보정 없음)을 넣는다.
음마다 0.6초를 렌더한 뒤 패닉(all sound off)으로 끊고 다음 음으로 넘어간다. 시각은 note on 샘플 기준이다.

지표(포락선 = 좌우 최대 절댓값을 0.5 ms(24샘플) 단위로 묶은 최대값):
  first_sample_ms : |x| > 1e-6 (약 -120 dBFS)인 첫 샘플
  t01_ms          : 첫 300 ms 안 최대값의 1%(-40 dB)에 처음 도달
  t10_ms          : 첫 300 ms 안 최대값의 10%(-20 dB)에 처음 도달  ← 보정 기본 지표(STEP 0.5, T19-R1 전에 고정)
  attack50_ms     : 첫 300 ms 안 최대값의 50%(-6 dB)에 처음 도달  (참고: 울림이 뒤에서 커지는 악기는 과대 추정)
  peak_ms         : 첫 300 ms 안 최대값 위치
소리가 나지 않으면(피크 < -90 dBFS) silent=True, 보정 0.

키스위치 패치: 키스위치 건반 범위(KS_RANGE)는 측정하지 않고(누르면 연주법이 바뀜), 매 음 앞에서 패치의 키스위치를
다시 눌러 연주법을 고정한다. 첫 STEP 0.5 측정은 이 처리가 없어 플루트 39번 건반 이후가 스타카토(무작위
라운드로빈)로 측정됐다(결과는 artifacts/step0/latency/superseded_keyswitch_bug/에 보존).

  python tools/measure_latency.py --out artifacts/step0/latency            # 기본 패치 전부
  python tools/measure_latency.py --patch vsco_harp_sfizz --keys 21-108   # 일부
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

SR = 48000
NOTE_FRAMES = 28800          # 0.6초(64의 배수: FluidSynth 내부 블록과 정렬)
GAP_FRAMES = 1280
WINDOW_MS = 300.0
FRAME = 24                   # 0.5 ms
BAND_VEL = [16, 32, 48, 64, 80, 96, 112, 127]  # velocity 대역 대표값(대역 = (vel-1)//16)
METRIC = "t10_ms"  # 근거: docs/INSTRUMENT_LATENCY_REPORT.md 2장
MAX_COMP_MS = 250.0
KS_RANGE = {C.SFZ_FLUTE_KS: (36, 39)}  # Flute-KS.sfz sw_lokey=c2 sw_hikey=d#2

PATCHES = {
    "vsco_harp_sfizz": ("sfizz", C.SFZ_HARP, 0, None),
    "vsco_harp_liquidsfz": ("liquidsfz", C.SFZ_HARP, 0, None),
    "vsco_flute_sus_sfizz": ("sfizz", C.SFZ_FLUTE_KS, 0, 36),
    "vsco_flute_sus_liquidsfz": ("liquidsfz", C.SFZ_FLUTE_KS, 0, 36),
    "vsco_flute_stac_liquidsfz": ("liquidsfz", C.SFZ_FLUTE_KS, 0, 39),
    "fluidr3_piano": ("fluidsynth", C.SF2_FLUIDR3, 0, None),
    "fluidr3_musicbox": ("fluidsynth", C.SF2_FLUIDR3, 10, None),
    "fluidr3_organ": ("fluidsynth", C.SF2_FLUIDR3, 19, None),
    "fluidr3_flute": ("fluidsynth", C.SF2_FLUIDR3, 73, None),
    "musescore_piano_sf3": ("fluidsynth", C.SF3_MUSESCORE, 0, None),
}


def envelope(x: np.ndarray) -> np.ndarray:
    m = np.abs(x).max(axis=1)
    n = len(m) // FRAME
    return m[: n * FRAME].reshape(n, FRAME).max(axis=1)


def metrics(x: np.ndarray) -> dict:
    w = int(WINDOW_MS * SR / 1000)
    seg = x[:w]
    peak = float(np.abs(seg).max())
    if peak < 10 ** (-90 / 20):
        return {"silent": True, "peak_dbfs": round(C.db(peak), 1)}
    env = envelope(seg)
    mx = env.max()
    fs = C.first_nonzero(seg, 0, 1e-6)

    def cross(frac):
        i = int(np.argmax(env >= frac * mx))
        # 프레임 안에서 실제 교차 샘플을 찾는다
        lo = i * FRAME
        s = np.abs(seg[lo:lo + FRAME]).max(axis=1)
        j = int(np.argmax(s >= frac * mx))
        return (lo + j) * 1000.0 / SR

    return {"silent": False, "peak_dbfs": round(C.db(peak), 1), "first_sample_ms": round(fs * 1000.0 / SR, 3),
            "t01_ms": round(cross(0.01), 3), "t10_ms": round(cross(0.1), 3), "attack50_ms": round(cross(0.5), 3),
            "peak_ms": round(int(np.argmax(np.abs(seg).max(axis=1))) * 1000.0 / SR, 3)}


def measure(fc, label, keys, vels):
    kind, path, program, ks = PATCHES[label]
    e = fc.Engine(48000.0, 4096, 960)
    t = e.add_track(label, kind, str(path), 0, program, 64, True)
    if ks is not None:  # 키스위치 선택
        e.live_note(t, ks, 100, True)
        e.render(512, 512)
        e.live_note(t, ks, 0, False)
        e.render(GAP_FRAMES, 512)
    rows = []
    t0 = time.time()
    ks_lo, ks_hi = KS_RANGE.get(path, (-1, -1))
    for key in keys:
        if ks_lo <= key <= ks_hi:
            rows += [{"key": key, "vel": vel, "silent": True, "keyswitch_key": True, "peak_dbfs": None} for vel in vels]
            continue
        for vel in vels:
            if ks is not None:  # 매 음 앞에서 연주법 고정
                e.live_note(t, ks, 100, True)
                e.render(64, 64)
                e.live_note(t, ks, 0, False)
                e.render(64, 64)
            e.live_note(t, key, vel, True)
            x = e.render(NOTE_FRAMES, 512)
            e.live_note(t, key, 0, False)
            e.panic()
            e.render(GAP_FRAMES, 512)
            rows.append({"key": key, "vel": vel, **metrics(x)})
    info = e.tracks()[0]["info"]
    e.shutdown()
    return rows, round(time.time() - t0, 1), info


def build_table(rows, metric=METRIC):
    """128 × 8 보정 표(샘플). 측정한 키 사이는 같은 velocity 대역에서 가장 가까운 측정값을 쓴다. 무음 키는 0."""
    table = np.zeros((128, 8), dtype=np.int64)
    by_band = {}
    for r in rows:
        if r.get("silent"):
            continue
        b = (r["vel"] - 1) // 16
        by_band.setdefault(b, {})[r["key"]] = min(r[metric], MAX_COMP_MS)
    sounding = {r["key"] for r in rows if not r.get("silent")}
    for b in range(8):
        meas = by_band.get(b) or by_band.get(min(by_band, key=lambda k: abs(k - b))) if by_band else {}
        if not meas:
            continue
        ks = np.array(sorted(meas))
        for key in range(128):
            if key not in sounding and rows and any(r["key"] == key for r in rows):
                continue  # 측정했는데 무음인 키
            k = int(ks[np.argmin(np.abs(ks - key))])
            table[key, b] = int(round(meas[k] * SR / 1000.0))
    return table


def summarize(rows, metric=METRIC):
    out = {}
    for b, vel in enumerate(BAND_VEL):
        vals = [r[metric] for r in rows if r["vel"] == vel and not r.get("silent")]
        if vals:
            out[str(vel)] = {"n": len(vals), "min": round(min(vals), 2), "median": round(float(np.median(vals)), 2),
                             "max": round(max(vals), 2), "p90": round(float(np.percentile(vals, 90)), 2)}
    sounding = [r for r in rows if not r.get("silent")]
    keys = sorted({r["key"] for r in sounding})
    return {"by_velocity": out, "sounding_keys": [keys[0], keys[-1]] if keys else None,
            "silent_notes": sum(1 for r in rows if r.get("silent"))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=C.ARTIFACTS / "latency")
    ap.add_argument("--patch", action="append")
    ap.add_argument("--keys", default="0-127")
    a = ap.parse_args()
    lo, hi = (int(v) for v in a.keys.split("-"))
    keys = list(range(lo, hi + 1))
    fc = C.load_engine_module()
    a.out.mkdir(parents=True, exist_ok=True)
    for label in a.patch or list(PATCHES):
        kind, path, _, _ = PATCHES[label]
        if not Path(path).is_file():
            print(label, "BLOCKED: 음원 없음", path)
            continue
        rows, secs, info = measure(fc, label, keys, BAND_VEL)
        table = build_table(rows)
        prof = {"patch": label, "engine": info["engine"], "engine_version": info["engine_version"], "file": str(path),
                "sample_rate": SR, "metric": METRIC, "window_ms": WINDOW_MS, "max_compensation_ms": MAX_COMP_MS,
                "velocity_band_representatives": BAND_VEL, "measure_seconds": secs, "summary": summarize(rows),
                "summary_by_metric": {m: summarize(rows, m)["by_velocity"] for m in ("first_sample_ms", "t01_ms", "t10_ms", "attack50_ms", "peak_ms")},
                "table_samples_attack50": build_table(rows, "attack50_ms").tolist(),
                "measurements": rows, "table_samples": table.tolist()}
        (a.out / f"{label}.json").write_text(json.dumps(prof, ensure_ascii=False), encoding="utf-8")
        s = prof["summary"]
        print(label, f"{secs}s", "keys", s["sounding_keys"], "silent", s["silent_notes"],
              {v: (d["min"], d["median"], d["max"]) for v, d in s["by_velocity"].items()})


if __name__ == "__main__":
    main()
