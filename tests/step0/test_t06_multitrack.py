"""T06: 8개 독립 트랙, 세 합성 백엔드 혼합, mute/게인 제어.

판정 방법: 트랙별 독립 출력이라면 (전체 믹스) = Σ(트랙 k만 켠 렌더)가 부동소수 오차 안에서 성립해야 한다.
게인 -6.0206 dB = 진폭 0.5배, mute = 0배를 같은 방식으로 확인한다. 결정성(같은 입력 → 같은 출력)도 함께 본다.
"""
import numpy as np
import pytest

import step0_common as C
import synth_probe as S

TRACKS = [
    ("piano_sf2", "fluidsynth", "SF2", 0),
    ("musicbox_sf2", "fluidsynth", "SF2", 10),
    ("organ_sf2", "fluidsynth", "SF2", 19),
    ("strings_sf3", "fluidsynth", "SF3", 48),
    ("harp_sfizz", "sfizz", "HARP", 0),
    ("flute_sfizz", "sfizz", "FLUTE", 0),
    ("harp_liquidsfz", "liquidsfz", "HARP", 0),
    ("flute_liquidsfz", "liquidsfz", "FLUTE", 0),
]
PATHS = {"SF2": C.SF2_FLUIDR3, "SF3": C.SF3_MUSESCORE, "HARP": C.SFZ_HARP, "FLUTE": C.SFZ_FLUTE_KS}


def build(fc, gains=None, mutes=None):
    e = fc.Engine(48000.0, 4096, 960)
    ids = []
    for name, kind, src, prog in TRACKS:
        ids.append(e.add_track(name, kind, str(PATHS[src]), 0, prog, 256, True))
    for i, tid in enumerate(ids):
        if gains and i in gains:
            e.set_track_gain_db(tid, gains[i])
        if mutes and i in mutes:
            e.set_track_mute(tid, True)
    ev = []
    melody = [60, 62, 64, 67, 69, 72, 71, 67]
    for i, tid in enumerate(ids):
        start = S.sec(0.5) + i * 240  # 첫 블록(게인 램프) 이후 시작
        for j, k in enumerate(melody):
            t0 = start + j * 480
            key = k + (12 if "musicbox" in TRACKS[i][0] else 0)
            ev += [(t0, tid, "on", 0, key, 70 + j * 5), (t0 + 420, tid, "off", 0, key, 0)]
    e.set_events(ev)
    return e, ids


def render(fc, seconds=4.0, **kw):
    e, ids = build(fc, **kw)
    e.play()
    x = e.render(int(seconds * 48000), 256)
    st = e.stats()
    tr = e.tracks()
    e.shutdown()
    return x, st, tr


def test_t06_multitrack(fc):
    missing = [str(p) for p in PATHS.values() if not p.is_file()]
    if missing or not {"sfizz", "liquidsfz"} <= set(fc.available_backends()):
        C.record("T06", "BLOCKED", {"reason": f"음원 또는 백엔드 없음: {missing}"})
        pytest.skip("음원 없음")
    full, st, tr = render(fc)
    full2, _, _ = render(fc)
    deterministic = bool(np.array_equal(full, full2))
    solos = []
    for k in range(len(TRACKS)):
        x, _, _ = render(fc, mutes=set(range(len(TRACKS))) - {k})
        solos.append(x)
    sum_err = float(np.abs(full - np.sum(solos, axis=0)).max())
    per_track_rms_db = {TRACKS[k][0]: round(C.db(C.rms(s)), 1) for k, s in enumerate(solos)}
    # 트랙 3(오르간) mute → 전체 - 해당 solo와 일치
    muted, _, _ = render(fc, mutes={2})
    mute_err = float(np.abs(muted - (full - solos[2])).max())
    # 트랙 5(sfizz 플루트) -6.0206 dB → solo 진폭 0.5배
    half, _, _ = render(fc, gains={5: -6.0206}, mutes=set(range(len(TRACKS))) - {5})
    gain_ratio = float(np.abs(half).max() / max(np.abs(solos[5]).max(), 1e-12))
    gain_err = float(np.abs(half - 0.5 * solos[5]).max())
    tol = 1e-5
    ok = (all(C.rms(s) > 1e-4 for s in solos) and sum_err < tol and mute_err < tol and gain_err < tol
          and st["non_finite_samples"] == 0 and st["dropped_events"] == 0)
    res = {
        "tracks": [{"name": t["name"], "engine": t["info"]["engine"]} for t in tr],
        "deterministic_repeat": deterministic,
        "sum_of_solos_max_error": sum_err,
        "mute_max_error": mute_err,
        "gain_minus6db_peak_ratio": gain_ratio,
        "gain_max_error": gain_err,
        "tolerance": tol,
        "per_track_solo_rms_db": per_track_rms_db,
        "mix_peak_dbfs": C.db(float(np.abs(full).max())),
        "engine_stats": st,
        "note": "8트랙은 STEP 0 초기 조건. 제품 목표 32트랙/256발음 성공을 뜻하지 않음",
        "command": "pytest tests/step0/test_t06_multitrack.py",
    }
    path = C.ARTIFACTS / "wav" / "T06_mix_8tracks_float32.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    fc.write_wav(str(path), full, 48000, "float32")
    res["mix_wav"] = str(path)
    C.record("T06", "PASS" if ok else "FAIL", res)
    assert ok, res
