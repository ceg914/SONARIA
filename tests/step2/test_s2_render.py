"""S2-10 렌더링. 기준: docs/STEP_2_TEST_PLAN.md 8장."""
from __future__ import annotations

import errno
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from .s2util import BEAT, ROOT, SR, db, pulses, real_instruments, record, synth_instruments


def _project(kind_map: dict[str, tuple[str, str]], bars: int = 4, seed: int = 3):
    """트랙마다 (엔진, 파일) 악기를 둔 자체 작곡 짧은 프로젝트."""
    from sonaria.model.document import new_document
    from sonaria.model.entities import ChannelStrip, Clip, Instrument, Note, Track, new_id

    rng = random.Random(seed)
    doc = new_document("렌더 시험")
    for i, (name, (eng, path)) in enumerate(kind_map.items()):
        iid = new_id()
        doc.instruments[iid] = Instrument(id=iid, name=name, engine=eng, source_kind="file", source=path)
        t = Track(id=new_id(), name=name, instrument_id=iid)
        doc.insert_track(t, i)
        doc.mix[t.id] = ChannelStrip(track_id=t.id, gain_db=-6.0, pan=[-0.4, 0.0, 0.4][i % 3])
        c = Clip(id=new_id(), track_id=t.id, start_tick=0, length_tick=3840 * bars)
        doc.put_clip(c)
        for b in range(bars * 4):
            p = [60, 62, 64, 67, 69, 72][(b * (i + 2) + rng.randrange(3)) % 6] - 12 * (i % 2)
            doc.put_note(Note(id=new_id(), clip_id=c.id, pitch=p, start_tick=b * 960 + 10 * i, length_tick=700,
                              velocity=70 + (b * 5 + i * 11) % 40))
    return doc


def _settings(path, **kw):
    from sonaria.audio.render import RenderSettings

    return RenderSettings(path=Path(path), **kw)


# ---------------------------------------------------------------- S2-10a
def test_s2_10a_offline_equals_realtime(native, tmp_path):
    from sonaria.audio import compile as C

    inst = {**synth_instruments(), **real_instruments()}
    cases = [("testpulse", "testpulse", ""), ("fluidsynth", "fluidsynth", inst.get("fluidr3", inst["sf2"]))]
    if "sfizz" in native.available_backends():
        cases.append(("sfizz", "sfizz", inst.get("vsco_harp", inst["sfz"])))
    res = {}
    for label, kind, path in cases:
        doc = _project({"a": (kind, path)}, bars=2)
        src = doc.snapshot()
        ix = C.Index(src)
        frames = 3 * SR

        def build(offline: bool):
            e = native.Engine(48000.0, 4096, 960)
            t = e.add_track("a", kind, path, 0, 0, 256, offline, "standard")
            evs = C.compile_note_events(src, {doc.track_order[0]: t}, ix)
            e.set_events_arrays(*evs.cols())
            e.set_track_gain_db(t, -6.0)
            return e

        # 실시간: null 장치(블록 256) 캡처. sfizz는 실시간 모드 로딩이 끝나도록 잠깐 기다린다
        e = build(False)
        time.sleep(1.0)
        e.enable_capture(frames)
        e.play()
        e.open_device(-1, 48000.0, 256, True)
        e.start_device()
        t_end = time.monotonic() + 10
        while time.monotonic() < t_end and e.device_stats(False)["callbacks"] * 256 < frames + 4096:
            time.sleep(0.05)
        e.stop_device()
        rt = e.take_capture()[:frames]
        e.shutdown()
        # 오프라인 표준 품질, 같은 블록 크기
        e = build(True)
        e.play()
        off = e.render(frames, 256)
        e.shutdown()
        diff = float(np.abs(rt - off).max()) if rt.shape == off.shape else float("inf")
        res[label] = {"frames": int(rt.shape[0]), "bit_identical": bool(rt.shape == off.shape and np.array_equal(rt, off)),
                      "max_diff_dbfs": round(db(diff), 1) if np.isfinite(diff) else "길이 다름",
                      "peak_dbfs": round(db(float(np.abs(off).max())), 1)}
    ok = all(res[k]["bit_identical"] for k in res if k in ("testpulse", "fluidsynth"))
    if "sfizz" in res:
        v = res["sfizz"]["max_diff_dbfs"]
        ok &= isinstance(v, float) and v <= -80.0
    record("S2-10a", "PASS" if ok else "FAIL", {"results": res, "instruments": {k: Path(p).name for _, k, p in cases if p},
                                                "criterion": "같은 블록 크기에서 null 장치 캡처 = 표준 오프라인 렌더: testpulse·FluidSynth 비트 동일, "
                                                             "sfizz 최대 차 ≤ -80 dBFS"})
    assert ok, res


# ---------------------------------------------------------------- S2-10b
def test_s2_10b_high_quality_difference(native, tmp_path):
    from sonaria.audio.render import render_project

    inst = {**synth_instruments(), **real_instruments()}
    res = {}
    for label, kind, path in (("sfizz", "sfizz", inst.get("vsco_harp", inst["sfz"])),
                              ("fluidsynth", "fluidsynth", inst.get("fluidr3", inst["sf2"]))):
        if kind not in native.available_backends():
            continue
        doc = _project({"a": (kind, path)}, bars=2)
        outs = {}
        for q in ("standard", "high"):
            p = tmp_path / f"{label}_{q}.wav"
            r = render_project(native, doc.snapshot(), None, _settings(p, bit_depth=32, quality=q, tail_max_s=2.0), search_dirs=[])
            outs[q] = sf.read(str(p), dtype="float32")[0]
        a, b = outs["standard"], outs["high"]
        n = min(len(a), len(b))
        d = a[:n] - b[:n]
        res[label] = {"identical": bool(len(a) == len(b) and np.array_equal(a, b)),
                      "diff_rms_dbfs": round(db(float(np.sqrt(np.mean(d ** 2)))), 1) if d.size else None,
                      "diff_max_dbfs": round(db(float(np.abs(d).max())), 1) if d.size else None,
                      "finite": bool(np.isfinite(a).all() and np.isfinite(b).all()), "instrument": Path(path).name}
    ok = res.get("fluidsynth", {}).get("identical", False) and res.get("sfizz", {}).get("identical") is False \
        and all(v["finite"] for v in res.values())
    record("S2-10b", "PASS" if ok else "FAIL", {"results": res,
                                                "criterion": "sfizz 고품질과 표준의 차(측정), 비트 불일치·유한값. FluidSynth는 비트 동일"})
    assert ok, res


# ---------------------------------------------------------------- S2-10c
def test_s2_10c_formats(native, tmp_path):
    from sonaria.audio.render import ffmpeg_path, render_project

    inst = synth_instruments()
    doc = _project({"a": ("fluidsynth", inst["sf2"]), "b": ("testpulse", "")}, bars=2)
    src = doc.snapshot()
    ref_p = tmp_path / "ref.wav"
    r = render_project(native, src, None, _settings(ref_p, bit_depth=32, tail_max_s=1.0), search_dirs=[])
    ref = sf.read(str(ref_p), dtype="float32")[0]
    res = {}
    for fmt, bits in (("wav", 16), ("wav", 24), ("wav", 32), ("flac", 16), ("flac", 24), ("mp3", 24), ("ogg", 24)):
        p = tmp_path / f"o_{fmt}{bits}.{fmt}"
        rr = render_project(native, src, None, _settings(p, format=fmt, bit_depth=bits, tail_max_s=1.0), search_dirs=[])
        item = {"status": rr.status, "error": rr.error_key}
        if fmt in ("mp3", "ogg") and ffmpeg_path() is None:
            item["rejected_without_ffmpeg"] = rr.status == "failed" and rr.error_key == "render.error.ffmpeg_missing"
            item["ok"] = item["rejected_without_ffmpeg"]
            res[f"{fmt}{bits}"] = item
            continue
        try:
            info = sf.info(str(p))
            y = sf.read(str(p), dtype="float64")[0]
        except Exception as ex:  # noqa: BLE001
            item.update(ok=False, read_error=type(ex).__name__)
            res[f"{fmt}{bits}"] = item
            continue
        item.update(samplerate=info.samplerate, channels=info.channels, frames=info.frames, ref_frames=len(ref))
        if fmt in ("wav", "flac"):
            lsb = 1.0 / (2 ** (bits - 1))
            diff = float(np.abs(y - ref.astype(np.float64)).max()) if len(y) == len(ref) else float("inf")
            lim = 0.0 if bits == 32 else (lsb if bits == 24 else 3 * lsb)  # 16비트: 1 LSB + 디더(최대 2 LSB)
            item.update(max_diff_lsb=round(diff / lsb, 3) if np.isfinite(diff) else None,
                        ok=info.samplerate == SR and info.channels == 2 and len(y) == len(ref) and diff <= lim + 1e-12)
        else:
            dur_err_ms = abs(info.frames - len(ref)) / SR * 1000
            item.update(duration_error_ms=round(dur_err_ms, 1), ok=info.samplerate == SR and info.channels == 2 and dur_err_ms <= 50)
        res[f"{fmt}{bits}"] = item
    ok = all(v["ok"] for v in res.values())
    record("S2-10c", "PASS" if ok else "FAIL", {"results": res, "ffmpeg": bool(ffmpeg_path()),
                                                "criterion": "읽기 가능, 샘플레이트·채널, PCM 길이 ±0·손실 ±50 ms, float 비트 동일, 24비트 ≤1 LSB, 16비트 ≤3 LSB(디더 포함)"})
    assert ok, res


# ---------------------------------------------------------------- S2-10d / S2-10e / S2-10f
def test_s2_10d_e_f_range_stems_tail(native, tmp_path):
    from sonaria.audio.render import render_project

    inst = {**synth_instruments(), **real_instruments()}
    doc = _project({"pulse": ("testpulse", ""), "sine": ("fluidsynth", inst["sf2"]),
                    "piano": ("fluidsynth", inst.get("fluidr3", inst["sf2"]))}, bars=4)
    src = doc.snapshot()
    # (d) 선택 범위: 2마디~3마디. testpulse 트랙의 첫 임펄스 위치 = 범위 안 첫 음 - 범위 시작
    sel = tmp_path / "sel.wav"
    r = render_project(native, src, None, _settings(sel, bit_depth=32, range="selection", start_tick=3840, end_tick=3840 * 3,
                                                    stems=True, tail_max_s=3.0), search_dirs=[])
    pulse_stem = sf.read(str(sel.with_name("sel_pulse.wav")), dtype="float32")[0]
    first = pulses(pulse_stem)[:1]
    pulse_track = doc.track_order[0]
    clip = doc.clips_in_track(pulse_track)[0]
    starts = sorted(clip.start_tick + n.start_tick for n in doc.notes_in_clip(clip.id))
    in_range = [s for s in starts if 3840 <= s < 3840 * 3]
    want_first = int(round((in_range[0] - 3840) / 960 * BEAT))
    full = tmp_path / "full.wav"
    rf = render_project(native, src, None, _settings(full, bit_depth=32, tail_max_s=3.0), search_dirs=[])
    last_end = max(c.start_tick + n.start_tick + n.length_tick for c in doc.clips.values() for n in doc.notes_in_clip(c.id))
    full_covers = rf.range_frames >= int(round(last_end / 960 * BEAT))
    d_ok = r.status == "done" and first == [want_first] and full_covers
    record("S2-10d", "PASS" if d_ok else "FAIL", {"selection_first_pulse": first, "want": want_first,
                                                  "full_range_frames": rf.range_frames, "last_note_end_frame": int(round(last_end / 960 * BEAT)),
                                                  "criterion": "선택 렌더 첫 음 위치 정확, 전체 렌더는 마지막 음 끝 포함"})
    # (e) stem 합 = 마스터
    master = sf.read(str(sel), dtype="float32")[0]
    stems = [sf.read(str(p), dtype="float32")[0] for p in sorted(tmp_path.glob("sel_*.wav"))]
    ssum = np.sum(stems, axis=0)
    e_diff = float(np.abs(ssum - master).max())
    e_ok = len(stems) == 3 and e_diff <= 1e-5
    record("S2-10e", "PASS" if e_ok else "FAIL", {"stems": [p.name for p in sorted(tmp_path.glob("sel_*.wav"))],
                                                  "max_abs_diff": e_diff, "criterion": "stem 합 = 마스터(최대 차 ≤ 1e-5), 파일 수 = 소리 나는 트랙 수"})
    # (f) 꼬리: 마지막 0.5초 < -90 dBFS 또는 최대 꼬리 도달 기록
    y = sf.read(str(full), dtype="float32")[0]
    last = db(float(np.abs(y[-SR // 2:]).max()))
    f_ok = rf.status == "done" and (last < -90.0 or rf.tail_hit_max) and rf.tail_frames > 0
    record("S2-10f", "PASS" if f_ok else "FAIL", {"tail_frames": rf.tail_frames, "tail_seconds": round(rf.tail_frames / SR, 2),
                                                  "tail_hit_max": rf.tail_hit_max, "last_half_second_peak_dbfs": round(last, 1),
                                                  "criterion": "마지막 0.5초 < -90 dBFS 또는 최대 꼬리 도달 기록"})
    assert d_ok and e_ok and f_ok


# ---------------------------------------------------------------- S2-10g
def test_s2_10g_progress_cancel(native, tmp_path):
    from sonaria.audio.render import render_project

    inst = synth_instruments()
    doc = _project({"a": ("fluidsynth", inst["sf2"]), "b": ("sfizz", inst["sfz"]) if "sfizz" in native.available_backends()
                    else ("testpulse", "")}, bars=24)
    src = doc.snapshot()
    prog = []
    p = tmp_path / "full.wav"
    r = render_project(native, src, None, _settings(p, tail_max_s=1.0), progress=prog.append, search_dirs=[])
    mono = all(b >= a for a, b in zip(prog, prog[1:])) and prog[-1] == 1.0
    rng = random.Random(10)
    cancels = []
    for k in range(10):
        ev = threading.Event()
        frac = rng.uniform(0.05, 0.9)
        stamp = {}

        def on_prog(f, ev=ev, frac=frac, stamp=stamp):
            if f >= frac and not ev.is_set():
                stamp["t"] = time.monotonic()
                ev.set()
        out = tmp_path / f"c{k}.wav"
        rr = render_project(native, src, None, _settings(out, tail_max_s=1.0), progress=on_prog, cancel=ev, search_dirs=[])
        lat = time.monotonic() - stamp.get("t", time.monotonic())
        leftovers = [x.name for x in tmp_path.iterdir() if x.name.startswith(f".c{k}.wav") or x.name == f"c{k}.wav"]
        cancels.append({"at": round(frac, 2), "status": rr.status, "return_s": round(lat, 3), "leftovers": leftovers})
    c_ok = all(c["status"] == "cancelled" and c["return_s"] <= 1.0 and not c["leftovers"] for c in cancels)
    ok = r.status == "done" and mono and c_ok
    record("S2-10g", "PASS" if ok else "FAIL", {"progress_monotonic": mono, "progress_points": len(prog), "cancels": cancels,
                                                "criterion": "진행률 증가, 무작위 취소 10회: 1초 안 반환, 결과·임시 파일 없음"})
    assert ok, cancels


# ---------------------------------------------------------------- S2-10h / S2-10i / S2-10j
_FSIZE_CHILD = r"""
import json, signal, sys, resource
sys.path.insert(0, {src!r}); sys.path.insert(0, {tests!r})
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
from sonaria.engine import native as N
mod, _ = N.load()
from pathlib import Path
from sonaria.audio.render import RenderSettings, render_project
import step2.test_s2_render as T
doc = T._project({{"a": ("testpulse", "")}}, bars=16)
resource.setrlimit(resource.RLIMIT_FSIZE, (200_000, 200_000))
r = render_project(mod, doc.snapshot(), None, RenderSettings(path=Path({out!r}), bit_depth=32, tail_max_s=0.5), search_dirs=[])
print(json.dumps({{"status": r.status, "error_key": r.error_key, "detail": r.error_detail[:120]}}, ensure_ascii=False))
"""


def test_s2_10h_i_j_errors(native, tmp_path):
    from sonaria.audio.render import render_project

    res = {}
    doc = _project({"a": ("testpulse", "")}, bars=2)
    # (h) 클리핑: 마스터 +12 dB → 경고와 함께 완료
    from sonaria.model.entities import Master

    doc.master = Master(gain_db=12.0)
    p = tmp_path / "clip.wav"
    r = render_project(native, doc.snapshot(), None, _settings(p, bit_depth=32, tail_max_s=0.5), search_dirs=[])
    res["clipping"] = {"status": r.status, "warnings": r.warnings, "clipped": r.clipped_samples, "peak_dbfs": r.peak_dbfs,
                       "file_exists": p.is_file()}
    doc.master = Master()
    # NaN을 내는 시험 백엔드 → 실패, 파일 없음
    from sonaria.model.entities import Instrument

    iid = next(iter(doc.instruments))
    doc.instruments[iid] = Instrument(id=iid, name="nan", engine="testpulse", source="nan_after=5000")
    p2 = tmp_path / "nan.wav"
    r2 = render_project(native, doc.snapshot(), None, _settings(p2, bit_depth=32, tail_max_s=0.5), search_dirs=[])
    res["nan"] = {"status": r2.status, "error": r2.error_key, "detail": r2.error_detail,
                  "file_exists": p2.is_file(), "temp_left": [x.name for x in tmp_path.iterdir() if x.name.startswith(".nan.wav")]}
    doc.instruments[iid] = Instrument(id=iid, name="p", engine="testpulse")
    h_ok = (res["clipping"]["status"] == "done_with_warnings" and res["clipping"]["clipped"] > 0 and res["clipping"]["file_exists"]
            and res["nan"]["status"] == "failed" and not res["nan"]["file_exists"] and not res["nan"]["temp_left"])
    record("S2-10h", "PASS" if h_ok else "FAIL", {"results": {k: res[k] for k in ("clipping", "nan")},
                                                  "criterion": "클리핑은 경고와 함께 완료(수·피크 보고), NaN은 실패·결과 파일 없음"})
    # (i) 쓰기 오류: 기존 파일 보존 확인용으로 같은 이름 파일을 미리 둔다
    errs = {}
    existing = tmp_path / "keep.wav"
    existing.write_bytes(b"ORIGINAL-CONTENT")

    def check(name, r_, final):
        errs[name] = {"status": r_.status, "error": r_.error_key, "detail": r_.error_detail[:100],
                      "final_untouched": final.read_bytes() == b"ORIGINAL-CONTENT" if final.exists() else "없음",
                      "temp_left": [x.name for x in final.parent.iterdir() if x.name.startswith("." + final.name)]}

    def fault_enospc(k):
        if k == 1:
            raise OSError(errno.ENOSPC, "No space left on device")

    def fault_eacces(k):
        if k == 0:
            raise OSError(errno.EACCES, "Permission denied")

    for name, fault in (("enospc_injected", fault_enospc), ("eacces_injected", fault_eacces)):
        r3 = render_project(native, doc.snapshot(), None, _settings(existing, bit_depth=32, tail_max_s=0.5), fault=fault,
                            search_dirs=[])
        check(name, r3, existing)
    # 실제 파일 크기 한도(RLIMIT_FSIZE)로 만든 디스크 가득 참(Linux)
    if sys.platform.startswith("linux"):
        out = tmp_path / "fsize" / "keep.wav"
        out.parent.mkdir()
        out.write_bytes(b"ORIGINAL-CONTENT")
        code = _FSIZE_CHILD.format(src=str(ROOT / "src"), tests=str(ROOT / "tests"), out=str(out))
        pr = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=300,
                            env={**os.environ, "PYTHONPATH": str(ROOT / "tests")})
        last = (pr.stdout.strip().splitlines() or ["{}"])[-1]
        try:
            child = json.loads(last)
        except ValueError:
            child = {"status": "child_error", "stderr": pr.stderr[-300:]}
        errs["rlimit_fsize"] = {**child, "final_untouched": out.read_bytes() == b"ORIGINAL-CONTENT",
                                "temp_left": [x.name for x in out.parent.iterdir() if x.name.startswith(".keep.wav")]}
    else:
        errs["rlimit_fsize"] = {"status": "BLOCKED", "reason": "RLIMIT_FSIZE는 Linux 전용"}
    i_ok = all(v.get("status") == "failed" and v.get("final_untouched") is True and not v.get("temp_left")
               and v.get("error_key", v.get("error")) in ("render.error.disk_full", "render.error.permission", "render.error.write")
               for v in errs.values() if v.get("status") != "BLOCKED")
    record("S2-10i", "PASS" if i_ok else "FAIL", {"results": errs,
                                                  "criterion": "한국어 오류, 결과·임시 파일 없음, 같은 이름의 기존 파일은 바이트 그대로"})
    j_ok = h_ok and i_ok
    record("S2-10j", "PASS" if j_ok else "FAIL", {"from": ["S2-10g", "S2-10h", "S2-10i"],
                                                  "criterion": "실패한 경우 최종 경로에 새 파일이 생기지 않음(S2-10g는 해당 시험에서 확인)"})
    assert h_ok and i_ok, (res, errs)


# ---------------------------------------------------------------- S2-10k(측정)
@pytest.mark.bench
def test_s2_10k_render_speed(native, tmp_path):
    from sonaria.audio.render import render_project

    inst = {**synth_instruments(), **real_instruments()}
    patches = [("fluidsynth", inst.get("fluidr3", inst["sf2"]))]
    if "sfizz" in native.available_backends():
        patches.append(("sfizz", inst.get("vsco_harp", inst["sfz"])))
        patches.append(("sfizz", inst.get("vsco_flute", inst["sfz"])))
    doc = _project({f"t{i}": patches[i % len(patches)] for i in range(16)}, bars=16)
    res = {}
    for q in ("standard", "high"):
        for th in (1, 4):
            p = tmp_path / f"{q}{th}.wav"
            t0 = time.perf_counter()
            r = render_project(native, doc.snapshot(), None, _settings(p, quality=q, worker_threads=th, tail_max_s=2.0), search_dirs=[])
            el = time.perf_counter() - t0
            res[f"{q}_threads{th}"] = {"status": r.status, "seconds": round(el, 2), "audio_seconds": round(r.frames / SR, 2),
                                       "realtime_factor": round(el / (r.frames / SR), 3)}
    record("S2-10k", "측정", {"results": res, "tracks": 16, "patches": [Path(p).name for _, p in patches],
                             "note": "실시간 배수 = 렌더 시간 / 곡 길이(1보다 작으면 실시간보다 빠름)"})


# ---------------------------------------------------------------- S2-10l
def _long_sine_sfz(folder: Path) -> tuple[str, dict[int, float]]:
    """sfizz가 미리 읽는 길이(8192표본)보다 긴 음원. 반환: SFZ 경로, 건반별 진폭."""
    folder.mkdir(parents=True, exist_ok=True)
    text, amps = "", {}
    for i, key in enumerate((60, 62, 64, 67, 69, 72)):
        amps[key] = 0.2 + 0.03 * i
        t = np.arange(3 * 44100) / 44100
        sf.write(folder / f"s{key}.wav", (amps[key] * np.sin(2 * np.pi * 440 * 2 ** ((key - 69) / 12) * t)).astype(np.float32), 44100, subtype="FLOAT")
        text += f"<region> sample=s{key}.wav key={key} pitch_keycenter={key} amp_veltrack=0 ampeg_release=0.05\n"
    (folder / "long.sfz").write_text(text, encoding="utf-8")
    return str(folder / "long.sfz"), amps


def test_s2_10l_export_under_load(native, tmp_path):
    """CPU가 바쁠 때도 내보낸 소리가 같고 잘리지 않아야 한다. 기준: STEP_2_TEST_PLAN 13장."""
    if "sfizz" not in native.available_backends():
        record("S2-10l", "SKIPPED", {"reason": "이 빌드에 sfizz가 없음"})
        pytest.skip("sfizz 없음")
    from sonaria.audio.render import render_project
    from sonaria.model.entities import Note, new_id

    path, amps = _long_sine_sfz(tmp_path / "instr")
    doc = _project({"a": ("sfizz", path)}, bars=4)
    for nid in list(doc.notes):
        doc.pop_note(nid)
    clip = next(iter(doc.clips.values()))
    keys = list(amps)
    for i in range(8):  # 1초마다 한 음, 0.75초 동안 누름
        doc.put_note(Note(id=new_id(), clip_id=clip.id, pitch=keys[(i * 5) % 6], start_tick=i * 1920, length_tick=1440, velocity=100))
    src, notes = doc.snapshot(), [(i * SR, keys[(i * 5) % 6]) for i in range(8)]

    def export(source, name):
        f = tmp_path / f"{name}.wav"
        r = render_project(native, source, None, _settings(f, bit_depth=32))
        assert r.status == "done", r
        x, _ = sf.read(f, dtype="float32")
        f.unlink()
        return x

    def loaded(fn):
        busy = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(2 * (os.cpu_count() or 2))]
        try:
            time.sleep(0.5)
            return fn()
        finally:
            for p in busy:
                p.kill()
                p.wait()

    idle = [export(src, f"i{k}") for k in range(4)]
    load = loaded(lambda: [export(src, f"l{k}") for k in range(24)])
    ref = idle[0]
    # 기대값: 진폭이 일정한 사인파이므로, 잘리기 전(미리 읽은 구간)인 0.05~0.15초의 크기가 그대로 이어져야 한다.
    # 건반마다 진폭이 다르므로 그 구간의 크기가 원본 진폭과 같은 비율인지도 함께 본다(트랙 게인·팬은 모든 음에 같다).
    rms = lambda seg: db(float(np.sqrt((seg ** 2).mean())))  # noqa: E731
    errors, gains = [], []
    for x in idle + load:
        for start, key in notes:
            early = rms(x[start + int(0.05 * SR):start + int(0.15 * SR)])
            errors.append(rms(x[start + int(0.45 * SR):start + int(0.70 * SR)]) - early)
            gains.append(early - db(amps[key] / np.sqrt(2)))
    cut = int(sum(abs(v) > 0.5 for v in errors))
    gain_spread = round(max(gains) - min(gains), 2)
    different = sum(not np.array_equal(ref, x) for x in idle + load)
    real = {}
    for name in ("vsco_harp", "vsco_flute"):
        p = real_instruments().get(name)
        if not p:
            real[name] = "음원 없음"
            continue
        s2 = _project({"a": ("sfizz", p)}, bars=2).snapshot()
        base = export(s2, "r")
        real[name] = {"exports_under_load": 12, "different": sum(not np.array_equal(base, x) for x in loaded(lambda: [export(s2, f"r{k}") for k in range(12)]))}
    ok = different == 0 and cut == 0 and gain_spread <= 0.5 and max(gains) > -60 and all(v == "음원 없음" or v["different"] == 0 for v in real.values())
    record("S2-10l", "PASS" if ok else "FAIL", {
        "criterion": "부하 유무와 관계없이 비트 동일, 모든 음의 0.45~0.70초 크기가 기대값과 0.5 dB 이내",
        "exports": {"idle": 4, "loaded": 24}, "different": different, "notes_checked": len(errors), "notes_cut": cut,
        "worst_level_error_db": round(max(abs(v) for v in errors), 2), "gain_spread_db": gain_spread, "real": real})
    assert ok, (different, cut, gain_spread, real)


# ---------------------------------------------------------------- S2-10m
def _sine_doc(paths: dict[str, tuple[str, str]], count: int = 8):
    """트랙마다 1초 간격으로 0.75초씩 누르는 음. 건반은 _long_sine_sfz의 6개를 돌려 쓴다."""
    from sonaria.model.entities import Note, new_id

    doc = _project(paths, bars=(count + 1) // 2)
    for nid in list(doc.notes):
        doc.pop_note(nid)
    for clip in list(doc.clips.values()):
        for i in range(count):
            doc.put_note(Note(id=new_id(), clip_id=clip.id, pitch=(60, 62, 64, 67, 69, 72)[i % 6], start_tick=i * 1920, length_tick=1440, velocity=100))
    return doc.snapshot()


def _truncate(folder: Path, keep: int) -> None:
    for f in folder.glob("*.wav"):
        f.write_bytes(f.read_bytes()[:keep])


def test_s2_10m_missing_sound_is_not_success(native, tmp_path):
    """소리가 빠졌을 수 있으면 done이라고 하지 않는다. 기준: docs/ike/IKE_P051_TEST_PLAN.md 3장."""
    if "sfizz" not in native.available_backends():
        record("S2-10m", "SKIPPED", {"reason": "이 빌드에 sfizz가 없음"})
        pytest.skip("sfizz 없음")
    from sonaria.audio.render import render_project

    n = iter(range(1000))

    def run(prep=None, at=None, others=0, kind="sfizz", existing=False):
        d = tmp_path / f"c{next(n)}"
        out = d / "out"
        out.mkdir(parents=True)
        tracks = {}
        for k in range(others + 1):  # t0이 고장 내는 트랙, 나머지는 멀쩡한 트랙
            tracks[f"t{k}"] = (kind, _long_sine_sfz(d / f"i{k}")[0])
        bad = d / "i0"
        if prep:
            prep(bad)
        if existing:
            (out / "o.wav").write_bytes(b"old file")
        r = render_project(native, _sine_doc(tracks), None, _settings(out / "o.wav", bit_depth=32), search_dirs=[],
                           fault=(lambda k: at(bad) if k == 0 else None) if at else None)
        return r, sorted(p.name for p in out.iterdir()), out / "o.wav"

    delete = lambda p: [f.unlink() for f in p.glob("*.wav")]  # noqa: E731
    res, ok = {}, {}

    def check(name, r, files, passed):
        ok[name] = bool(passed)
        res[name] = {"status": r.status, "error": r.error_key, "detail": r.error_detail[:120], "warnings": r.warnings, "files": files, "ok": ok[name]}

    r, files, _ = run()
    check("정상", r, files, r.status == "done" and not r.warnings)

    r, files, _ = run(prep=lambda p: (p / "s64.wav").unlink())
    named = getattr(r, "missing_samples", [])
    check("1 처음부터 샘플 하나 없음", r, files, r.status == "done_with_warnings" and [m[1] for m in named] == ["t0"] and "s64.wav" in str(named))

    r, files, _ = run(prep=lambda p: _truncate(p, 60000))
    check("2 처음부터 잘린 샘플", r, files, r.status != "done")

    def short(p):  # 3000표본보다 짧은 파일은 sfizz가 통째로 읽어 두는 다른 경로를 탄다
        for f in p.glob("*.wav"):
            sf.write(f, np.full(2000, 0.3, np.float32), 44100, subtype="FLOAT")
        _truncate(p, 4000)
    r, files, _ = run(prep=short)
    check("2 처음부터 잘린 짧은 샘플", r, files, r.status != "done")

    for label, act in (("3 렌더 중 삭제", delete), ("4 렌더 중 잘림", lambda p: _truncate(p, 60000))):
        r, files, out = run(at=act, existing=True)
        check(label, r, files, r.status == "failed" and files == ["o.wav"] and out.read_bytes() == b"old file")
        r, files, _ = run(at=act, others=2)
        check(label + "(3트랙 중 하나)", r, files, r.status == "failed" and files == [])

    for label, act in (("5 SFZ 파일 없음", lambda p: (p / "long.sfz").unlink()), ("5 모든 샘플 없음", delete)):
        r, files, _ = run(prep=act)
        check(label, r, files, r.status == "failed" and files == [])
    r, files, _ = run(prep=lambda p: (p / "long.sfz").unlink(), others=1)
    check("6 트랙 일부만 못 불러옴", r, files, r.status == "done_with_warnings" and len(r.problems) == 1)

    # 7 동시에 실행해도 서로의 실패가 섞이지 않는다
    ref = sf.read(run()[2], dtype="float32")[0]
    got: dict = {}
    ts = [threading.Thread(target=lambda k=k: got.__setitem__(k, run(at=delete if k % 2 else None))) for k in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    st = [got[k][0].status for k in range(6)]
    same = all(np.array_equal(ref, sf.read(got[k][2], dtype="float32")[0]) for k in (0, 2, 4) if got[k][0].files)
    ok["7 동시 실행"] = st == ["done", "failed"] * 3 and same
    res["7 동시 실행"] = {"status": st, "good_files_identical": same, "ok": ok["7 동시 실행"]}

    # 9 오탐: 이미 다 읽은 샘플 파일이 지워진 경우는 소리가 빠지지 않는다
    d = tmp_path / "late"
    path = _long_sine_sfz(d)[0]
    src = _sine_doc({"t0": ("sfizz", path)}, count=8)
    plain = render_project(native, src, None, _settings(tmp_path / "late_a.wav", bit_depth=32), search_dirs=[])
    late = render_project(native, src, None, _settings(tmp_path / "late_b.wav", bit_depth=32), search_dirs=[], fault=lambda k: delete(d) if k == 6 else None)
    same = late.status == "done" and np.array_equal(sf.read(plain.files[0], dtype="float32")[0], sf.read(late.files[0], dtype="float32")[0])
    check("9 다 읽은 뒤 삭제", late, [], same)
    for ext, sub in (("flac", "PCM_16"), ("ogg", "VORBIS"), ("aiff", "PCM_24")):  # 다른 형식의 정상 샘플
        d = tmp_path / ext
        path = _long_sine_sfz(d)[0]
        for f in d.glob("*.wav"):
            x, sr = sf.read(f)
            sf.write(f.with_suffix("." + ext), x, sr, subtype=sub)
        Path(path).write_text(Path(path).read_text(encoding="utf-8").replace(".wav", "." + ext), encoding="utf-8")
        r = render_project(native, _sine_doc({"t0": ("sfizz", path)}), None, _settings(tmp_path / f"{ext}.wav", bit_depth=32), search_dirs=[])
        silent = r.peak_dbfs < -40  # sfizz 1.2.3은 AIFF의 샘플레이트를 0으로 읽어 소리를 내지 못한다. 그때는 done이면 안 된다
        check(f"9 {ext} 샘플", r, [], r.status == ("done_with_warnings" if silent else "done"))
        res[f"9 {ext} 샘플"]["peak_dbfs"] = r.peak_dbfs
    inst = {**synth_instruments(), **real_instruments()}
    for name, kind in (("sf2", "fluidsynth"), ("sf3", "fluidsynth"), ("sfz", "sfizz"), ("fluidr3", "fluidsynth"), ("vsco_harp", "sfizz"), ("vsco_flute", "sfizz"), ("sfz", "liquidsfz")):
        if inst.get(name) and kind in native.available_backends():
            r = render_project(native, _project({"a": (kind, inst[name])}, bars=2).snapshot(), None, _settings(tmp_path / f"n_{name}_{kind}.wav"), search_dirs=[])
            check(f"9 정상 {name}({kind})", r, [], r.status == "done" and not r.warnings)

    measured = {}
    if "liquidsfz" in native.available_backends():
        r, files, _ = run(at=delete, kind="liquidsfz")
        measured["liquidsfz 렌더 중 삭제"] = {"status": r.status, "files": files}
    record("S2-10m", "PASS" if all(ok.values()) else "FAIL", {"criterion": "IKE_P051_TEST_PLAN 3장", "cases": res, "measured_only": measured})
    assert all(ok.values()), [k for k, v in ok.items() if not v]


def test_s2_10m_messages():
    """경고 종류마다 맞는 문구가 나온다. 클리핑이 아닌 경고에 클리핑 문구가 나오면 안 된다."""
    from sonaria.audio.render import RenderResult
    from sonaria.ui.audio_ui import render_message
    from sonaria.core.strings import tr

    base = dict(files=[Path("a.wav")], frames=48000)
    clip = tr("render.warn.clipped", count=3)
    cases = {
        "clipped": (RenderResult("done_with_warnings", warnings=["render.warn.clipped"], clipped_samples=3, **base), [clip], []),
        "missing": (RenderResult("done_with_warnings", warnings=["render.warn.missing_samples"], missing_samples=[("id", "하프", 2, "a.wav")], **base), ["하프", "a.wav"], ["0 dBFS"]),
        "problems": (RenderResult("done_with_warnings", warnings=["render.warn.problems"], problems=[("id", "audio.problem.load_failed", "x")], **base), [tr("render.warn.problems", count=1)], ["0 dBFS"]),
        "dropped": (RenderResult("done_with_warnings", warnings=["render.warn.notes_dropped"], dropped_notes=5, **base), ["5"], ["0 dBFS"]),
        "unread": (RenderResult("failed", error_key="render.error.sample_read", error_detail="a.wav"), ["a.wav"], ["render."]),
        "nothing": (RenderResult("failed", error_key="render.error.no_tracks", error_detail="1"), ["실패"], ["render."]),
    }
    for name, (r, want, unwanted) in cases.items():
        text, _ok = render_message(r, 48000)
        assert all(w in text for w in want) and not any(u in text for u in unwanted), (name, text)
        assert _ok == (r.status != "failed")


# ---------------------------------------------------------------- S2-10n
CROWD = """
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, sys.argv[1])
import sonaria_native as sn
folder, live = Path(sys.argv[2]), sys.argv[3] == "live"

def render(name):
    e = sn.Engine(48000.0, 4096, 960)
    t = e.add_track("p", "sfizz", str(folder / name), 0, 0, 256, not live, "standard")
    if live:
        e.enable_capture(19200)
        e.open_device(-1, 48000.0, 256, True)
    for k in range(128):
        e.live_note(t, k, 100, True)
    if live:
        import time
        e.start_device()
        time.sleep(0.5)
        e.stop_device()
        x = e.take_capture()
    else:
        x = e.render(19200, 512)
    e.shutdown()
    return x

for kind in ("free", "choke"):
    truth = None if live else render(f"{kind}_ram.sfz")
    for _ in range(12):
        x = render(f"{kind}.sfz")
        good = (len(x) and np.abs(x).max() > 1e-3) if live else np.array_equal(truth, x)
        print("RESULT", kind, int(bool(good)), flush=True)
print("END", flush=True)
"""


def test_s2_10n_more_notes_than_read_queue(native, tmp_path):
    """읽기 대기열보다 많은 음이 한순간에 시작돼도 죽거나 소리가 빠지지 않는다. 기준: STEP_2_TEST_PLAN 14장."""
    if "sfizz" not in native.available_backends():
        record("S2-10n", "SKIPPED", {"reason": "이 빌드에 sfizz가 없음"})
        pytest.skip("sfizz 없음")
    t = np.arange(3 * 44100) / 44100
    for i in range(4):
        sf.write(tmp_path / f"s{i}.wav", (0.02 * np.sin(2 * np.pi * 220 * (i + 1) * t)).astype(np.float32), 44100, subtype="FLOAT")
    for kind, extra in (("free", ""), ("choke", "group=1 off_by=1")):
        body = "".join(f"<region> sample=s{i % 4}.wav lokey=0 hikey=127 {extra} ampeg_release=0.001\n" for i in range(8))
        (tmp_path / f"{kind}.sfz").write_text(body, encoding="utf-8")
        (tmp_path / f"{kind}_ram.sfz").write_text("<control> hint_ram_based=1\n" + body, encoding="utf-8")
    folder = str(Path(native.__file__).parent)
    res = {}
    for mode in ("offline", "live"):
        p = subprocess.run([sys.executable, "-c", CROWD, folder, str(tmp_path), mode], capture_output=True, text=True, errors="replace", timeout=120)
        good = [ln.endswith("1") for ln in p.stdout.splitlines() if ln.startswith("RESULT")]
        res[mode] = {"exit_code": p.returncode, "renders_finished": len(good), "good": sum(good),
                     "assert": sorted({ln for ln in p.stderr.splitlines() if "Assert failed:" in ln}),
                     "ok": p.returncode == 0 and "END" in p.stdout and len(good) == 24 and all(good)}
    ok = all(v["ok"] for v in res.values())
    record("S2-10n", "PASS" if ok else "FAIL", {"criterion": "종료 코드 0, 오프라인은 메모리 렌더와 비트 동일, 실시간은 소리가 남", "results": res})
    assert ok, res
