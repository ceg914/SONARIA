"""S1-03 시간 모델: 템포 맵 tick↔샘플, 네이티브 엔진 일치, 정확값 비교, 왕복, 박자 맵."""
from __future__ import annotations

import math
import random
from fractions import Fraction

import pytest
from .s1util import record

from sonaria.model.timebase import MeterMap, MeterPoint, TempoMap, TempoPoint, TimeMapError

SR_LIST = (48000.0, 44100.0)


def random_maps(n: int, seed: int = 20261201):
    rng = random.Random(seed)
    maps = []
    for _ in range(n):
        k = rng.randint(1, 20)
        ticks = [0] + sorted(rng.sample(range(1, 960 * 4 * 600), k - 1))  # 최대 600마디
        pts = []
        for t in ticks:
            bpm = rng.choice([round(rng.uniform(20, 400), 2), float(rng.randint(20, 400)), round(rng.uniform(60, 180), 3)])
            pts.append(TempoPoint(tick=t, bpm=min(400.0, max(20.0, bpm))))
        maps.append(pts)
    return maps


def exact_sample(points, sr, tick, ppq=960) -> Fraction:
    start = Fraction(0)
    for i, p in enumerate(points):
        spt = Fraction(60) * Fraction(sr) / (Fraction(p.bpm) * ppq)
        nxt = points[i + 1].tick if i + 1 < len(points) else None
        if nxt is None or tick < nxt:
            return start + (tick - p.tick) * spt
        start += (nxt - p.tick) * spt
    raise AssertionError


def _pick_points(points, rng, hour_ticks):
    return sorted({p.tick for p in points} | {rng.randint(0, hour_ticks) for _ in range(1000)})


def test_s1_03_abcd(native):
    maps = random_maps(200)
    rng = random.Random(7)
    mismatch_native, worst_exact, roundtrip_fail, sec_fail, total = 0, 0.0, 0, 0, 0
    blocked = native is None
    for points in maps:
        for sr in SR_LIST:
            tm = TempoMap(points, sr)
            hour_ticks = tm.seconds_to_tick(3600.0)  # 곡 시작부터 1시간까지
            ticks = _pick_points(points, rng, hour_ticks)
            if native is not None:
                e = native.Engine(sr, 4096, 960)
                e.set_tempo_map([(p.tick, p.bpm) for p in points])
                eng = [e.tick_to_sample(t) for t in ticks]
                e.shutdown()
            for i, t in enumerate(ticks):
                total += 1
                s = tm.tick_to_sample(t)
                if native is not None and eng[i] != s:
                    mismatch_native += 1
                err = abs(Fraction(s) - exact_sample(points, sr, t))
                worst_exact = max(worst_exact, float(err))
                if tm.sample_to_tick(s) != t:
                    roundtrip_fail += 1
                if tm.seconds_to_tick(tm.tick_to_seconds(t)) != t:
                    sec_fail += 1
    ok_b = worst_exact <= 0.5 + 1e-6
    ok_c = roundtrip_fail == 0
    ok_d = sec_fail == 0
    record("S1-03a", "BLOCKED" if blocked else ("PASS" if mismatch_native == 0 else "FAIL"),
           {"maps": len(maps), "sample_rates": SR_LIST, "points": total, "native_mismatch": mismatch_native,
            "criterion": "파이썬 tick→sample = 네이티브 엔진, 불일치 0"})
    record("S1-03b", "PASS" if ok_b else "FAIL", {"points": total, "worst_abs_error_samples": worst_exact,
                                                   "criterion": "|파이썬 - 유리수 정확값| ≤ 0.5샘플 + 1e-6"})
    record("S1-03c", "PASS" if ok_c else "FAIL", {"points": total, "failures": roundtrip_fail})
    record("S1-03d", "PASS" if ok_d else "FAIL", {"points": total, "failures": sec_fail})
    assert ok_b and ok_c and ok_d
    if not blocked:
        assert mismatch_native == 0


def random_meter_maps(n: int, seed: int = 99):
    rng = random.Random(seed)
    choices = [(4, 4), (3, 4), (7, 8), (6, 8), (5, 4), (2, 2), (12, 8), (9, 8), (3, 8), (5, 16)]
    out = []
    for _ in range(n):
        pts = [MeterPoint(tick=0, numerator=4, denominator=4)]
        tick = 0
        for _ in range(rng.randint(1, 12)):
            prev = pts[-1]
            bar = 960 * 4 // prev.denominator * prev.numerator
            tick += bar * rng.randint(1, 16)
            num, den = rng.choice(choices)
            pts.append(MeterPoint(tick=tick, numerator=num, denominator=den))
        out.append(pts)
    return out


def test_s1_03e_meter_roundtrip():
    fails, total = 0, 0
    rng = random.Random(3)
    for pts in random_meter_maps(50):
        mm = MeterMap(pts)
        end = pts[-1].tick + 960 * 64
        for t in sorted({rng.randint(0, end) for _ in range(500)} | {p.tick for p in pts}):
            total += 1
            b, beat, sub = mm.tick_to_bbt(t)
            if mm.bbt_to_tick(b, beat, sub) != t:
                fails += 1
        # 각 지점은 마디의 1박 0 tick이어야 한다
        for p in pts:
            b, beat, sub = mm.tick_to_bbt(p.tick)
            if (beat, sub) != (1, 0):
                fails += 1
    record("S1-03e", "PASS" if fails == 0 else "FAIL", {"maps": 50, "points": total, "failures": fails})
    assert fails == 0


def test_s1_03f_insert_tempo_keeps_earlier_positions():
    rng = random.Random(5)
    viol = 0
    for points in random_maps(100, seed=11):
        base = TempoMap(points)
        new_tick = rng.randint(1, 960 * 4 * 600)
        if new_tick in {p.tick for p in points}:
            continue
        added = sorted(points + [TempoPoint(tick=new_tick, bpm=133.0)], key=lambda p: p.tick)
        tm2 = TempoMap(added)
        for t in [rng.randint(0, new_tick) for _ in range(200)]:
            if base.tick_to_sample(t) != tm2.tick_to_sample(t):
                viol += 1
        # 지점 삭제(첫 지점 제외)도 같은 성질
        if len(points) > 1:
            j = rng.randint(1, len(points) - 1)
            removed = points[:j] + points[j + 1:]
            tm3 = TempoMap(removed)
            for t in [rng.randint(0, points[j].tick) for _ in range(100)]:
                if base.tick_to_sample(t) != tm3.tick_to_sample(t):
                    viol += 1
    record("S1-03f", "PASS" if viol == 0 else "FAIL", {"violations": viol})
    assert viol == 0


def test_s1_03g_invalid_maps_rejected():
    from pydantic import ValidationError

    cases = {
        "first_not_zero": lambda: TempoMap([TempoPoint(tick=10, bpm=120)]),
        "not_increasing": lambda: TempoMap([TempoPoint(tick=0, bpm=120), TempoPoint(tick=0, bpm=90)]),
        "bpm_low": lambda: TempoPoint(tick=0, bpm=19.99),
        "bpm_high": lambda: TempoPoint(tick=0, bpm=400.01),
        "bpm_nan": lambda: TempoPoint(tick=0, bpm=math.nan),
        "meter_not_on_bar": lambda: MeterMap([MeterPoint(tick=0, numerator=4, denominator=4),
                                              MeterPoint(tick=960 * 3, numerator=3, denominator=4)]),
        "meter_bad_den": lambda: MeterPoint(tick=0, numerator=4, denominator=3),
        "empty": lambda: TempoMap([]),
    }
    rejected = {}
    for name, fn in cases.items():
        try:
            fn()
            rejected[name] = False
        except (TimeMapError, ValidationError):
            rejected[name] = True
    ok = all(rejected.values())
    record("S1-03g", "PASS" if ok else "FAIL", {"rejected": rejected})
    assert ok
