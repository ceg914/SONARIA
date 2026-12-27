"""분석 계산(numpy만 사용). 시간은 분석 구간의 처음부터 잰 초로 돌려준다. check()는 취소되면 예외를 낸다."""
from __future__ import annotations

import numpy as np

from ..model.entities import CHORDS

NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])   # Krumhansl-Kessler
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
QUALITIES = ("", "m", "7", "maj7", "m7", "dim", "sus4")
BATCH = 256


def _none() -> None:
    pass


def decimate(x: np.ndarray, sr: int, check=_none) -> tuple[np.ndarray, float]:
    """20~48 kHz 사이가 되도록 정수로 나눈다. 앞뒤 지연이 없는 저역 통과를 먼저 건다."""
    q = max(1, int(sr // 20000))
    if q == 1:
        return x.astype(np.float32), float(sr)
    n = 32 * q + 1
    k = np.arange(n) - n // 2
    h = np.sinc(k * 0.9 / q) * np.blackman(n)
    h /= h.sum()
    out = []
    step = q * 65536
    pad = np.concatenate([np.zeros(n // 2), x, np.zeros(n // 2)])
    for a in range(0, len(x), step):
        check()
        out.append(np.convolve(pad[a:min(len(x), a + step) + n - 1], h, "valid")[::q])
    return np.concatenate(out).astype(np.float32) if out else np.zeros(0, np.float32), sr / q


def frames(x: np.ndarray, size: int, hop: int) -> np.ndarray:
    """가운데가 k*hop인 창들."""
    p = np.concatenate([np.zeros(size // 2, x.dtype), x, np.zeros(size, x.dtype)])
    return np.lib.stride_tricks.sliding_window_view(p, size)[: len(x) + 1: hop]


def spectra(x: np.ndarray, size: int, hop: int, check=_none):
    f, w = frames(x, size, hop), np.hanning(size).astype(np.float32)
    for a in range(0, len(f), BATCH):
        check()
        yield np.abs(np.fft.rfft(f[a:a + BATCH] * w)).astype(np.float32) * (2 / w.sum())


# ---------------------------------------------------------------- 박
ENV_LEAD = 0.012         # 창이 소리를 미리 보는 만큼 발음이 앞서 잡힌다(합성 신호로 잰 값)


def onset_envelope(x: np.ndarray, sr: float, check=_none) -> tuple[np.ndarray, np.ndarray, float]:
    """(전체 상승량, 저역 상승량, 초당 값 수). 대역별 로그 크기가 커진 양의 평균이다."""
    size = 2048 if sr > 30000 else 1024
    hop = int(round(sr / 100))
    edges = np.geomspace(40, min(10000, sr * 0.45), 41)
    fq = np.fft.rfftfreq(size, 1 / sr)
    m = np.zeros((len(fq), 40), np.float32)
    for b in range(40):
        s = (fq >= edges[b]) & (fq < edges[b + 1])
        if not s.any():
            s[np.argmin(np.abs(fq - (edges[b] + edges[b + 1]) / 2))] = True
        m[s, b] = 1 / s.sum()
    e = [s @ m for s in spectra(x, size, hop, check)]
    band = np.log1p(1000 * np.concatenate(e)) if e else np.zeros((1, 40))
    d = np.maximum(0, band[2:] - band[:-2])
    d = np.vstack([np.zeros((1, 40)), d, np.zeros((1, 40))])[: len(band)]
    return d.mean(1), d[:, edges[:-1] < 200].mean(1), sr / hop


def _local(o: np.ndarray, width: int) -> np.ndarray:
    k = np.ones(width) / width
    return np.maximum(0, o - np.convolve(np.pad(o, (width // 2, width - 1 - width // 2), "edge"), k, "valid"))


def _acf(o: np.ndarray, n: int) -> np.ndarray:
    size = 1 << int(np.ceil(np.log2(2 * len(o))))
    r = np.fft.irfft(np.abs(np.fft.rfft(o, size)) ** 2)[:n]
    return r / np.maximum(1, len(o) - np.arange(n)) / max(1e-12, r[0] / len(o))


def _at(a: np.ndarray, i: np.ndarray) -> np.ndarray:
    return np.interp(i, np.arange(len(a)), a, right=0.0)


def _local_period(o: np.ndarray, period: float, rate: float) -> np.ndarray:
    """8초 창마다 전체 박 간격과 가까운 곳에서 다시 잰 박 간격. 템포가 흔들리는 곡을 따라간다."""
    win, hop = int(8 * rate), int(2 * rate)
    if len(o) < win * 1.5:
        return np.full(len(o), period)
    lag = period * np.geomspace(0.7, 1.43, 160)
    prior = np.exp(-0.5 * (np.log2(lag / period) / 0.3) ** 2)
    at, got = [], []
    for a in range(0, len(o) - win // 2, hop):
        s = o[a:a + win]
        r = _acf(s - s.mean(), min(len(s) - 1, int(lag[-1] * 2) + 2))
        got.append(lag[int(np.argmax((_at(r, lag) + _at(r, 2 * lag)) * prior))])
        at.append(a + len(s) / 2)
    med = [float(np.median(got[max(0, i - 1): i + 2])) for i in range(len(got))]
    return np.interp(np.arange(len(o)), at, med)


def _track(o: np.ndarray, period: float, local: np.ndarray) -> np.ndarray:
    """박 추적(동적 계획법). 그 자리의 박 간격과 가까울수록 값을 준다."""
    n = len(o)
    lo, hi = max(1, int(period * 0.6)), max(2, int(period * 1.6))
    lags = np.arange(lo, hi + 1)
    ll = np.log(lags)
    score, back = o.copy(), np.full(n, -1)
    for i in range(lo, n):
        j = i - lags
        ok = j >= 0
        c = score[j[ok]] - 100 * (ll[ok] - np.log(local[i])) ** 2
        b = int(np.argmax(c))
        if c[b] > 0:
            score[i] += c[b]
            back[i] = j[ok][b]
    i = int(np.argmax(score[max(0, n - hi):])) + max(0, n - hi)
    out = []
    while i >= 0:
        out.append(i)
        i = back[i]
    return np.array(out[::-1])


def tempo(env: np.ndarray, low: np.ndarray, rate: float, check=_none) -> dict:
    """BPM 후보, 박 위치, 박자. 박이 뚜렷하지 않으면 unknown."""
    none = {"tempo": {}, "meter": {}}
    if len(env) < rate * 4 or env.max() < 1e-3:
        return none
    o = _local(env, int(rate * 0.8) | 1)
    peaks = o[1:-1][(o[1:-1] > o[:-2]) & (o[1:-1] >= o[2:])]
    if np.count_nonzero(peaks > max(0.03, 0.1 * o.max())) < 4:                       # 처음의 소리 켜짐뿐이거나 지속음뿐이다
        return none
    o = np.minimum(o / max(1e-9, np.percentile(np.sort(peaks)[-max(8, len(peaks) // 4):], 50)), 1.5)
    o = np.convolve(o, (0.25, 0.5, 0.25), "same")
    n = min(len(o) // 2, int(rate * 9))
    r = _acf(o - o.mean(), n)
    bpms = np.geomspace(45, 220, 700)
    lag = 60 * rate / bpms
    use = (1, 2, 3, 4)
    w = np.array([1, 1, 0.5, 1])
    comb = sum(wk * np.where(lag * k < n - 1, _at(r, lag * k), 0) for wk, k in zip(w, use))
    comb = comb / np.maximum(1, sum(wk * (lag * k < n - 1) for wk, k in zip(w, use)))
    score = comb * np.exp(-0.5 * (np.log2(bpms / 115) / 1.1) ** 2)
    pk = [i for i in range(1, len(score) - 1) if score[i] > score[i - 1] and score[i] >= score[i + 1] and score[i] > 0]
    pk.sort(key=lambda i: -score[i])
    if not pk:
        return none
    clarity = float(np.clip(comb[pk[0]], 0, 1))
    cands = [(float(bpms[i]), float(score[i] / score[pk[0]])) for i in pk[:4] if score[i] > 0.3 * score[pk[0]]]
    if clarity < 0.12:
        return none
    check()
    period = 60 * rate / cands[0][0]
    beats = _track(o, period, np.full(len(o), period))
    loose = _track(o, period, _local_period(o, period, rate))
    if len(loose) and o[loose].mean() > 1.1 * o[beats].mean():  # 따라가는 쪽이 발음과 뚜렷이 더 맞을 때만 흔들리는 템포로 본다
        beats = loose
    # 처음과 끝에서 소리 없이 이어 붙인 박은 버린다
    near = np.array([o[max(0, b - 3): b + 4].max() for b in beats])
    ok = np.flatnonzero(near > 0.15)
    if len(ok) < 4:
        return none
    beats, near = beats[ok[0]: ok[-1] + 1], near[ok[0]: ok[-1] + 1]
    t = np.array([_peak(o, b) for b in beats]) / rate + ENV_LEAD
    k = np.arange(len(t))
    use2 = near > 0.15
    a, b = np.polyfit(k[use2], t[use2], 1)
    resid = np.abs(t[use2] - (a * k[use2] + b))
    iv = np.diff(t[use2]) / np.diff(k[use2])
    drift = float(np.percentile(np.abs(iv / np.median(iv) - 1), 80)) if len(iv) else 0.0
    steady = bool(np.percentile(resid, 90) < 0.035)
    if steady:                                                # 템포가 일정하면 곧은 격자가 더 정확하다
        t = a * k + b
        t = t[t >= -0.02].clip(0)
        near = near[-len(t):]
    bpm = 60 / float(a if steady else np.median(iv))
    rival = max([s for c, s in cands[1:]], default=0)
    level = "clear" if clarity > 0.35 and rival < 0.8 and float(np.mean(near > 0.15)) > 0.6 else "unsure"
    out = {"certainty": level, "bpm": round(bpm, 3), "clarity": round(clarity, 3), "drift": round(0.0 if steady else max(drift, 0.001), 4),
           "beats": tuple(round(float(v), 4) for v in t), "candidates": tuple({"value": f"{c:.1f}", "score": round(s, 3)} for c, s in cands)}
    return {"tempo": out, "meter": meter(o, low, t, rate)}


def _peak(o: np.ndarray, i: int) -> float:
    a, b = max(1, i - 2), min(len(o) - 1, i + 3)
    j = a + int(np.argmax(o[a:b])) if b > a else i
    if 0 < j < len(o) - 1:
        d = o[j - 1] - 2 * o[j] + o[j + 1]
        if d < 0:
            return j + 0.5 * (o[j - 1] - o[j + 1]) / d
    return float(j)


def meter(o: np.ndarray, low: np.ndarray, beats: np.ndarray, rate: float) -> dict:
    """강한 박이 몇 박마다 오는지. 2박과 4박은 소리만으로 나누기 어려워 4로 적는다."""
    if len(beats) < 12:
        return {}
    ix = np.round(beats * rate).astype(int).clip(0, len(o) - 1)
    lw = low / max(1e-9, low.max())
    s = np.array([o[max(0, i - 3): i + 4].max() + 2 * lw[max(0, i - 3): i + 4].max() for i in ix])
    if s.std() < 0.08 * max(1e-9, s.mean()):
        return {}
    best = []
    for n in (2, 3, 4):
        m = len(s) // n * n
        g = s[:m].reshape(-1, n).mean(0)
        # 묶음이 크면 우연히도 커지므로 자유도로 나눈 설명량을 쓴다
        f = m / n * ((g - s[:m].mean()) ** 2).sum() / max(1, n - 1) / max(1e-9, ((s[:m].reshape(-1, n) - g) ** 2).sum() / max(1, m - n) + 1e-4)
        best.append((f, n, int(np.argmax(g))))
    f, n, phase = max(best)
    if f < 6:
        return {}
    if n == 2:
        four = next(b for b in best if b[1] == 4)
        n, phase = 4, four[2] if four[2] % 2 == phase else phase
        level = "unsure"
    else:
        level = "clear" if f > 20 and f > 2 * max(b[0] for b in best if b[1] != n and not (n == 4 and b[1] == 2)) else "unsure"
    return {"certainty": level, "numerator": n, "downbeat": phase, "contrast": round(float(min(f, 1e4)), 2)}


# ---------------------------------------------------------------- 음높이 분포, 조성, 화성
def chromagram(x: np.ndarray, sr: float, check=_none) -> tuple[np.ndarray, np.ndarray, float]:
    """(시간별 12음 크기, 저음 12음 크기, 초당 값 수). 스펙트럼 봉우리만 세고 전체 조율 차이를 먼저 맞춘다."""
    size = 8192 if sr <= 30000 else 16384
    hop = int(round(sr / 10))
    fq = np.fft.rfftfreq(size, 1 / sr)
    lo, hi = np.searchsorted(fq, 55), np.searchsorted(fq, 2200)
    rows, peaks = [], []
    for s in spectra(x, size, hop, check):
        for f in s:
            m = f[lo:hi]
            top = m.max() if len(m) else 0
            i = np.flatnonzero((m[1:-1] > m[:-2]) & (m[1:-1] >= m[2:]) & (m[1:-1] > max(1e-4, top * 0.03))) + 1 + lo
            if len(i):
                a, b, c = np.log(f[i - 1] + 1e-9), np.log(f[i] + 1e-9), np.log(f[i + 1] + 1e-9)
                p = i + 0.5 * (a - c) / (a - 2 * b + c - 1e-12)
                peaks.append((69 + 12 * np.log2(np.clip(p, 1, None) * sr / size / 440), np.sqrt(f[i])))
            else:
                peaks.append((np.zeros(0), np.zeros(0)))
    al = np.concatenate([p for p, _ in peaks]) if peaks else np.zeros(0)
    aw = np.concatenate([w for _, w in peaks]) if peaks else np.zeros(0)
    tune = float(np.angle((aw * np.exp(2j * np.pi * al)).sum()) / 2 / np.pi) if len(al) else 0.0
    bass = []
    for p, w in peaks:
        q = np.round(p - tune)
        good = np.abs(p - tune - q) < 0.35
        pc = q[good].astype(int) % 12
        rows.append(np.bincount(pc, w[good], 12))
        deep = good & (p < 52)
        bass.append(np.bincount(q[deep].astype(int) % 12, w[deep], 12))
    return np.array(rows).reshape(-1, 12), np.array(bass).reshape(-1, 12), sr / hop


def _corr(a, b):
    a, b = a - a.mean(), b - b.mean()
    return float(a @ b / max(1e-12, np.sqrt((a @ a) * (b @ b))))


def key(chroma: np.ndarray) -> dict:
    total = chroma.sum(0)
    if total.sum() < 1e-6:
        return {}
    c = np.array([r / max(1e-9, r.sum()) for r in chroma if r.sum() > 0]).mean(0)
    def outside(t, m):                                        # 음계 밖 소리의 비율. 단조는 올린 6·7음도 음계로 친다
        return float(sum(c[k] for k in range(12) if (k - t) % 12 not in ((0, 2, 4, 5, 7, 9, 11) if m == "major" else (0, 2, 3, 5, 7, 8, 9, 10, 11))))
    sc = sorted(((_corr(np.roll(p, t), c) - outside(t, m), t, m) for t in range(12) for p, m in ((MAJOR, "major"), (MINOR, "minor"))), reverse=True)
    cands = tuple({"value": f"{NAMES[t]} {m}", "score": round(r, 3)} for r, t, m in sc[:4])
    (r, t, m), margin = sc[0], sc[0][0] - sc[1][0]
    if r < 0.5 or np.count_nonzero(c > 0.02) < 4:             # 음이 네 가지보다 적으면 조성을 가릴 근거가 없다
        return {"candidates": cands}
    return {"certainty": "clear" if r > 0.7 and margin > 0.08 else "unsure", "tonic": NAMES[t], "mode": m, "margin": round(margin, 3),
            "candidates": cands}


def _templates() -> tuple[np.ndarray, list]:
    rows, names = [], []
    for q in QUALITIES:
        for root in range(12):
            v = np.zeros(12)
            for iv in CHORDS[q]:                              # 배음(5도와 장3도)이 함께 울리는 만큼 넣는다
                for d, a in ((0, 1.0), (7, 0.25), (4, 0.1)):
                    v[(root + iv + d) % 12] += a
            rows.append(v / np.linalg.norm(v))
            names.append((root, q))
    return np.array(rows), names


def chords(chroma: np.ndarray, bass: np.ndarray, rate: float, beats, length: float) -> list[dict]:
    """박(없으면 0.5초)마다 가장 가까운 코드. 같은 코드는 잇고 자주 바뀌는 것은 누른다."""
    if len(beats) >= 4:
        b = [t for t in beats if 0 < t < length]
        edges = np.array([0.0, *(b if not b or b[0] > 0.05 else b[1:]), length])
    else:
        edges = np.append(np.arange(0, length - 0.25, 0.5), length)
    T, names = _templates()
    loud = np.percentile(chroma.sum(1), 95) if len(chroma) else 0
    n, S = len(edges) - 1, len(names) + 1
    obs = np.zeros((n, S))
    for i in range(n):
        a, b = edges[i] * rate, edges[i + 1] * rate
        # 경계 근처 창에는 옆 코드가 섞이므로 가운데를 쓴다
        m = (b - a) * 0.2
        fr = slice(int(np.ceil(a + m)), max(int(np.ceil(a + m)) + 1, int(b - m) + 1))
        c, lw = chroma[fr].sum(0), bass[fr].sum(0)
        k = max(1, len(chroma[fr]))
        if c.sum() / k < 0.08 * loud or c.sum() < 1e-6 or np.count_nonzero(c > 0.1 * c.max()) < 2:
            obs[i, -1] = 1.0
            continue
        c = np.sqrt(c / c.max())
        s = T @ (c / np.linalg.norm(c))
        if lw.sum() > 0:
            s += 0.06 * np.array([lw[r] for r, _ in names]) / lw.max()
        s -= np.array([0 if q in ("", "m") else 0.02 for _, q in names])
        obs[i, :-1] = s
        obs[i, -1] = 0.72
    move = 0.05
    score, back = obs[0].copy(), []
    for i in range(1, n):
        j = int(np.argmax(score))
        stay = score >= score[j] - move
        back.append(np.where(stay, np.arange(S), j))
        score = np.where(stay, score, score[j] - move) + obs[i]
    path = [int(np.argmax(score))]
    for bk in reversed(back):
        path.append(int(bk[path[-1]]))
    path.reverse()
    out: list[dict] = []
    for i, s in enumerate(path):
        alt = np.delete(obs[i], s).max()
        good = obs[i, s] - alt > 0.02 and obs[i, s] > 0.85
        if out and out[-1]["_s"] == s:
            out[-1]["end_s"] = float(edges[i + 1])
            out[-1]["_g"].append(good)
        else:
            out.append({"_s": s, "_g": [good], "start_s": float(edges[i]), "end_s": float(edges[i + 1])})
    for c in out:
        s, g = c.pop("_s"), c.pop("_g")
        root, q = names[s] if s < len(names) else (None, "")
        c.update(root=None if root is None else NAMES[root], quality=q, certainty="clear" if np.mean(g) > 0.6 else "unsure",
                 start_s=round(c["start_s"], 4), end_s=round(c["end_s"], 4))
    return out if any(c["root"] for c in out) else []


# ---------------------------------------------------------------- 단선율
FMIN, FMAX, CANDS = 50.0, 2200.0, 5
UNVOICED = 0.28


def pitch_track(x: np.ndarray, sr: float, check=_none) -> tuple[np.ndarray, float]:
    """10 ms마다의 음높이(MIDI 번호, 없으면 nan). YIN의 후보 여러 개를 비터비로 잇는다."""
    W, tmax, hop = int(sr * 0.046), int(sr / FMIN), int(round(sr / 100))
    tmin = max(2, int(sr / FMAX))
    size = W + tmax
    nfft = 1 << int(np.ceil(np.log2(size + W)))
    f = frames(x.astype(np.float64), size, hop)
    n = len(f)
    pit, cost = np.full((n, CANDS), np.nan), np.full((n, CANDS), 9.0)
    lvl = np.zeros(n)
    taus = np.arange(tmax)
    for a in range(0, n, BATCH):
        check()
        g = f[a:a + BATCH]
        cs = np.concatenate([np.zeros((len(g), 1)), np.cumsum(g ** 2, 1)], 1)
        e0, et = cs[:, W:W + 1], cs[:, W: W + tmax] - cs[:, :tmax]
        r = np.fft.irfft(np.fft.rfft(g, nfft) * np.conj(np.fft.rfft(g[:, :W], nfft)), nfft)[:, :tmax]
        d = np.maximum(0, e0 + et - 2 * r)
        d[:, 0] = 0
        cm = d * taus / np.maximum(1e-12, np.cumsum(d, 1))
        cm[:, 0] = 1
        lvl[a:a + len(g)] = np.sqrt(cs[:, -1] / size)
        mid = cm[:, 1:-1]
        low = (mid < cm[:, :-2]) & (mid <= cm[:, 2:]) & (mid < 0.5)
        low[:, : tmin - 1] = False
        for i in np.flatnonzero(low.any(1)):
            t = np.flatnonzero(low[i]) + 1
            y0, y1, y2 = cm[i, t - 1], cm[i, t], cm[i, t + 1]
            den = y0 - 2 * y1 + y2
            sh = np.where(den > 1e-12, 0.5 * (y0 - y2) / np.maximum(den, 1e-12), 0)
            v = np.maximum(0, y1 - 0.25 * (y0 - y2) * sh)
            c = v + 0.06 * np.log2(t / t[0])                   # 한 옥타브 아래로 떨어지지 않게 짧은 주기를 조금 더 친다
            k = np.argsort(c)[:CANDS]
            pit[a + i, :len(k)] = 69 + 12 * np.log2(sr / (t[k] + sh[k]) / 440)
            cost[a + i, :len(k)] = c[k]
    quiet = lvl < max(1e-4, np.percentile(lvl, 95) * 0.01) if n else lvl
    cost[quiet] = 9.0
    S = CANDS + 1
    acc = np.append(cost[0], UNVOICED) if n else np.zeros(S)
    back = np.zeros((n, S), int)
    prev = pit[0] if n else None
    for i in range(1, n):
        if i % 2048 == 0:
            check()
        tr = np.full((S, S), 0.12)
        tr[-1, -1] = 0
        j = np.abs(prev[:, None] - pit[i][None, :])
        tr[:-1, :-1] = np.where(np.isnan(j), 5, np.minimum(0.3, 0.12 * j))
        tot = acc[:, None] + tr
        back[i] = tot.argmin(0)
        acc = tot.min(0) + np.append(cost[i], UNVOICED)
        prev = pit[i]
    out = np.full(n, np.nan)
    s = int(acc.argmin()) if n else 0
    for i in range(n - 1, -1, -1):
        out[i] = pit[i, s] if s < CANDS else np.nan
        s = int(back[i, s])
    return out, sr / hop


def level_db(x: np.ndarray, sr: float, hop_s: float = 0.005, win_s: float = 0.02) -> np.ndarray:
    hop, win = int(round(sr * hop_s)), int(sr * win_s)
    c = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    k = np.arange(0, len(x) + 1, hop)
    a, b = np.clip(k - win // 2, 0, len(x)), np.clip(k + win // 2, 0, len(x))
    return 10 * np.log10(np.maximum(1e-10, (c[b] - c[a]) / np.maximum(1, b - a)))


RISE_DB, MIN_NOTE = 6.0, 0.06


def melody(x: np.ndarray, sr: float, check=_none) -> dict:
    """음표 목록. 음높이가 반음 넘게 옮겨 가거나, 같은 음이라도 소리가 60 ms 안에 6 dB 넘게 다시 커지면 새 음이다."""
    p, rate = pitch_track(x, sr, check)
    v = ~np.isnan(p)
    lv = level_db(x, sr)
    loud = np.percentile(lv, 95) if len(lv) else -100
    lrate = 200.0 * (sr * 0.005 / round(sr * 0.005))
    sounding = np.interp(np.arange(len(p)) / rate * lrate, np.arange(len(lv)), lv) > loud - 40 if len(lv) else v
    ratio = float(v[sounding].mean()) if sounding.any() else 0.0
    if not v.any() or loud < -80:
        return {"method": "mono", "voiced": round(ratio, 3)}
    # 비브라토 한 바퀴쯤(180 ms)을 고른 음높이. 멀리 뛴 값은 섞지 않는다
    k = np.arange(-9, 10)
    w = np.where(((ix := np.arange(len(p))[:, None] + k) >= 0) & (ix < len(p)), p[ix.clip(0, len(p) - 1)], np.nan)
    w[~(np.abs(w - p[:, None]) < 1.5)] = np.nan
    cnt = np.maximum(1, (~np.isnan(w)).sum(1))
    smooth = np.where(v, np.nansum(w, 1) / cnt, np.nan)
    tune = float(np.angle(np.exp(2j * np.pi * smooth[v]).sum()) / 2 / np.pi)

    def center(a):                                             # 새 음의 음높이: 처음 180 ms 가운데 첫머리와 가까운 값의 평균
        q = p[a: a + 18]
        q = q[np.abs(q - np.nanmedian(p[a: a + need])) < 1.5]
        return int(round(float(np.mean(q)) - tune)) if len(q) else int(round(p[a] - tune))
    # 다시 치는 자리: 직전 60 ms의 바닥에서 얼마나 올랐는가
    back = 12
    floor = np.array([lv[max(0, i - back): i + 1].min() for i in range(len(lv))])
    rise = lv - floor
    hits, i = [], 0
    while i < len(rise):
        if rise[i] > RISE_DB and lv[i] > loud - 40:
            j = i
            while j + 1 < len(rise) and rise[j + 1] > RISE_DB * 0.5:
                j += 1
            seg = np.diff(lv[max(0, i - back): j + 1])
            hits.append((max(0, i - back) + int(np.argmax(seg)) + 0.5) / lrate if len(seg) else i / lrate)
            i = j + 1
        else:
            i += 1
    # 음높이로 나누기. 떨림(비브라토)이 옆 음을 잠깐 넘어가도 나누지 않는다
    need = max(2, int(0.04 * rate))
    segs, cur, away = [], None, 0
    for i in range(len(p)):
        if not v[i]:
            if cur is not None and (i + need > len(p) or not v[i: i + need].any()):
                segs.append([cur[0], i, cur[1]])
                cur = None
            continue
        m = p[i] - tune
        if cur is None:
            cur, away = [i, center(i)], 0
        elif abs(m - cur[1]) > 0.7 and abs(smooth[i] - tune - cur[1]) > 0.5:
            away += 1
            if away >= need:
                a = i - away + 1
                segs.append([cur[0], a, cur[1]])
                cur, away = [a, center(a)], 0
        else:
            away = 0
    if cur is not None:
        segs.append([cur[0], len(p), cur[1]])
    notes = []
    for a, b, m in segs:
        a, b = a / rate, b / rate
        near = [h for h in hits if abs(h - a) < 0.07]
        if near:
            a = min(near, key=lambda h: abs(h - a))
        cuts = [a, *(h for h in hits if a + 0.05 < h < b - 0.05), b]
        for s, e in zip(cuts, cuts[1:]):
            if e - s >= MIN_NOTE:
                notes.append([s, e, m])
    merged: list = []
    for s, e, m in notes:                                      # 같은 음이 끊김 없이 이어지고 다시 친 흔적이 없으면 한 음이다
        if merged and merged[-1][2] == m and s - merged[-1][1] < 0.03 and not any(abs(h - s) < 0.02 for h in hits):
            merged[-1][1] = e
        else:
            merged.append([s, e, m])
    out = []
    for s, e, m in merged:
        q = p[int(s * rate): max(int(s * rate) + 1, int(e * rate))]
        q = q[~np.isnan(q)]
        q = q[np.abs(q - tune - m) < 1.5]
        if not len(q) or not 0 <= m <= 127:
            continue
        top = lv[int(s * lrate): max(int(s * lrate) + 1, int(e * lrate))].max()
        off = float(np.median(q)) - m
        wide = float(np.percentile(q, 95) - np.percentile(q, 5)) * 100
        out.append({"start_s": round(s, 4), "end_s": round(e, 4), "pitch": int(m), "velocity": int(np.clip(round(100 + (top - loud) * 1.6), 20, 120)),
                    "cents": round(float(np.clip(off * 100, -100, 100)), 1), "bend_cents": round(wide, 1),
                    "certainty": "clear" if e - s >= 0.09 and len(q) >= 0.6 * (e - s) * rate else "unsure"})
    sure = float(np.mean([n["certainty"] == "clear" for n in out])) if out else 0.0
    if ratio < 0.3 or not out:                                 # 타악기의 짧은 울림을 선율로 적지 않는다
        return {"method": "mono", "voiced": round(ratio, 3)}
    return {"method": "mono", "voiced": round(ratio, 3), "notes": tuple(out),
            "certainty": "clear" if ratio > 0.85 and sure > 0.8 else "unsure"}


# ---------------------------------------------------------------- 소리의 성격, 음압, 반복
def loudness(x: np.ndarray, sr: int, check=_none) -> float | None:
    """통합 음량(LUFS, BS.1770 문턱). 가중은 주파수 영역에서 건다."""
    n, hop = int(sr * 0.4), int(sr * 0.1)
    if len(x) < n:
        return None
    w = 2j * np.pi * np.fft.rfftfreq(n, 1 / sr)
    z1 = np.exp(-w / sr)

    def biquad(b, a):
        return (b[0] + b[1] * z1 + b[2] * z1 ** 2) / (a[0] + a[1] * z1 + a[2] * z1 ** 2)
    K = np.tan(np.pi * 1681.974450955533 / sr)
    Vh, Q = 10 ** (3.999843853973347 / 20), 0.7071752369554196
    Vb = Vh ** 0.4996667741545416
    a0 = 1 + K / Q + K * K
    h = biquad(((Vh + Vb * K / Q + K * K) / a0, 2 * (K * K - Vh) / a0, (Vh - Vb * K / Q + K * K) / a0), (1, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0))
    K, Q = np.tan(np.pi * 38.13547087602444 / sr), 0.5003270373238773
    a0 = 1 + K / Q + K * K
    g = np.abs(h * biquad((1, -2, 1), (1, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0))) ** 2
    dbl = np.full(len(g), 2.0)
    dbl[0] = 1
    if n % 2 == 0:
        dbl[-1] = 1
    p = []
    for i in range(0, len(x) - n + 1, hop):
        if i % (hop * 64) == 0:
            check()
        p.append(float((np.abs(np.fft.rfft(x[i:i + n], axis=0)) ** 2 * (g * dbl)[:, None]).sum()) / n / n)
    p = np.array(p)
    p = p[p > 10 ** ((-70 + 0.691) / 10)]
    if not len(p):
        return None
    p = p[p > p.mean() * 0.1]
    return round(float(-0.691 + 10 * np.log10(p.mean())), 2)


def sound(x: np.ndarray, sr: float, env: np.ndarray, erate: float, chroma: np.ndarray, voiced: float | None) -> dict:
    """치거나 뜯는 소리, 끌리는 소리, 음높이 없는 소리를 나눈다. 근거가 엇갈리면 mixed."""
    lv = level_db(x, sr, 0.01, 0.03)
    if not len(lv) or lv.max() < -70:
        return {}
    spec = np.zeros(2049)
    flat, k = [], 0
    for s in spectra(x, 4096, 8192):
        spec += (s ** 2).sum(0)
        for f in s:
            if f.max() > 1e-4:
                q = f[20:1500] ** 2 + 1e-14
                flat.append(np.exp(np.log(q).mean()) / q.mean())
        k += len(s)
    fq = np.fft.rfftfreq(4096, 1 / sr)
    tot = max(1e-20, spec.sum())
    out = {"centroid_hz": round(float((spec * fq).sum() / tot), 1),
           "bands": tuple(round(float(spec[a & b].sum() / tot), 3) for a, b in ((fq < 250, fq >= 0), (fq >= 250, fq < 4000), (fq >= 4000, fq > 0)))}
    noisy = float(np.median(flat)) if flat else 0.0
    pitched = voiced if voiced is not None and voiced > 0.5 else float(np.clip(1 - noisy * 8, 0, 1))
    out["pitched"] = round(pitched, 3)
    # 발음 뒤 소리가 줄어드는 빠르기. 다음 발음 전까지만 본다
    o = _local(env, int(erate * 0.5) | 1)
    th = max(0.05, o.max() * 0.35)
    on = [i for i in range(1, len(o) - 1) if o[i] > th and o[i] >= o[i - 1] and o[i] > o[i + 1]]
    on = [a for a, b in zip(on, [-99, *on]) if a - b > erate * 0.08]
    slopes = []
    for a, b in zip(on, [*on[1:], len(o)]):
        a, b = a / erate, min(b / erate, a / erate + 1.2)
        seg = lv[int((a + 0.05) * 100): int((b - 0.04) * 100)]
        if len(seg) >= 8:
            i = np.arange(len(seg)) / 100
            slopes.append(float(np.polyfit(i, np.maximum(seg, seg.max() - 50), 1)[0]))
    if not slopes:
        return out
    d = float(np.median(slopes))
    out["decay_db_s"] = round(d, 1)
    if pitched < 0.4:
        kind, sure = ("percussive", d < -40) if d < -15 else ("unknown", False)
    elif d < -9:
        kind, sure = "decaying", d < -14 and np.percentile(slopes, 75) < -6
    elif d > -5:
        kind, sure = "sustained", np.percentile(slopes, 25) > -9
    else:
        kind, sure = "mixed", False
    out.update(kind=kind, certainty="unknown" if kind == "unknown" else "clear" if sure and len(slopes) >= 4 else "unsure")
    return out


def sections(chroma: np.ndarray, rate: float, env: np.ndarray, erate: float, edges: list[float]) -> list[dict]:
    """같은 크기로 자른 묶음끼리 음높이 흐름과 발음 모양을 견줘 비슷하면 같은 글자를 붙인다."""
    if len(edges) < 3:
        return []
    feats = []
    for a, b in zip(edges, edges[1:]):
        i = np.linspace(a * rate, b * rate, 17)[:-1]
        c = np.array([chroma[int(p): max(int(p) + 1, int(q))].mean(0) if int(p) < len(chroma) else np.zeros(12) for p, q in zip(i, [*i[1:], b * rate])])
        j = np.linspace(a * erate, b * erate, 65)
        e = np.array([env[int(p): max(int(p) + 1, int(q))].mean() if int(p) < len(env) else 0 for p, q in zip(j, j[1:])])
        feats.append((c.ravel() / max(1e-9, np.linalg.norm(c)), (e - e.mean()) / max(1e-9, np.linalg.norm(e - e.mean()))))
    labels, heads = [], []
    for c, e in feats:
        s = [0.75 * float(c @ hc) + 0.25 * float(e @ he) for hc, he in heads]
        if s and max(s) > 0.85:
            labels.append(int(np.argmax(s)))
        else:
            labels.append(len(heads))
            heads.append((c, e))
    if len(heads) == len(labels):                              # 되풀이가 하나도 없으면 구조라고 부를 근거가 없다
        return []
    name = lambda k: chr(65 + k % 26) + (str(k // 26) if k >= 26 else "")
    return [{"start_s": round(a, 4), "end_s": round(b, 4), "label": name(k)} for a, b, k in zip(edges, edges[1:], labels)]
