"""음색 미리 듣기. 재생 중인 프로젝트 엔진과 따로, 짧은 악구를 자기 엔진과 장치 스트림으로 낸다. 작업 스레드에서 부른다."""
from __future__ import annotations

import time

import numpy as np


def preview_keys(caps: dict) -> list[int]:
    """음원에 있는 범위 안에서 고른 건반 셋. 키스위치 건반은 피한다. 범위를 모르면 가운데 C부터."""
    lo, hi = caps.get("key_low"), caps.get("key_high")
    lo, hi = (48, 84) if lo is None or hi is None else (lo, hi)
    sw = {k for k, _ in caps.get("keyswitches", ())}
    ok = [k for k in range(lo, hi + 1) if k not in sw]
    if not ok:
        return []
    root = min(ok, key=lambda k: abs(k - 60))
    return [min(ok, key=lambda k: abs(k - t)) for t in (root, root + 4, root + 7)]


def play_preview(module, patch: dict, *, device_index: int = -1, null: bool = True, sample_rate: int = 48000, buffer: int = 256,
                 token=None, gain_db: float = -9.0) -> dict:
    """반환: 최대 진폭과 무음 여부. 취소하면 바로 멈춘다. 소리가 났다는 것은 청취 통과를 뜻하지 않는다."""
    keys = preview_keys(patch["caps"])
    e = module.Engine(float(sample_rate), 4096, 960)
    try:
        t = e.add_track("preview", patch["engine"], patch["path"], patch["bank"], patch["program"], 64, False, "standard")
        e.set_track_gain_db(t, gain_db)
        q = 960
        seq = sorted([(i * q // 2, t, "on", 0, k, 90) for i, k in enumerate(keys)]
                     + [(i * q // 2 + q, t, "off", 0, k, 0) for i, k in enumerate(keys)])
        e.set_events(seq)
        dur = 2.0
        e.enable_capture(int(sample_rate * dur))
        e.open_device(device_index, float(sample_rate), int(buffer), null)
        e.play()
        e.start_device()
        end = time.monotonic() + dur
        while time.monotonic() < end:
            if token is not None:
                token.check()
            time.sleep(0.02)
        e.stop_device()
        x = e.take_capture()
        peak = float(np.abs(x).max()) if x.size else 0.0
        return {"peak": peak, "silent": peak < 1e-4, "keys": keys}
    finally:
        e.shutdown(5000)
