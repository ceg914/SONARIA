"""음량 표시용 계산(BS.1770-4, EBU R128). 엔진이 100 ms마다 주는 K 가중 평균 제곱을 모아 LUFS로 바꾼다.

K 가중 에너지 한 칸은 LUFS가 아니다. 순간은 0.4초, 단기는 3초를 모은 값이고 통합은 -70 LUFS와 -10 LU 문턱을 거친다.
"""
from __future__ import annotations

import math

import numpy as np


def lufs(z: float) -> float | None:
    return -0.691 + 10.0 * math.log10(z) if z > 1e-12 else None


class LoudnessMeter:
    HIST = 1 << 17          # 100 ms × 131,072 = 약 3.6시간

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._last: list[float] = []            # 최근 3초(100 ms 칸)
        self._win = np.empty(1024)              # 0.4초 창(0.1초 간격)의 평균. -70 LUFS보다 큰 것만
        self._n = 0
        self.max_true_peak = 0.0
        self.max_short: float | None = None

    def add(self, blocks, true_peak: float = 0.0) -> None:
        self.max_true_peak = max(self.max_true_peak, float(true_peak))
        for b in blocks:
            self._last.append(float(b))
            del self._last[:-30]
            if len(self._last) >= 4:
                m = sum(self._last[-4:]) / 4
                if m > 10 ** ((-70 + 0.691) / 10) and self._n < self.HIST:
                    if self._n == len(self._win):
                        self._win = np.concatenate([self._win, np.empty(len(self._win))])
                    self._win[self._n] = m
                    self._n += 1
            if len(self._last) == 30:
                s = lufs(sum(self._last) / 30)
                if s is not None and (self.max_short is None or s > self.max_short):
                    self.max_short = s

    def momentary(self) -> float | None:
        return lufs(sum(self._last[-4:]) / 4) if len(self._last) >= 4 else None

    def short_term(self) -> float | None:
        return lufs(sum(self._last) / 30) if len(self._last) == 30 else None

    def integrated(self) -> float | None:
        if not self._n:
            return None
        w = self._win[:self._n]
        return lufs(float(w[w > w.mean() * 0.1].mean()))


def true_peak(x: np.ndarray) -> float:
    """4배 보간 트루 피크(선형). 엔진 미터와 같은 65탭 필터를 쓴다."""
    m = np.arange(65) - 32
    h = np.sinc(m / 4) * (0.42 + 0.5 * np.cos(np.pi * m / 33) + 0.08 * np.cos(2 * np.pi * m / 33))
    h *= 4 / h.sum()
    x = x[:, None] if x.ndim == 1 else x
    return max((float(np.abs(np.convolve(x[:, c].astype(np.float64), h[p::4])).max()) for c in range(x.shape[1]) for p in range(4)), default=0.0) if len(x) else 0.0


def db(x: float) -> float:
    return 20.0 * math.log10(x) if x > 1e-9 else -144.0
