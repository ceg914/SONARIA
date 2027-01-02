"""압축 사운드폰트(SF3). FluidSynth가 libsndfile 없이 빌드되면 열리지 않는다(Windows 패키지가 그랬다)."""
from __future__ import annotations

import numpy as np

from .s2util import synth_instruments

SR = 48000


def _play(native, path: str) -> np.ndarray:
    e = native.Engine(float(SR), 4096, 960)
    try:
        t = e.add_track("t", "fluidsynth", path, 0, 0, 64, True, "standard")
        e.set_events([(0, t, "on", 0, 69, 100), (1900, t, "off", 0, 69, 0)])
        e.play()
        return np.array(e.render_chunk(SR, 512)[0])[:, 0]
    finally:
        e.shutdown()


def test_sf3_sounds_like_the_same_sf2(native):
    inst = synth_instruments()
    a, b = _play(native, inst["sf2"]), _play(native, inst["sf3"])
    assert np.abs(b).max() > 0.01
    assert np.abs(a - b).max() < 0.05 * np.abs(a).max()      # Vorbis 손실만큼만 다르다(Linux에서 2.3%)
    tone = np.abs(np.fft.rfft(b[4800:28800] * np.hanning(24000)))
    assert abs(int(tone.argmax()) * SR / 24000 - 440) <= 2
