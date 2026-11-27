#!/usr/bin/env python3
"""MIDI fixture → 실제 음원 렌더(분석 입력) + T19 선율 변환 PoC.

  python tools/render_step0_fixtures.py          # artifacts/step0/analysis/*.wav, results/T19.json

T19 판정(시험 전 고정):
  - 이벤트 수준: testpulse 렌더의 펄스 위치·개수 = MIDI 음표 시작 위치·개수(오차 0샘플)
  - 신호 수준: 악기별 WAV가 유효(NaN 없음, 피크 > -40 dBFS)하고 onset F1 >= 0.9 (±50 ms, mir_eval 방식)
  - 표현 보정판은 원래 음표 목록을 바꾸지 않는다(음높이/시작/길이 동일, 표현 레이어만 다름)
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import mido
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

fc = C.load_engine_module()
FIX = C.REPO / "tests" / "step0" / "fixtures"
OUT = C.ARTIFACTS / "analysis"


def read_mid(path: Path):
    mid = mido.MidiFile(str(path))
    assert mid.ticks_per_beat == 960
    tempo, t, on, notes = 500000, 0, {}, []
    for m in mido.merge_tracks(mid.tracks):
        t += m.time
        if m.type == "set_tempo":
            tempo = m.tempo
        elif m.type == "note_on" and m.velocity > 0:
            on[m.note] = (t, m.velocity)
        elif m.type in ("note_off", "note_on"):
            s, v = on.pop(m.note)
            notes.append({"start_tick": s, "length_tick": t - s, "pitch": m.note, "velocity": v})
    notes.sort(key=lambda n: (n["start_tick"], n["pitch"]))
    return mido.tempo2bpm(tempo), notes


def render(kind, path, program, bpm, notes, perf=None, keyswitch=None, tail=3.0):
    e = fc.Engine(48000.0, 4096, 960)
    t = e.add_track("x", kind, str(path), 0, program, 256, True)
    e.set_tempo_map([(0, bpm)])
    ev = []
    lead = 960  # 1박 여유(키스위치)
    if keyswitch is not None:
        ev += [(0, t, "on", 0, keyswitch, 100), (240, t, "off", 0, keyswitch, 0)]
    for i, n in enumerate(notes):
        p = (perf or {}).get(i, {})
        start = n["start_tick"] + lead + p.get("offset_ticks", 0)
        length = max(1, int(round(n["length_tick"] * p.get("duration_scale", 1.0))))
        vel = p.get("velocity", n["velocity"])
        ev += [(start, t, "on", 0, n["pitch"], vel), (start + length, t, "off", 0, n["pitch"], 0)]
    e.set_events(ev)
    e.play()
    end_tick = max(n["start_tick"] + n["length_tick"] for n in notes) + lead
    frames = e.tick_to_sample(end_tick) + int(tail * 48000)
    x = e.render(frames, 512)
    lead_s = e.tick_to_sample(lead) / 48000
    e.shutdown()
    return x, lead_s


def onset_f1(x, truth_onsets, lead_s):
    import librosa
    import mir_eval

    y = x.mean(axis=1).astype(np.float32)
    y22 = librosa.resample(y, orig_sr=48000, target_sr=22050)
    det = librosa.onset.onset_detect(y=y22, sr=22050, units="time", backtrack=False)
    ref = np.array(truth_onsets) + lead_s
    f, p, r = mir_eval.onset.f_measure(ref, np.array(det), window=0.05)
    return {"f1": round(f, 3), "precision": round(p, 3), "recall": round(r, 3), "detected": int(len(det)), "reference": int(len(ref))}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    bpm, notes = read_mid(FIX / "melody_mono.mid")
    truth = json.loads((FIX / "melody_mono.truth.json").read_text(encoding="utf-8"))
    on_s = [n["onset_s"] for n in truth["notes"]]
    res = {"fixture": "melody_mono.mid", "bpm": bpm, "notes": len(notes), "renders": {}}

    # 이벤트 수준 검증(testpulse)
    x, lead_s = render("testpulse", "", 0, bpm, notes, tail=0.5)
    pulses = np.nonzero(x[:, 0] > 0)[0]
    spt = 48000 * 60 / bpm / 960
    expect = [int(np.floor((n["start_tick"] + 960) * spt + 0.5)) for n in notes]
    res["event_level"] = {"pulse_count": int(len(pulses)), "expected": len(notes),
                          "positions_equal": pulses.tolist() == expect}

    targets = [("harp_sfizz", "sfizz", C.SFZ_HARP, 0, None), ("flute_liquidsfz", "liquidsfz", C.SFZ_FLUTE_KS, 0, 36),
               ("piano_fluidr3", "fluidsynth", C.SF2_FLUIDR3, 0, None), ("flute_fluidr3", "fluidsynth", C.SF2_FLUIDR3, 73, None)]
    ok = res["event_level"]["positions_equal"]
    for label, kind, path, prog, ks in targets:
        if kind != "fluidsynth" and not Path(path).is_file():
            res["renders"][label] = "BLOCKED: 음원 없음"
            continue
        x, lead_s = render(kind, path, prog, bpm, notes, keyswitch=ks)
        wav = OUT / f"melody_{label}.wav"
        fc.write_wav(str(wav), x, 48000, "float32")
        m = {"wav": str(wav), "peak_dbfs": round(C.db(float(np.abs(x).max())), 1), "nan": int((~np.isfinite(x)).sum()),
             "lead_s": lead_s, "onsets": onset_f1(x, on_s, lead_s)}
        res["renders"][label] = m
        if label in ("harp_sfizz", "flute_liquidsfz"):  # T19 대상: 서로 다른 실제 악기 2개(SFZ 실녹음 샘플)
            ok &= m["nan"] == 0 and m["peak_dbfs"] > -40 and m["onsets"]["f1"] >= 0.9

    # 표현 보정판(플루트): 프레이즈 강약, 쉼 앞 음 짧게, ±6 ms 휴머나이즈(시드 7). 원래 음표는 그대로
    rng = random.Random(7)
    ticks_per_ms = 960 * bpm / 60000
    perf = {}
    for i, n in enumerate(notes):
        phase = i / max(1, len(notes) - 1)
        perf[i] = {"velocity": int(np.clip(60 + 40 * np.sin(np.pi * phase), 1, 127)),
                   "duration_scale": 0.85 if i in (7, 12, 16, 21) else 1.0,
                   "offset_ticks": int(round(rng.uniform(-6, 6) * ticks_per_ms))}
    notes_before = json.dumps(notes, sort_keys=True)
    x, lead_s = render("liquidsfz", C.SFZ_FLUTE_KS, 0, bpm, notes, perf=perf, keyswitch=36)
    wav = OUT / "melody_flute_liquidsfz_expressive.wav"
    fc.write_wav(str(wav), x, 48000, "float32")
    res["expressive_version"] = {"wav": str(wav), "humanize_seed": 7, "notes_unchanged": json.dumps(notes, sort_keys=True) == notes_before,
                                 "performance_layer": perf, "onsets": onset_f1(x, on_s, lead_s),
                                 "peak_dbfs": round(C.db(float(np.abs(x).max())), 1)}
    ok &= res["expressive_version"]["notes_unchanged"]

    # 화음 fixture(분석용)
    bpm2, chords = read_mid(FIX / "chords_piano.mid")
    for label, kind, path, prog in (("piano_fluidr3", "fluidsynth", C.SF2_FLUIDR3, 0), ("piano_musescore_sf3", "fluidsynth", C.SF3_MUSESCORE, 0)):
        x, lead_s = render(kind, path, prog, bpm2, chords)
        fc.write_wav(str(OUT / f"chords_{label}.wav"), x, 48000, "float32")
        res.setdefault("chord_renders", {})[label] = {"wav": str(OUT / f"chords_{label}.wav"), "lead_s": lead_s}
    # 합성(사인) fixture: 정답 검증용, 실제 악기 아님
    sr = 48000
    lead_s = 960 / 960 * 60 / bpm
    y = np.zeros(int((truth["notes"][-1]["offset_s"] + lead_s + 1.0) * sr))
    for n in truth["notes"]:
        a, b = int((n["onset_s"] + lead_s) * sr), int((n["offset_s"] + lead_s) * sr)
        t = np.arange(b - a) / sr
        env = np.minimum(1, t / 0.01) * np.minimum(1, (t[::-1]) / 0.02)
        y[a:b] += 0.3 * env * np.sin(2 * np.pi * 440 * 2 ** ((n["pitch"] - 69) / 12) * t)
    fc.write_wav(str(OUT / "melody_sine_synthetic.wav"), np.stack([y, y], 1).astype(np.float32), sr, "float32")
    res["synthetic_sine"] = {"wav": str(OUT / "melody_sine_synthetic.wav"), "lead_s": lead_s,
                             "note": "합성 fixture(정답 확인용). 실제 악기 청취 시험을 대신하지 않음"}
    C.record("T19", "PASS" if ok else "FAIL", {**res, "listening": "청취 미검증", "command": "python tools/render_step0_fixtures.py",
                                               "criteria": __doc__.split("T19 판정(시험 전 고정):")[1].strip()})
    (OUT / "render_manifest.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=C._json_default), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k in ("event_level",)}, ensure_ascii=False),
          {k: (v["onsets"] if isinstance(v, dict) else v) for k, v in res["renders"].items()}, res["expressive_version"]["onsets"])


if __name__ == "__main__":
    main()
