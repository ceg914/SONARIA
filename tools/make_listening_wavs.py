#!/usr/bin/env python3
"""사용자 청취 검증용 WAV 생성(STEP 0.5). 곡은 자체 작성(D 도리안, 96 BPM, 16마디), 외부 저작물 없음.

출력: artifacts/step0/listening/
  solo_<악기>_ilc.wav              실제 음원 기반 악기별 독주(발음 지연 보정 켬)
  ensemble_before_ilc.wav           5악기 합주, 보정 끔
  ensemble_after_ilc.wav            같은 곡, 보정 켬(원본 음표 동일)
  *_with_click.wav                  정확한 박 위치의 1 kHz 클릭을 얹은 비교용
PCM 24-bit, 48 kHz, 스테레오. 판정은 사람이 듣고 한다(자동 합격 판정 없음).
엔진 출력이 작아(합주 피크 약 -19 dBFS) 모든 파일에 같은 +12 dB를 곱한다. 보정 전후 비교에는 영향이 없다.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

fc = C.load_engine_module()
SR = 48000
BPM = 96.0
Q = 960
OUT = C.ARTIFACTS / "listening"
LAT = C.ARTIFACTS / "latency"
OUTPUT_GAIN_DB = 12.0

# (이름, 엔진, 파일, 프로그램, 키스위치, 지연 프로파일, 게인 dB, 팬)
INSTR = {
    "flute": ("liquidsfz", C.SFZ_FLUTE_KS, 0, 36, "vsco_flute_sus_liquidsfz", -2.0, 0.1),
    "harp": ("sfizz", C.SFZ_HARP, 0, None, "vsco_harp_sfizz", -4.0, -0.3),
    "piano": ("fluidsynth", C.SF2_FLUIDR3, 0, None, "fluidr3_piano", -9.0, 0.2),
    "organ": ("fluidsynth", C.SF2_FLUIDR3, 19, None, "fluidr3_organ", -20.0, 0.0),
    "musicbox": ("fluidsynth", C.SF2_FLUIDR3, 10, None, "fluidr3_musicbox", -12.0, 0.4),
}

# 화성 진행(마디당 하나): Dm7, C, Bb, C, Dm, Am, Bb, A / 반복
CHORDS = [[50, 57, 60, 65], [48, 55, 60, 64], [46, 53, 58, 62], [48, 55, 60, 64],
          [50, 57, 62, 65], [45, 52, 57, 60], [46, 53, 58, 62], [45, 52, 57, 61]] * 2
MELODY = [(0, 74, 2), (2, 76, 1), (3, 77, 1), (4, 76, 2), (6, 74, 1), (7, 72, 1), (8, 74, 3), (11, 69, 1),
          (12, 70, 2), (14, 72, 1), (15, 74, 1), (16, 72, 4), (20, 74, 2), (22, 77, 2), (24, 81, 3), (27, 79, 1),
          (28, 77, 2), (30, 76, 2), (32, 74, 2), (34, 72, 1), (35, 70, 1), (36, 69, 4), (40, 74, 2), (42, 76, 1),
          (43, 77, 1), (44, 79, 2), (46, 81, 2), (48, 82, 3), (51, 81, 1), (52, 79, 2), (54, 77, 2), (56, 76, 4),
          (60, 73, 2), (62, 76, 2)]  # (박, 음높이, 길이 박)


def score():
    ev = {k: [] for k in INSTR}
    for i, (b, p, ln) in enumerate(MELODY):
        ev["flute"].append((b * Q, p, int(ln * Q * 0.92), 70 + (i * 11) % 40))
    for bar, ch in enumerate(CHORDS):
        b0 = bar * 4 * Q
        arp = [ch[0] + 12, ch[1] + 12, ch[2] + 12, ch[3] + 12, ch[2] + 24, ch[3] + 12, ch[1] + 12, ch[2] + 12]
        for j, p in enumerate(arp):
            ev["harp"].append((b0 + j * Q // 2, p, Q * 2, 64 + (j * 9) % 30))
        for half in (0, 2):
            for p in ch[1:]:
                ev["piano"].append((b0 + half * Q, p, int(Q * 1.9), 58))
            ev["piano"].append((b0 + half * Q, ch[0] - 12, int(Q * 1.9), 66))
        for p in (ch[0], ch[1] + 12):
            ev["organ"].append((b0, p, 4 * Q - 40, 90))
        if bar >= 8:  # 후반부 오르골 대선율
            for j, p in enumerate((ch[3] + 24, ch[2] + 24, ch[1] + 24)):
                ev["musicbox"].append((b0 + (j + 1) * Q, p, Q // 2, 80))
    return ev


def table(profile):
    d = json.loads((LAT / f"{profile}.json").read_text(encoding="utf-8"))
    return [int(v) for row in d["table_samples"] for v in row]


def render(names, ilc):
    e = fc.Engine(48000.0, 4096, 960)
    e.set_tempo_map([(0, BPM)])
    ids, evs = {}, []
    sc = score()
    lead = Q  # 첫 박 앞 여유(키스위치)
    for n in names:
        kind, path, prog, ks, prof, gain, pan = INSTR[n]
        t = e.add_track(n, kind, str(path), 0, prog, 256, True)
        e.set_track_gain_db(t, gain)
        e.set_track_pan(t, pan)
        ids[n] = t
        if ks is not None:
            evs += [(0, t, "on", 0, ks, 100), (120, t, "off", 0, ks, 0)]
        for tick, p, ln, v in sc[n]:
            evs += [(tick + lead, t, "on", 0, p, v), (tick + lead + ln, t, "off", 0, p, 0)]
    e.set_events(evs)
    if ilc:
        for n in names:
            e.set_track_compensation(ids[n], table(INSTR[n][4]), True, -1)
    frames = e.tick_to_sample(lead + 16 * 4 * Q) + 4 * SR
    x = e.render_from(0, frames, 512) * np.float32(10 ** (OUTPUT_GAIN_DB / 20))
    info = {"preroll_samples": e.preroll_samples, "stats": e.stats(), "lead_s": e.tick_to_sample(lead) / SR}
    e.shutdown()
    return x, info


def click(n, lead_s):
    y = np.zeros(n, dtype=np.float32)
    t = np.arange(int(0.01 * SR)) / SR
    c = (0.25 * np.sin(2 * np.pi * 1000 * t) * np.exp(-t / 0.003)).astype(np.float32)
    for b in range(16 * 4):
        s = int(round((lead_s + b * 60 / BPM) * SR))
        if s + len(c) < n:
            y[s:s + len(c)] += c * (1.6 if b % 4 == 0 else 1.0)
    return np.stack([y, y], 1)


def write(name, x):
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / name
    fc.write_wav(str(p), np.clip(x, -1, 1).astype(np.float32), SR, "pcm24")
    return p


def main():
    missing = [n for n, v in INSTR.items() if not Path(v[1]).is_file() or not (LAT / f"{v[4]}.json").is_file()]
    if missing:
        raise SystemExit(f"음원 또는 지연 측정 결과 없음: {missing}")
    files = {}
    for n in INSTR:
        x, info = render([n], ilc=True)
        files[f"solo_{n}_ilc.wav"] = {"peak_dbfs": round(C.db(float(np.abs(x).max())), 1), "preroll_ms": round(info["preroll_samples"] / 48, 1)}
        write(f"solo_{n}_ilc.wav", x)
    for ilc in (False, True):
        x, info = render(list(INSTR), ilc)
        tag = "after_ilc" if ilc else "before_ilc"
        write(f"ensemble_{tag}.wav", x)
        write(f"ensemble_{tag}_with_click.wav", x + click(len(x), info["lead_s"]))
        files[f"ensemble_{tag}.wav"] = {"peak_dbfs": round(C.db(float(np.abs(x).max())), 1), "preroll_ms": round(info["preroll_samples"] / 48, 1),
                                        "clipped": info["stats"]["clipped_samples"], "nonfinite": info["stats"]["non_finite_samples"]}
    (OUT / "listening_manifest.json").write_text(json.dumps({"bpm": BPM, "bars": 16, "files": files, "output_gain_db": OUTPUT_GAIN_DB,
                                                             "guide": "ensemble_before/after_ilc_with_click을 번갈아 들으며 하프·플루트가 클릭(박)보다 늦게 들리는지 비교"},
                                                            ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(files, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
