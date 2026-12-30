"""S2-09 메모리. 기준: docs/STEP_2_TEST_PLAN.md 7장."""
from __future__ import annotations

import gc
import json
import os
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

import numpy as np
import pytest

from .s2util import ROOT, SR, real_instruments, record, synth_instruments, wait_until

TOOL = ROOT / "tools" / "measure_instrument_memory.py"


def _measure(*args) -> dict:
    p = subprocess.run([sys.executable, str(TOOL), *map(str, args)], capture_output=True, text=True, timeout=900)
    line = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
    return json.loads(line[-1]) if line else {"error": p.stderr[-300:]}


# ---------------------------------------------------------------- S2-09a
@pytest.mark.skipif(not sys.platform.startswith("linux") and os.name != "nt", reason="RSS 측정 함수 없음")
def test_s2_09a_shared_samples(native):
    inst = {**synth_instruments(), **real_instruments()}
    cases = []
    if "fluidr3" in inst:
        cases.append(("fluidsynth_sf2_fluidr3", "fluidsynth", inst["fluidr3"], 0))
    if "musescore_sf3" in inst:
        cases.append(("fluidsynth_sf3_musescore", "fluidsynth", inst["musescore_sf3"], 48))
    if "vsco_harp" in inst and "sfizz" in native.available_backends():
        cases.append(("sfizz_vsco_harp", "sfizz", inst["vsco_harp"], 0))
    if not cases:
        cases = [("fluidsynth_test_sine", "fluidsynth", inst["sf2"], 0), ("sfizz_test_sine", "sfizz", inst["sfz"], 0)]
    res = {}
    for label, kind, path, prog in cases:
        pts = {n: _measure("same", kind, path, prog, n) for n in (1, 2, 4, 8, 16)}
        inc = {n: v.get("rss_increase_mb") for n, v in pts.items()}
        per_track = (inc[16] - inc[1]) / 15 if None not in (inc[16], inc[1]) else None
        size_mb = Path(path).stat().st_size / 1e6
        if path.endswith(".sfz"):  # SFZ: 샘플 폴더 크기
            root = Path(path).parent
            size_mb = sum(f.stat().st_size for f in root.rglob("*") if f.suffix.lower() in (".wav", ".flac", ".ogg")) / 1e6
        res[label] = {"rss_increase_mb": inc, "per_extra_track_mb": round(per_track, 2) if per_track is not None else None,
                      "sample_data_mb": round(size_mb, 1), "load_s": {n: v.get("load_s") for n, v in pts.items()},
                      "first_track_mb": inc[1]}
    fs = {k: v for k, v in res.items() if k.startswith("fluidsynth")}
    ok = bool(fs) and all(v["per_extra_track_mb"] is not None and v["per_extra_track_mb"] < 0.1 * v["sample_data_mb"]
                          for v in fs.values())
    record("S2-09a", "PASS" if ok else "FAIL", {"results": res,
                                                "criterion": "FluidSynth는 트랙을 더할 때 RSS 증가가 음원 샘플 크기의 10% 미만(공유 확인). sfizz는 측정",
                                                "method": "설정마다 새 프로세스에서 VmRSS(Linux)·WorkingSet(Windows) 증가를 잰다. 샘플 크기 = SF2/SF3 파일 크기, "
                                                          "SFZ는 샘플 폴더의 오디오 파일 합"})
    assert ok, res


# ---------------------------------------------------------------- S2-09b
def test_s2_09b_shared_safety(native):
    inst = {**synth_instruments(), **real_instruments()}
    path = inst.get("fluidr3", inst["sf2"])

    def render_a(with_b: bool, remove_b: bool):
        e = native.Engine(48000.0, 4096, 960)
        a = e.add_track("a", "fluidsynth", path, 0, 0, 256, True, "standard")
        b = e.add_track("b", "fluidsynth", path, 0, 0, 256, True, "standard") if with_b else None
        ev = [(0, a, "on", 0, 60, 100), (1920, a, "off", 0, 60, 0), (960, a, "on", 0, 64, 90), (2880, a, "off", 0, 64, 0)]
        if b is not None:
            ev += [(0, b, "on", 0, 67, 100), (1920, b, "off", 0, 67, 0)]
        e.set_events(ev)
        e.play()
        x1 = e.render_chunk(SR // 2, 256, [a])[1][0]
        if remove_b and b is not None:
            e.remove_track(b)
        x2 = e.render_chunk(SR * 2, 256, [a])[1][0]
        e.shutdown()
        return np.concatenate([x1, x2])

    alone = render_a(False, False)
    shared = render_a(True, False)
    removed = render_a(True, True)
    ok = bool(np.array_equal(alone, shared) and np.array_equal(alone, removed) and np.abs(alone).max() > 0)
    record("S2-09b", "PASS" if ok else "FAIL", {"a_alone_vs_with_b": bool(np.array_equal(alone, shared)),
                                                "a_alone_vs_b_removed_mid": bool(np.array_equal(alone, removed)),
                                                "instrument": Path(path).name,
                                                "criterion": "공유 트랙 하나를 제거해도 남은 트랙 출력 비트 동일, 충돌 0"})
    assert ok


# ---------------------------------------------------------------- S2-09c
def test_s2_09c_idle_reclaim(native):
    from sonaria.audio.compile import BackendSpec
    from sonaria.audio.service import AudioEngineService
    from sonaria.commands.base import CommandHistory
    from sonaria.commands.edits import DeleteNotes
    from sonaria.model.entities import Instrument
    from sonaria.model.factory import sample_project

    doc = sample_project()
    for iid, inst in list(doc.instruments.items()):
        doc.instruments[iid] = Instrument(id=iid, name=inst.name, engine="testpulse")
    # 음표 없는 트랙 하나 추가
    from sonaria.model.entities import Track, new_id

    empty = Track(id=new_id(), name="빈 트랙")
    doc.insert_track(empty, 3)
    svc = AudioEngineService(native, default_spec=BackendSpec("testpulse"), search_dirs=[], worker_threads=1, idle_unload_s=0.5)
    svc.load_project(doc.snapshot(), None).result()
    loaded0 = sorted(svc.track_index)
    empty_loaded = empty.id in svc.track_index
    h = CommandHistory(doc)
    t0 = doc.track_order[0]
    ids = [n for c in doc.clips_in_track(t0) for n in doc.notes_by_clip[c.id]]
    h.execute(DeleteNotes(ids))
    svc.update(doc.snapshot(), None).result()
    still = t0 in svc.track_index
    ok_wait = wait_until(None, lambda: t0 not in svc.track_index, 5.0)
    engine_names = sorted(t["name"] for t in svc.engine.tracks())
    svc.shutdown()
    ok = (not empty_loaded) and still and ok_wait
    record("S2-09c", "PASS" if ok else "FAIL", {"empty_track_loaded": empty_loaded, "loaded_after_delete_before_idle": still,
                                                "unloaded_after_idle": ok_wait, "idle_unload_s": 0.5,
                                                "engine_tracks_end": engine_names,
                                                "criterion": "음표 없는 트랙은 악기를 올리지 않음, 음표가 사라지면 유휴 시간 뒤 내림(엔진 트랙 수로 확인)",
                                                "note": "RSS 변화는 S2-09a·e에서 측정(백엔드 해제 뒤 할당자가 OS에 돌려주는지는 플랫폼마다 다름)"})
    assert ok


# ---------------------------------------------------------------- S2-09d(측정 비교, 할당 0은 S2-08a step2)
def test_s2_09d_loading_off_rt(native):
    inst = {**synth_instruments(), **real_instruments()}
    path = inst.get("fluidr3", inst["sf2"])
    real = "fluidr3" in inst  # 합성 사인 SF2(CI)에는 프로그램 0만 있다(Windows CI에서 프로그램 8을 찾다 오류)
    e = native.Engine(48000.0, 4096, 960)
    ids = [e.add_track(f"t{i}", "fluidsynth", path, 0, i * 8 if real else 0, 256, False, "standard") for i in range(8)]
    ev = []
    for t in ids:
        for b in range(400):
            ev += [(b * 480, t, "on", 0, 48 + (b + t) % 24, 80), (b * 480 + 400, t, "off", 0, 48 + (b + t) % 24, 0)]
    e.set_events(ev)
    e.set_worker_threads(4)
    e.open_device(-1, 48000.0, 256, True)
    e.start_device()
    e.play()
    time.sleep(0.5)
    s0 = e.device_stats(False)
    time.sleep(3.0)
    s1 = e.device_stats(False)
    for i in range(8):  # 재생 중 악기 8개를 더 올리고 내린다(제어 스레드)
        t = e.add_track("x", "fluidsynth", path, 0, 0, 256, False, "standard")
        e.remove_track(t)
    s2 = e.device_stats(False)
    dur_load = 0.0
    e.shutdown()
    quiet = {"callbacks": s1["callbacks"] - s0["callbacks"], "deadline_misses": s1["deadline_misses"] - s0["deadline_misses"],
             "late": s1["underflow_flags"] - s0["underflow_flags"]}
    load = {"callbacks": s2["callbacks"] - s1["callbacks"], "deadline_misses": s2["deadline_misses"] - s1["deadline_misses"],
            "late": s2["underflow_flags"] - s1["underflow_flags"]}
    rate = lambda d: d["late"] / max(1, d["callbacks"])
    alloc = json.loads((Path(ROOT) / "artifacts" / "step2" / "results" / "S2-08a.json").read_text(encoding="utf-8")) \
        if (Path(ROOT) / "artifacts" / "step2" / "results" / "S2-08a.json").is_file() else None
    ok = rate(load) <= max(rate(quiet), 0.005) and (alloc is None or alloc["status"] == "PASS")
    record("S2-09d", "PASS" if ok else "FAIL", {"quiet_window": quiet, "loading_window": load,
                                                "late_ratio_quiet": round(rate(quiet), 4), "late_ratio_loading": round(rate(load), 4),
                                                "S2-08a_status": alloc["status"] if alloc else "미실행",
                                                "criterion": "재생 중 트랙 추가·제거 조건에서 오디오 스레드 할당 0(S2-08a), 로딩 동안 늦은 콜백 비율이 "
                                                             "로딩 없는 구간보다 늘지 않음(VM 잡음 바닥 0.5%까지 같은 것으로 봄)"})
    assert ok


# ---------------------------------------------------------------- S2-09e(측정)
@pytest.mark.bench
def test_s2_09e_peak_memory(native):
    inst = real_instruments()
    if "fluidr3" not in inst:
        record("S2-09e", "BLOCKED", {"reason": "실제 음원(FluidR3) 없음"})
        pytest.skip("음원 없음")
    res = {n: _measure("mix", n) for n in (8, 16, 32, 64)}
    record("S2-09e", "측정", {"results": res, "compare_step05": {"64_tracks_peak_rss_mb": 1489},
                             "note": "STEP 0.5 벤치마크와 같은 8종 순환(VSCO가 없으면 그 패치는 빠짐). 엔진만 올린 프로세스의 최대 RSS"})


# ---------------------------------------------------------------- S2-09f(측정)
def test_s2_09f_history_memory():
    from sonaria.commands.base import CommandHistory
    from sonaria.commands.edits import MoveNotes
    from sonaria.model.factory import large_project

    doc = large_project(100_000)
    ids = list(doc.notes)
    h = CommandHistory(doc, limit=5000)
    gc.collect()
    tracemalloc.start()
    s0 = tracemalloc.take_snapshot()
    for nid in ids[:1000]:
        h.execute(MoveNotes([nid], 0, 1))
    s1 = tracemalloc.take_snapshot()
    single = sum(x.size_diff for x in s1.compare_to(s0, "filename"))
    h.execute(MoveNotes(ids, 0, 1))
    s2 = tracemalloc.take_snapshot()
    bulk = sum(x.size_diff for x in s2.compare_to(s1, "filename"))
    tracemalloc.stop()
    record("S2-09f", "측정", {"single_note_edits_1000_mb": round(single / 1e6, 2), "per_single_edit_kb": round(single / 1000 / 1e3, 2),
                             "move_100k_once_mb": round(bulk / 1e6, 1),
                             "note": "tracemalloc으로 잰 파이썬 할당 증가. 이력은 바뀐 음표의 이전·새 개체를 둘 다 들고 있다(실행 취소용)"})


# ---------------------------------------------------------------- S2-09g
_SWITCH_CHILD = r"""
import sys, time, json
sys.setswitchinterval({iv})
sys.path.insert(0, {src!r})
import tempfile
from pathlib import Path
from sonaria.model.factory import large_project
from sonaria.storage.session import ProjectSession
t = []
for k in range(3):
    t0 = time.perf_counter()
    doc = large_project(50_000)
    s = ProjectSession.create(Path(tempfile.mkdtemp()), "벤치", doc=doc)
    s.save("bench")
    s.close()
    r = ProjectSession.open(s.root, verify_resources=False)
    r.session.close()
    t.append(time.perf_counter() - t0)
print(json.dumps(sorted(t)[1]))
"""


def test_s2_09g_gc_gil(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from sonaria.core.paths import AppPaths
    from sonaria.model.factory import large_project
    from sonaria.storage.session import ProjectSession
    from sonaria.ui.context import AppContext
    from sonaria.ui.main_window import MainWindow

    sys.path.insert(0, str(ROOT / "tools"))
    from bench_step1 import current_rss_mb

    # 오프스크린 시험에서 모달 대화 상자가 이벤트 루프를 막지 않도록 경고·알림을 기록만 한다.
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: shown.append(("warning", a[1:3])) or QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: shown.append(("information", a[1:3])) or QMessageBox.Ok))
    ctx = AppContext.create(qapp, AppPaths.resolve(False, tmp_path / "data"), start_engine=False)
    win = MainWindow(ctx)
    s = ProjectSession.create(tmp_path / "p", "대형", doc=large_project(100_000))
    s.close()
    rss = []
    gc_ok = []
    for k in range(10):
        win.open_project(str(s.root))
        assert wait_until(qapp, lambda: win.session is not None and not win._loading, 120)
        gc_ok.append(gc.isenabled())
        win.close_project()
        wait_until(qapp, lambda: win.session is None, 30)
        qapp.processEvents()
        rss.append(round(current_rss_mb(), 1))
    win.open_project(str(tmp_path / "없는 프로젝트"))
    wait_until(qapp, lambda: not win._loading, 30)
    gc_after_fail = gc.isenabled()
    fail_dialog_shown = any(kind == "warning" for kind, _ in shown)
    win.close()
    ctx.shutdown()
    growth = rss[-1] - rss[0]
    # 전환 간격 1 ms와 5 ms의 데이터 처리량(5만 음표 생성·저장·열기, 3회 중앙값)
    times = {}
    for iv in (0.005, 0.001):
        p = subprocess.run([sys.executable, "-c", _SWITCH_CHILD.format(iv=iv, src=str(ROOT / "src"))], capture_output=True,
                           text=True, timeout=900)
        times[str(iv)] = float(p.stdout.strip().splitlines()[-1])
    ratio = times["0.005"] / times["0.001"]
    ok = all(gc_ok) and gc_after_fail and growth <= 50.0 and ratio >= 0.9
    record("S2-09g", "PASS" if ok else "FAIL", {"gc_enabled_after_each_open": gc_ok, "gc_enabled_after_failed_open": gc_after_fail,
                                                "failed_open_error_dialog": fail_dialog_shown, "dialogs": [k for k, _ in shown],
                                                "rss_after_each_close_mb": rss, "rss_growth_mb": round(growth, 1),
                                                "seconds_switch_5ms": round(times["0.005"], 3), "seconds_switch_1ms": round(times["0.001"], 3),
                                                "throughput_ratio_1ms_vs_5ms": round(ratio, 3),
                                                "criterion": "열기 성공·실패 뒤 gc 켜짐, 100,000음표 열기·닫기 10회 RSS 증가 ≤ 50 MB, 전환 간격 1 ms 처리량 ≥ 5 ms의 90%"})
    assert ok


def test_task_history_bounded():
    """S2-09g 조사에서 찾은 문제: 끝난 작업 핸들이 결과(연 프로젝트)를 쥔 채 끝없이 쌓였다."""
    from sonaria.core.tasks import TaskManager

    m = TaskManager(max_workers=1)
    try:
        hs = [m.submit("t", lambda tok, prog, i=i: [i] * 1000) for i in range(TaskManager.KEEP_FINISHED * 3)]
        for h in hs:
            h.future.result(timeout=10)
        m.submit("t", lambda tok, prog: None).future.result(timeout=10)
        assert len(m.tasks()) <= TaskManager.KEEP_FINISHED + 1
        assert m.tasks()[-1].id == hs[-1].id + 1  # 최근 것은 남는다
    finally:
        m.shutdown()


# ---------------------------------------------------------------- TD-25: 쓰는 프리셋만 읽기
def _sf2(path: Path, presets) -> str:
    """프리셋마다 악기와 샘플이 다르고, 전역 존과 모듈레이터가 있는 작은 SF2."""
    import struct

    def ck(i, b):
        return i + struct.pack("<I", len(b)) + b

    name = lambda s: s.encode()[:19].ljust(20, b"\0")  # noqa: E731
    pcm, shdr, phdr, pbag, pgen, inst, ibag, igen, imod = b"", b"", b"", b"", b"", b"", b"", b"", b""
    n = len(presets)
    for i, (bank, prog) in enumerate(presets):
        rev = n - 1 - i                                         # 프리셋 순서와 악기·샘플 순서를 어긋나게 둔다
        start = len(pcm) // 2
        w = (12000 * np.sin(2 * np.pi * np.arange(4800) * (i + 1) / 96)).astype("<i2").tobytes()
        pcm += w + b"\0" * 92
        shdr += struct.pack("<20s5IBbHH", name(f"s{i}"), start, start + 4800, start + 96, start + 4704, SR, 60, 0, rev, 1)
        phdr += struct.pack("<20s3H3I", name(f"p{i}"), prog, bank, len(pbag) // 4, 0, 0, 0)
        pbag += struct.pack("<HH", len(pgen) // 4, 0)
        pgen += struct.pack("<HhHH", 48, 10 * i, 41, rev)
        inst += struct.pack("<20sH", name(f"i{i}"), len(ibag) // 4)
        ibag += struct.pack("<HH", len(igen) // 4, len(imod) // 10)     # 전역 존
        igen += struct.pack("<Hh", 17, 100 * i - 100)
        imod += struct.pack("<HHhHH", 0x0081, 48, 200, 0, 0)            # CC1 → 감쇠
        ibag += struct.pack("<HH", len(igen) // 4, len(imod) // 10)
        igen += struct.pack("<HhHH", 54, 1, 53, i)
    phdr += struct.pack("<20s3H3I", name("EOP"), 0, 0, len(pbag) // 4, 0, 0, 0)
    pbag += struct.pack("<HH", len(pgen) // 4, 0)
    inst += struct.pack("<20sH", name("EOI"), len(ibag) // 4)
    ibag += struct.pack("<HH", len(igen) // 4, len(imod) // 10)
    pdta = b"".join(ck(i, b) for i, b in ((b"phdr", phdr), (b"pbag", pbag), (b"pmod", bytes(10)), (b"pgen", pgen + bytes(4)), (b"inst", inst), (b"ibag", ibag),
                                          (b"imod", imod + bytes(10)), (b"igen", igen + bytes(4)), (b"shdr", shdr + name("EOS") + bytes(26))))
    body = b"sfbk" + ck(b"LIST", b"INFO" + ck(b"ifil", struct.pack("<HH", 2, 1)) + ck(b"isng", b"EMU8000\0") + ck(b"INAM", b"t\0")) + \
        ck(b"LIST", b"sdta" + ck(b"smpl", pcm)) + ck(b"LIST", b"pdta" + pdta)
    path.write_bytes(ck(b"RIFF", body))
    return str(path)


def _play(native, path, bank, prog, n=1):
    e = native.Engine(48000.0, 4096, 960)
    try:
        ts = [e.add_track(f"t{i}", "fluidsynth", path, bank, prog, 64, True, "standard") for i in range(n)]
        e.set_events([(0, ts[-1], "cc", 0, 1, 80), (0, ts[-1], "on", 0, 60, 100), (960, ts[-1], "off", 0, 60, 0)])
        e.play()
        x = np.array(e.render_chunk(SR, 512, [])[0])
        return x, e.tracks()[0]["info"]["presets"]
    finally:
        e.shutdown()


def test_one_preset_loader_sounds_like_the_whole_font(native, tmp_path):
    """같은 음원을 한 프리셋만 담아 만든 파일과 여러 프리셋이 든 파일이 같은 소리를 낸다. 목록은 전체가 보인다. 한글 경로."""
    where = [(0, 0), (0, 5), (8, 5), (128, 0)]
    (tmp_path / "음원").mkdir()
    f = _sf2(tmp_path / "음원" / "여럿.sf2", where)
    sounds = []
    for bank, prog in where:
        x, names = _play(native, f, bank, prog)
        assert sorted(k for k, _ in names) == sorted(b * 128 + p for b, p in where) and {v for _, v in names} == {"p0", "p1", "p2", "p3"}
        assert np.abs(x).max() > 0.001 and np.array_equal(x, _play(native, f, bank, prog, 3)[0])
        sounds.append(x)
    freq = [int(np.argmax(np.abs(np.fft.rfft(x[2400:12000, 0] + x[2400:12000, 1])))) for x in sounds]
    # i번 프리셋은 (3-i)번 샘플(500 Hz의 4-i배)을 10i 센트벨 낮춰 낸다
    assert [round(v * SR / 9600 / 500) for v in freq] == [4, 3, 2, 1]
    with pytest.raises(ValueError, match="bank=0 program=7"):
        _play(native, f, 0, 7)


def test_every_channel_plays_the_track_instrument(native, tmp_path):
    """엔진에 채널을 나눠 넣어도 트랙의 악기로 울린다(S2-07h가 채널 0~5를 쓴다)."""
    f = _sf2(tmp_path / "a.sf2", [(0, 0), (0, 5)])

    def play(ch):
        e = native.Engine(48000.0, 4096, 960)
        try:
            t = e.add_track("t", "fluidsynth", f, 0, 5, 64, True, "standard")
            e.set_events([(0, t, "on", ch, 60, 100), (960, t, "off", ch, 60, 0)])
            e.play()
            return np.array(e.render_chunk(SR, 512, [])[0])
        finally:
            e.shutdown()

    first = play(0)
    assert np.abs(first).max() > 0.001 and all(np.array_equal(first, play(c)) for c in (1, 5, 9, 15))


def test_modulator_outside_the_spec_is_neutralised(native, tmp_path):
    """규격(60)을 넘는 번호를 가리키는 모듈레이터. FluidSynth는 검사 없이 배열 밖에 써서 힙을 깼다. 소리는 그 모듈레이터가 없는 것과 같다."""
    import struct

    good = Path(_sf2(tmp_path / "a.sf2", [(0, 0), (0, 1)])).read_bytes()
    at = good.index(b"imod") + 8
    sounds = []
    for dest, amount in ((201, 200), (0x7FFF, 200), (48, 0)):
        b = bytearray(good)
        for k in range(2):
            struct.pack_into("<Hh", b, at + 10 * k + 2, dest, amount)
        (tmp_path / "b.sf2").write_bytes(bytes(b))
        sounds.append(_play(native, str(tmp_path / "b.sf2"), 0, 1)[0])
    assert np.abs(sounds[2]).max() > 0.001 and np.array_equal(sounds[0], sounds[2]) and np.array_equal(sounds[1], sounds[2])


def test_broken_soundfonts_fail_cleanly(native, tmp_path):
    good = Path(_sf2(tmp_path / "a.sf2", [(0, 0), (0, 1)])).read_bytes()
    rng = np.random.default_rng(3)
    at = good.index(b"pdta")
    for k in range(150):
        b = bytearray(good)
        if k % 3 == 0:
            b = b[: int(rng.integers(0, len(good)))]
        else:
            for _ in range(int(rng.integers(1, 6))):
                b[int(rng.integers(at, len(b)))] = int(rng.integers(0, 256))
        (tmp_path / "x.sf2").write_bytes(bytes(b))
        try:
            x, _ = _play(native, str(tmp_path / "x.sf2"), 0, 1)
            assert x.shape == (SR, 2)
        except (RuntimeError, ValueError):
            pass                                                # 열지 못한다고 알리면 된다. 프로세스가 죽지 않는 것을 본다
