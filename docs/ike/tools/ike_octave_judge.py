#!/usr/bin/env python3
"""음높이 계산이 옥타브쯤 벗어났을 때 원인을 가른다(TD-76 보완 명세, docs/ike/IKE_PITCH_SUPPLEMENT.md). 판정과 값을 고치지 않는다.

  python docs/ike/tools/ike_octave_judge.py --synthetic 결과.json             # 정답을 아는 합성음
  python docs/ike/tools/ike_octave_judge.py --recheck pitch_judge.json --root 이름=폴더 ... --out 결과.json

기대하는 음 f의 배음 자리(f의 0.5배 간격)마다 바로 옆의 잡음보다 얼마나 큰지 본다. 배음끼리의 크기를 견주지 않으므로 기본음이 약해도 쓴다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

SNR_DB = 15.0      # 배음이 있다고 보는 문턱(바로 옆 잡음의 중앙값 대비)
SEEN_DB = -40.0    # 가장 센 배음보다 이만큼 작은 것까지 센다
QUIET_DB = -35.0   # 홀수 배음이 없다고 말하려면 그 자리의 잡음이 가장 센 배음보다 이만큼 작아야 한다
HALF_DB = -20.0    # 절반 높이라고 말하려면 그 성분이 이보다 커야 한다
PERIODS, SECONDS = 12, 0.3
LONG = 2.0
OK, DOUBLE, HALF, SHORT, UNKNOWN = "기대 옥타브", "두 배 높이", "절반 높이", "구간 부족", "미확인"


def segment(x: np.ndarray, sr: int) -> np.ndarray:
    """소리가 난 지 50 ms 뒤부터, 가장 클 때보다 30 dB 작아질 때까지. 길어도 2초."""
    m = (x.mean(1) if x.ndim == 2 else x).astype(float)
    a = np.abs(m)
    on = int(np.argmax(a > 0.1 * a.max()))
    w = max(sr // 50, 1)
    e = np.sqrt(np.convolve(m[on:] ** 2, np.ones(w) / w, "same"))
    top = int(np.argmax(e))
    low = np.nonzero(e[top:] < e[top] * 10 ** (-30 / 20))[0]
    end = on + (top + int(low[0]) if len(low) else len(e))
    return m[on + int(0.05 * sr):min(end, on + int((0.05 + LONG) * sr))]


def judge(x: np.ndarray, sr: int, midi: int) -> dict:
    f = 440 * 2 ** ((midi - 69) / 12)
    s = segment(x, sr)
    T = len(s) / sr
    if T < SECONDS or T * f < PERIODS:
        return {"cause": SHORT, "seconds": round(T, 2)}
    n = 1 << int(np.ceil(np.log2(len(s) * 8)))
    p = np.abs(np.fft.rfft((s - s.mean()) * np.hanning(len(s)), n)) ** 2
    hz = sr / n
    band = lambda a, b: p[max(int(np.ceil(a / hz)), 1):max(int(np.floor(b / hz)) + 1, 2)]  # noqa: E731

    def noise(m, g):
        q = np.concatenate([band((m + a) * g, (m + b) * g) for a, b in ((-.35, -.15), (.15, .35))])
        return float(np.median(q)) + 1e-30

    def peak(m, g):
        c = m * g
        w = max(c * (2 ** (25 / 1200) - 1), 0.5 / T)
        q = band(c - w, c + w)
        return float(q.max()) if len(q) else 0.0
    grid = np.arange(-120, 121, 4)
    fit = [sum(min(10 * np.log10(max(peak(m, f * 2 ** (c / 1200)), 1e-30) / noise(m, f * 2 ** (c / 1200))), 40) for m in range(1, 9)) for c in grid]
    best = np.nonzero(np.array(fit) >= max(fit) - 1e-9)[0]
    d = float(grid[best].mean())
    g = f * 2 ** (d / 1200)
    # 자리를 다시 다듬는다: 센 배음의 봉우리에서 g를 구한다
    r = {m: (peak(m, g), noise(m, g)) for m in (.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8)}
    big = max(v for m, (v, _) in r.items())
    snr = {m: 10 * np.log10(max(v, 1e-30) / z) for m, (v, z) in r.items()}
    rel = {m: 10 * np.log10(max(v, 1e-30) / big) for m, (v, _) in r.items()}
    hit = lambda ms, lo=SEEN_DB: [m for m in ms if snr[m] >= SNR_DB and rel[m] >= lo]  # noqa: E731
    odd, even, half = hit((1, 3, 5, 7)), hit((2, 4, 6, 8)), hit((.5, 1.5, 2.5, 3.5), HALF_DB)
    quiet = max(10 * np.log10(r[m][1] / big) for m in (1, 3, 5))
    seen = []
    for m in odd + even:
        lo, hi = int(m * g * 2 ** (-30 / 1200) / hz), int(m * g * 2 ** (30 / 1200) / hz) + 2
        seen.append((1200 * np.log2((lo + int(np.argmax(p[lo:hi]))) * hz / (m * f)), min(rel[m] + 40, 40)))
    ref = round(float(np.average([c for c, _ in seen], weights=[w + 1 for _, w in seen])), 1) if seen else None
    if len(half) >= 2:
        cause = HALF
    elif len(hit((.5, 1.5, 2.5, 3.5))) >= 2:  # 절반 높이의 성분이 약하게라도 둘 있으면 단정하지 않는다
        cause = UNKNOWN
    elif len(odd) >= 2:
        cause = OK
    elif not hit((1, 3, 5, 7), -200) and len(even) >= 2 and quiet <= QUIET_DB:
        cause = DOUBLE
    else:
        cause = UNKNOWN
    return {"cause": cause, "seconds": round(T, 2), "odd": odd, "even": even, "half": half, "odd_noise_db": round(quiet, 1), "reference_cents": ref if cause == OK else None}


# 합성음 -------------------------------------------------------------
def tone(midi, amps, sr=48000, sec=2.0, t60=6.0, cents=0.0, noise_db=-60.0, inharm=1e-4, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(sec * sr)) / sr
    f = 440 * 2 ** ((midi - 69 + cents / 100) / 12)
    x = sum(a * np.sin(2 * np.pi * k * f * np.sqrt(1 + inharm * k * k) * t + rng.uniform(0, 6.28)) * 10 ** (-3 * t / t60 * (1 + 0.05 * k)) for k, a in amps.items() if k * f < sr / 2 - 100)
    x *= np.minimum(t / 0.01, 1)
    x += rng.standard_normal(len(x)) * 10 ** (noise_db / 20) * np.abs(x).max()
    return np.concatenate([np.zeros(sr // 10), x])


def cases(seeds=6):
    """(종류, 정답, 건반, 소리). 정답은 만들 때 정한다."""
    norm = {k: 1 / k for k in range(1, 13)}
    for s in range(seeds):
        r = np.random.default_rng(1000 + s)
        for m in (24, 28, 31, 36, 43, 50, 57):
            j = {k: 10 ** (r.uniform(-6, 6) / 20) for k in range(1, 13)}
            A = {k: a * j[k] for k, a in norm.items()}
            c = float(r.uniform(-60, 60))
            yield "기본음이 뚜렷함", OK, m, tone(m, A, cents=c, seed=s)
            yield "기본음이 약함", OK, m, tone(m, A | {1: 0.004}, cents=c, seed=s)
            yield "짝수 배음이 강함", OK, m, tone(m, {k: a * (1 if k % 2 == 0 else 0.08) for k, a in A.items()}, cents=c, seed=s)
            yield "한 옥타브 높게 매핑됨", DOUBLE, m, tone(m + 12, A, cents=c, seed=s)
            yield "한 옥타브 낮게 매핑됨", HALF, m, tone(m - 12, A, cents=c, seed=s) if m >= 31 else None
            yield "낮고 짧음", OK, m, tone(m, A, sec=0.35, cents=c, seed=s)
            yield "빠른 감쇠", OK, m, tone(m, A, t60=0.8, cents=c, seed=s)
            yield "잡음 -25 dB", OK, m, tone(m, A, noise_db=-25, cents=c, seed=s)
            yield "높게 매핑 + 잡음", DOUBLE, m, tone(m + 12, A, noise_db=-25, cents=c, seed=s)
            yield "높게 매핑 + 빠른 감쇠", DOUBLE, m, tone(m + 12, A, t60=0.8, cents=c, seed=s)
            yield "음높이 없음(잡음)", UNKNOWN, m, np.random.default_rng(s).standard_normal(96000)


def synthetic(seeds=6) -> dict:
    t = {}
    for kind, truth, m, x in cases(seeds):
        if x is None:
            continue
        r = judge(x, 48000, m)["cause"]
        q = t.setdefault(kind, {"truth": truth, "n": 0, "right": 0, "unresolved": 0, "wrong": 0, "wrong_at": []})
        q["n"] += 1
        k = "right" if r == truth else "unresolved" if r in (UNKNOWN, SHORT) else "wrong"
        q[k] += 1
        if k == "wrong":
            q["wrong_at"].append([m, r])
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", type=Path)
    ap.add_argument("--recheck", type=Path)
    ap.add_argument("--root", action="append", default=[], help="패치 이름=녹음 폴더")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if a.synthetic:
        t = synthetic()
        a.synthetic.write_text(json.dumps({"schema": "ike.octave_synthetic.v1", "kinds": t}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        for k, v in t.items():
            print(k, {x: v[x] for x in ("n", "right", "unresolved", "wrong")}, v["wrong_at"][:4])
        return
    import soundfile as sf
    roots, rows = dict(r.split("=", 1) for r in a.root), []
    for name, v in json.loads(a.recheck.read_text(encoding="utf-8"))["patches"].items():
        for r in v["rows"]:
            if r["verdict"] in ("PASS", "WARN", "FAIL"):
                continue
            p = next(Path(roots[name]).rglob(r["sample"]))
            x, sr = sf.read(p, always_2d=True)
            rows.append({"patch": name, "sample": r["sample"], "note": r["note"], "verdict_before": r["verdict"], "pe02_cents": r["pe02_cents"], "yin_cents": r["yin_cents"], **judge(x, sr, r["note"])})
    a.out.write_text(json.dumps({"schema": "ike.octave_recheck.v1", "note": "원래 판정은 그대로다. cause는 원인의 설명이고 합격이 아니다", "rows": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in rows:
        print(r["patch"], r["note"], r["pe02_cents"], r["yin_cents"], "→", r["cause"], r.get("reference_cents"), r.get("odd"), r.get("half"), r.get("odd_noise_db"))


if __name__ == "__main__":
    main()
