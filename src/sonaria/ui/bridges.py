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

    def _mark(self):
        self.call_threads.append(threading.get_ident())

    @Slot()
    def start(self):
        self._mark()
        self.module, st = native.load(self.configured)
        self.status.emit(st)

    @Slot(float)
    def render_test(self, seconds: float):
        if self.module is None:
            self.result.emit("render_test", {"ok": False, "error_key": "engine.error.not_found"})
            return
        self._mark()
        t0 = time.perf_counter()
        try:
            e = self.module.Engine(48000.0, 4096, 960)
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

    @Slot(object)
    def time_check(self, payload):
        """(템포 지점 목록, 샘플레이트, tick 목록) → 엔진의 tick→sample 결과."""
        if self.module is None:
            self.result.emit("time_check", {"ok": False, "error_key": "engine.error.not_found"})
            return
        self._mark()
        tempo, sr, ticks = payload
        try:
            e = self.module.Engine(float(sr), 4096, 960)
            e.set_tempo_map([(p.tick, p.bpm) for p in tempo])
            vals = [int(e.tick_to_sample(int(t))) for t in ticks]
            e.shutdown()
            self.result.emit("time_check", {"ok": True, "samples": vals, "ticks": list(ticks)})
        except Exception as ex:  # noqa: BLE001
            self.result.emit("time_check", {"ok": False, "error_key": "engine.error.call", "detail": type(ex).__name__})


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

    def shutdown(self) -> None:
        self.thread.quit()
        self.thread.wait(5000)
