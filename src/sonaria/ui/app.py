"""애플리케이션 시작: QApplication, 관리자 묶음, 처리되지 않은 예외 처리, 메인 창."""
from __future__ import annotations

import logging
import sys
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from ..core.diagnostics import write_crash_report
from ..core.paths import AppPaths
from ..core.strings import tr
from .context import AppContext
from .main_window import MainWindow

log = logging.getLogger("sonaria.ui.app")


def make_qapp(argv: list[str]) -> QApplication:
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("SONARIA")
    app.setOrganizationName("SONARIA")
    app.setApplicationDisplayName("SONARIA")
    return app


def install_excepthook(ctx: AppContext) -> None:
    def hook(exc_type, exc, tb):
        path = write_crash_report(ctx.paths.crash_reports, exc_type, exc, tb)
        log.critical("처리되지 않은 예외: %s (보고서 %s)", exc_type.__name__, path)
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
    ctx.shutdown()
    return code
