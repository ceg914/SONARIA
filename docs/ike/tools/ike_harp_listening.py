#!/usr/bin/env python3
"""하프 청취 평가용 WAV. 소리의 순서와 이름에 정답이 드러나지 않게 섞고, 정답과 측정값은 따로 적는다.

  python docs/ike/tools/ike_harp_listening.py --out artifacts/ike/harp_listening --key docs/ike/harp/listening_key.json

- 원본 음원은 고치지 않는다. 비교하려고 소리의 크기만 바꾸거나 그대로 둔다. 어느 쪽인지 정답지에 적는다(level).
- WAV는 커밋하지 않는다. 같은 음원과 같은 엔진이면 이 스크립트가 같은 파일을 만든다(정답지의 sha256).
- 확인하는 것은 파일뿐이다(피크, 클리핑, 무음 구간, 소리의 위치). 들어 본 결과가 아니다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools"), str(Path(__file__).resolve().parent)]
SR, SEED = 48000, 20261223
SFZ = Path.home() / "step0-samples/vsco2ce/Harp.sfz"
db = lambda v: 20 * np.log10(max(float(v), 1e-12))  # noqa: E731
gap = lambda s: np.zeros((int(s * SR), 2))  # noqa: E731


def fade(x, ms=30):
    n = int(ms * SR / 1000)
    x = x.copy()
    x[-n:] *= np.linspace(1, 0, n)[:, None]
    return x


def weighted(x) -> float:
    """A 가중 RMS(dB). 낮은 음은 같은 크기라도 작게 들리므로, 크기를 맞출 때 귀의 감도를 어림해 넣는다."""
    m = x.mean(axis=1)[:int(1.5 * SR)]
    f = np.fft.rfftfreq(len(m), 1 / SR) + 1e-9
    a = 12194 ** 2 * f ** 4 / ((f ** 2 + 20.6 ** 2) * np.sqrt((f ** 2 + 107.7 ** 2) * (f ** 2 + 737.9 ** 2)) * (f ** 2 + 12194 ** 2)) * 1.2589
    return db(np.sqrt(np.mean(np.fft.irfft(np.fft.rfft(m) * a, len(m)) ** 2)))


def matched(xs, target=-30.0):
    """크기를 맞춘다. 피크가 넘치면 모두를 같은 만큼 낮춘다."""
    out = [x * 10 ** ((target - weighted(x)) / 20) for x in xs]
    over = max(np.abs(x).max() for x in out)
    return [x * min(1.0, 0.7 / over) for x in out]


def ref(midi: float, sec=1.6, stretch=0.0):
    """비교 기준음: 평균율 A4=440, 배음 10개. 낮은 음도 작은 스피커에서 높이를 알 수 있게 배음을 넣는다."""
    f, t = 440 * 2 ** ((midi - 69) / 12), np.arange(int(sec * SR)) / SR
    x = sum(np.sin(2 * np.pi * f * k * t) / k for k in range(1, 11) if f * k < 8000) * np.minimum(t / 0.01, 1) * np.exp(-1.2 * t)
    return fade(np.stack([x, x], 1) * 0.1)


class Harp:
    def __init__(self):
        from sonaria.engine import native as N
        mod, _ = N.load()
        self.e = mod.Engine(float(SR), 4096, 960)
        self.t = self.e.add_track("p", "sfizz", str(SFZ), 0, 0, 256, True)

    def r(self, sec):
        return np.asarray(self.e.render(int(sec * SR) // 64 * 64, 512), dtype=np.float64)

    def note(self, key, sec, vel=100):
        self.e.panic()
        self.r(0.5)
        self.e.live_note(self.t, key, vel, True)
        x = self.r(sec)
        self.e.live_note(self.t, key, 0, False)
        return x

    def repeat(self, key, ms, vels):
        self.e.panic()
        self.r(0.5)
        out = []
        for v in vels:
            self.e.live_note(self.t, key, v, True)
            out.append(self.r(ms / 1000))
            self.e.live_note(self.t, key, 0, False)
        return np.concatenate([*out, self.r(1.5)])


def make(out: Path) -> dict:
    h, rng, files = Harp(), np.random.default_rng(SEED), {}

    def put(name, x, item, level, answer, one_gain=True):
        x = np.concatenate([gap(0.5), x, gap(0.5)])
        g = 10 ** (-3 / 20) / np.abs(x).max() if one_gain else 1.0
        y = x * g + (rng.random(x.shape) - rng.random(x.shape)) / 2 ** 15 * 0.5
        sf.write(out / name, np.clip(y, -1, 1 - 2 ** -15), SR, subtype="PCM_16")
        files[name] = {"item": item, "seconds": round(len(x) / SR, 1), "level": level, "file_gain_db": round(db(g), 1), "answer": answer}

    # 1. 음역 전체. 한 음 1초씩, 크기 차이를 그대로 둔다
    keys = list(range(28, 102))
    put("H1_range.wav", np.concatenate([fade(h.note(k, 1.0)) for k in keys]), "HL-01", "원래 크기 차이를 그대로 둠(파일 전체에 같은 이득)", {"order_midi": keys, "how": "0.5초 뒤부터 1초에 한 음. 재생 시간이 n초일 때 들리는 음이 n번째 음이고 건반은 27+n번"})

    # 2. 낮은 음 아홉 개를 섞음. a는 원래 크기, b는 같은 순서로 크기를 맞춤
    low = [int(k) for k in rng.permutation([28, 29, 30, 31, 32, 34, 38, 41, 45])]
    xs = [fade(h.note(k, 2.5), 100) for k in low]
    put("H2_low_a.wav", np.concatenate([np.concatenate([x, gap(0.5)]) for x in xs]), "HL-02", "원래 크기 차이를 그대로 둠", {"order_midi": low, "quiet_recording": [30, 31, 32]})
    put("H2_low_b.wav", np.concatenate([np.concatenate([x, gap(0.5)]) for x in matched(xs)]), "HL-02", "아홉 음의 크기를 맞춤(A 가중 RMS)", {"order_midi": low, "quiet_recording": [30, 31, 32]})

    # 3. 조율. 기준음 → 하프 → 함께
    tune = [int(k) for k in rng.permutation([28, 30, 32, 100, 101, 45, 48, 65, 72, 88])]
    rows = []
    for k in tune:
        r, x = matched([ref(k), fade(h.note(k, 1.6))])
        rows += [r, gap(0.2), x, gap(0.2), (r + x) * 0.7, gap(1.4)]
    put("H3_tuning.wav", np.concatenate(rows), "HL-03", "기준음과 하프의 크기를 맞춤", {"order_midi": tune, "below_20_cents": [28, 30, 32, 100, 101], "each_seconds": 6.6})

    # 4. 옥타브. 하프 → 기준음 가 → 기준음 나(둘은 한 옥타브 차이, 순서는 문제마다 섞음)
    octv = [int(k) for k in rng.permutation([33, 34, 35, 36, 38, 43, 48])]
    rows, order = [], []
    for k in octv:
        first = int(rng.integers(2))
        x, lo, hi = matched([fade(h.note(k, 2.0)), ref(k), ref(k + 12)])
        rows += [x, gap(0.4), *((lo, gap(0.4), hi) if first == 0 else (hi, gap(0.4), lo)), gap(1.8)]
        order.append({"harp_midi": k, "ga": k if first == 0 else k + 12, "na": k + 12 if first == 0 else k})
    put("H4_octave.wav", np.concatenate(rows), "HL-04", "세 소리의 크기를 맞춤", {"questions": order, "suspect": [33, 34, 35, 36], "each_seconds": 7.8})

    # 5. 녹음 끝. 네 음을 끝까지 울리고 1.5초 무음을 붙임
    for n, k in enumerate(int(k) for k in rng.permutation([31, 41, 45, 35])):
        x = h.note(k, 24.0)
        end = int(np.nonzero(np.abs(x).max(axis=1) > np.abs(x).max() * 1e-4)[0][-1])
        put(f"H5_end_{n + 1}.wav", np.concatenate([x[:end + 1], gap(1.5)]), "HL-05", "파일마다 피크를 맞춤", {"midi": k, "recording_ends_early": k in (31, 41), "sound_ends_at_s": round(0.5 + end / SR, 2)})

    # 6. 반복음. 매번 같은 세기 / 세기를 조금씩 바꿈
    same, varied = [100] * 8, [100, 82, 92, 78, 104, 84, 90, 76]
    pair = [("same", same), ("varied", varied)]
    if rng.integers(2):
        pair.reverse()
    for tag, (kind, vels) in zip("ab", pair, strict=True):
        put(f"H6_repeat_{tag}.wav", np.concatenate([np.concatenate([h.repeat(65, ms, vels), gap(0.8)]) for ms in (500, 250, 125)]), "HL-08", "파일마다 피크를 맞춤", {"kind": kind, "midi": 65, "velocities": vels, "intervals_ms": [500, 250, 125]})
    h.e.shutdown()

    # 7. 발음 지연 보정. 제품의 내보내기로 렌더하고 메트로놈 소리를 더함
    onoff = [False, True]
    if rng.integers(2):
        onoff.reverse()
    got = {on: timed(on, out) for on in onoff}
    g = 10 ** (-3 / 20) / max(np.abs(x).max() for x, _ in got.values())
    for tag, on in zip("ab", onoff, strict=True):
        x, late = got[on]
        put(f"H7_timing_{tag}.wav", x * g, "HL-12", "두 파일의 이득이 같음", {"compensation": on, "t10_after_click_ms": late}, one_gain=False)
    return files


PHRASE = [55, 62, 67, 71, 74, 71, 67, 62, 48, 55, 60, 64, 67, 64, 60, 55]


def timed(on: bool, out: Path):
    import make_step2_listening as L
    from sonaria.audio.render import RenderSettings, render_project
    from sonaria.engine import native as N
    from sonaria.model.entities import LatencySettings

    mod, _ = N.load()
    lat = LatencySettings(enabled=True, metric="t10", profile_ref="vsco_harp_sfizz") if on else LatencySettings(enabled=False)
    beat = 60 / 96
    notes = [(p, (4 + i) * L.Q, L.Q, 100) for i, p in enumerate(PHRASE)]

    def render(ns):
        doc = L.make_doc({"하프": ("sfizz", SFZ, 0, ns, 0.0, 0.0, lat)}, "지연", bars=6)
        p = out / "_tmp.wav"
        r = render_project(mod, doc.snapshot(), None, RenderSettings(path=p, bit_depth=32, tail_max_s=2.0), search_dirs=[], profile_dirs=[ROOT / "artifacts/step0/latency"])
        assert r.status == "done", r.status
        y = sf.read(p, dtype="float64")[0]
        p.unlink()
        return y
    x = render(notes)
    # 앞 음의 여운이 남아 있으면 시작 시각을 잴 수 없어, 음마다 하나만 남긴 곡으로 잰다
    late = [round(L.t10_onsets(render([n]), [int(round(n[1] / L.Q * beat * SR))], (-150, 300))[0], 1) for n in notes]
    click = np.sin(2 * np.pi * 2000 * np.arange(int(0.02 * SR)) / SR) * np.exp(-np.arange(int(0.02 * SR)) / (0.004 * SR)) * 0.25 * np.abs(x).max()
    for i in range(20):
        s = int(round(i * beat * SR))
        x[s:s + len(click)] += click[:, None]
    return x[:int(21.5 * beat * SR)], late


def check(p: Path) -> dict:
    x, sr = sf.read(p)
    a = np.abs(x).max(axis=1)
    return {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "peak_dbfs": round(db(a.max()), 1), "clipped": int((a >= 1).sum()), "tail_silence_s": round((len(a) - 1 - int(np.nonzero(a > a.max() * 0.003)[0][-1])) / sr, 2), "sample_rate": sr}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--key", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    files = make(a.out)
    for n in files:
        files[n]["file_check"] = check(a.out / n)
    a.key.write_text(json.dumps({"schema": "ike.listening_key.v1", "instrument": "harp", "note": "평가를 마친 뒤에 여는 정답지. 숫자는 측정값이고 들어 본 결과가 아니다", "patch_sha256": hashlib.sha256(SFZ.read_bytes()).hexdigest(), "script": "docs/ike/tools/ike_harp_listening.py", "seed": SEED, "results": "미실시", "files": files}, ensure_ascii=False, indent=1), encoding="utf-8")
    for n, f in files.items():
        print(n, f["seconds"], f["file_gain_db"], f["file_check"]["peak_dbfs"], f["file_check"]["clipped"], json.dumps(f["answer"], ensure_ascii=False)[:230])


if __name__ == "__main__":
    sys.exit(main())
