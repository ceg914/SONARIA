"""시간 모델: 960 PPQ 정수 tick, 템포 맵, 박자 맵, 조성 맵, tick ↔ 초 ↔ 샘플 변환.

tick → 샘플 계산은 네이티브 엔진(`native/engine/tempo_map.cpp`)과 같은 배정밀도 연산 순서를 쓴다.
그래야 GUI·프로젝트 코어가 계산한 위치와 엔진이 재생하는 위치가 같다(시험 S1-03a).

샘플 → tick은 "그 샘플보다 늦지 않게 시작하는 마지막 tick"이다. tick → 샘플이 반올림하므로 단순 내림으로 구하면
왕복이 어긋날 수 있어, 내림 값 주변을 확인해 보정한다(엔진 PoC의 `sampleToTick`은 단순 내림이다: TECHNICAL_DEBT 참고).
"""
from __future__ import annotations

import bisect
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PPQ = 960
BPM_MIN = 20.0
BPM_MAX = 400.0
DENOMINATORS = (1, 2, 4, 8, 16, 32)
TONICS = ("C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G", "G#", "Ab", "A", "A#", "Bb", "B")
MODES = ("major", "minor", "dorian", "phrygian", "lydian", "mixolydian", "aeolian", "locrian")


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class TempoPoint(_Frozen):
    tick: int = Field(ge=0)
    bpm: float = Field(ge=BPM_MIN, le=BPM_MAX)


class MeterPoint(_Frozen):
    tick: int = Field(ge=0)
    numerator: int = Field(ge=1, le=32)
    denominator: Literal[1, 2, 4, 8, 16, 32]


class KeyPoint(_Frozen):
    tick: int = Field(ge=0)
    tonic: Literal[TONICS]  # type: ignore[valid-type]
    mode: Literal[MODES]  # type: ignore[valid-type]


class TimeMapError(ValueError):
    """맵 검증 실패. args[0]은 문자열 리소스 키, args[1]은 매개변수."""

    def __init__(self, code: str, **params):
        super().__init__(code, params)
        self.code = code
        self.params = params


def _check_points(points, what: str) -> None:
    if not points:
        raise TimeMapError("error.time.empty_map", map=what)
    if points[0].tick != 0:
        raise TimeMapError("error.time.first_not_zero", map=what)
    for a, b in zip(points, points[1:]):
        if b.tick <= a.tick:
            raise TimeMapError("error.time.not_increasing", map=what, tick=b.tick)


class TempoMap:
    """계단식 템포(구간마다 일정). 선형 템포 변화(가속·감속)는 STEP 4 이후."""

    def __init__(self, points: list[TempoPoint], sample_rate: float = 48000.0, ppq: int = PPQ):
        _check_points(points, "tempo")
        if not (sample_rate > 0 and math.isfinite(sample_rate)):
            raise TimeMapError("error.time.sample_rate", value=sample_rate)
        self.points = list(points)
        self.sample_rate = float(sample_rate)
        self.ppq = int(ppq)
        self._ticks: list[int] = []
        self._spt: list[float] = []
        self._start: list[float] = []
        start = 0.0
        for i, p in enumerate(self.points):
            spt = (60.0 * self.sample_rate) / (p.bpm * float(self.ppq))  # 엔진과 같은 연산 순서
            self._ticks.append(p.tick)
            self._spt.append(spt)
            self._start.append(start)
            if i + 1 < len(self.points):
                start += float(self.points[i + 1].tick - p.tick) * spt
        # 구간 시작의 정수 샘플(샘플 → tick 탐색용)
        self._start_int = [self.tick_to_sample(t) for t in self._ticks]

    # ---- tick → 시간
    def _seg(self, tick: int) -> int:
        return bisect.bisect_right(self._ticks, tick) - 1

    def tick_to_sample_exact(self, tick: int) -> float:
        if tick < 0:
            raise TimeMapError("error.time.negative", value=tick)
        i = self._seg(tick)
        return self._start[i] + float(tick - self._ticks[i]) * self._spt[i]

    def tick_to_sample(self, tick: int) -> int:
        return int(math.floor(self.tick_to_sample_exact(tick) + 0.5))

    def tick_to_seconds(self, tick: int) -> float:
        return self.tick_to_sample_exact(tick) / self.sample_rate

    def bpm_at(self, tick: int) -> float:
        return self.points[self._seg(max(0, tick))].bpm

    # ---- 시간 → tick
    def sample_to_tick(self, sample: int) -> int:
        """tick_to_sample(t) <= sample인 가장 큰 t."""
        if sample < 0:
            raise TimeMapError("error.time.negative", value=sample)
        i = bisect.bisect_right(self._start_int, sample) - 1
        t = self._ticks[i] + int(math.floor((sample - self._start[i]) / self._spt[i] + 1e-9))
        while self.tick_to_sample(t + 1) <= sample:
            t += 1
        while t > 0 and self.tick_to_sample(t) > sample:
            t -= 1
        return t

    def seconds_to_tick(self, seconds: float) -> int:
        """tick_to_seconds(t) <= seconds(+1 ns 허용)인 가장 큰 t."""
        if seconds < 0 or not math.isfinite(seconds):
            raise TimeMapError("error.time.negative", value=seconds)
        x = seconds * self.sample_rate
        i = bisect.bisect_right(self._start, x + 1e-9 * self.sample_rate) - 1
        t = self._ticks[i] + int(math.floor((x - self._start[i]) / self._spt[i] + 1e-9))
        eps = 1e-9
        while self.tick_to_seconds(t + 1) <= seconds + eps:
            t += 1
        while t > 0 and self.tick_to_seconds(t) > seconds + eps:
            t -= 1
        return t


class MeterMap:
    """박자표. 바뀌는 지점은 앞 박자의 마디 경계여야 한다. 마디·박 번호는 1부터."""

    def __init__(self, points: list[MeterPoint], ppq: int = PPQ):
        _check_points(points, "meter")
        self.points = list(points)
        self.ppq = ppq
        self._bar_index: list[int] = []  # 각 지점이 시작하는 마디 번호(0부터)
        bar = 0
        for i, p in enumerate(self.points):
            if i > 0:
                prev = self.points[i - 1]
                span = p.tick - prev.tick
                if span % self.ticks_per_bar(prev) != 0:
                    raise TimeMapError("error.time.meter_not_on_bar", tick=p.tick)
                bar += span // self.ticks_per_bar(prev)
            self._bar_index.append(bar)
        self._ticks = [p.tick for p in self.points]

    def ticks_per_beat(self, p: MeterPoint) -> int:
        return self.ppq * 4 // p.denominator

    def ticks_per_bar(self, p: MeterPoint) -> int:
        return self.ticks_per_beat(p) * p.numerator

    def at(self, tick: int) -> MeterPoint:
        return self.points[bisect.bisect_right(self._ticks, tick) - 1]

    def tick_to_bbt(self, tick: int) -> tuple[int, int, int]:
        if tick < 0:
            raise TimeMapError("error.time.negative", value=tick)
        i = bisect.bisect_right(self._ticks, tick) - 1
        p = self.points[i]
        off = tick - p.tick
        tpbar, tpb = self.ticks_per_bar(p), self.ticks_per_beat(p)
        bar = self._bar_index[i] + off // tpbar
        rem = off % tpbar
        return bar + 1, rem // tpb + 1, rem % tpb

    def bar_start_tick(self, bar: int) -> int:
        """마디 번호(1부터)의 시작 tick."""
        if bar < 1:
            raise TimeMapError("error.time.bar_range", value=bar)
        b0 = bar - 1
        i = bisect.bisect_right(self._bar_index, b0) - 1
        p = self.points[i]
        return p.tick + (b0 - self._bar_index[i]) * self.ticks_per_bar(p)

    def bbt_to_tick(self, bar: int, beat: int, tick: int) -> int:
        start = self.bar_start_tick(bar)
        p = self.at(start)
        if not (1 <= beat <= p.numerator):
            raise TimeMapError("error.time.beat_range", value=beat, numerator=p.numerator)
        if not (0 <= tick < self.ticks_per_beat(p)):
            raise TimeMapError("error.time.subtick_range", value=tick)
        return start + (beat - 1) * self.ticks_per_beat(p) + tick


def format_bbt(meter: MeterMap, tick: int) -> str:
    b, beat, t = meter.tick_to_bbt(tick)
    return f"{b}:{beat}:{t:03d}"


def parse_position(text: str, meter: MeterMap) -> int:
    """'마디', '마디:박', '마디:박:tick'."""
    try:
        parts = [int(x) for x in text.strip().split(":")]
    except ValueError:
        parts = []
    if not 1 <= len(parts) <= 3:
        raise TimeMapError("error.timing.position", position=text.strip())
    return meter.bbt_to_tick(*(parts + [1, 0][len(parts) - 1:]))
