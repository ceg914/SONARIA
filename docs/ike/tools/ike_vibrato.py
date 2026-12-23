#!/usr/bin/env python3
"""녹음에 비브라토가 있는가(명세 4판 부록 PE-14). 음높이가 규칙적으로 오르내리는 빠르기(Hz)와 폭(±센트)을 잰다.

  python docs/ike/tools/ike_vibrato.py --synthetic                 # 정답을 아는 합성음
  python docs/ike/tools/ike_vibrato.py <패치.sfz> --out 결과.json   # 패치가 쓰는 원본 WAV마다

방법: 배음 1~6번 가운데 가장 센 것 셋을 골라 대역(±90센트)만 남기고, 위상의 기울기로 순간 음높이를 구해 세기로 가중 평균한다.
시작 0.3초를 버리고 최대 3초를 쓴다. 1.0초가 안 되면 재지 않는다(too_short).
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

BAND = (3.0, 10.0)  # Hz
PRESENT, ABSENT, SHARE = 8.0, 4.0, 0.5


def contour(x, sr, f0, rate=200):
    """순간 음높이(센트, f0 기준)를 1초에 rate개로."""
    n = 1 << int(np.ceil(np.log2(len(x) + sr // 2)))
    X, f = np.fft.fft(x, n), np.fft.fftfreq(n, 1 / sr)
    parts = []
    for h in range(1, 7):
        c = f0 * h
        if c > 0.4 * sr:
            break
        w = c * (2 ** (90 / 1200) - 1)
        z = np.fft.ifft(X * np.where(np.abs(f - c) < 2 * w, np.exp(-0.5 * ((f - c) / w) ** 2) * 2, 0))[:len(x)]
        parts.append((float((np.abs(z) ** 2).sum()), h, z))
    num = den = 0
    for _, h, z in sorted(parts, key=lambda p: -p[0])[:3]:
        d = np.angle(z[1:] * np.conj(z[:-1])) * sr / (2 * np.pi)
        w = np.abs(z[1:]) ** 2
        num, den = num + w * d / h, den + w
    step = sr // rate
    m = len(num) // step * step
    hz = num[:m].reshape(-1, step).sum(1) / np.maximum(den[:m].reshape(-1, step).sum(1), 1e-30)
    return 1200 * np.log2(np.maximum(hz, 1) / f0)


def measure(x, sr, f0) -> dict:
    m = x.mean(axis=1) if x.ndim > 1 else x
    a = np.abs(m)
    live = np.nonzero(a > a.max() * 10 ** (-30 / 20))[0]
    m = m[live[0] + int(0.3 * sr):min(live[-1], live[0] + int(3.3 * sr))]
    if len(m) < sr:
        return {"verdict": "too_short", "seconds": round(len(m) / sr, 2)}
    c = contour(m, sr, f0)[10:-10]
    t = np.arange(len(c)) / 200
    c = c - np.polyval(np.polyfit(t, c, 2), t)
    S = np.abs(np.fft.rfft(c * np.hanning(len(c)), 4096)) ** 2
    f = np.fft.rfftfreq(4096, 1 / 200)
    band, wide = (f >= BAND[0]) & (f <= BAND[1]), (f >= 1) & (f <= 20)
    peak = f[band][S[band].argmax()]
    near = np.abs(f - peak) <= 1.0
    share = float(S[near & wide].sum() / S[wide].sum())
    F = np.fft.rfft(c)
    g = np.fft.rfftfreq(len(c), 1 / 200)
    extent = float(np.sqrt(2) * np.fft.irfft(np.where(np.abs(g - peak) <= 1.5, F, 0), len(c)).std())
    v = "present" if extent >= PRESENT and share >= SHARE else "absent" if extent < ABSENT else "unclear"
    return {"verdict": v, "rate_hz": round(float(peak), 1), "extent_cents": round(extent, 1), "share": round(share, 2), "seconds": round(len(m) / sr, 2)}


def tone(f0, extent=0.0, rate=5.5, noise=0.0, am=0.0, drift=0.0, sec=2.5, sr=44100, irregular=0.0, seed=1):
    r, t = np.random.default_rng(seed), np.arange(int(sec * sr)) / sr
    cents = extent * np.sin(2 * np.pi * rate * t) + drift * t
    if irregular:
        w = np.cumsum(r.standard_normal(len(t)))
        w -= np.linspace(w[0], w[-1], len(t))
        cents = cents + irregular * w / np.abs(w).max()
    ph = 2 * np.pi * np.cumsum(f0 * 2 ** (cents / 1200)) / sr
    x = sum(np.sin(h * ph) / h for h in range(1, 13) if h * f0 < 16000) * (1 + am * np.sin(2 * np.pi * 6 * t))
    return x * 0.1 + noise * r.standard_normal(len(t)), sr


CASES = [(f"{f}Hz ±{e}", dict(f0=f, extent=e, noise=n), w) for f in (196, 440, 1319, 2637) for n in (0.001, 0.01) for e, w in ((0, "absent"), (2, "absent"), (15, "present"), (35, "present"))] + [
    ("4 Hz", dict(f0=440, extent=20, rate=4.0), "present"), ("7.5 Hz", dict(f0=660, extent=20, rate=7.5), "present"),
    ("세기만 흔들림", dict(f0=440, am=0.5, noise=0.001), "absent"), ("음높이가 천천히 오름", dict(f0=440, drift=15, noise=0.001), "absent"),
    ("1.6초짜리", dict(f0=440, extent=20, sec=1.6), "present"), ("짧은 음", dict(f0=440, extent=20, sec=0.8), "too_short")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("patch", type=Path, nargs="?")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if a.synthetic:
        rows = [(n, w, measure(*tone(**k), k["f0"])) for n, k, w in CASES]
        for n, w, r in rows:
            print("맞음" if r["verdict"] == w else "틀림", n, w, r)
        return int(any(r["verdict"] != w for _, w, r in rows))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ike_patch_probe as probe
    rows = []
    st = probe.static_checks(a.patch)
    for wav, center in sorted({(r["_wav"], r["_center"]) for r in st["_regions"]}):
        x, sr = sf.read(wav, always_2d=True)
        rows.append({"folder": wav.parent.name, "sample": wav.name, "pitch_keycenter": center, **measure(x, sr, 440 * 2 ** ((center - 69) / 12))})
    by = {}
    for r in rows:
        by.setdefault(r["folder"], []).append(r)
    summary = {k: {"recordings": len(v), **{w: sum(r["verdict"] == w for r in v) for w in ("present", "absent", "unclear", "too_short")},
                   **({"median_rate_hz": round(float(np.median([r["rate_hz"] for r in v if r["verdict"] == "present"])), 1), "median_extent_cents": round(float(np.median([r["extent_cents"] for r in v if r["verdict"] == "present"])), 1)} if any(r["verdict"] == "present" for r in v) else {})} for k, v in by.items()}
    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    print(json.dumps(summary, ensure_ascii=False))
    if a.out:
        a.out.write_text(json.dumps({"schema": "ike.vibrato.v1", "test": "PE-14", "patch": a.patch.name, "patch_sha256": sha(a.patch), "script": "docs/ike/tools/ike_vibrato.py", "script_sha256": sha(__file__), "thresholds": {"present_extent_cents": PRESENT, "absent_extent_cents": ABSENT, "share": SHARE, "band_hz": BAND}, "summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
