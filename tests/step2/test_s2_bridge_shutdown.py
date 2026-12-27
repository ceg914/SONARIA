"""TD-83: 진단용 엔진 스레드(EngineBridge)가 제한 시간 뒤에도 돌고 있을 때의 종료.

도는 QThread를 해제하면 프로세스가 abort로 끝나므로 자식 프로세스에서 돌리고 종료 코드를 본다.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

PRE = textwrap.dedent("""
    import sys, threading, time, gc
    from types import SimpleNamespace
    from PySide6.QtCore import QCoreApplication
    app = QCoreApplication([])
    from sonaria.engine import native
    from sonaria.ui import bridges
    gate, entered = threading.Event(), threading.Event()
    """)

SLOW_LOAD = PRE + textwrap.dedent("""
    def load(_):
        entered.set(); gate.wait(60)
        return None, native.EngineStatus(False, error_key="engine.error.not_found")
    bridges.native = SimpleNamespace(load=load, EngineStatus=native.EngineStatus)
    b = bridges.EngineBridge("")
    assert entered.wait(10)
    """)


def _run(body: str, timeout: float = 60) -> subprocess.CompletedProcess:
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, "-c", body], capture_output=True, text=True, encoding="utf-8", timeout=timeout, env=env)


def test_td83_timeout_is_reported_and_retry_finishes():
    p = _run(SLOW_LOAD + textwrap.dedent("""
        t = time.monotonic()
        r = b.shutdown(300)
        assert r is False, r                      # 성공으로 꾸미지 않는다
        assert time.monotonic() - t < 3
        assert b.thread.isRunning()
        gate.set()
        assert b.shutdown(10000) is True          # 다시 불러 이어서 끝낸다
        assert b.shutdown(0) is True
        assert not b.thread.isRunning()
        print("OK")
        """))
    assert p.returncode == 0 and "OK" in p.stdout, (p.returncode, p.stderr[-600:])


def test_td83_dropping_bridge_after_timeout_does_not_abort():
    p = _run(SLOW_LOAD + textwrap.dedent("""
        b.shutdown(300) if "timeout_ms" in b.shutdown.__code__.co_varnames else (b.thread.quit(), b.thread.wait(300))
        del b; gc.collect()                       # 도는 QThread를 해제하면 여기서 abort
        time.sleep(0.2)
        gate.set(); time.sleep(0.3)
        print("OK")
        """))
    assert p.returncode == 0 and "OK" in p.stdout, (p.returncode, p.stderr[-600:])


def test_td83_long_diagnostic_render_is_stopped(native):
    """5초를 훌쩍 넘길 진단 렌더도 다음 블록 앞에서 멈추고, 대기 중이던 진단은 시작하지 않는다."""
    p = _run(PRE + textwrap.dedent("""
        got = []
        b = bridges.EngineBridge("")
        b.result.connect(lambda k, v: got.append((k, v)))
        while not b.status.available:
            app.processEvents(); time.sleep(0.01)
        b.render_test(3000.0); b.render_test(3000.0)
        while len(b.worker.call_threads) < 2:
            time.sleep(0.005)
        time.sleep(0.1)
        t = time.monotonic()
        assert b.shutdown(5000) is True
        dt = time.monotonic() - t
        assert dt < 2.0, dt
        assert len(b.worker.call_threads) == 2    # 불러오기 1 + 렌더 1. 둘째 렌더는 시작하지 않음
        app.processEvents()
        assert not any(v.get("ok") for _, v in got), got
        print("OK", dt)
        """))
    assert p.returncode == 0 and "OK" in p.stdout, (p.returncode, p.stderr[-600:])


@pytest.mark.parametrize("release_after", [0.5, None])
def test_td83_app_exit_path(release_after):
    """앱 종료 경로: 늦게 끝나면 기다렸다가 정상 종료, 끝내 안 끝나면 해제 없이 실패 코드로 끝낸다."""
    rel = f"threading.Timer({release_after}, gate.set).start()" if release_after else ""
    p = _run(SLOW_LOAD + textwrap.dedent(f"""
        from sonaria.ui import app as A
        ctx = SimpleNamespace(shutdown=lambda timeout_ms=5000: b.shutdown(min(timeout_ms, 200)))
        {rel}
        print("BEFORE", flush=True)
        code = A.finish(ctx, 0, limit_s=3.0)
        print("CODE", code, flush=True)
        sys.exit(code)
        """))
    assert "BEFORE" in p.stdout
    if release_after:
        assert p.returncode == 0 and "CODE 0" in p.stdout, (p.returncode, p.stderr[-600:])
    else:
        assert p.returncode == 1 and "CODE" not in p.stdout, (p.returncode, p.stderr[-600:])
