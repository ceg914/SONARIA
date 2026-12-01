"""STEP 0 테마 PoC: 토큰 로딩·검증·fallback, WCAG 대비 계산, PySide6 화면(QSS) 적용·전환.

실행(화면 캡처): QT_QPA_PLATFORM=offscreen python prototypes/step0/python/theme_poc.py --shots artifacts/step0/ui
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
THEMES_DIR = REPO / "resources" / "themes"
STRINGS = REPO / "resources" / "strings" / "ko" / "step0_ui.json"
FONT_DIR = Path(os.environ.get("SONARIA_FONTS", Path.home() / "step0-fonts" / "final"))
DEFAULT_THEME = "eclipse_cathedral"
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
REQUIRED = ["background", "panel", "border_selection", "accent_primary", "accent_secondary", "text_primary",
            "success", "warning", "error", "info", "ai_suggestion",
            "selection_bg", "selection_border", "focus_ring", "interactive_border"]

# 필수 대비(STEP 0.5 확정): (전경, 배경, 목표, 역할). 실패하면 경고로 알린다(사용자 색은 바꾸지 않음).
REQUIRED_CONTRAST = [
    ("text_primary", "background", 4.5, "본문 텍스트"), ("text_primary", "panel", 4.5, "본문 텍스트"),
    ("text_primary", "selection_bg", 4.5, "선택 영역 위 텍스트"),
    ("selection_border", "panel", 3.0, "선택 표시"), ("selection_border", "background", 3.0, "선택 표시"),
    ("selection_border", "selection_bg", 3.0, "선택 표시"),
    ("focus_ring", "panel", 3.0, "포커스 표시"), ("focus_ring", "background", 3.0, "포커스 표시"),
    ("focus_ring", "selection_bg", 3.0, "포커스 표시(선택 항목 위)"),
    ("interactive_border", "panel", 3.0, "상호작용 컨트롤 경계"), ("interactive_border", "background", 3.0, "상호작용 컨트롤 경계"),
]


def contrast_failures(theme: dict) -> list[str]:
    c = theme["colors"]
    out = []
    for fg, bg, need, role in REQUIRED_CONTRAST:
        r = contrast(c[fg], c[bg])
        if r < need:
            out.append(f"대비 미달({role}): {fg}/{bg} {r:.2f}:1 < {need}:1")
    return out


def load_strings() -> dict[str, str]:
    return json.loads(STRINGS.read_text(encoding="utf-8"))["strings"]


def load_builtin(theme_id: str) -> dict:
    return json.loads((THEMES_DIR / f"{theme_id}.json").read_text(encoding="utf-8"))


def load_theme(data: dict | Path | str, base_id: str = DEFAULT_THEME) -> tuple[dict, list[str]]:
    """사용자 테마 로딩. 잘못된/누락 토큰은 기본 테마 값으로 대체하고 경고 목록을 돌려준다."""
    S = load_strings()
    warnings: list[str] = []
    if not isinstance(data, dict):
        try:
            data = json.loads(Path(data).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return load_builtin(base_id), [f"테마 파일을 읽지 못해 기본 테마를 씁니다: {type(e).__name__}"]
    base = load_builtin(base_id)
    out = json.loads(json.dumps(base))
    out["id"] = str(data.get("id", "user_theme"))
    out["name"] = str(data.get("name", "사용자 테마"))
    out["is_default"] = False
    for group in ("colors", "track_colors"):
        src = data.get(group, {}) if isinstance(data.get(group, {}), dict) else {}
        for k, v in src.items():
            if k not in base[group]:
                warnings.append(f"알 수 없는 토큰 무시: {group}.{k}")
                continue
            if isinstance(v, str) and HEX.match(v):
                out[group][k] = v.upper()
            else:
                warnings.append(S["error.invalid_theme_token"].format(token=f"{group}.{k}"))
        for k in base[group]:
            if k not in src:
                warnings.append(f"누락 토큰은 기본값 사용: {group}.{k}")
    warnings += contrast_failures(out)  # 사용자 색은 그대로 두고 접근성 경고만 남긴다
    return out, warnings


# ---------------------------------------------------------------- 대비(WCAG 2.x 상대 휘도)
def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def contrast_report(theme: dict) -> list[dict]:
    c = theme["colors"]
    rows = []
    pairs = [("text_primary", "background", 4.5, "일반 텍스트"), ("text_primary", "panel", 4.5, "일반 텍스트"),
             ("accent_primary", "background", 4.5, "강조 텍스트"), ("accent_primary", "panel", 4.5, "강조 텍스트"),
             ("accent_secondary", "panel", 4.5, "보조 강조 텍스트"),
             ("success", "panel", 4.5, "상태 텍스트"), ("warning", "panel", 4.5, "상태 텍스트"),
             ("error", "panel", 4.5, "상태 텍스트"), ("info", "panel", 4.5, "상태 텍스트"),
             ("ai_suggestion", "panel", 4.5, "상태 텍스트"),
             ("border_selection", "panel", 3.0, "장식용 경계(STEP 0.5부터 상호작용 표시에 쓰지 않음)"),
             ("border_selection", "background", 3.0, "장식용 경계(STEP 0.5부터 상호작용 표시에 쓰지 않음)")]
    pairs += [(fg, bg, need, role) for fg, bg, need, role in REQUIRED_CONTRAST]
    for fg, bg, need, role in pairs:
        r = contrast(c[fg], c[bg])
        rows.append({"fg": fg, "bg": bg, "role": role, "ratio": round(r, 2), "target": need, "meets": r >= need})
    for k, v in theme["track_colors"].items():
        r = contrast(v, c["panel"])
        rows.append({"fg": f"track.{k}", "bg": "panel", "role": "트랙 색(비텍스트)", "ratio": round(r, 2), "target": 3.0,
                     "meets": r >= 3.0})
    return rows


# ---------------------------------------------------------------- Qt
def build_qss(theme: dict, ui_family: str, mono_family: str) -> str:
    c = theme["colors"]
    return f"""
    QWidget {{ background: {c['background']}; color: {c['text_primary']}; font-family: "{ui_family}"; font-size: 13px; }}
    QFrame#panel, QWidget#panel {{ background: {c['panel']}; border: 1px solid {c['border_selection']}; border-radius: 4px; }}
    QLabel {{ background: transparent; }}
    QLabel#title {{ font-size: 18px; font-weight: 600; }}
    QLabel#display {{ font-family: "Cinzel", "{ui_family}"; font-size: 20px; color: {c['accent_primary']}; }}
    QLabel#mono {{ font-family: "{mono_family}"; color: {c['accent_secondary']}; }}
    QPushButton {{ background: {c['panel']}; border: 1px solid {c['interactive_border']}; border-radius: 4px; padding: 4px 12px; }}
    QPushButton:focus {{ border: 2px solid {c['focus_ring']}; }}
    QPushButton:disabled {{ color: {c['border_selection']}; }}
    QListWidget {{ background: {c['panel']}; border: 1px solid {c['border_selection']}; }}
    QListWidget::item:selected {{ background: {c['selection_bg']}; color: {c['text_primary']}; border: 1px solid {c['selection_border']}; }}
    QLineEdit {{ background: {c['background']}; border: 1px solid {c['interactive_border']}; border-radius: 3px; padding: 4px; }}
    QLineEdit:focus {{ border: 2px solid {c['focus_ring']}; }}
    """


def register_fonts() -> dict:
    from PySide6.QtGui import QFontDatabase, QRawFont, QFont

    report = {"dir": str(FONT_DIR), "loaded": {}, "families": []}
    if FONT_DIR.is_dir():
        for f in sorted(FONT_DIR.iterdir()):
            if f.suffix.lower() in (".otf", ".ttf", ".woff", ".woff2"):
                fid = QFontDatabase.addApplicationFont(str(f))
                fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
                report["loaded"][f.name] = fams
                report["families"] += fams
    report["families"] = sorted(set(report["families"]))
    ui = "Pretendard" if "Pretendard" in report["families"] else None
    mono = "JetBrains Mono" if "JetBrains Mono" in report["families"] else None
    fallback_ko = next((f for f in ("Noto Sans CJK KR", "Malgun Gothic", "WenQuanYi Zen Hei") if f in QFontDatabase.families()), None)
    report["ui_family"] = ui or fallback_ko or "sans-serif"
    report["mono_family"] = mono or "monospace"
    report["fallback_korean"] = fallback_ko
    raw = QRawFont.fromFont(QFont(report["ui_family"]))
    report["hangul_supported"] = {ch: raw.supportsCharacter(ord(ch)) for ch in "가힣한글악보"}  # str 인자는 다른 오버로드로 해석됨
    report["qt_writing_systems"] = [ws.name for ws in QFontDatabase.writingSystems(report["ui_family"])]
    rawc = QRawFont.fromFont(QFont("Cinzel"))
    report["cinzel_has_hangul"] = rawc.supportsCharacter(ord("가")) if "Cinzel" in report["families"] else None
    return report


def make_window(theme: dict, fonts: dict):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen
    from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMainWindow, QPushButton,
                                   QVBoxLayout, QWidget)

    S = load_strings()

    class PianoRoll(QWidget):
        def __init__(self, th):
            super().__init__()
            self.th = th
            self.setMinimumSize(520, 220)

        def paintEvent(self, _):
            c, tc = self.th["colors"], self.th["track_colors"]
            p = QPainter(self)
            p.fillRect(self.rect(), QColor(c["panel"]))
            rows, cols = 12, 16
            h, w = self.height() / rows, self.width() / cols
            p.setPen(QPen(QColor(c["border_selection"]), 1))
            for r in range(rows + 1):
                p.drawLine(0, int(r * h), self.width(), int(r * h))
            for k in range(cols + 1):
                p.drawLine(int(k * w), 0, int(k * w), self.height())
            notes = [(0, 3, 2), (2, 5, 2), (4, 7, 1), (5, 9, 3), (8, 7, 2), (10, 5, 2), (12, 3, 4)]
            for i, (x, y, ln) in enumerate(notes):
                rect = QRectF(x * w + 1, y * h + 1, ln * w - 2, h - 2)
                p.fillRect(rect, QColor(tc["strings"]))
                if i == 3:  # 선택된 음표: 색 외에 굵은 테두리로 구분
                    p.setPen(QPen(QColor(c["selection_border"]), 2))
                    p.drawRect(rect)
            ghost = QColor(tc["woodwinds"])
            ghost.setAlpha(90)
            for x, y, ln in [(1, 1, 2), (6, 2, 2), (9, 1, 3)]:  # 고스트 노트(다른 트랙)
                p.fillRect(QRectF(x * w + 1, y * h + 1, ln * w - 2, h - 2), ghost)
            p.end()

    win = QMainWindow()
    win.setWindowTitle(S["app.title"])
    root = QWidget()
    lay = QVBoxLayout(root)
    lay.setContentsMargins(12, 12, 12, 12)
    lay.setSpacing(8)
    top = QFrame(objectName="panel")
    tl = QHBoxLayout(top)
    disp = QLabel("Eclipse Cathedral", objectName="display")
    tl.addWidget(disp)
    for key in ("transport.play", "transport.stop", "transport.loop"):
        tl.addWidget(QPushButton(S[key]))
    tl.addWidget(QLabel(f"{S['transport.tempo']} ", objectName=""))
    tl.addWidget(QLabel("096.00 BPM  3/4  D 도리안  |  001.2.480", objectName="mono"))
    lay.addWidget(top)
    mid = QHBoxLayout()
    lib = QListWidget()
    for n in ["하프 (VSCO 2 CE)", "플루트 키스위치 (VSCO 2 CE)", "그랜드 피아노 (FluidR3 GM, 대체 음색)", "오르골 (FluidR3 GM, 대체 음색)"]:
        lib.addItem(n)
    lib.setCurrentRow(0)
    lib.setFixedWidth(250)
    mid.addWidget(lib)
    roll = PianoRoll(theme)
    mid.addWidget(roll, 1)
    insp = QFrame(objectName="panel")
    il = QVBoxLayout(insp)
    il.addWidget(QLabel(S["panel.inspector"], objectName="title"))
    states = [("success", "✔", S["state.success"]), ("warning", "▲", S["state.warning"]), ("error", "✖", S["state.error"]),
              ("info", "ⓘ", S["state.info"]), ("ai_suggestion", "✦", S["state.ai"])]
    for tok, icon, label in states:
        lb = QLabel(f"{icon} {label}")  # 색 + 아이콘 + 텍스트 병행
        lb.setStyleSheet(f"color: {theme['colors'][tok]};")
        il.addWidget(lb)
    dis = QPushButton(S["state.unsupported"] + ": 레가토")
    dis.setEnabled(False)
    il.addWidget(dis)
    edit = QLineEdit(S["sample.user_text"])
    il.addWidget(edit)
    insp.setFixedWidth(300)
    mid.addLayout(lay2 := QVBoxLayout())
    lay2.addWidget(insp)
    lay.addLayout(mid, 1)
    status = QFrame(objectName="panel")
    sl = QHBoxLayout(status)
    sl.addWidget(QLabel(f"{S['status.device']}: null(가상)   {S['status.buffer']}: 256   {S['status.jobs']}: 대기 없음"))
    lay.addWidget(status)
    win.setCentralWidget(root)
    win.resize(1180, 520)
    win._roll, win._edit, win._top, win._disp = roll, edit, top, disp
    return win


def apply_theme(app, win, theme, fonts):
    app.setStyleSheet(build_qss(theme, fonts["ui_family"], fonts["mono_family"]))
    win._roll.th = theme
    win._disp.setText(theme.get("name", ""))
    win._roll.update()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", type=Path, default=REPO / "artifacts" / "step0" / "ui")
    a = ap.parse_args()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    fonts = register_fonts()
    a.shots.mkdir(parents=True, exist_ok=True)
    theme = load_builtin(DEFAULT_THEME)
    win = make_window(theme, fonts)
    for tid in ("eclipse_cathedral", "lunar_cathedral", "obsidian_crown"):
        apply_theme(app, win, load_builtin(tid), fonts)
        win.show()
        app.processEvents()
        win.grab().save(str(a.shots / f"theme_{tid}.png"))
    print(json.dumps(fonts, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
