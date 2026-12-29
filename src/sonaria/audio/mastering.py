"""마스터 음량 재기와 자동 게인. 곡 전체를 실제로 렌더해 재고, 체인 맨 앞의 이득만 바꾼다."""
from __future__ import annotations

import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

from .loudness import LoudnessMeter, db
from .render import RenderSettings, render_project

KEEP_DB, HEAVY_DB, NEAR_LU = 3.0, 6.0, 0.3


@dataclass(frozen=True)
class Measure:
    integrated: float | None
    short: float | None
    true_peak_db: float
    clipped: int
    reduction_db: float      # 마스터 리미터


class MeasureFailed(Exception):
    pass


def measure(module, src, root, *, cancel=None, progress=None, **dirs) -> Measure:
    m = LoudnessMeter()
    with tempfile.TemporaryDirectory(prefix="sonaria-master-") as d:
        f = Path(d) / "m.wav"
        r = render_project(module, src, root, RenderSettings(path=f, bit_depth=32, sample_rate=int(src.timing.sample_rate)), cancel=cancel, progress=progress, meter=m, **dirs)
        if not f.exists():
            raise MeasureFailed("cancelled" if r.status == "cancelled" else r.error_key or r.status)
    lim = [f.instance_id for f in src.master.insert_effects if f.type_id == "builtin.limiter"]
    return Measure(m.integrated(), m.max_short, db(m.max_true_peak), r.clipped_samples, max((r.reduction_db.get(i, 0.0) for i in lim), default=0.0))


def bypassed(src):
    fx = tuple(f.model_copy(update={"enabled": False}) for f in src.master.insert_effects)
    return replace(src, master=src.master.model_copy(update={"insert_effects": fx}))


def with_gain(src, gain_db: float):
    fx = src.master.insert_effects
    return replace(src, master=src.master.model_copy(update={"insert_effects": (fx[0].model_copy(update={"params": {**fx[0].params, "gain_db": gain_db}}), *fx[1:])}))


def can_auto(src) -> bool:
    fx = src.master.insert_effects
    return bool(fx) and fx[0].type_id == "builtin.gain" and fx[0].enabled and src.master.loudness_target_lufs is not None


def auto_gain(module, src, root, *, keep_dynamics: bool, cancel=None, progress=None, **dirs) -> tuple[float, Measure]:
    """(이득 dB, 그 이득으로 잰 값). 목표에 0.3 LU 안으로 들거나 여섯 번 재면 멈춘다. 재지 않은 이득은 돌려주지 않는다.

    keep_dynamics면 리미터가 3 dB 넘게 줄이는 이득은 고르지 않는다. 목표에 못 미쳐도 그대로 둔다.
    """
    target, gain = src.master.loudness_target_lufs, float(src.master.insert_effects[0].params.get("gain_db", 0.0))
    top, best = 24.0, None
    for k in range(6):
        m = measure(module, with_gain(src, gain), root, cancel=cancel, progress=(lambda f, k=k: progress((k + f) / 6)) if progress else None, **dirs)
        if m.integrated is None:
            return gain, m
        if keep_dynamics and m.reduction_db > KEEP_DB + 0.05:
            top = gain
            nxt = gain - (m.reduction_db - KEEP_DB)
        else:
            err = target - m.integrated
            if best is None or abs(err) < abs(target - best[1].integrated):
                best = (gain, m)
            nxt = gain + err
            if nxt >= top:
                nxt = (gain + top) / 2
        nxt = round(max(-24.0, min(24.0, nxt)), 2)
        if best and abs(target - best[1].integrated) <= NEAR_LU or abs(nxt - gain) < 0.1:
            break
        gain = nxt
    return best or (gain, m)


def warnings(m: Measure, target: float | None, ceiling: float | None) -> list[tuple[str, dict]]:
    if m.integrated is None:
        return [("mastering.warn.silent", {})]
    out = []
    if target is not None and m.integrated < target - 1:
        out.append(("mastering.warn.under", {"d": f"{target - m.integrated:.1f}"}))
    if target is not None and m.integrated > target + 1:
        out.append(("mastering.warn.over", {"d": f"{m.integrated - target:.1f}"}))
    if m.reduction_db > HEAVY_DB:
        out.append(("mastering.warn.limit", {}))
    if ceiling is not None and m.true_peak_db > ceiling + 0.1:
        out.append(("mastering.warn.peak", {"tp": f"{ceiling:g}"}))
    if m.clipped:
        out.append(("mastering.warn.clip", {"n": m.clipped}))
    return out
