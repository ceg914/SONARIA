"""STEP 1 pytest 고정물(fixture). 공용 도구는 s1util.py(STEP 0의 conftest와 이름이 겹치지 않게)."""
from __future__ import annotations

import sys

import pytest

from .s1util import ROOT  # noqa: F401  (경로 설정 부수 효과)


@pytest.fixture(scope="session")
def native():
    from sonaria.engine import native as N

    mod, st = N.load()
    return mod


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    from sonaria.core import strings
    from sonaria.core.paths import find_resources_dir

    from sonaria.ui.app import make_qapp

    app = make_qapp([sys.argv[0]])  # 실제 실행과 같은 초기화(Qt 한국어 번역 포함)
    strings.load(find_resources_dir())
    return app


@pytest.fixture
def app_paths(tmp_path):
    from sonaria.core.paths import AppPaths

    return AppPaths.resolve(False, tmp_path / "data")


@pytest.fixture
def make_window(qapp, app_paths):
    """메인 창을 만든다. 시험이 끝나면 닫고 작업 스레드를 멈춘다."""
    from sonaria.ui.context import AppContext
    from sonaria.ui.main_window import MainWindow

    made = []

    def make(start_engine: bool = False, paths=None):
        ctx = AppContext.create(qapp, paths or app_paths, start_engine=start_engine)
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
