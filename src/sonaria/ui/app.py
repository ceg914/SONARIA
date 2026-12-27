"""애플리케이션 시작: QApplication, 관리자 묶음, 처리되지 않은 예외 처리, 메인 창."""
from __future__ import annotations

import logging
import os
import sys
import threading
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from ..core.diagnostics import write_crash_report
from ..core.paths import AppPaths
from ..core.strings import tr
from .context import AppContext
from .main_window import MainWindow

log = logging.getLogger("sonaria.ui.app")


_translators: list = []


def install_qt_korean(app: QApplication) -> bool:
    """Qt가 그리는 표준 문구(확인·취소·저장 버튼, 파일 대화 상자 등)를 한국어로. 번역 파일은 PySide6에 들어 있다."""
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    QLocale.setDefault(QLocale(QLocale.Korean, QLocale.SouthKorea))
    ok = False
    for name in ("qtbase_ko", "qt_ko"):
        t = QTranslator(app)
        if t.load(name, QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            app.installTranslator(t)
            _translators.append(t)
            ok = True
    return ok


GIL_SWITCH_INTERVAL_S = 0.001


def make_qapp(argv: list[str]) -> QApplication:
    # 작업 스레드가 파이썬 코드를 도는 동안 GUI 스레드가 GIL을 더 빨리 돌려받게 한다(기본 5 ms → 1 ms).
    # 10만 음표 프로젝트를 백그라운드로 열 때 이벤트 루프 간격 p95가 약 40 → 17 ms로 줄었다(ARCHITECTURE_DECISIONS AD-22).
    sys.setswitchinterval(GIL_SWITCH_INTERVAL_S)
    app = QApplication.instance() or QApplication(argv)
    if not _translators:
        install_qt_korean(app)
    app.setApplicationName("SONARIA")
    app.setOrganizationName("SONARIA")
    app.setApplicationDisplayName("SONARIA")
    return app


def install_excepthook(ctx: AppContext) -> None:
    def hook(exc_type, exc, tb):
        path = write_crash_report(ctx.paths.crash_reports, exc_type, exc, tb)
        log.critical(tr("log.unhandled", kind=exc_type.__name__, path=str(path)))
        if threading.current_thread() is threading.main_thread() and QApplication.instance() is not None:
            QMessageBox.critical(None, tr("dialog.crash"), tr("crash.message", path=str(path)))

    sys.excepthook = hook
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)


def build(argv: list[str], paths: AppPaths, start_engine: bool = True) -> tuple[QApplication, AppContext, MainWindow]:
    app = make_qapp(argv)
    ctx = AppContext.create(app, paths, start_engine=start_engine)
    install_excepthook(ctx)
    win = MainWindow(ctx)
    return app, ctx, win


def run(argv: list[str], paths: AppPaths, project: str | None = None) -> int:
    app, ctx, win = build(argv, paths)
    win.show()
    if project:
        QTimer.singleShot(0, lambda: win.open_project(project))
    code = app.exec()
    return finish(ctx, code)


def finish(ctx: AppContext, code: int, limit_s: float = 30.0) -> int:
    """앱 정리. 엔진 스레드가 limit_s 안에 끝나지 않으면 아무것도 해제하지 않고 실패 코드로 프로세스를 끝낸다.
    이때 프로젝트는 창을 닫을 때 이미 저장·정리된 상태다. 평범하게 돌아가면 도는 스레드의 객체가 해제되어 abort로 끝난다(TD-83)."""
    end = time.monotonic() + limit_s
    while not ctx.shutdown():
        if time.monotonic() >= end:
            log.critical(tr("log.engine_thread_stuck", seconds=int(limit_s)))
            logging.shutdown()
            os._exit(code or 1)
    return code
