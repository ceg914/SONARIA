"""테마를 Qt에 적용: 글꼴 등록, 스타일시트(QSS), 사용자 그리기 위젯이 쓸 색."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from ..core.strings import tr

log = logging.getLogger("sonaria.ui.theme")

FALLBACK_UI = ["Pretendard", "Noto Sans CJK KR", "Malgun Gothic", "Apple SD Gothic Neo", "Sans Serif"]
FALLBACK_MONO = ["JetBrains Mono", "Consolas", "DejaVu Sans Mono", "Monospace"]
FALLBACK_DISPLAY = ["Cinzel"]


@dataclass
class FontReport:
    loaded_files: list[str]
    failed_files: list[str]
    ui_family: str
    mono_family: str
    display_family: str
    missing: list[str]


def load_fonts(font_dir: Path) -> FontReport:
    loaded, failed = [], []
    if font_dir.is_dir():
        for f in sorted(font_dir.iterdir()):
            if f.suffix.lower() in (".otf", ".ttf", ".woff", ".woff2"):
                fid = QFontDatabase.addApplicationFont(str(f))
                (loaded if fid >= 0 else failed).append(f.name)
    fams = set(QFontDatabase.families())

    def pick(cands):
        for c in cands:
            if c in fams:
                return c
        return QApplication.font().family()

    rep = FontReport(loaded, failed, pick(FALLBACK_UI), pick(FALLBACK_MONO), pick(FALLBACK_DISPLAY + FALLBACK_UI), [])
    for want, got in (("Pretendard", rep.ui_family), ("JetBrains Mono", rep.mono_family), ("Cinzel", rep.display_family)):
        if want != got:
            rep.missing.append(want)
    if rep.missing:
        log.warning(tr("log.fonts_missing", fonts=", ".join(rep.missing)))
    return rep


@dataclass
class Palette:
    """사용자 그리기 위젯(타임라인·피아노 롤)이 쓰는 색."""
    background: QColor
    panel: QColor
    border: QColor
    accent: QColor
    accent2: QColor
    text: QColor
    selection_bg: QColor
    selection_border: QColor
    focus_ring: QColor
    interactive_border: QColor
    warning: QColor
    error: QColor
    track: dict

    @staticmethod
    def from_theme(theme: dict) -> "Palette":
        c = theme["colors"]
        return Palette(QColor(c["background"]), QColor(c["panel"]), QColor(c["border_selection"]),
                       QColor(c["accent_primary"]), QColor(c["accent_secondary"]), QColor(c["text_primary"]),
                       QColor(c["selection_bg"]), QColor(c["selection_border"]), QColor(c["focus_ring"]),
                       QColor(c["interactive_border"]), QColor(c["warning"]), QColor(c["error"]),
                       {k: QColor(v) for k, v in theme["track_colors"].items()})


def build_qss(theme: dict, fonts: FontReport) -> str:
    c = theme["colors"]
    ui, mono, disp = fonts.ui_family, fonts.mono_family, fonts.display_family
    return f"""
* {{ font-family: "{ui}"; font-size: 13px; }}
QWidget {{ background: {c['background']}; color: {c['text_primary']}; }}
QMainWindow::separator {{ background: {c['border_selection']}; width: 4px; height: 4px; }}
QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{ background: {c['panel']}; padding: 6px 8px; border-bottom: 1px solid {c['border_selection']}; }}
QFrame#panel, QWidget#panel, QScrollArea {{ background: {c['panel']}; border: 1px solid {c['border_selection']}; border-radius: 4px; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 18px; font-weight: 600; }}
QLabel#display {{ font-family: "{disp}", "{ui}"; font-size: 20px; color: {c['accent_primary']}; letter-spacing: 1px; }}
QLabel#mono, QLineEdit#mono, QSpinBox, QDoubleSpinBox {{ font-family: "{mono}", "{ui}"; }}
QLabel#planned {{ color: {c['warning']}; }}
QLabel#muted {{ color: {c['accent_secondary']}; }}
QMenuBar {{ background: {c['panel']}; border-bottom: 1px solid {c['border_selection']}; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: {c['selection_bg']}; }}
QMenu {{ background: {c['panel']}; border: 1px solid {c['interactive_border']}; padding: 4px; }}
QMenu::item {{ padding: 5px 24px 5px 12px; border-radius: 3px; }}
QMenu::item:selected {{ background: {c['selection_bg']}; border: 1px solid {c['selection_border']}; }}
QMenu::item:disabled {{ color: {c['interactive_border']}; }}
QMenu::separator {{ height: 1px; background: {c['border_selection']}; margin: 4px 6px; }}
QToolBar {{ background: {c['panel']}; border: none; border-bottom: 1px solid {c['border_selection']}; spacing: 8px; padding: 4px; }}
QToolButton, QPushButton {{ background: {c['panel']}; border: 1px solid {c['interactive_border']}; border-radius: 4px; padding: 4px 12px; }}
QToolButton:hover, QPushButton:hover {{ border-color: {c['accent_primary']}; }}
QToolButton:pressed, QPushButton:pressed, QToolButton:checked {{ background: {c['selection_bg']}; }}
QToolButton:focus, QPushButton:focus {{ border: 2px solid {c['focus_ring']}; }}
QToolButton:disabled, QPushButton:disabled {{ color: {c['interactive_border']}; border-style: dashed; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QKeySequenceEdit {{
  background: {c['background']}; border: 1px solid {c['interactive_border']}; border-radius: 3px; padding: 3px 6px; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
  border: 2px solid {c['focus_ring']}; }}
QComboBox QAbstractItemView {{ background: {c['panel']}; selection-background-color: {c['selection_bg']}; }}
QListWidget, QTreeWidget, QTableWidget {{ background: {c['panel']}; border: 1px solid {c['border_selection']}; outline: none; }}
QListWidget:focus, QTreeWidget:focus, QTableWidget:focus {{ border: 2px solid {c['focus_ring']}; }}
QSlider {{ border: 2px solid transparent; }}
QSlider:focus {{ border: 2px solid {c['focus_ring']}; }}
QListWidget::item:selected, QTreeWidget::item:selected, QTableWidget::item:selected {{
  background: {c['selection_bg']}; color: {c['text_primary']}; border: 1px solid {c['selection_border']}; }}
QHeaderView::section {{ background: {c['panel']}; border: none; border-bottom: 1px solid {c['border_selection']}; padding: 4px; }}
QTabWidget::pane {{ border: 1px solid {c['border_selection']}; }}
QTabBar::tab {{ background: {c['panel']}; padding: 5px 12px; border: 1px solid {c['border_selection']}; }}
QTabBar::tab:selected {{ background: {c['selection_bg']}; border-color: {c['selection_border']}; }}
QTabBar::tab:focus {{ border: 2px solid {c['focus_ring']}; }}
QStatusBar {{ background: {c['panel']}; border-top: 1px solid {c['border_selection']}; }}
QStatusBar QLabel {{ padding: 0 8px; }}
QProgressBar {{ border: 1px solid {c['interactive_border']}; border-radius: 3px; text-align: center; background: {c['background']}; }}
QProgressBar::chunk {{ background: {c['accent_primary']}; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {c['interactive_border']}; background: {c['background']}; }}
QCheckBox::indicator:checked {{ background: {c['accent_primary']}; }}
QCheckBox:focus, QRadioButton:focus {{ outline: none; border: 1px solid {c['focus_ring']}; }}
QScrollBar {{ background: {c['background']}; width: 12px; height: 12px; }}
QScrollBar::handle {{ background: {c['interactive_border']}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QToolTip {{ background: {c['panel']}; color: {c['text_primary']}; border: 1px solid {c['interactive_border']}; padding: 4px; }}
QSplitter::handle {{ background: {c['border_selection']}; }}
"""


def apply_theme(app: QApplication, theme: dict, fonts: FontReport) -> Palette:
    app.setStyleSheet(build_qss(theme, fonts))
    f = QFont(fonts.ui_family)
    f.setPixelSize(13)
    app.setFont(f)
    return Palette.from_theme(theme)
