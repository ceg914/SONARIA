"""스레드 경계: 작업 관리자 알림과 네이티브 엔진 호출을 GUI 스레드와 분리한다.

- TaskBridge: 작업 스레드에서 오는 알림을 Qt 신호(대기열 연결)로 GUI 스레드에 넘긴다.
- EngineBridge: 엔진 모듈 불러오기와 모든 엔진 호출을 전용 QThread에서 한다. GUI 스레드는 신호만 보낸다.
  (오디오 콜백 스레드는 엔진 내부(C++)가 따로 만든다. GUI → 엔진 브리지 스레드 → 엔진 명령 큐 → 오디오 스레드)
"""
from __future__ import annotations

import logging
import threading
import time

import numpy as np
from PySide6.QtCore import QObject, QThread, Signal, Slot

from ..core.tasks import TaskHandle, TaskManager
from ..engine import native

log = logging.getLogger("sonaria.ui.bridges")


class TaskBridge(QObject):
    task_changed = Signal(object)
    _done = Signal(object, object)

    def __init__(self, max_workers: int = 2):
        super().__init__()
        self.manager = TaskManager(max_workers=max_workers, notify=self.task_changed.emit)
        self._done.connect(self._run_done)

    def submit(self, name_key: str, fn, on_done=None) -> TaskHandle:
        cb = (lambda h: self._done.emit(on_done, h)) if on_done else None
        return self.manager.submit(name_key, fn, cb)

    @Slot(object, object)
    def _run_done(self, fn, handle):
        try:
            fn(handle)  # GUI 스레드
        finally:
            # 결과는 완료 콜백에 한 번만 넘긴다. 작업 목록에 남는 핸들이 결과(예: 연 프로젝트 전체)와 예외의
            # traceback을 계속 쥐면 프로젝트를 열고 닫을 때마다 메모리가 쌓인다(S2-09g 조사). 오류 문자열은 남긴다.
            handle.result = None
            handle.exception = None

    def shutdown(self) -> None:
        self.manager.shutdown(wait=True, cancel=True)


class _EngineWorker(QObject):
    status = Signal(object)
    result = Signal(str, object)

    def __init__(self, configured: str):
        super().__init__()
        self.configured = configured
        self.module = None
        self.call_threads: list[int] = []  # 시험 S1-11b: 엔진 호출이 일어난 스레드
        self.stopping = threading.Event()  # 켜지면 대기 중인 진단을 시작하지 않는다
        self._active = None  # 진단이 쓰는 엔진. 종료 요청이 다음 블록 앞에서 렌더를 멈춘다

    def _mark(self):
        self.call_threads.append(threading.get_ident())

    def _engine(self, *args):
        self._active = e = self.module.Engine(*args)
        if self.stopping.is_set():  # 만드는 사이에 온 종료 요청
            e.shutdown(0)
        return e

    def request_stop(self) -> None:
        """다른 스레드에서 부른다. 엔진은 진행 중인 호출이 돌아온 뒤에만 해제된다(ENGINE_CONCURRENCY_CONTRACT)."""
        self.stopping.set()
        e = self._active
        if e is not None:
            e.shutdown(0)

    @Slot()
    def start(self):
        if self.stopping.is_set():
            return
        self._mark()
        self.module, st = native.load(self.configured)
        self.status.emit(st)

    @Slot(float)
    def render_test(self, seconds: float):
        if self.stopping.is_set():
            return
        if self.module is None:
            self.result.emit("render_test", {"ok": False, "error_key": "engine.error.not_found"})
            return
        self._mark()
        t0 = time.perf_counter()
        try:
            e = self._engine(48000.0, 4096, 960)
            t = e.add_track("probe", "testpulse", "", 0, 0, 16, True)
            evs = []
            beats = max(1, int(seconds * 2))
            for b in range(beats):
                evs += [(b * 960, t, "on", 0, 60, 100), (b * 960 + 480, t, "off", 0, 60, 0)]
            e.set_events(evs)
            x = e.render_from(0, int(seconds * 48000), 256)
            e.shutdown()
            peak = float(np.abs(x).max()) if x.size else 0.0
            self.result.emit("render_test", {"ok": True, "seconds": seconds, "frames": int(x.shape[0]), "peak": peak,
                                             "elapsed": time.perf_counter() - t0, "thread": threading.get_ident()})
        except Exception as ex:  # noqa: BLE001
            self.result.emit("render_test", {"ok": False, "error_key": "engine.error.call", "detail": type(ex).__name__})
        finally:
            self._active = None

    @Slot(object)
    def time_check(self, payload):
        """(템포 지점 목록, 샘플레이트, tick 목록) → 엔진의 tick→sample 결과."""
        if self.stopping.is_set():
            return
        if self.module is None:
            self.result.emit("time_check", {"ok": False, "error_key": "engine.error.not_found"})
            return
        self._mark()
        tempo, sr, ticks = payload
        try:
            e = self._engine(float(sr), 4096, 960)
            e.set_tempo_map([(p.tick, p.bpm) for p in tempo])
            vals = [int(e.tick_to_sample(int(t))) for t in ticks]
            e.shutdown()
            self.result.emit("time_check", {"ok": True, "samples": vals, "ticks": list(ticks)})
        except Exception as ex:  # noqa: BLE001
            self.result.emit("time_check", {"ok": False, "error_key": "engine.error.call", "detail": type(ex).__name__})
        finally:
            self._active = None


# 제한 시간 안에 끝나지 않은 브리지. 도는 QThread를 해제하면 프로세스가 abort로 끝나므로 끝날 때까지 참조를 쥔다(TD-83).
_unfinished: set = set()


class EngineBridge(QObject):
    status_changed = Signal(object)
    result = Signal(str, object)
    _start = Signal()
    _render = Signal(float)
    _time = Signal(object)

    def __init__(self, configured: str = ""):
        super().__init__()
        self.thread = QThread()
        self.thread.setObjectName("sonaria-engine-bridge")
        self.worker = _EngineWorker(configured)
        self.worker.moveToThread(self.thread)
        self._start.connect(self.worker.start)
        self._render.connect(self.worker.render_test)
        self._time.connect(self.worker.time_check)
        self.worker.status.connect(self._on_status)
        self.worker.result.connect(self.result)
        self.status = native.EngineStatus(False, error_key="engine.status.loading")
        self.thread.start()
        self._start.emit()

    @Slot(object)
    def _on_status(self, st):
        self.status = st
        self.status_changed.emit(st)

    def render_test(self, seconds: float = 2.0) -> None:
        self._render.emit(float(seconds))

    def time_check(self, tempo, sample_rate, ticks) -> None:
        self._time.emit((list(tempo), sample_rate, list(ticks)))

    @property
    def bridge_thread_id(self) -> int | None:
        return self.worker.call_threads[0] if self.worker.call_threads else None

    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """스레드가 끝났으면 True. 제한 시간을 넘기면 False이고 아무것도 해제하지 않는다. 다시 불러 이어서 끝낼 수 있다."""
        self.worker.request_stop()
        self.thread.quit()
        done = bool(self.thread.wait(max(0, int(timeout_ms))))
        if done:
            _unfinished.discard(self)
        else:
            _unfinished.add(self)
        return done
