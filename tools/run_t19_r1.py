#!/usr/bin/env python3
"""T19-R1: 발음 지연 보정(ILC)을 켠 뒤 T19와 같은 기준으로 다시 판정한다. 기존 T19 결과는 바꾸지 않는다.

시험 전에 고정한 조건(T19와 동일):
  - fixture: tests/step0/fixtures/melody_mono.mid (22음)
  - 대상: VSCO 하프(sfizz), VSCO 플루트 지속 키스위치 36(liquidsfz)
  - 검출: librosa.onset.onset_detect 기본값(22,050 Hz 재표본), mir_eval.onset.f_measure, 창 ±50 ms
  - 통과: 악기별 onset F1 >= 0.9
  - 바뀐 것: 보정 표(tools/measure_latency.py, 지표 t10_ms)로 ILC를 켜고 render_from(0)으로 곡 위치에 맞춰 렌더
참고 분석(판정에 쓰지 않음): attack50 표로 보정했을 때의 F1, 검출 onset 분류(일치/음 끝 근처/음 중간)

실행: PYTHONPATH=<분석 venv site-packages> python tools/run_t19_r1.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import mido
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

fc = C.load_engine_module()
FIX = C.REPO / "tests" / "step0" / "fixtures"
LAT = C.ARTIFACTS / "latency"
OUT = C.ARTIFACTS / "listening"
SR = 48000


def read_mid(path):
    mid = mido.MidiFile(str(path))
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


def table_from(profile: str, key: str = "table_samples"):
    d = json.loads((LAT / f"{profile}.json").read_text(encoding="utf-8"))
    return [int(v) for row in d[key] for v in row]


def render(kind, path, prog, bpm, notes, keyswitch=None, table=None, extra_tracks=(), seconds_tail=3.0):
    e = fc.Engine(48000.0, 4096, 960)
    e.set_tempo_map([(0, bpm)])
    t = e.add_track("main", kind, str(path), 0, prog, 256, True)
    lead = 960  # 1박(키스위치 여유)
    ev = []
    if keyswitch is not None:
        ev += [(0, t, "on", 0, keyswitch, 100), (240, t, "off", 0, keyswitch, 0)]
    for n in notes:
        s = n["start_tick"] + lead
        ev += [(s, t, "on", 0, n["pitch"], n["velocity"]), (s + n["length_tick"], t, "off", 0, n["pitch"], 0)]
    for (k2, p2, prog2, evs2, tab2) in extra_tracks:
        t2 = e.add_track("extra", k2, str(p2), 0, prog2, 256, True)
        ev += [(tick + lead, t2, typ, 0, d1, d2) for tick, typ, d1, d2 in evs2]
        if tab2 is not None:
            e.set_events(ev)  # 트랙 ID 확정 후 표 설정을 위해 임시로 넣는다
            e.set_track_compensation(t2, tab2, True, -1)
    e.set_events(ev)
    original = [tuple(x[:6]) for x in e.events()]
    if table is not None:
        e.set_track_compensation(t, table, True, -1)
    unchanged = [tuple(x[:6]) for x in e.events()] == original
    end_tick = max(n["start_tick"] + n["length_tick"] for n in notes) + lead
    frames = e.tick_to_sample(end_tick) + int(seconds_tail * SR)
    x = e.render_from(0, frames, 512)
    lead_s = e.tick_to_sample(lead) / SR
    st = e.stats()
    pre = e.preroll_samples
    e.shutdown()
    return x, lead_s, unchanged, st, pre


def onset_eval(x, ref_onsets, ref_offsets):
    import librosa
    import mir_eval

    y = x.mean(axis=1).astype(np.float32)
    y22 = librosa.resample(y, orig_sr=SR, target_sr=22050)
    det = librosa.onset.onset_detect(y=y22, sr=22050, units="time", backtrack=False)
    ref = np.array(ref_onsets)
    f, p, r = mir_eval.onset.f_measure(ref, np.array(det), window=0.05)
    nearest = [float((det[np.argmin(np.abs(det - o))] - o) * 1000) for o in ref] if len(det) else []
    # 검출 onset 분류: 기준 onset ±50 ms / 음 끝(off) ±80 ms / 그 밖(음 중간)
    cls = {"matched": 0, "near_note_end": 0, "mid_note_or_other": 0}
    fp_after_start = []  # 음 중간 오탐이 직전 기준 음 시작에서 몇 ms 뒤인가(이중 검출 진단용)
    for d in det:
        if np.min(np.abs(ref - d)) <= 0.05:
            cls["matched"] += 1
        elif np.min(np.abs(np.array(ref_offsets) - d)) <= 0.08:
            cls["near_note_end"] += 1
        else:
            cls["mid_note_or_other"] += 1
            prev = ref[ref <= d]
            if len(prev):
                fp_after_start.append(round(float(d - prev.max()) * 1000))
    missed = [{"index": i, "nearest_ms": round(e, 1)} for i, e in enumerate(nearest) if abs(e) > 50.0]
    return {"f1": round(f, 3), "precision": round(p, 3), "recall": round(r, 3), "detected": int(len(det)),
            "reference": int(len(ref)), "nearest_error_ms": {"median": round(float(np.median(nearest)), 1) if nearest else None,
                                                              "min": round(min(nearest), 1) if nearest else None,
                                                              "max": round(max(nearest), 1) if nearest else None},
            "detected_classification": cls, "mid_note_fp_ms_after_note_start": sorted(fp_after_start),
            "missed_reference_notes": missed}


def click_track(n_frames, bpm, lead_s, beats):
    """정확한 위치의 1 kHz 짧은 클릭(10 ms, -18 dBFS). 청취 비교용 기준."""
    y = np.zeros(n_frames, dtype=np.float32)
    t = np.arange(int(0.01 * SR)) / SR
    c = (0.125 * np.sin(2 * np.pi * 1000 * t) * np.exp(-t / 0.003)).astype(np.float32)
    for b in range(beats):
        s = int(round((lead_s + b * 60.0 / bpm) * SR))
        if s + len(c) < n_frames:
            y[s:s + len(c)] += c
    return np.stack([y, y], axis=1)


def write(name, x):
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / name
    fc.write_wav(str(p), np.clip(x, -1, 1).astype(np.float32), SR, "pcm24")
    return str(p)


def main():
    bpm, notes = read_mid(FIX / "melody_mono.mid")
    truth = json.loads((FIX / "melody_mono.truth.json").read_text(encoding="utf-8"))
    res = {"criteria": __doc__.split("시험 전에 고정한 조건(T19와 동일):")[1].split("실행:")[0].strip(), "instruments": {}}
    beats = int(truth["notes"][-1]["offset_s"] * bpm / 60) + 2
    targets = [("harp", "sfizz", C.SFZ_HARP, 0, None, "vsco_harp_sfizz"),
               ("flute", "liquidsfz", C.SFZ_FLUTE_KS, 0, 36, "vsco_flute_sus_liquidsfz")]
    ok = True
    for name, kind, path, prog, ks, prof in targets:
        if not Path(path).is_file() or not (LAT / f"{prof}.json").is_file():
            res["instruments"][name] = "BLOCKED: 음원 또는 지연 측정 결과 없음"
            ok = False
            continue
        out = {}
        for variant, table in (("before_ilc", None), ("after_ilc_t10", table_from(prof)),
                               ("after_ilc_attack50_reference", table_from(prof, "table_samples_attack50"))):
            x, lead_s, unchanged, st, pre = render(kind, path, prog, bpm, notes, keyswitch=ks, table=table)
            ref_on = [n["onset_s"] + lead_s for n in truth["notes"]]
            ref_off = [n["offset_s"] + lead_s for n in truth["notes"]]
            ev = onset_eval(x, ref_on, ref_off)
            files = {"wav": write(f"T19R1_{name}_{variant}.wav", x)}
            if variant != "after_ilc_attack50_reference":
                files["wav_with_click"] = write(f"T19R1_{name}_{variant}_with_click.wav", x + click_track(len(x), bpm, lead_s, beats))
            out[variant] = {**ev, "original_notes_unchanged": unchanged, "preroll_samples": pre,
                            "late_dispatches": st["late_dispatches"], **files}
        passed = out["after_ilc_t10"]["f1"] >= 0.9
        out["T19_R1_pass"] = passed
        ok &= passed and out["after_ilc_t10"]["original_notes_unchanged"]
        res["instruments"][name] = out
        print(name, {k: (v["f1"], v["detected"], v["nearest_error_ms"]["median"], v["detected_classification"])
                     for k, v in out.items() if isinstance(v, dict)})
    C.record("T19_R1", "PASS" if ok else "FAIL", {**res, "previous_T19": "FAIL(보존, docs/step0_evidence/results/T19.json)",
                                                  "listening": "청취 미검증(사용자 확인용 WAV 제공)",
                                                  "history": "첫 T19-R1 실행(플루트 F1 0.486)은 플루트 지연 표가 키스위치 처리 오류로 스타카토를 측정한 상태였다. "
                                                             "기록은 artifacts/step0/results/T19_R1_superseded_keyswitch_bug.json에 보존",
                                                  "command": "python tools/run_t19_r1.py"})


if __name__ == "__main__":
    main()
