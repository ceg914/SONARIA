"""T02: Python 바인딩 — import, 생성/종료, 오류 전파, 잘못된 입력에서 크래시 없음."""
import json
import subprocess
import sys
import textwrap

import numpy as np
import pytest

import step0_common as C


def test_t02_bindings(fc, tmp_path):
    checks = {}
    checks["backends"] = fc.available_backends()
    e = fc.Engine(48000.0, 4096, 960)
    checks["sample_rate"] = e.sample_rate
    tid = e.add_track("pulse", "testpulse")
    e.set_events([(0, tid, "on", 0, 60, 100), (960, tid, "off", 0, 60, 0)])
    e.play()
    x = e.render(4800, 256)
    checks["render_shape"] = list(x.shape)
    assert x.shape == (4800, 2) and x[0, 0] > 0

    errors = {}

    def expect(name, exc, fn):
        try:
            fn()
        except exc as ex:  # 기대한 예외 타입
            errors[name] = f"{type(ex).__name__}: {ex}"
            return
        errors[name] = "예외 없음(실패)"
        raise AssertionError(name)

    expect("missing_file", ValueError, lambda: e.add_track("x", "fluidsynth", str(tmp_path / "없음.sf2")))
    expect("unknown_backend", ValueError, lambda: e.add_track("x", "vst3"))
    expect("bad_event_type", ValueError, lambda: e.set_events([(0, tid, "boom", 0, 60, 100)]))
    expect("midi_range", ValueError, lambda: e.set_events([(0, tid, "on", 0, 128, 100)]))
    expect("negative_tick", ValueError, lambda: e.set_events([(-1, tid, "on", 0, 60, 100)]))
    expect("bad_track_id", IndexError, lambda: e.set_track_gain_db(42, 0.0))
    expect("nan_gain", ValueError, lambda: e.set_track_gain_db(tid, float("nan")))
    expect("bad_tempo", ValueError, lambda: e.set_tempo_map([(0, 0.0)]))
    expect("bad_loop", ValueError, lambda: e.set_loop_ticks(960, 0, True))
    expect("bad_render_block", ValueError, lambda: e.render(100, 0))
    expect("bad_buffer", ValueError, lambda: e.open_device(-1, 48000.0, 3, True))
    expect("sr_mismatch", ValueError, lambda: e.open_device(-1, 44100.0, 256, True))
    expect("start_unopened", RuntimeError, lambda: e.start_device())
    # 이전 타임라인이 유지되는지(검증 실패가 원본을 바꾸지 않음)
    e.seek_sample(0)
    e.play()
    y = e.render(4800, 256)
    assert y[0, 0] > 0

    # null 장치 열기/시작/정지/닫기 및 중복 호출
    e.open_device(-1, 48000.0, 256, True)
    expect("double_open", RuntimeError, lambda: e.open_device(-1, 48000.0, 256, True))
    e.start_device()
    e.start_device()
    e.stop_device()
    e.stop_device()
    e.close_device()
    e.close_device()
    e.shutdown()
    e.shutdown()
    expect("after_shutdown", RuntimeError, lambda: e.play())

    # 손상 파일: 별도 프로세스에서 실행해 크래시 여부를 종료 코드로 확인
    bad_sf2 = tmp_path / "손상.sf2"
    bad_sf2.write_bytes(b"RIFF\x10\x00\x00\x00sfbkLIST" + bytes(range(256)) * 4)
    bad_sfz = tmp_path / "손상.sfz"
    bad_sfz.write_text("<region> sample=없는샘플.wav lokey=a hikey=\n<<<>>> \x00\x01 garbage", encoding="utf-8")
    empty_sfz = tmp_path / "빈.sfz"
    empty_sfz.write_text("", encoding="utf-8")
    script = textwrap.dedent(f"""
        import sys, json
        sys.path.insert(0, {str(C.BUILD)!r})
        import sonaria_poc as fc
        out = {{}}
        e = fc.Engine(48000.0, 4096, 960)
        for name, kind, path in [("sf2", "fluidsynth", {str(bad_sf2)!r}),
                                 ("sfz_sfizz", "sfizz", {str(bad_sfz)!r}),
                                 ("sfz_liquid", "liquidsfz", {str(bad_sfz)!r}),
                                 ("empty_sfizz", "sfizz", {str(empty_sfz)!r}),
                                 ("empty_liquid", "liquidsfz", {str(empty_sfz)!r})]:
            if kind not in fc.available_backends():
                out[name] = "백엔드 미포함"; continue
            try:
                t = e.add_track(name, kind, path)
                e.set_events([(0, t, "on", 0, 60, 100)]); e.play()
                x = e.render(4800, 256)
                out[name] = "로드됨(무음 여부: %s)" % (float(abs(x).max()) == 0.0)
            except Exception as ex:
                out[name] = type(ex).__name__ + ": " + str(ex)
        e.shutdown()
        print(json.dumps(out, ensure_ascii=False))
    """)
    r = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=120)
    corrupt = {"returncode": r.returncode, "stdout_tail": r.stdout.strip().splitlines()[-1:] if r.stdout else [],
               "stderr_tail": r.stderr.strip().splitlines()[-3:]}
    ok = r.returncode == 0
    status = "PASS" if ok else "FAIL"
    C.record("T02", status, {"checks": checks, "errors": errors, "corrupt_files": corrupt,
                             "command": "pytest tests/step0/test_t02_bindings.py"})
    assert ok, corrupt
