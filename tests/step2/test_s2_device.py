"""S2-05 오디오 장치. 기준: docs/STEP_2_TEST_PLAN.md 3장. 실제 장치는 없으므로 null 장치와 고장 주입으로 시험한다.
Windows 실기기(S2-05h)는 사용자 실행 도구(tools/windows/step2_device_test.py)의 결과가 올 때까지 BLOCKED."""
from __future__ import annotations

import time

import numpy as np
import pytest

from .s2util import ROOT, SR, record, wait_until


def _svc(native, **kw):
    from sonaria.audio.compile import BackendSpec
    from sonaria.audio.service import AudioEngineService

    return AudioEngineService(native, default_spec=BackendSpec("testpulse"), search_dirs=[], worker_threads=2, **kw)


def _doc():
    from sonaria.model.entities import Instrument
    from sonaria.model.factory import sample_project

    doc = sample_project()
    for iid, inst in list(doc.instruments.items()):
        doc.instruments[iid] = Instrument(id=iid, name=inst.name, engine="testpulse")
    return doc


# ---------------------------------------------------------------- S2-05a
def test_s2_05a_device_selection(native):
    from sonaria.audio import devices as D

    devs = [
        {"index": 0, "name": "Speakers", "host_api": "MME", "host_api_type": 2, "max_output_channels": 2, "is_default_output": True},
        {"index": 3, "name": "Speakers", "host_api": "Windows DirectSound", "host_api_type": 1, "max_output_channels": 2},
        {"index": 7, "name": "Speakers (Realtek)", "host_api": "Windows WASAPI", "host_api_type": 13, "max_output_channels": 2},
        {"index": 9, "name": "Speakers (Realtek)", "host_api": "Windows WDM-KS", "host_api_type": 11, "max_output_channels": 2},
        {"index": 11, "name": "Headphones (USB)", "host_api": "Windows WASAPI", "host_api_type": 13, "max_output_channels": 2},
    ]
    apis = [{"index": 0, "type": 2, "name": "MME", "default_output_device": 0}, {"index": 1, "type": 1, "name": "Windows DirectSound", "default_output_device": 3},
            {"index": 2, "type": 13, "name": "Windows WASAPI", "default_output_device": 7}, {"index": 3, "type": 11, "name": "Windows WDM-KS", "default_output_device": 9}]
    cases = {}
    c = D.choose_default(devs, apis, "win32")
    cases["windows_default_is_wasapi"] = c.host_api == "Windows WASAPI" and c.index == 7
    apis_no_wasapi = [a for a in apis if a["type"] != 13]
    c = D.choose_default([d for d in devs if d["host_api_type"] != 13], apis_no_wasapi, "win32")
    cases["fallback_directsound"] = c.host_api == "Windows DirectSound"
    c = D.choose_default([d for d in devs if d["host_api_type"] in (2, 11)], [a for a in apis if a["type"] in (2, 11)], "win32")
    cases["fallback_mme_not_wdmks"] = c.host_api == "MME"
    c, notice = D.select(devs, apis, "Windows WASAPI", "Headphones (USB)", "win32")
    cases["saved_found_by_name"] = c.index == 11 and notice == ""
    c, notice = D.select(devs, apis, "Windows WASAPI", "없는 장치", "win32")
    cases["saved_missing_default_notice"] = c.index == 7 and notice == "audio.notice.saved_missing"
    c, notice = D.select([], [], "", "", "linux")
    cases["no_device_null"] = c.null and notice == "audio.notice.no_device"
    real = native.list_devices()
    fields = {"index", "name", "host_api", "max_output_channels", "default_sample_rate", "host_api_type"}
    cases["real_list_fields"] = all(fields <= set(d) for d in real)
    ok = all(cases.values())
    record("S2-05a", "PASS" if ok else "FAIL", {"cases": cases, "real_devices": [{k: d[k] for k in ("name", "host_api")} for d in real],
                                                "host_apis": [h["name"] for h in native.host_apis()],
                                                "criterion": "Windows 기본 = WASAPI 기본 출력 → DirectSound → MME(WDM-KS 제외), 저장 장치는 (호스트 API, 이름)으로"})
    assert ok, cases


# ---------------------------------------------------------------- S2-05b
def test_s2_05b_validation(native):
    from sonaria.audio import devices as D
    from sonaria.audio.service import DeviceSettings
    from sonaria.core import strings
    from sonaria.core.paths import find_resources_dir

    strings.load(find_resources_dir())
    cases = {}
    for sr, buf, key in ((22050, 256, "audio.reject.rate"), (48000, 100, "audio.reject.buffer"), (48000, 4096, "audio.reject.buffer"),
                         (88200, 256, "audio.reject.rate")):
        try:
            D.validate(sr, buf)
            cases[f"{sr}/{buf}"] = {"rejected": False}
        except D.SettingsRejected as ex:
            cases[f"{sr}/{buf}"] = {"rejected": ex.key == key, "suggestion": ex.params.get("suggestion"),
                                    "message": strings.tr(ex.key, **ex.params)}
    for sr in D.ALLOWED_RATES:
        for b in D.ALLOWED_BUFFERS:
            D.validate(sr, b)
    probe = [{"sample_rate": 44100.0, "supported": True, "error": ""}, {"sample_rate": 48000.0, "supported": True, "error": ""},
             {"sample_rate": 96000.0, "supported": False, "error": "Invalid sample rate"}]
    try:
        D.check_formats(probe, 96000)
        cases["device_format"] = {"rejected": False}
    except D.SettingsRejected as ex:
        cases["device_format"] = {"rejected": ex.key == "audio.reject.device_format", "suggestion": ex.params["suggestion"],
                                  "message": strings.tr(ex.key, **ex.params)}
    # 서비스: 잘못된 설정을 주면 거부되고 기존 장치는 그대로
    svc = _svc(native)
    svc.open_device(DeviceSettings(device_name="null", buffer_frames=256)).result()
    before = svc.engine.device_stats(False)
    f = svc.open_device(DeviceSettings(device_name="null", buffer_frames=300))
    try:
        f.result()
        cases["service_reject"] = {"rejected": False}
    except D.SettingsRejected as ex:
        time.sleep(0.2)
        after = svc.engine.device_stats(False)
        cases["service_reject"] = {"rejected": True, "device_kept": after["running"] and after["requested_frames"] == before["requested_frames"]}
    svc.shutdown()
    ok = all(v.get("rejected") for v in cases.values()) and cases["service_reject"].get("device_kept") \
        and cases["device_format"].get("suggestion") == 48000 and all("가까운" in v.get("message", "가까운") for v in cases.values())
    record("S2-05b", "PASS" if ok else "FAIL", {"cases": cases,
                                                "criterion": "범위 밖·장치 미지원 값은 한국어 오류와 대안으로 거부, 거부 뒤 기존 장치 유지"})
    assert ok, cases


# ---------------------------------------------------------------- S2-05d
def test_s2_05d_overrun_recording(native):
    e = native.Engine(48000.0, 4096, 960)
    e.add_track("p", "testpulse")
    e.open_device(-1, 48000.0, 256, True)
    e.start_device()
    time.sleep(0.2)
    m0 = e.device_stats(False)["deadline_misses"]
    e.inject_device_fault("slow", 9000, 5)  # 블록 5.33 ms보다 긴 9 ms × 5회
    time.sleep(0.6)
    st = e.device_stats(True)
    e.shutdown()
    added = st["deadline_misses"] - m0
    ok = added >= 5 and st["underflow_flags"] >= 1
    record("S2-05d", "PASS" if ok else "FAIL", {"injected": 5, "deadline_misses_added": added, "underflow_flags": st["underflow_flags"],
                                                "max_callback_us": round(st["max_callback_us"]), "budget_us": round(st["budget_us"]),
                                                "criterion": "처리 지연 N회 주입 → 마감 초과 ≥ N(상태 표시줄 숫자 일치는 S2-11f에서)"})
    assert ok


# ---------------------------------------------------------------- S2-05e
def test_s2_05e_device_loss_recovery(native):
    from sonaria.audio.service import DeviceSettings

    events = []
    svc = _svc(native, notify=events.append)
    doc = _doc()
    svc.load_project(doc.snapshot(), None).result()
    svc.open_device(DeviceSettings(device_name="null")).result()
    trials = []
    for k in range(20):
        kind = "stall" if k % 2 == 0 else "error"
        svc.play()
        time.sleep(0.25)
        n_rec = len(svc.recoveries)
        pos_before = svc.position_samples()
        t_inj = time.monotonic()
        svc.engine.inject_device_fault(kind)
        ok_wait = wait_until(None, lambda: len(svc.recoveries) > n_rec, 5.0)
        t_rec = time.monotonic()
        rec = svc.recoveries[-1] if ok_wait else {}
        time.sleep(0.15)
        playing_after = svc.is_playing()
        trials.append({"kind": kind, "recovered": ok_wait, "detect_and_recover_s": round(t_rec - t_inj, 3),
                       "position_jump_s": round(abs(rec.get("position_after", 0) - rec.get("position_before", 0)) / SR, 3) if rec else None,
                       "playing_after": playing_after, "reason": rec.get("reason")})
        svc.pause()
        time.sleep(0.05)
    svc.seek_tick(3840 * 30)
    time.sleep(0.3)
    held = svc.engine.stats()["held_notes"]
    keys = {e.key for e in events if e.kind in ("device_lost", "device_recovered")}
    svc.shutdown()
    from sonaria.core import strings
    from sonaria.core.paths import find_resources_dir

    strings.load(find_resources_dir())
    korean = all(strings.tr(k) != k for k in keys) and bool(keys)
    ok = (all(t["recovered"] and t["detect_and_recover_s"] <= 1.0 and t["playing_after"] and (t["position_jump_s"] or 0) <= 0.25
              for t in trials) and held == 0 and korean)
    record("S2-05e", "PASS" if ok else "FAIL", {"trials": trials, "held_notes_end": held, "notice_keys": sorted(keys),
                                                "criterion": "정지·오류 각 10회: 1초 안 감지·다시 열기, 재생 계속(위치 차 ≤ 0.25초), 남은 음 0, 한국어 알림",
                                                "note": "detect_and_recover_s = 주입부터 복구 완료까지(감지만이 아니라 다시 열기까지 포함)"})
    assert ok, trials


@pytest.mark.parametrize("how", ["pause", "stop"])
def test_play_right_after_pause_is_not_lost(native, how):
    """엔진이 정지를 아직 처리하지 않았을 때 누른 재생을 버리지 않는다(S2-05e가 느린 PC에서 실패한 원인)."""
    from sonaria.audio.service import DeviceSettings

    svc = _svc(native)
    svc.load_project(_doc().snapshot(), None).result()
    svc.open_device(DeviceSettings(device_name="null", buffer_frames=2048)).result()
    try:
        svc.seek_tick(1920)
        svc.play()                                  # 옮긴 직후의 재생도 옮긴 자리에서 시작한 것으로 안다
        assert svc.play_start_tick == 1920 and wait_until(None, svc.is_playing, 2.0)
        for _ in range(5):
            time.sleep(0.12)
            getattr(svc, how)()
            svc.play()
            time.sleep(0.15)
            assert svc.is_playing() and svc.play_requested()
        assert how == "pause" or svc.play_start_tick == 1920
        svc.play()
        svc.pause()
        assert wait_until(None, lambda: not svc.is_playing(), 2.0)
    finally:
        svc.shutdown()


# ---------------------------------------------------------------- S2-05f
def test_s2_05f_device_change_while_playing(native):
    from sonaria.audio.service import DeviceSettings

    svc = _svc(native)
    doc = _doc()
    svc.load_project(doc.snapshot(), None).result()
    svc.open_device(DeviceSettings(device_name="null", buffer_frames=256)).result()
    svc.play()
    time.sleep(0.5)
    res = {}
    for label, settings in (("buffer_512", DeviceSettings(device_name="null", buffer_frames=512)),
                            ("rate_44100", DeviceSettings(device_name="null", sample_rate=44100, buffer_frames=512))):
        tick_before = svc.position_tick()
        tm_b = svc.tempo_map()
        t0 = time.monotonic()
        svc.open_device(settings).result()
        dt = time.monotonic() - t0
        tick_after = svc.position_tick()
        tm_a = svc.tempo_map()
        # 장치를 바꾸는 동안 지난 실제 시간만큼은 앞으로 가 있을 수 있다(재생 중). 그 시간을 빼고 비교한다
        moved_s = tm_a.tick_to_seconds(max(0, tick_after)) - tm_b.tick_to_seconds(max(0, tick_before))
        st = svc.engine.device_stats(False)
        res[label] = {"playing": svc.is_playing(), "reopen_s": round(dt, 3), "moved_s": round(moved_s, 3),
                      "error_vs_elapsed_ms": round(1000 * abs(moved_s - min(moved_s, dt)), 1),
                      "sample_rate": st["actual_sample_rate"], "buffer": st["requested_frames"],
                      "limit_ms": round(1000 * settings.buffer_frames / settings.sample_rate + 50, 1)}
        time.sleep(0.3)
    svc.pause()
    time.sleep(0.1)
    held = svc.engine.stats()["held_notes"]
    svc.shutdown()
    ok = all(v["playing"] and v["moved_s"] >= -0.001 and v["moved_s"] <= v["reopen_s"] + v["limit_ms"] / 1000 for v in res.values()) \
        and res["rate_44100"]["sample_rate"] == 44100 and held == 0
    record("S2-05f", "PASS" if ok else "FAIL", {"results": res, "held_notes_after_pause": held,
                                                "criterion": "변경 뒤 재생 유지, 곡 위치 차 ≤ 버퍼 1개 + 50 ms(다시 여는 동안 흐른 시간 제외), 남은 음 0"})
    assert ok, res


# ---------------------------------------------------------------- S2-05g
def test_s2_05g_settings_persist(qapp, tmp_path, native):
    from sonaria.audio import devices as D
    from sonaria.core.settings import SettingsManager

    f = tmp_path / "settings.json"
    s = SettingsManager(f)
    s.update(audio_host_api="Windows WASAPI", audio_device="Headphones (USB)", audio_sample_rate=96000, audio_buffer=512)
    s2 = SettingsManager(f)
    d = s2.data
    same = (d.audio_host_api, d.audio_device, d.audio_sample_rate, d.audio_buffer) == ("Windows WASAPI", "Headphones (USB)", 96000, 512)
    choice, notice = D.select([{"index": 0, "name": "Speakers", "host_api": "Windows WASAPI", "host_api_type": 13,
                                "max_output_channels": 2, "is_default_output": True}],
                              [{"index": 0, "type": 13, "name": "Windows WASAPI", "default_output_device": 0}],
                              d.audio_host_api, d.audio_device, "win32")
    ok = same and choice.name == "Speakers" and notice == "audio.notice.saved_missing"
    record("S2-05g", "PASS" if ok else "FAIL", {"restored_same": same, "missing_device_fallback": choice.name, "notice": notice,
                                                "criterion": "다시 실행 뒤 같은 장치·샘플레이트·버퍼, 없으면 기본 장치 + 알림"})
    assert ok


# ---------------------------------------------------------------- S2-05h
def test_s2_05h_windows_real_device_blocked():
    import json

    p = ROOT / "artifacts" / "step2" / "windows_device" / "result.json"
    if p.is_file():
        d = json.loads(p.read_text(encoding="utf-8"))
        record("S2-05h", d.get("status", "FAIL"), {"from_user_pc": d})
        return
    record("S2-05h", "BLOCKED", {"reason": "Windows 실기기(WASAPI) 결과 없음. 이 환경에는 오디오 장치가 없고, CI 성공은 실기기 시험을 대신하지 않는다",
                                 "tool": "tools/windows/step2_device_test.py",
                                 "criterion": "실제 음원 8트랙 10분 underrun 0, 남은 음 0, 장치 분리·재연결 복구"})
