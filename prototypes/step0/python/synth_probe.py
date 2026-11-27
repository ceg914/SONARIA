"""실제 음원 합성 기능 측정(T03/T04/T05/T06/T08/T19 공용). 시나리오마다 새 엔진을 만들어 이전 상태가 섞이지 않게 한다."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

import step0_common as C

SR = C.SR
TPS = 1920  # 120 BPM, 960 PPQ에서 1초 = 1920 tick


def sec(t: float) -> int:
    return int(round(t * TPS))


@dataclass
class Patch:
    label: str
    kind: str
    path: Path
    program: int = 0
    bank: int = 0
    keyswitch: int | None = None  # 시험 전 누를 키스위치
    test_key: int = 60


@dataclass
class RenderResult:
    audio: np.ndarray
    voices_end: int
    info: dict
    stats: dict
    extra: dict = field(default_factory=dict)


def render(fc, patch: Patch, events: list[tuple], seconds: float, block: int = 512, offline: bool = True,
           mid_actions: list[tuple[float, str]] | None = None) -> RenderResult:
    """events: (tick, type, data1, data2[, bend]) — 트랙 번호는 자동. mid_actions: (초, 'panic'|'stop')."""
    e = fc.Engine(48000.0, 4096, 960)
    try:
        t = e.add_track(patch.label, patch.kind, str(patch.path), patch.bank, patch.program, 256, offline)
        evs = []
        if patch.keyswitch is not None:
            evs += [(0, t, "on", 0, patch.keyswitch, 100), (sec(0.05), t, "off", 0, patch.keyswitch, 0)]
        for ev in events:
            tick, typ, d1, d2 = ev[:4]
            bend = ev[4] if len(ev) > 4 else 0
            evs.append((tick, t, typ, 0, d1, d2, bend))
        e.set_events(evs)
        e.play()
        total = int(seconds * SR)
        if not mid_actions:
            x = e.render(total, block)
        else:
            parts, done = [], 0
            for at, act in sorted(mid_actions):
                n = int(at * SR) - done
                if n > 0:
                    parts.append(e.render(n, block))
                    done += n
                getattr(e, act)()
            parts.append(e.render(total - done, block))
            x = np.concatenate(parts)
        tr = e.tracks()[0]
        return RenderResult(x, tr["active_voices"], tr["info"], e.stats())
    finally:
        e.shutdown()


def seg(x: np.ndarray, a: float, b: float) -> np.ndarray:
    return x[int(a * SR):int(b * SR)]


def spectral_centroid(x: np.ndarray) -> float:
    mono = x.mean(axis=1)
    spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono))))
    f = np.fft.rfftfreq(len(mono), 1 / SR)
    return float((spec * f).sum() / (spec.sum() + 1e-20))


def probe_patch(fc, p: Patch, release_window: float = 6.0) -> dict:
    """기본 기능 측정. 판정은 호출하는 시험이 한다."""
    k = p.test_key
    out: dict = {"patch": p.label, "engine": p.kind, "file": str(p.path), "program": p.program}

    # 1) note on/off + 감쇠 + 활성 발음 수
    r = render(fc, p, [(sec(0.25), "on", k, 100), (sec(1.25), "off", k, 0)], 1.25 + release_window)
    x = r.audio
    out["info"] = {kk: r.info[kk] for kk in ("engine", "engine_version", "unknown_opcodes", "key_labels", "features")}
    out["peak_dbfs"] = C.db(float(np.abs(x).max()))
    out["onset_sample"] = C.first_nonzero(x, 0, 1e-6)
    out["scheduled_sample"] = int(0.25 * SR)
    out["rms_hold_db"] = C.db(C.rms(seg(x, 0.3, 1.2)))
    out["rms_after_off_db"] = [round(C.db(C.rms(seg(x, 1.25 + a, 1.25 + a + 0.25))), 1) for a in (0.0, 0.5, 1.0, 2.0, 4.0)]
    out["voices_end"] = r.voices_end
    out["non_finite"] = int((~np.isfinite(x)).sum())
    out["_audio_example"] = x

    # 2) velocity
    vels = [20, 50, 80, 110, 127]
    rmsv, cent = [], []
    for v in vels:
        rv = render(fc, p, [(sec(0.1), "on", k, v), (sec(0.9), "off", k, 0)], 1.0)
        s = seg(rv.audio, 0.1, 0.9)
        rmsv.append(round(C.db(C.rms(s)), 2))
        cent.append(round(spectral_centroid(s), 1))
    out["velocity"] = {"velocities": vels, "rms_db": rmsv, "centroid_hz": cent,
                       "monotonic": all(b > a for a, b in zip(rmsv, rmsv[1:]))}

    # 3) 음역 바깥
    oor = {}
    for key in (0, 10, 120, 127):
        ro = render(fc, p, [(sec(0.1), "on", key, 100), (sec(0.6), "off", key, 0)], 1.0)
        oor[str(key)] = round(C.db(float(np.abs(ro.audio).max())), 1)
    out["out_of_range_peak_dbfs"] = oor

    # 4) 서스테인 페달 CC64
    def pedal(on: bool) -> float:
        ev = [(sec(0.1), "cc", 64, 127 if on else 0), (sec(0.2), "on", k, 100), (sec(0.5), "off", k, 0)]
        rp = render(fc, p, ev, 1.6)
        return C.rms(seg(rp.audio, 1.0, 1.5))
    with_p, without_p = pedal(True), pedal(False)
    out["sustain_cc64"] = {"rms_db_with": round(C.db(with_p), 1), "rms_db_without": round(C.db(without_p), 1),
                           "difference_db": round(C.db(with_p) - C.db(without_p), 1)}

    # 5) 피치 벤드 +8191(기본 범위 +2반음 기대)
    rb = render(fc, p, [(sec(0.1), "on", k, 100), (sec(1.0), "bend", 0, 0, 8191), (sec(1.9), "off", k, 0)], 2.0)
    f0 = C.dominant_freq(seg(rb.audio, 0.4, 0.9))
    f1 = C.dominant_freq(seg(rb.audio, 1.3, 1.8))
    want = 2 ** (2 * 8191 / 8192 / 12)
    out["pitch_bend"] = {"f_before": round(f0, 2), "f_after": round(f1, 2), "ratio": round(f1 / f0, 5),
                         "expected_ratio_2st": round(want, 5), "error_cents": round(1200 * np.log2((f1 / f0) / want), 1)}

    # 6) 리셋(패닉)
    rr = render(fc, p, [(sec(0.1), "on", k, 100), (sec(0.1), "on", k + 4, 100)], 1.0, mid_actions=[(0.5, "panic")])
    out["panic"] = {"voices_after": rr.voices_end, "peak_after_dbfs": round(C.db(float(np.abs(seg(rr.audio, 0.52, 1.0)).max())), 1)}
    return out


def strip_audio(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}
