"""T08-R1: STEP 0.5 확정 결정(D2)에 따른 백엔드별 타이밍 판정. 측정 방법은 T08과 같다(상대 onset).
  - testpulse(내부 스케줄러), sfizz, liquidsfz: |오차| <= 1 샘플(기존 목표 유지)
  - FluidSynth: |오차| <= 63 샘플(64프레임 내부 처리 단위, 사용자 승인으로 허용)
T08의 원래 판정(FAIL)은 바꾸지 않고 결과 파일도 따로 남긴다."""
import step0_common as C
import synth_probe as S
from test_t08_timing import BLOCKS, OFFSETS, onset_for

TOL = {"testpulse": 1, "sfizz": 1, "liquidsfz": 1, "fluidsynth": 63}


def test_t08_r1(fc):
    patches = [S.Patch("testpulse", "testpulse", "", test_key=60)]
    if C.SF2_FLUIDR3.is_file():
        patches.append(S.Patch("fluidsynth_piano", "fluidsynth", C.SF2_FLUIDR3, program=0, test_key=60))
    if C.SF3_MUSESCORE.is_file():
        patches.append(S.Patch("fluidsynth_piano_sf3", "fluidsynth", C.SF3_MUSESCORE, program=0, test_key=60))
    if C.SFZ_HARP.is_file():
        for eng in ("sfizz", "liquidsfz"):
            if eng in fc.available_backends():
                patches.append(S.Patch(f"{eng}_harp", eng, C.SFZ_HARP, test_key=60))
                patches.append(S.Patch(f"{eng}_flute", eng, C.SFZ_FLUTE_KS, keyswitch=None, test_key=72))
    res, ok = {}, True
    for p in patches:
        errs = []
        for block in BLOCKS:
            base = 2000
            o0 = onset_for(fc, p, base, block)
            for d in OFFSETS:
                o = onset_for(fc, p, base + d, block)
                errs.append(None if (o is None or o0 is None) else (o - o0) - d)
        vals = [e for e in errs if e is not None]
        worst = max(abs(v) for v in vals) if vals else None
        tol = TOL[p.kind]
        passed = worst is not None and worst <= tol
        res[p.label] = {"engine": p.kind, "worst_abs_error_samples": worst, "tolerance_samples": tol, "pass": passed,
                        "measurements": len(vals)}
        ok &= passed
    C.record("T08_R1", "PASS" if ok else "FAIL", {"results": res, "offsets": OFFSETS, "blocks": BLOCKS,
                                                  "decision": "STEP 0.5 D2: FluidSynth 최대 63샘플 허용, 내부 스케줄러·SFZ ±1샘플 유지",
                                                  "previous_T08": "FAIL(FluidSynth 36샘플, 원래 기준 ±1) — 기록 보존",
                                                  "command": "pytest tests/step0/test_t08_r1_timing.py"})
    assert ok, res
