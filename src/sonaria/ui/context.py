"""앱 전체가 공유하는 관리자 묶음: 경로, 설정, 테마, 글꼴, 단축키, 작업, 엔진."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from PySide6.QtWidgets import QApplication

from ..core import strings
from ..core.logging_setup import setup_logging
from ..core.paths import AppPaths
from ..core.settings import SettingsManager
from ..core.shortcuts import ShortcutManager
from ..themes.manager import ThemeManager
from .actions import shortcut_actions
from .bridges import EngineBridge, TaskBridge
from .theme_apply import FontReport, Palette, apply_theme, load_fonts

log = logging.getLogger("sonaria.ui")


@dataclass
class AppContext:
    app: QApplication
    paths: AppPaths
    settings: SettingsManager
    themes: ThemeManager
    fonts: FontReport
    shortcuts: ShortcutManager
    tasks: TaskBridge
    engine: EngineBridge
    palette: Palette
    log_file: str

    @staticmethod
    def create(app: QApplication, paths: AppPaths, start_engine: bool = True) -> "AppContext":
        paths.ensure()
        log_file = setup_logging(paths.logs, paths.dev_mode)
        strings.load(paths.resources)
        settings = SettingsManager(paths.settings_file)
        themes = ThemeManager(paths.resources / "themes", paths.user_themes)
        fonts = load_fonts(paths.fonts)
        shortcuts = ShortcutManager(shortcut_actions(), settings.data.shortcut_overrides)
        tasks = TaskBridge(max_workers=2)
        engine = EngineBridge(settings.data.engine_build_dir) if start_engine else None
        theme = themes.get(settings.data.theme_id)
        palette = apply_theme(app, theme, fonts)
        log.info(strings.tr("log.started", data=str(paths.data), dev=paths.dev_mode))
        return AppContext(app, paths, settings, themes, fonts, shortcuts, tasks, engine, palette, str(log_file))

    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """모두 끝났으면 True. False이면 진단용 엔진 스레드가 아직 돌고 있다. 다시 부를 수 있다."""
        self.tasks.shutdown()
        return self.engine is None or self.engine.shutdown(timeout_ms)
