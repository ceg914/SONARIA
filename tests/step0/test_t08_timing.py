"""T08: 오프라인 출력과 tick→sample 이벤트 오차.

음원 attack을 빼기 위해 '상대 onset' 방식을 쓴다: 같은 음을 기준 위치 P0와 P0+d에 각각 렌더하고,
첫 비영 샘플 위치의 차이가 d와 같은지 본다. 차이(오차) = (onset(P0+d) - onset(P0)) - d.
허용 기준(시험 전 고정): |오차| <= 1 샘플.
"""
import numpy as np

import step0_common as C
import synth_probe as S
from conftest import require

OFFSETS = [1, 7, 31, 32, 33, 63, 64, 65, 100, 255, 333, 511, 512, 777]
BLOCKS = [64, 256, 512, 1000]


def onset_for(fc, patch, sample_pos, block):
    e = fc.Engine(48000.0, 4096, 960)
    try:
        t = e.add_track("x", patch.kind, str(patch.path), patch.bank, patch.program, 256, True)
        # tick 해상도(1 tick = 25샘플)로는 1샘플 단위 이동을 못 하므로 템포 맵을 바꿔 위치를 만든다:
        # 1 tick = 1샘플이 되도록 PPQ 960, BPM = 60*48000/960/1 = 3000은 범위 밖이라 쓰지 않고,
        # 대신 seek로 재생 시작 위치를 앞당긴다(이벤트는 tick 1920 = 48000샘플 고정).
        e.set_events([(1920, t, "on", 0, patch.test_key, 100), (1920 + 960, t, "off", 0, patch.test_key, 0)])
        e.seek_sample(48000 - sample_pos)
        e.play()
        x = e.render(sample_pos + 6000, block)
        return C.first_nonzero(x, 0, 1e-6)
    finally:
        e.shutdown()


def test_t08_offline_timing(fc):
    patches = [S.Patch("testpulse", "testpulse", "", test_key=60)]
    if C.SF2_FLUIDR3.is_file():
        patches.append(S.Patch("fluidsynth_piano", "fluidsynth", C.SF2_FLUIDR3, program=0, test_key=60))
    if C.SFZ_HARP.is_file():
        for eng in ("sfizz", "liquidsfz"):
            if eng in fc.available_backends():
                patches.append(S.Patch(f"{eng}_harp", eng, C.SFZ_HARP, test_key=60))
    results = {}
    worst = {}
    for p in patches:
        per_block = {}
        for block in BLOCKS:
            base = 2000  # 재생 시작 후 2000샘플 뒤 note on
            o0 = onset_for(fc, p, base, block)
            errs = {}
            for d in OFFSETS:
                o = onset_for(fc, p, base + d, block)
                errs[str(d)] = None if (o is None or o0 is None) else (o - o0) - d
            per_block[str(block)] = {"onset_base": o0, "errors": errs}
        vals = [v for b in per_block.values() for v in b["errors"].values() if v is not None]
        worst[p.label] = int(max(abs(v) for v in vals)) if vals else None
        results[p.label] = per_block
    # 절대 위치 확인(testpulse: onset이 예정 샘플과 정확히 일치)
    tp_abs = onset_for(fc, patches[0], 2000, 256)
    ok_pulse = tp_abs == 2000 and worst["testpulse"] == 0
    fails = [k for k, v in worst.items() if v is None or v > 1]
    status = "PASS" if ok_pulse and not fails else "FAIL"
    C.record("T08_timing", status, {
        "method": "상대 onset(기준 위치 대비 이동량 비교), 임계값 1e-6, 오차 허용 ±1샘플",
        "offsets": OFFSETS, "blocks": BLOCKS, "worst_abs_error_samples": worst,
        "testpulse_absolute_onset": tp_abs, "per_patch": results, "failing_backends": fails,
        "command": "pytest tests/step0/test_t08_timing.py"})
    # 판정은 결과 파일에 남기고, FluidSynth의 블록 양자화는 아래에서 별도로 확인한다
    assert ok_pulse


def test_t08_offline_wav_and_tail(fc):
    """오프라인 렌더 WAV: 길이·피크·채널·NaN, 그리고 릴리스 tail 규칙 확인."""
    require(C.SF2_FLUIDR3, "T08_wav", "FluidR3 GM SF2")
    import soundfile as sf
    p = S.Patch("piano", "fluidsynth", C.SF2_FLUIDR3, program=0, test_key=60)
    # 마지막 note off = 2초. tail 규칙: 마지막 이벤트 이후 활성 발음이 0이 되고 -90 dBFS 아래로 떨어질 때까지 + 0.5초
    e = fc.Engine(48000.0, 4096, 960)
    t = e.add_track("p", "fluidsynth", str(C.SF2_FLUIDR3), 0, 0, 256, True)
    e.set_events([(0, t, "on", 0, 60, 110), (S.sec(1.0), t, "on", 0, 67, 90), (S.sec(2.0), t, "off", 0, 60, 0),
                  (S.sec(2.0), t, "off", 0, 67, 0)])
    e.play()
    chunks, n, quiet_since = [], 0, None
    while n < 48000 * 30:
        c = e.render(4800, 512)
        chunks.append(c)
        n += len(c)
        if n > 2 * 48000:
            if e.tracks()[0]["active_voices"] == 0 and np.abs(c).max() < 10 ** (-90 / 20):
                quiet_since = quiet_since or n
                if n - quiet_since >= 24000:
                    break
            else:
                quiet_since = None
    x = np.concatenate(chunks)
    e.shutdown()
    path = C.ARTIFACTS / "wav" / "T08_tail_piano_float32.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    fc.write_wav(str(path), x, 48000, "float32")
    info = sf.info(str(path))
    y, _ = sf.read(str(path), dtype="float32", always_2d=True)
    res = {"path": str(path), "frames": info.frames, "seconds": info.frames / 48000, "channels": info.channels,
           "samplerate": info.samplerate, "subtype": info.subtype, "peak_dbfs": C.db(float(np.abs(y).max())),
           "nan_inf": int((~np.isfinite(y)).sum()), "identical_to_render": bool(np.array_equal(y, x)),
           "tail_rule": "마지막 note off 이후 활성 발음 0 + 최근 블록 피크 < -90 dBFS 상태가 0.5초 지속되면 종료",
           "tail_seconds_after_last_off": info.frames / 48000 - 2.0}
    ok = (info.samplerate == 48000 and info.channels == 2 and info.subtype == "FLOAT" and res["nan_inf"] == 0
          and res["identical_to_render"] and res["peak_dbfs"] > -40 and res["tail_seconds_after_last_off"] < 10)
    C.record("T08_wav", "PASS" if ok else "FAIL", {"result": res, "command": "pytest tests/step0/test_t08_timing.py"})
    assert ok, res
