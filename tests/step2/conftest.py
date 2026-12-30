"""STEP 2 pytest 고정물. 공용 도구는 s2util.py."""
from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("OMP_NUM_THREADS", "1")  # 앱과 같게(sonaria.engine.native.limit_openmp), 라이브러리 적재 전에

from .s2util import ROOT  # noqa: F401  (경로 설정 부수 효과)


@pytest.fixture(scope="session")
def native():
    from sonaria.engine import native as N

    mod, st = N.load()
    if mod is None:
        pytest.skip("네이티브 엔진 없음(BLOCKED로 기록하는 시험은 따로 처리)")
    return mod


@pytest.fixture(scope="session")
def qapp():
    from sonaria.core import strings
    from sonaria.core.paths import find_resources_dir
    from sonaria.ui.app import make_qapp

    app = make_qapp([sys.argv[0]])
    strings.load(find_resources_dir())
    yield app
    # 남은 창을 Qt가 살아 있을 때 지운다. 인터프리터가 끝날 때 PySide가 지우면 순서에 따라 이미 지워진 것을 또 지운다(TD-94)
    import gc

    from PySide6.QtCore import QCoreApplication, QEvent

    for w in app.topLevelWidgets():
        if w.parent() is None:
            w.hide()
            w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    gc.collect()


@pytest.fixture
def make_window(qapp, tmp_path):
    from sonaria.core.paths import AppPaths
    from sonaria.ui.context import AppContext
    from sonaria.ui.main_window import MainWindow

    made = []

    def make(start_engine: bool = True):
        ctx = AppContext.create(qapp, AppPaths.resolve(False, tmp_path / f"data{len(made)}"), start_engine=start_engine)
        win = MainWindow(ctx)
        made.append((ctx, win))
        return ctx, win

    yield make
    for ctx, win in made:
        if win.session is not None:
            win.session.history.mark_saved()
        win._saving = False
        win.close()
        ctx.shutdown()
