"""백그라운드 작업 관리자(Qt와 무관한 코어). GUI 쪽은 `notify` 콜백을 Qt 신호로 옮겨 GUI 스레드에서 처리한다.

작업 함수는 `fn(token, progress)` 형태다. `token.check()`가 취소를 확인하고, `progress(0.0~1.0, 메시지키)`로 진행을 알린다.
"""
from __future__ import annotations

import itertools
import logging
import threading
import time
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger("sonaria.tasks")


class TaskCancelled(Exception):
    pass


class CancelToken:
    def __init__(self) -> None:
        self._ev = threading.Event()

    def cancel(self) -> None:
        self._ev.set()

    @property
    def cancelled(self) -> bool:
        return self._ev.is_set()

    def check(self) -> None:
        if self._ev.is_set():
            raise TaskCancelled()


@dataclass
class TaskHandle:
    id: int
    name_key: str
    state: str = "queued"  # queued / running / done / cancelled / failed
    progress: float = 0.0
    message_key: str = ""
    error: str = ""
    exception: BaseException | None = field(default=None, repr=False)
    result: Any = None
    created: float = field(default_factory=time.time)
    finished: float = 0.0
    token: CancelToken = field(default_factory=CancelToken, repr=False)
    future: Future | None = field(default=None, repr=False)

    @property
    def active(self) -> bool:
        return self.state in ("queued", "running")


class TaskManager:
    # 끝난 작업은 작업 목록 대화 상자용으로 최근 것만 남긴다. 끝난 핸들은 결과(예: 연 프로젝트)와 예외를 쥐고 있어
    # 모두 남기면 프로젝트를 열 때마다 메모리가 쌓인다(S2-09g 조사).
    KEEP_FINISHED = 50

    def __init__(self, max_workers: int = 2, notify: Callable[[TaskHandle], None] | None = None):
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="sonaria-task")
        self._ids = itertools.count(1)
        self._tasks: dict[int, TaskHandle] = {}
        self._lock = threading.Lock()
        self.notify = notify or (lambda h: None)

    def _prune(self) -> None:
        finished = [k for k, v in self._tasks.items() if not v.active]
        for k in finished[:max(0, len(finished) - self.KEEP_FINISHED)]:
            del self._tasks[k]

    def submit(self, name_key: str, fn: Callable[[CancelToken, Callable[[float, str], None]], Any],
               on_done: Callable[[TaskHandle], None] | None = None) -> TaskHandle:
        h = TaskHandle(id=next(self._ids), name_key=name_key)
        with self._lock:
            self._prune()
            self._tasks[h.id] = h

        def progress(value: float, message_key: str = "") -> None:
            h.progress = max(0.0, min(1.0, float(value)))
            if message_key:
                h.message_key = message_key
            self.notify(h)
            h.token.check()

        def run():
            if h.token.cancelled:
                h.state = "cancelled"
            else:
                h.state = "running"
                self.notify(h)
                try:
                    h.result = fn(h.token, progress)
                    h.state = "done"
                    h.progress = 1.0
                except TaskCancelled:
                    h.state = "cancelled"
                except Exception as e:  # noqa: BLE001 - 작업 실패는 기록하고 GUI에 알린다
                    h.state = "failed"
                    h.exception = e
                    h.error = f"{type(e).__name__}: {e}"
                    log.error("작업 실패 %s: %s\n%s", h.name_key, h.error, traceback.format_exc())
            h.finished = time.time()
            self.notify(h)
            if on_done is not None:
                on_done(h)

        h.future = self._pool.submit(run)
        self.notify(h)
        return h

    def cancel(self, task_id: int) -> bool:
        h = self._tasks.get(task_id)
        if h is None or not h.active:
            return False
        h.token.cancel()
        return True

    def tasks(self) -> list[TaskHandle]:
        with self._lock:
            return list(self._tasks.values())

    def active_count(self) -> int:
        return sum(1 for t in self.tasks() if t.active)

    def clear_finished(self) -> None:
        with self._lock:
            self._tasks = {k: v for k, v in self._tasks.items() if v.active}

    def shutdown(self, wait: bool = True, cancel: bool = True) -> None:
        if cancel:
            for t in self.tasks():
                t.token.cancel()
        self._pool.shutdown(wait=wait, cancel_futures=cancel)
