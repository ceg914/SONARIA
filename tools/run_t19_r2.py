"""T19-R2 측정(STEP 6). 네 가지를 나누어 잰다. 판정은 하지 않는다: 합격 기준은 사용자가 아직 정하지 않았다(TD-06).

a 실제 발음 위치: 정답 음마다 창(-30~+80 ms) 안에서 포락선이 최대값의 -20 dB에 처음 닿는 시각의 오차. 검출기를 쓰지 않는다.
b 음표 단위 채보: 시작 ±50 ms, 같은 반음의 F1. Basic Pitch(별도 환경)와 내장 단선율 분석기를 함께 적는다.
c 지속음 중복 검출: 정답 음 하나 안에서 더 검출된 시작 수. librosa 기본 검출기와 내장 분석기, 사인 대조군.
d 청취: 이름을 가린 파일과 기록 양식을 만든다. 채우는 것은 사용자다.

T19-R1의 기록과 판정(FAIL)은 바꾸지 않는다.
실행: python tools/run_t19_r2.py [--analysis-python 분석용 python] (먼저 tools/measure_latency.py로 지연 표를 만든다)
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

import run_t19_r1 as R1
from sonaria.analysis import dsp, poly

OUT = R1.OUT.parent / "t19_r2"
SR = R1.SR
DOC = R1.C.REPO / "docs" / "step6_evidence" / "results" / "T19_R2.json"
LIBROSA = """
import json,sys,librosa
y,sr=librosa.load(sys.argv[1],sr=22050,mono=True)
print(json.dumps(librosa.onset.onset_detect(y=y,sr=sr,units='time').tolist()))
"""


def timing(x, ons):
    m, err = np.abs(x).max(1) if x.ndim > 1 else np.abs(x), []
    m = np.array([m[max(0, i - 48): i + 1].max() for i in range(0, len(m), 12)])      # 1 ms 최대값, 0.25 ms 간격
    for t in ons:
        a, b = int((t - 0.03) * SR / 12), int((t + 0.08) * SR / 12)
        w = m[max(0, a):b]
        err.append(round((int(np.argmax(w >= w.max() * 0.1)) + max(0, a)) * 12 / SR * 1000 - t * 1000, 2))
    e = np.abs(err)
    return {"notes": len(err), "within_20ms": round(float((e <= 20).mean()), 3), "median_ms": round(float(np.median(err)), 2), "max_abs_ms": round(float(e.max()), 2),
            "at_window_start": int(sum(v <= -29.7 for v in err)), "errors_ms": err}


def f1(ref, got, tol=0.05):
    left, hit = list(got), 0
    for a, p in ref:
        c = [g for g in left if g[1] == p and abs(g[0] - a) <= tol]
        if c:
            left.remove(min(c, key=lambda g: abs(g[0] - a)))
            hit += 1
    return {"f1": round(2 * hit / max(1, len(ref) + len(got)), 3), "matched": hit, "detected": len(got), "reference": len(ref)}


def repeats(spans, got):
    """음마다 하나를 넘는 시작의 수. 음 시작 30 ms 전부터 음 끝 30 ms 전까지를 그 음으로 본다."""
    extra = [max(0, sum(a - 0.03 <= g < b - 0.03 for g in got) - 1) for a, b in spans]
    return {"notes_with_repeats": round(sum(e > 0 for e in extra) / len(extra), 3), "extra_onsets": int(sum(extra)), "notes": len(extra)}


def sine(truth, lead):
    x = np.zeros(int((truth[-1]["offset_s"] + lead + 1) * SR))
    for n in truth:
        k = int((n["offset_s"] - n["onset_s"]) * SR)
        t, i = np.arange(k) / SR, int((n["onset_s"] + lead) * SR)
        x[i:i + k] += 0.3 * np.sin(2 * np.pi * 440 * 2 ** ((n["pitch"] - 69) / 12) * t) * np.minimum(1, np.minimum(t / 0.01, (k - np.arange(k)) / (0.02 * SR)))
    return x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--analysis-python", default="")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    bpm, notes = R1.read_mid(R1.FIX / "melody_mono.mid")
    truth = json.loads((R1.FIX / "melody_mono.truth.json").read_text(encoding="utf-8"))["notes"]
    rt = poly.probe(a.analysis_python) if a.analysis_python else None
    cases = [("sine", None, None)]
    for name, kind, path, ks, prof in (("harp", "sfizz", R1.C.SFZ_HARP, None, "vsco_harp_sfizz"), ("flute", "liquidsfz", R1.C.SFZ_FLUTE_KS, 36, "vsco_flute_sus_liquidsfz")):
        if Path(path).is_file() and (R1.LAT / f"{prof}.json").is_file():
            cases += [(f"{name}_before", (kind, path, ks), None), (f"{name}_after", (kind, path, ks), prof)]
    res = {"id": "T19_R2", "status": "MEASURED(판정 없음. 기준은 사용자 결정 대기)", "poly": rt.version if rt else None, "algorithm": "builtin-1", "cases": {}}
    pairs = {}
    for name, inst, prof in cases:
        if inst is None:
            lead, x = 0.5, sine(truth, 0.5)
        else:
            x, lead, *_ = R1.render(inst[0], inst[1], 0, bpm, notes, keyswitch=inst[2], table=R1.table_from(prof) if prof else None)
        f = OUT / f"{name}.wav"
        sf.write(str(f), x, SR, subtype="PCM_24")
        mono, r = dsp.decimate(np.asarray(x).mean(1) if np.ndim(x) > 1 else x, SR)
        ref = [(n["onset_s"] + lead, n["pitch"]) for n in truth]
        spans = [(n["onset_s"] + lead, n["offset_s"] + lead) for n in truth]
        mel = [(n["start_s"], n["pitch"]) for n in dsp.melody(mono, r).get("notes", ())]
        c = res["cases"][name] = {"a_timing": timing(np.asarray(x), [t for t, _ in ref]), "b_builtin": f1(ref, mel), "c_builtin": repeats(spans, [t for t, _ in mel])}
        if rt:
            bp = [(n["start_s"], n["pitch"]) for n in poly.transcribe(rt, mono, r, lambda: None)["notes"]]
            c["b_basic_pitch"], c["c_basic_pitch"] = f1(ref, bp), repeats(spans, [t for t, _ in bp])
            p = subprocess.run([a.analysis_python, "-c", LIBROSA, str(f)], capture_output=True, text=True)
            c["c_librosa"] = repeats(spans, json.loads(p.stdout.strip().splitlines()[-1])) if p.returncode == 0 else {"error": p.returncode}
        if inst is not None:
            pairs.setdefault(name.rsplit("_", 1)[0], []).append(f)
    # d: 이름을 가린 청취 묶음. 정답 표는 따로 둔다
    blind, key = OUT / "listening", {}
    blind.mkdir(exist_ok=True)
    rng = random.Random(19)
    with open(blind / "기록.csv", "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.writer(fp)
        w.writerow(["묶음", "음 번호", "A(늦음/맞음/이름)", "B(늦음/맞음/이름)", "전체 선호(A/B/같음)"])
        for k, fs in pairs.items():
            fs = rng.sample(fs, len(fs))
            for s, f in zip("AB", fs):
                (blind / f"{k}_{s}.wav").write_bytes(f.read_bytes())
                key[f"{k}_{s}"] = f.stem
            w.writerows([k, i + 1, "", "", ""] for i in range(len(truth)))
    (OUT / "정답표.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    res["d_listening"] = "NOT_RUN(사용자 청취 필요). 파일과 양식은 artifacts/step0/t19_r2/listening에 만든다"
    DOC.parent.mkdir(parents=True, exist_ok=True)
    DOC.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for n, c in res["cases"].items():
        print(n, {k: {q: z for q, z in v.items() if q != "errors_ms"} for k, v in c.items()})


if __name__ == "__main__":
    sys.exit(main())
