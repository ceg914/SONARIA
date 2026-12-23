"""음높이 추정: 기대하는 음을 쓰지 않고, 들리는 배음들을 가장 잘 설명하는 기본 주파수를 고른다(명세 4판 PE-02).

후보마다 두 가지를 곱한다. ① 들리는 봉우리의 에너지 가운데 그 음의 배음으로 설명되는 몫 ② 그 음이라면 있어야 할 배음 가운데 실제로 있는 몫.
①만 보면 잡음 봉우리까지 설명하는 지나치게 낮은 음을 고르고, ②만 보면 기본음이 약한 음을 놓친다.
홀수 배음만 센 소리(클라리넷형)가 있어 ②는 홀수 배음만 센 것으로도 한 번 더 따진다. 점수가 비슷하면 높은 음을 고른다.
"""
from __future__ import annotations

import numpy as np

LO, HI = 25.0, 4500.0
FLOOR_DB = -40.0  # 가장 센 배음보다 이만큼 작은 봉우리까지 본다
STRONG_DB = -25.0  # 어디까지의 배음이 있어야 하는지는 이보다 센 봉우리로 정한다
MUST_DB = -12.0  # 이보다 센 봉우리를 설명하지 못하면 하나마다 점수를 0.8배로 깎는다
TIE = 0.95  # 점수가 가장 좋은 것의 95% 안이면 높은 음


def peaks(x: np.ndarray, sr: int) -> list[tuple[float, float]]:
    """(주파수, 진폭) 목록. 진폭은 가장 센 것이 1."""
    m = (x.mean(axis=1) if x.ndim == 2 else x).astype(np.float64)
    m = m - m.mean()
    n, size = len(m), 4 * len(m)
    sp = np.abs(np.fft.rfft(m * np.hanning(n), size))
    hz = sr / size
    top = min(int(12000 / hz), len(sp) - 2)
    a = max(int(LO * 0.9 / hz), 2)
    near = max(int(2.0 * sr / n / hz), 1)  # 창의 주엽 반폭. 이 안에서 가장 큰 점만 봉우리로 본다
    lim, out = sp[a:top].max() * 10 ** (FLOOR_DB / 20), []
    for i in np.nonzero((sp[a:top] >= lim) & (sp[a:top] >= sp[a - 1:top - 1]) & (sp[a:top] > sp[a + 1:top + 1]))[0] + a:
        if sp[i] < sp[max(i - near, 0):i + near + 1].max():
            continue
        p, q, r = np.log(sp[i - 1:i + 2] + 1e-30)
        out.append(((i + 0.5 * (p - r) / (p - 2 * q + r)) * hz, float(sp[i])))
    big = max((v for _, v in out), default=1.0)
    return [(f, v / big) for f, v in sorted(out, key=lambda t: -t[1])[:24]]


def matched(ps, f: float) -> dict[int, tuple[float, float]]:
    """배음 번호 → (주파수, 진폭). 현의 배음은 위로 갈수록 조금 벌어지므로 허용 폭을 넓힌다."""
    at = {}
    for p, v in ps:
        k = round(p / f)
        if k >= 1 and abs(p / f - k) <= min(0.03 * k, 0.15) and v > at.get(k, (0, 0))[1]:
            at[k] = (p, v)
    return at


def score(ps, f: float) -> float:
    at = matched(ps, f)
    strong = [k for k, (_, v) in at.items() if v >= 10 ** (STRONG_DB / 20)]
    if not strong:
        return 0.0
    top = max(strong)
    need = [range(1, top + 1)] + ([range(1, top + 1, 2)] if top % 2 else [])
    present = max(sum(k in at for k in r) / len(r) for r in need)
    used = {p for p, _ in at.values()}
    lost = sum(v >= 10 ** (MUST_DB / 20) and p not in used for p, v in ps)
    return sum(v * v for _, v in at.values()) / sum(v * v for _, v in ps) * present ** 0.5 * 0.8 ** lost


def estimate(x: np.ndarray, sr: int) -> dict | None:
    """{"hz", "score", "fundamental_db"(가장 센 배음 대비), "strongest"(가장 센 배음의 번호)}. 못 구하면 None."""
    if len(x) < 0.04 * sr:
        return None
    ps = peaks(x, sr)
    if not ps:
        return None
    sc = {f: score(ps, f) for f in {p / n for p, v in ps[:8] for n in range(1, 13) if LO <= p / n <= HI}}
    if not sc or max(sc.values()) <= 0:
        return None
    best = max(f for f, v in sc.items() if v >= TIE * max(sc.values()))
    at = matched(ps, best)
    base = at.get(1, (0, 1e-6))
    # 기본음이 웬만큼 있으면 그 봉우리, 없으면 센 배음들이 말하는 값의 중앙값
    hz = base[0] if base[1] >= 10 ** (-30 / 20) else float(np.median([p / k for k, (p, v) in at.items() if v >= 10 ** (-30 / 20)]))
    return {"hz": float(hz), "score": round(sc[best], 3), "fundamental_db": round(20 * np.log10(base[1]), 1), "strongest": max(at, key=lambda k: at[k][1])}


def cents(hz: float, midi: int) -> float:
    return float(1200 * np.log2(hz / (440 * 2 ** ((midi - 69) / 12))))
