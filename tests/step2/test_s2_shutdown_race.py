"""ENGINE-S1.1(TD-81): 진행 중인 호출과 엔진 종료의 순서. 순서는 렌더 위치와 호출 붙잡기로 정한다.

네이티브 시험은 프로세스를 죽일 수 있어 따로 띄운 파이썬에서 돌린다. 계약은 docs/ENGINE_CONCURRENCY_CONTRACT.md.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import threading
import time

import pytest

from .s2util import ROOT, wait_until

PRE = """
import gc, sys, threading, time
from sonaria.engine import native
m, st = native.load()
assert m is not None
def engine(threads=2, spec=""):
    e = m.Engine(48000.0, 256, 960)
    t = e.add_track("t", "testpulse", spec)
    e.set_events([(0, t, "on", 0, 60, 100)])
    e.set_worker_threads(threads)
    e.play()
    return e
def start(fn):
    got = []
    def run():
        try:
            got.append(("done", fn()))
        except RuntimeError as ex:
            got.append(("error", str(ex)))
    th = threading.Thread(target=run)
    th.start()
    return th, got
SLOW = "render_delay_us=1000;delay_count=100000000"
"""


def isolated(body: str, timeout: float = 90) -> None:
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT / "src"), os.environ.get("PYTHONPATH", "")]))
    r = subprocess.run([sys.executable, "-c", PRE + textwrap.dedent(body)], env=env, capture_output=True, timeout=timeout)
    assert r.returncode == 0, (r.returncode, r.stdout.decode("utf-8", "replace")[-1000:], r.stderr.decode("utf-8", "replace")[-2000:])


# ---------------------------------------------------------------- 네이티브 바인딩
@pytest.mark.parametrize("call", ["render(48000 * 60, 64)", "render_from(0, 48000 * 60, 64)", "render_chunk(48000 * 60, 64)"])
def test_shutdown_while_rendering(native, call):
    """A·B: 렌더 도중 종료하면 렌더는 예외로 멈추고(짧은 결과를 주지 않는다) 종료는 True."""
    isolated(f"""
    for _ in range(5):
        e = engine(spec=SLOW)
        th, got = start(lambda: e.{call})
        while e.position <= 0: time.sleep(0)
        assert e.shutdown(20000) is True
        th.join(20)
        assert got and got[0][0] == "error" and "멈췄습니다" in got[0][1], got
        assert not e.alive
    """)


def test_double_and_late_calls(native):
    """G·J·L: 겹친 종료는 모두 True, 종료 뒤의 호출은 RuntimeError, 렌더 예외 뒤에도 종료된다."""
    isolated("""
    for _ in range(50):
        e = engine(4)
        try: e.render(10, 100000); raise SystemExit("예외 없음")
        except ValueError: pass
        b = threading.Barrier(3); res = []
        def stop(): b.wait(); res.append(e.shutdown(20000))
        ts = [threading.Thread(target=stop) for _ in range(3)]
        [t.start() for t in ts]; [t.join(20) for t in ts]
        assert res == [True] * 3, res
        assert e.shutdown() is True
        for f in (lambda: e.render(64), lambda: e.position, lambda: e.meters(), lambda: e.device_stats(False)):
            try: f(); raise SystemExit("거절하지 않음")
            except RuntimeError: pass
    """)


def test_drop_reference_while_rendering(native):
    """I: 렌더 중에 마지막 이름을 지워도 호출이 참조를 쥐어 끝까지 간다."""
    isolated("""
    for _ in range(5):
        e = engine(spec=SLOW)
        f = e.render
        th, got = start(lambda: f(48000, 256).shape)
        while e.position <= 0: time.sleep(0)
        del e, f; gc.collect()
        th.join(30)
        assert got == [("done", (48000, 2))], got
    """)


def test_failed_shutdown_is_not_success(native):
    """K: 백엔드가 1초 붙잡는 동안의 짧은 종료는 False. 다시 부르면 실제로 끝난 뒤 True.
    종료 요청이 느린 블록 앞에 오면 첫 종료가 True인 것이 맞다. 느린 블록에 걸릴 때까지 새 엔진으로 되풀이한다."""
    isolated("""
    for i in range(50):
        e = engine(1, "render_delay_us=1000000;delay_start=1;delay_count=1")
        th, got = start(lambda: e.render(48000 * 20, 64))
        while e.position <= 0: time.sleep(0)
        t0 = time.perf_counter()
        first = e.shutdown(50)
        assert time.perf_counter() - t0 < 0.8
        if not first:
            assert e.shutdown(20000) is True
            assert time.perf_counter() - t0 > 0.5
        th.join(20)
        assert got[0][0] == "error", got
        if not first: break
    else:
        raise SystemExit("느린 블록에 걸리지 않음")
    assert m.build_info()["leaked_engines"] == 0
    """)


# ---------------------------------------------------------------- 제품 경로: 재생 서비스
class _Gate:
    """엔진 메서드 하나를 부르기 직전에 붙잡는다. 이름을 찾는 순간은 참조를 얻은 뒤, 호출하기 전이다."""

    def __init__(self, engine):
        self._e = engine
        self.name = None
        self.reached = threading.Event()
        self.go = threading.Event()

    def __getattr__(self, name):
        if name == self.name:
            self.name = None
            self.reached.set()
            assert self.go.wait(20)
        return getattr(self._e, name)


class _GateModule:
    def __init__(self, mod):
        self._m = mod

    def __getattr__(self, name):
        return getattr(self._m, name)

    def Engine(self, *a):
        return _Gate(self._m.Engine(*a))


def _service(native):
    from sonaria.audio.devices import NULL_DEVICE
    from sonaria.audio.service import AudioEngineService, DeviceSettings

    svc = AudioEngineService(_GateModule(native), worker_threads=2, search_dirs=[], watchdog_interval=60)
    svc.open_device(DeviceSettings("", NULL_DEVICE, 48000, 256)).result(20)
    return svc, lambda sr: svc.open_device(DeviceSettings("", NULL_DEVICE, sr, 256))


@pytest.mark.parametrize("method,name", [("meters", "meters"), ("position_samples", "position"), ("is_playing", "playing"),
                                         ("stats", "stats"), ("play", "playing"), ("stop", "seek_tick"),
                                         ("panic", "panic"), ("pause", "stop")])
def test_rebuild_waits_for_gui_call(native, method, name):
    """H: 샘플레이트 변경이 옛 엔진을 끝낼 때, 그 엔진을 막 얻은 GUI 호출이 실패하지 않아야 한다."""
    svc, reopen = _service(native)
    try:
        old = svc.engine
        old.name = name
        err = []

        def gui():
            try:
                getattr(svc, method)()
            except Exception as ex:  # noqa: BLE001
                err.append(repr(ex))
        th = threading.Thread(target=gui)
        th.start()
        assert old.reached.wait(10)
        fut = reopen(44100)
        deadline = time.monotonic() + 1.0
        while not fut.done() and time.monotonic() < deadline:
            time.sleep(0.01)
        old.go.set()
        th.join(20)
        fut.result(20)
        assert not err, err
        assert not old.alive and svc.engine is not old and svc.sample_rate == 44100
    finally:
        assert svc.shutdown()


def test_service_shutdown_reports_real_result(native):
    """G: 겹친 서비스 종료는 첫 종료가 끝난 뒤에 같은 결과를 준다."""
    svc, _ = _service(native)
    e = svc.engine
    e.name = "shutdown"
    first, second = [], []
    a = threading.Thread(target=lambda: first.append(svc.shutdown()))
    a.start()
    assert e.reached.wait(10)
    b = threading.Thread(target=lambda: second.append(svc.shutdown()))
    b.start()
    b.join(0.5)
    early = list(second)
    e.go.set()
    a.join(20)
    b.join(20)
    assert early == [] and first == [True] and second == [True]


# ---------------------------------------------------------------- 제품 경로: 내보내기 중 앱 종료
def test_app_exit_cancels_export(qapp, make_window, tmp_path, monkeypatch):
    """E·F: 파일을 쓰는 중에 앱을 닫으면 내보내기를 취소하고, 있던 파일은 그대로 두고, 임시 파일을 지운다."""
    from sonaria.audio.render import RenderSettings, render_project
    from sonaria.ui import audio_ui

    from .test_s2_gui import _window

    ctx, win = _window(make_window, qapp, tmp_path)
    out = tmp_path / "out" / "곡.wav"
    out.parent.mkdir()
    out.write_bytes(b"keep me")
    started, results = threading.Event(), []

    def fault(k):  # 첫 덩어리를 쓴 자리에서 앱 종료가 취소를 알릴 때까지 붙잡는다
        if k == 0:
            started.set()
            end = time.monotonic() + 20
            while not any(h.token.cancelled for h in ctx.tasks.manager.tasks()) and time.monotonic() < end:
                time.sleep(0.005)

    def wrapped(*a, **kw):
        results.append(render_project(*a, fault=fault, **kw))
        return results[-1]
    monkeypatch.setattr(audio_ui, "render_project", wrapped)
    win.audio.export_audio()
    win.audio.render_dialog.start_requested.emit(RenderSettings(path=str(out), tail_max_s=1.0))
    assert wait_until(qapp, started.is_set, 20)
    win.session.history.mark_saved()
    win.close()
    ctx.shutdown()
    assert [r.status for r in results] == ["cancelled"]
    assert out.read_bytes() == b"keep me"
    assert [p.name for p in out.parent.iterdir()] == [out.name]


def test_repeated_export_cancel(native, tmp_path):
    """내보내기 취소 200회: 있던 파일을 지키고 임시 파일을 남기지 않는다. 끝에 한 번은 정상 완료."""
    from sonaria.audio.render import render_project

    from .test_s2_render import _project, _settings

    src = _project({"a": ("testpulse", "")}, bars=8).snapshot()
    out = tmp_path / "곡.wav"
    out.write_bytes(b"keep me")
    for i in range(200):
        ev = threading.Event()
        r = render_project(native, src, None, _settings(out, tail_max_s=0.5), cancel=ev, search_dirs=[],
                           fault=lambda k, i=i: ev.set() if k == i % 3 else None)
        assert r.status == "cancelled", (i, r)
        assert out.read_bytes() == b"keep me" and len(list(tmp_path.iterdir())) == 1
    r = render_project(native, src, None, _settings(out, tail_max_s=0.5), search_dirs=[])
    assert r.status.startswith("done") and out.stat().st_size > 1000 and len(list(tmp_path.iterdir())) == 1
