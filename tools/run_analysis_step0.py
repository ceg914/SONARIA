#!/usr/bin/env python3
"""T12(Basic Pitch) + pYIN + FFmpeg 디코딩 시험. 분석 전용 가상환경에서 실행한다(엔진 모듈 불필요).

  <analysis-venv>/bin/python tools/run_analysis_step0.py

비교 허용 오차(시험 전 고정, STEP_0_SPEC 6장):
  - onset ±50 ms, pitch는 같은 반음(±50 cents)
  - offset 조건: (a) 무시(onset-only), (b) mir_eval 기본: max(50 ms, 음 길이의 20%)
  - 정확도 임계값은 정하지 않는다(데이터 부족). 수치만 기록한다.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

REPO = Path(__file__).resolve().parents[1]
ART = REPO / "artifacts" / "step0"
OUT = ART / "analysis"
RES = ART / "results"
FIX = REPO / "tests" / "step0" / "fixtures"


def record(tid, status, payload):
    RES.mkdir(parents=True, exist_ok=True)
    payload = {"id": tid, "status": status, "environment": {"python": sys.version.split()[0], "platform": platform.platform(),
               "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, **payload}
    (RES / f"{tid}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")


def truth(name, lead_s):
    t = json.loads((FIX / f"{name}.truth.json").read_text(encoding="utf-8"))
    iv = np.array([[n["onset_s"] + lead_s, n["offset_s"] + lead_s] for n in t["notes"]])
    hz = np.array([440 * 2 ** ((n["pitch"] - 69) / 12) for n in t["notes"]])
    return iv, hz


def score(ref_iv, ref_hz, est_iv, est_hz):
    import mir_eval

    out = {}
    if len(est_iv) == 0:
        return {"onset_only": {"precision": 0, "recall": 0, "f1": 0}, "with_offset": {"precision": 0, "recall": 0, "f1": 0}, "notes": 0}
    for key, ratio in (("onset_only", None), ("with_offset", 0.2)):
        p, r, f, _ = mir_eval.transcription.precision_recall_f1_overlap(ref_iv, ref_hz, est_iv, est_hz, onset_tolerance=0.05,
                                                                        pitch_tolerance=50.0, offset_ratio=ratio, offset_min_tolerance=0.05)
        out[key] = {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3)}
    out["notes"] = int(len(est_iv))
    return out


def basic_pitch_run(wav: Path):
    from basic_pitch import ICASSP_2022_MODEL_PATH
    from basic_pitch.inference import predict

    onnx = Path(ICASSP_2022_MODEL_PATH).parent / "nmp.onnx"
    t0 = time.perf_counter()
    _, midi, events = predict(str(wav), model_or_model_path=str(onnx))
    dt = time.perf_counter() - t0
    mid_path = OUT / (wav.stem + ".basic_pitch.mid")
    midi.write(str(mid_path))
    iv = np.array([[e[0], e[1]] for e in events]) if events else np.zeros((0, 2))
    hz = np.array([440 * 2 ** ((e[2] - 69) / 12) for e in events]) if events else np.zeros(0)
    return iv, hz, dt, mid_path


def pyin_run(wav: Path):
    import librosa

    y, sr = librosa.load(str(wav), sr=22050, mono=True)
    t0 = time.perf_counter()
    f0, voiced, _ = librosa.pyin(y, fmin=librosa.note_to_hz("C3"), fmax=librosa.note_to_hz("C7"), sr=sr, frame_length=2048, hop_length=256)
    onsets = set(librosa.onset.onset_detect(y=y, sr=sr, hop_length=256, backtrack=True).tolist())
    dt = time.perf_counter() - t0
    hop_s = 256 / sr
    midi = np.where(voiced & np.isfinite(f0), np.round(librosa.hz_to_midi(np.nan_to_num(f0, nan=1.0))), -1)
    notes, cur = [], None
    for i, m in enumerate(midi):
        split = i in onsets
        if cur and (m != cur[2] or split or m < 0):
            if (i - cur[0]) * hop_s >= 0.06:
                notes.append((cur[0] * hop_s, i * hop_s, cur[2]))
            cur = None
        if m >= 0 and cur is None:
            cur = [i, i, m]
    if cur and (len(midi) - cur[0]) * hop_s >= 0.06:
        notes.append((cur[0] * hop_s, len(midi) * hop_s, cur[2]))
    iv = np.array([[a, b] for a, b, _ in notes]) if notes else np.zeros((0, 2))
    hz = np.array([440 * 2 ** ((p - 69) / 12) for _, _, p in notes]) if notes else np.zeros(0)
    times = np.arange(len(f0)) * hop_s
    return iv, hz, dt, (times, np.nan_to_num(f0, nan=0.0), voiced)


def raw_pitch_accuracy(ref_iv, ref_hz, times, f0, voiced):
    import mir_eval

    ref_f = np.zeros_like(times)
    for (a, b), h in zip(ref_iv, ref_hz):
        ref_f[(times >= a) & (times < b)] = h
    scores = mir_eval.melody.evaluate(times, ref_f, times, np.where(voiced, f0, 0.0))
    return {k: round(float(scores[k]), 3) for k in ("Raw Pitch Accuracy", "Voicing Recall", "Voicing False Alarm", "Overall Accuracy")}


def t12(manifest):
    import basic_pitch
    import librosa
    import onnxruntime

    cases = []
    for label, m in manifest["renders"].items():
        if isinstance(m, dict):
            cases.append(("melody_mono", f"melody_{label}", Path(m["wav"]), m["lead_s"], "샘플 기반 렌더(SFZ/SF2)"))
    cases.append(("melody_mono", "melody_flute_expressive", Path(manifest["expressive_version"]["wav"]), manifest["renders"]["flute_liquidsfz"]["lead_s"], "샘플 기반 렌더 + 표현(±6 ms)"))
    cases.append(("melody_mono", "melody_sine", Path(manifest["synthetic_sine"]["wav"]), manifest["synthetic_sine"]["lead_s"], "합성 사인 fixture"))
    for label, m in manifest["chord_renders"].items():
        cases.append(("chords_piano", f"chords_{label}", Path(m["wav"]), m["lead_s"], "샘플 기반 렌더(화음)"))
    rows = {}
    for fixture, label, wav, lead, kind in cases:
        ref_iv, ref_hz = truth(fixture, lead)
        dur = sf.info(str(wav)).duration
        iv, hz, dt, mid = basic_pitch_run(wav)
        row = {"kind": kind, "audio_seconds": round(dur, 2), "reference_notes": int(len(ref_iv)),
               "basic_pitch": {**score(ref_iv, ref_hz, iv, hz), "seconds": round(dt, 2), "realtime_factor": round(dt / dur, 3), "midi": str(mid)}}
        if fixture == "melody_mono":
            piv, phz, pdt, (times, f0, voiced) = pyin_run(wav)
            row["pyin"] = {**score(ref_iv, ref_hz, piv, phz), "seconds": round(pdt, 2),
                           "frame_level": raw_pitch_accuracy(ref_iv, ref_hz, times, f0, voiced)}
        rows[label] = row
        print(label, row["basic_pitch"]["onset_only"], row.get("pyin", {}).get("onset_only"))
    record("T12", "PASS", {
        "criteria_fixed_before_run": __doc__.split("비교 허용 오차(시험 전 고정, STEP_0_SPEC 6장):")[1].strip(),
        "versions": {"basic_pitch": "0.4.0", "model": "ICASSP 2022 nmp.onnx", "onnxruntime": onnxruntime.__version__,
                     "librosa": librosa.__version__, "execution": "CPU(onnxruntime CPUExecutionProvider)"},
        "install_note": "Python 3.13 + basic-pitch 0.4.0은 tensorflow<2.15.1 의존성 때문에 기본 설치 불가 → --no-deps + onnxruntime으로 ONNX 모델 사용",
        "basic_pitch_defaults": {"onset_threshold": 0.5, "frame_threshold": 0.3, "minimum_note_length_ms": 127.7},
        "results": rows,
        "status_reason": "실행·MIDI 출력·정답 비교를 수행함(통과 기준은 실행과 기록). 실제 연주 녹음 시험은 BLOCKED",
        "real_recordings": "BLOCKED: 정답 MIDI가 있는 실제 연주 녹음 없음",
        "gpu": "SKIPPED: GPU 없음",
        "command": "<analysis-venv>/bin/python tools/run_analysis_step0.py"})


def ffmpeg_codecs():
    src = OUT / "melody_flute_liquidsfz.wav"
    x, sr = sf.read(str(src), dtype="float32", always_2d=True)
    rows = {}
    encs = {"wav": ["-c:a", "pcm_s24le"], "flac": ["-c:a", "flac"], "mp3": ["-c:a", "libmp3lame", "-b:a", "192k"],
            "ogg": ["-c:a", "libvorbis", "-q:a", "5"], "m4a": ["-c:a", "aac", "-b:a", "192k"]}
    with tempfile.TemporaryDirectory() as d:
        for ext, args in encs.items():
            enc = Path(d) / f"t.{ext}"
            r1 = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), *args, str(enc)], capture_output=True, text=True)
            dec = Path(d) / f"t_{ext}.wav"
            r2 = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(enc), "-ar", "48000", "-c:a", "pcm_f32le", str(dec)], capture_output=True, text=True)
            row = {"encode_ok": r1.returncode == 0, "decode_ok": r2.returncode == 0, "encoded_bytes": enc.stat().st_size if enc.exists() else 0}
            if r2.returncode == 0:
                y, sr2 = sf.read(str(dec), dtype="float32", always_2d=True)
                # 소리가 있는 구간(1~2초)을 기준으로 ±100 ms 범위에서 상호상관 최대 위치를 찾는다
                a = x[48000:96000, 0]
                b = y[48000 - 4800:96000 + 4800, 0]
                corr = np.correlate(b, a, mode="valid")
                lag = int(np.argmax(corr)) - 4800
                row.update({"decoded_frames": int(len(y)), "source_frames": int(len(x)), "frame_diff": int(len(y) - len(x)),
                            "estimated_start_offset_samples": lag})
            try:
                z, _ = sf.read(str(enc), dtype="float32", always_2d=True)
                row["libsndfile_direct_decode"] = f"가능({len(z)} frames)"
            except Exception as e:
                row["libsndfile_direct_decode"] = f"불가: {type(e).__name__}"
            rows[ext] = row
    ver = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True).stdout.splitlines()[0]
    ok = all(r["encode_ok"] and r["decode_ok"] for r in rows.values())
    record("T_ffmpeg_decode", "PASS" if ok else "FAIL", {
        "ffmpeg": ver, "source": str(src), "results": rows,
        "note": "디코딩 가능 여부는 이 FFmpeg 빌드 기준. 시험 파일은 자체 렌더를 FFmpeg로 인코딩한 것(외부 실제 파일 아님). "
                "frame_diff/start_offset은 인코더 지연·패딩 영향",
        "command": "<analysis-venv>/bin/python tools/run_analysis_step0.py"})
    print(json.dumps(rows, ensure_ascii=False))


if __name__ == "__main__":
    manifest = json.loads((OUT / "render_manifest.json").read_text(encoding="utf-8"))
    ffmpeg_codecs()
    if "--codecs-only" not in sys.argv:
        t12(manifest)
