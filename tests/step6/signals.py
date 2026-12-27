"""STEP 6 시험용 합성 신호. 모두 이 파일이 만든 소리라 권리 문제가 없다."""
from __future__ import annotations

import numpy as np

SR = 48000


def hz(p):
    return 440 * 2 ** ((p - 69) / 12)


def tone(p, dur, kind="pluck", sr=SR, vibrato=0.0, amp=0.25, detune=0.0):
    n = int(dur * sr)
    t = np.arange(n) / sr
    f = hz(p + detune / 100) * (2 ** (vibrato / 1200 * np.sin(2 * np.pi * 5.5 * t)))
    ph = 2 * np.pi * np.cumsum(f) / sr
    y = sum(np.sin(k * ph) / k ** (1.2 if kind == "pluck" else 1.6) for k in range(1, 9) if hz(p) * k < sr * 0.45)
    if kind == "pluck":
        e = np.minimum(1, t / 0.004) * np.exp(-t * 3.5)
    elif kind == "swell":
        e = np.minimum(1, t / min(1.0, dur * 0.7)) ** 0.7
    else:
        e = np.minimum(1, t / 0.03)
    return amp * y * e * np.minimum(1, (n - 1 - np.arange(n)) / (0.015 * sr)).clip(0)


def mix(events, dur, sr=SR, **kw):
    """events: (시작초, 길이초, 음높이[, 종류])"""
    x = np.zeros(int(dur * sr))
    for a, d, p, *k in events:
        y = tone(p, d, *(k or [kw.get("kind", "pluck")]), sr=sr, **{q: v for q, v in kw.items() if q != "kind"})
        i = int(round(a * sr))
        x[i:i + len(y)] += y[: len(x) - i]
    return x


def drum(kind, sr=SR, seed=0):
    t = np.arange(int(0.18 * sr)) / sr
    n = np.random.default_rng(seed).standard_normal(len(t))
    if kind == "kick":
        return 0.8 * np.sin(2 * np.pi * (50 * t + 4 * (1 - np.exp(-t * 40)))) * np.exp(-t * 22)
    if kind == "snare":
        return 0.35 * n * np.exp(-t * 25)
    return 0.12 * np.diff(n, prepend=0) * np.exp(-t * 60)


def beat(bpm, bars, per_bar=4, lead=0.0, sr=SR, jitter=0.0, seed=1):
    """킥(첫 박), 스네어(가운데), 8분 하이햇. (신호, 박 시각들)"""
    rng, b = np.random.default_rng(seed), 60 / bpm
    x = np.zeros(int((lead + bars * per_bar * b + 0.3) * sr))
    times = [lead + k * b for k in range(bars * per_bar)]

    def put(at, y):
        i = int(round(max(0, at + rng.normal(0, jitter) if jitter else at) * sr))
        x[i:i + len(y)] += y[: len(x) - i]
    for k, t in enumerate(times):
        if k % per_bar == 0:
            put(t, drum("kick"))
        elif per_bar == 4 and k % 4 == 2:
            put(t, drum("kick") * 0.5)
        if per_bar == 3 and k % 3 or per_bar == 4 and k % 2:
            put(t, drum("snare", seed=k))
        put(t, drum("hat", seed=k))
        put(t + b / 2, drum("hat", seed=k + 999))
    return x, times


def score(ref, got, tol=0.05):
    """음표 F1(시작 ±tol, 같은 음높이). ref와 got은 (시작초, 음높이)."""
    left, hit = list(got), 0
    for a, p in ref:
        c = [g for g in left if g[1] == p and abs(g[0] - a) <= tol]
        if c:
            left.remove(min(c, key=lambda g: abs(g[0] - a)))
            hit += 1
    return 2 * hit / max(1, len(ref) + len(got))
