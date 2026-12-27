"""STEP 3: WAV 악기, 목표 집계, 엔진 사이 음량. 음원은 합성 파일이다."""
from __future__ import annotations

import struct
import wave
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtWidgets import QInputDialog

from sonaria.core.errors import SonariaError
from sonaria.core.strings import tr
from sonaria.library.index import LibraryIndex
from sonaria.library.knowledge import KnowledgeBase
from sonaria.library.targets import load_targets, progress, totals
from sonaria.library.wavinst import make_instrument, read_wav
from tests.step2.s2util import ROOT, synth_instruments

from .test_s3_library import _wait

pytestmark = pytest.mark.usefixtures("qapp")
SR = 48000


def _sine(p: Path, hz=440.0, sr=SR, width=2, ch=1, sec=1.0, smpl: bytes = b"") -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    x = 0.5 * np.sin(2 * np.pi * hz * np.arange(int(sr * sec)) / sr)
    raw = {1: ((x * 127 + 128).astype("u1")).tobytes(), 2: (x * 32767).astype("<i2").tobytes(),
           3: b"".join(struct.pack("<i", int(v * 8388607))[:3] for v in x)}[width]
    if ch == 2:
        raw = b"".join(raw[i:i + width] * 2 for i in range(0, len(raw), width))
    with wave.open(str(p), "wb") as w:
        w.setnchannels(ch); w.setsampwidth(width); w.setframerate(sr); w.writeframes(raw)
    if smpl:
        b = p.read_bytes() + b"smpl" + struct.pack("<I", len(smpl)) + smpl
        p.write_bytes(b[:4] + struct.pack("<I", len(b) - 8) + b[8:])
    return p


def _render(native, kind, path, key=60, vel=100, frames=SR, program=(0, 0)):
    e = native.Engine(48000.0, 4096, 960)
    t = e.add_track("t", kind, str(path), *program, 16, True, "standard")
    e.set_events([(0, t, "on", 0, key, vel)])
    x = e.render_from(0, frames, 256)
    assert e.shutdown()
    return x


def _hz(x) -> float:
    x = x[4800:4800 + 32768, 0] * np.hanning(32768)
    return float(np.abs(np.fft.rfft(x, 1 << 18)).argmax() * SR / (1 << 18))


@pytest.mark.parametrize("name,kw", [("a = b // $c <region> #1.wav" if __import__("os").name != "nt" else "a = b $c #1.wav", {}),
                                     ("한글 소리.wav", {"width": 3, "ch": 2}), ("x.WAV", {"width": 1, "sr": 44100})])
def test_wav_plays_at_the_right_pitch(tmp_path, native, name, kw):
    name = name.replace("/", "_")
    src = _sine(tmp_path / "원본 폴더" / name, **kw)
    before = src.read_bytes()
    sfz = make_instrument(src, tmp_path / "wav", 69)
    ix = LibraryIndex(tmp_path / "i.sqlite")
    fid, new = ix.register(sfz)
    r = ix.search()[0]
    assert new and r["name"] == src.stem and r["state"] == "ready" and (r["caps"]["key_low"], r["caps"]["key_high"]) == (0, 127)
    assert make_instrument(src, tmp_path / "wav", 69) == sfz and ix.register(sfz) == (fid, False) and src.read_bytes() == before
    assert abs(_hz(_render(native, "sfizz", sfz, 69)) - 440) < 1 and abs(_hz(_render(native, "sfizz", sfz, 81, frames=SR)) - 880) < 2
    assert not [p for p in (tmp_path / "wav").iterdir() if p.name.startswith(".")]


def test_wav_loop_and_root_from_file(tmp_path, native):
    smpl = struct.pack("<9I", 0, 0, 0, 69, 0, 0, 0, 1, 0) + struct.pack("<6I", 0, 0, 4800, 43199, 0, 0)   # 440 Hz의 352주기
    src = _sine(tmp_path / "loop.wav", smpl=smpl)
    i = read_wav(src)
    assert i.root == 69 and i.loop == (4800, 43199)
    x = _render(native, "sfizz", make_instrument(src, tmp_path / "w", 69), 69, frames=SR * 3)
    assert np.abs(x[int(2.5 * SR):]).max() > 0.5 * np.abs(x[:SR]).max()      # 원본은 1초지만 이어진다
    y = _render(native, "sfizz", make_instrument(_sine(tmp_path / "one.wav"), tmp_path / "w", 69), 69, frames=SR * 2)
    assert np.abs(y[int(1.5 * SR):]).max() < 1e-6


def test_bad_wav(tmp_path):
    good = _sine(tmp_path / "g.wav").read_bytes()
    tag5 = good[:20] + struct.pack("<H", 2) + good[22:]
    cases = {"not_wav": b"RIFFxxxxAVI ", "truncated": good[:-100], "wav_format": tag5, "wav_empty": good[:40] + struct.pack("<I", 0)}
    for code, b in cases.items():
        p = tmp_path / "bad.wav"
        p.write_bytes(b)
        with pytest.raises(SonariaError) as e:
            make_instrument(p, tmp_path / "w", 60)
        assert e.value.code == f"library.error.{code}" and not (tmp_path / "w").exists()


def test_targets_count_only_real_things(tmp_path):
    t = load_targets(ROOT / "resources")
    kb = KnowledgeBase(ROOT / "resources").profiles
    assert len(t) == 38 and len({x["id"] for x in t}) == 38 and all(p in kb for x in t for p in x["profiles"])
    zero = totals(progress(t, [], kb))
    assert zero["knowledge"] == 13 and all(zero[k] == 0 for k in ("acquired", "redistributable", "mapped", "played", "listened"))
    ix = LibraryIndex(tmp_path / "i.sqlite")
    for n in ("a", "b"):                                               # 첼로 음원 둘은 목표 하나다
        ix.register(make_instrument(_sine(tmp_path / f"{n}.wav", 220 if n == "a" else 330), tmp_path / "w", 57), target="cello")
    ix.set_played(ix.search()[0]["id"])
    got = totals(progress(t, ix.search(), kb))
    assert (got["acquired"], got["mapped"], got["played"], got["redistributable"], got["listened"]) == (1, 1, 1, 0, 0)


def test_engine_levels(native):
    """TD-05: 같은 사인파 샘플을 엔진만 바꿔 재생한 차이. 화면에서 고를 수 있는 두 엔진(FluidSynth, sfizz)은 1 dB 안이어야 한다."""
    s = synth_instruments()
    kinds = {"fluidsynth": s["sf2"], "sfizz": s["sfz"]}
    if "liquidsfz" in native.available_backends():
        kinds["liquidsfz"] = s["sfz"]
    for vel in (1, 32, 64, 100, 127):
        lv = {k: 20 * np.log10(np.sqrt((_render(native, k, p, vel=vel)[12000:36000] ** 2).mean())) for k, p in kinds.items()}
        assert abs(lv["fluidsynth"] - lv["sfizz"]) < 1.0, (vel, lv)
        if "liquidsfz" in lv:
            assert 3.5 < lv["liquidsfz"] - lv["sfizz"] < 5.0, (vel, lv)      # 알려진 차이. 바뀌면 다시 재야 한다


def test_wav_ui_and_targets_dialog(qapp, make_window, tmp_path, monkeypatch):
    ctx, win = make_window(start_engine=False)
    win.create_project(tmp_path / "p", "wav")
    ui = win.library_ui
    d = ui.show()
    asked = []
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a, **k: asked.append((a[2], a[4])) or ("A4", True))
    ui._ask_wav(str(_sine(tmp_path / "내 소리.wav")))
    assert _wait(qapp, lambda: len(d.rows) == 1), d.status.text()
    assert asked == [(tr("library.wav.root"), 60)] and d.status.text() == tr("library.wav.added")
    ui.set_profile(d.rows[0], "profile.cello.modern_acoustic")
    t = ui.show_targets()
    assert t.table.rowCount() == 38 and tr("library.targets.summary", targets=38, knowledge=13, acquired=1, redistributable=0, mapped=1, played=0,
                                            listened=0) == t.summary.text()
    t.close()
    (tmp_path / "bad.wav").write_bytes(b"x")
    ui._ask_wav(str(tmp_path / "bad.wav"))
    assert d.status.text() == tr("library.error.not_wav") and len(asked) == 1
