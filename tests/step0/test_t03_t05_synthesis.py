"""T03(SF2), T04(SF3), T05(SFZ) 실제 음원 합성 시험. 형식별 결과는 서로 대신하지 않는다."""
import numpy as np
import pytest
import soundfile as sf

import step0_common as C
import synth_probe as S
from conftest import require


def wav_roundtrip(fc, x, stem):
    """float32/pcm24/pcm16으로 써서 soundfile로 다시 읽고 헤더·길이·오차를 확인."""
    res = {}
    for fmt, subtype, tol in (("float32", "FLOAT", 0.0), ("pcm24", "PCM_24", 1.2 / 2**23), ("pcm16", "PCM_16", 1.2 / 2**15)):
        path = C.ARTIFACTS / "wav" / f"{stem}_{fmt}.wav"
        path.parent.mkdir(parents=True, exist_ok=True)
        fc.write_wav(str(path), x, 48000, fmt)
        info = sf.info(str(path))
        y, sr = sf.read(str(path), dtype="float64", always_2d=True)
        err = float(np.abs(y - np.clip(x, -1, 1)).max())
        res[fmt] = {"path": str(path), "samplerate": info.samplerate, "channels": info.channels, "frames": info.frames,
                    "subtype": info.subtype, "max_abs_error": err,
                    "ok": info.samplerate == 48000 and info.channels == 2 and info.frames == len(x)
                    and info.subtype == subtype and err <= tol and np.isfinite(y).all()}
    return res


def judge_basic(m):
    """형식 공통 최소 통과 조건."""
    reasons = []
    if m["peak_dbfs"] < -60:
        reasons.append("신호 없음")
    if m["non_finite"]:
        reasons.append("NaN/Inf")
    if m["voices_end"] != 0:
        reasons.append(f"note off 후 활성 발음 {m['voices_end']}개 남음")
    if m["panic"]["voices_after"] != 0 or m["panic"]["peak_after_dbfs"] > -90:
        reasons.append("패닉 후 소리 남음")
    return reasons


def run_format(fc, test_id, patches, release_window):
    results, reasons = [], []
    for p in patches:
        m = S.probe_patch(fc, p, release_window)
        m["wav"] = wav_roundtrip(fc, m["_audio_example"], f"{test_id}_{p.label}")
        r = judge_basic(m)
        if not all(v["ok"] for v in m["wav"].values()):
            r.append("WAV 왕복 검증 실패")
        if not m["velocity"]["monotonic"]:
            r.append("velocity 증가에 따른 RMS 증가 아님")
        m["fail_reasons"] = r
        reasons += [f"{p.label}: {x}" for x in r]
        results.append(S.strip_audio(m))
    status = "PASS" if not reasons else "FAIL"
    C.record(test_id, status, {"patches": results, "fail_reasons": reasons,
                               "command": f"pytest tests/step0/test_t03_t05_synthesis.py -k {test_id.lower()}",
                               "listening": "청취 미검증(헤드리스 환경, 사람이 듣지 않음)"})
    return status, reasons, results


def test_t03_sf2(fc):
    require(C.SF2_FLUIDR3, "T03", "FluidR3 GM SF2")
    patches = [S.Patch("fluidr3_piano", "fluidsynth", C.SF2_FLUIDR3, program=0, test_key=60),
               S.Patch("fluidr3_musicbox", "fluidsynth", C.SF2_FLUIDR3, program=10, test_key=72),
               S.Patch("fluidr3_church_organ", "fluidsynth", C.SF2_FLUIDR3, program=19, test_key=60)]
    status, reasons, _ = run_format(fc, "T03", patches, release_window=4.0)
    assert status == "PASS", reasons


def test_t04_sf3(fc):
    require(C.SF3_MUSESCORE, "T04", "MuseScore General SF3")
    patches = [S.Patch("musescore_piano_sf3", "fluidsynth", C.SF3_MUSESCORE, program=0, test_key=60),
               S.Patch("musescore_musicbox_sf3", "fluidsynth", C.SF3_MUSESCORE, program=10, test_key=72)]
    status, reasons, _ = run_format(fc, "T04", patches, release_window=4.0)
    assert status == "PASS", reasons


@pytest.mark.parametrize("engine", ["sfizz", "liquidsfz"])
def test_t05_sfz(fc, engine):
    require(C.SFZ_HARP, "T05", "VSCO 2 CE Harp.sfz")
    require(C.SFZ_FLUTE_KS, "T05", "VSCO 2 CE Flute-KS.sfz")
    if engine not in fc.available_backends():
        pytest.skip(f"{engine} 미포함 빌드")
    patches = [S.Patch(f"vsco_harp_{engine}", engine, C.SFZ_HARP, test_key=60),
               S.Patch(f"vsco_flute_ks_{engine}", engine, C.SFZ_FLUTE_KS, keyswitch=36, test_key=72)]
    tid = f"T05_{engine}"
    status, reasons, results = run_format(fc, tid, patches, release_window=14.0)

    # 키스위치: 36(지속 비브라토 없음) vs 39(스타카토) — 0.5~1.4초 RMS 비교
    ks = {}
    for sw in (36, 39):
        p = S.Patch("ks", engine, C.SFZ_FLUTE_KS, keyswitch=sw, test_key=72)
        r = S.render(fc, p, [(S.sec(0.2), "on", 72, 100), (S.sec(1.6), "off", 72, 0)], 1.8)
        ks[sw] = C.rms(S.seg(r.audio, 0.6, 1.5))
    ks_diff = C.db(ks[39]) - C.db(ks[36])
    keyswitch = {"rms_db_sustain_sw36": round(C.db(ks[36]), 1), "rms_db_staccato_sw39": round(C.db(ks[39]), 1),
                 "staccato_minus_sustain_db": round(ks_diff, 1), "works": bool(ks_diff < -20)}
    # 긴 음 유지(샘플 루프 여부): 지속 키스위치로 14초 누름
    p = S.Patch("long", engine, C.SFZ_FLUTE_KS, keyswitch=36, test_key=72)
    r = S.render(fc, p, [(S.sec(0.2), "on", 72, 100), (S.sec(14.0), "off", 72, 0)], 14.5)
    long_hold = {f"{t}s": round(C.db(C.rms(S.seg(r.audio, t, t + 0.5))), 1) for t in (1, 5, 9, 11, 13)}
    extra = {"keyswitch": keyswitch, "long_hold_rms_db": long_hold,
             "note": "VSCO 플루트 지속 샘플은 약 10~13초이며 루프 지점이 없으면 그 뒤 무음이 정상"}
    data = C.RESULTS / f"{tid}.json"
    import json
    d = json.loads(data.read_text(encoding="utf-8"))
    d.update(extra)
    if not keyswitch["works"]:
        d["status"] = "FAIL"
        d["fail_reasons"].append("키스위치 전환이 렌더에 반영되지 않음")
    data.write_text(json.dumps(d, ensure_ascii=False, indent=2, default=C._json_default), encoding="utf-8")
    assert d["status"] == "PASS", d["fail_reasons"]
