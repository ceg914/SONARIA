"""T17-R1: 상호작용 토큰(selection_bg, selection_border, focus_ring, interactive_border) 분리와 대비 검증.
기존 테마 색은 그대로여야 하고, 선택·포커스·상호작용 경계는 인접 색 대비 3:1 이상, 선택 영역 위 본문은 4.5:1 이상."""
import json
import os

import pytest

import step0_common as C
import theme_poc as T
from test_t17_t18_theme_ui import COMMON, ROLES, SPEC, TRACKS

NEW = ["selection_bg", "selection_border", "focus_ring", "interactive_border"]


@pytest.fixture(scope="module")
def qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def px(widget, x, y):
    return widget.grab().toImage().pixelColor(x, y).name().upper()


def test_t17_r1(qt, tmp_path):
    res, ok = {"builtin": {}, "pixels": {}, "user_themes": {}}, True
    for tid, vals in SPEC.items():
        th = T.load_builtin(tid)
        unchanged = [th["colors"][r] for r in ROLES] == vals and all(th["colors"][k] == v for k, v in COMMON.items()) \
            and th["track_colors"] == TRACKS
        fails = T.contrast_failures(th)
        rows = {f"{fg}/{bg}": round(T.contrast(th["colors"][fg], th["colors"][bg]), 2) for fg, bg, _, _ in T.REQUIRED_CONTRAST}
        res["builtin"][tid] = {"original_colors_unchanged": unchanged, "new_tokens": {k: th["colors"][k] for k in NEW},
                               "required_contrast": rows, "failures": fails}
        ok &= unchanged and not fails and all(k in th["colors"] for k in NEW)

    # 실제 화면 픽셀: 포커스 링, 컨트롤 경계, 선택 테두리
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLineEdit, QListWidget, QPushButton, QVBoxLayout, QWidget

    fonts = T.register_fonts()
    for tid in SPEC:
        th = T.load_builtin(tid)
        qt.setStyleSheet(T.build_qss(th, fonts["ui_family"], fonts["mono_family"]))
        w = QWidget()
        lay = QVBoxLayout(w)
        btn = QPushButton("재생")
        edit = QLineEdit("모티프 이름")
        lst = QListWidget()
        lst.addItems(["하프", "플루트", "오르골"])
        for x in (btn, edit, lst):
            lay.addWidget(x)
        w.resize(320, 260)
        w.show()
        qt.processEvents()
        edit.setFocus(Qt.OtherFocusReason)  # 포커스를 입력란으로 옮긴 뒤 버튼(포커스 없음) 경계와 입력란(포커스) 경계를 잰다
        w.activateWindow()
        qt.processEvents()
        border_px = px(btn, btn.width() // 2, 0)
        focus_px = px(edit, edit.width() // 2, 0)
        lst.setCurrentRow(1)
        qt.processEvents()
        rect = lst.visualItemRect(lst.item(1))
        sel_border_px = px(lst.viewport(), rect.center().x(), rect.top())
        sel_bg_px = px(lst.viewport(), rect.left() + 3, rect.center().y())
        c = th["colors"]
        got = {"interactive_border": border_px, "focus_ring": focus_px, "selection_border": sel_border_px, "selection_bg": sel_bg_px}
        match = {k: got[k] == c[k] for k in got}
        res["pixels"][tid] = {"got": got, "expected": {k: c[k] for k in got}, "match": match}
        ok &= all(match.values())
        w.grab().save(str(C.ARTIFACTS / "ui" / f"t17r1_{tid}.png"))
        w.close()

    # 사용자 테마: 대비 미달 경고(색은 바꾸지 않음)
    cases = {
        "low_contrast_focus": {"id": "u1", "colors": {"focus_ring": "#2A2C34"}},
        "old_format_no_new_tokens": {"id": "u2", "colors": {"background": "#0B0B10", "panel": "#15161C"}},
        "light_panel_with_default_interaction": {"id": "u3", "colors": {"background": "#F4F4F6", "panel": "#FFFFFF", "text_primary": "#1A1A1A"}},
    }
    for name, data in cases.items():
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        th, warns = T.load_theme(p)
        cw = [w for w in warns if w.startswith("대비 미달")]
        res["user_themes"][name] = {"contrast_warnings": cw, "user_colors_kept": all(th["colors"][k] == v.upper() for k, v in data["colors"].items())}
    ok &= bool(res["user_themes"]["low_contrast_focus"]["contrast_warnings"])
    ok &= not res["user_themes"]["old_format_no_new_tokens"]["contrast_warnings"]
    ok &= bool(res["user_themes"]["light_panel_with_default_interaction"]["contrast_warnings"])
    ok &= all(v["user_colors_kept"] for v in res["user_themes"].values())
    C.record("T17_R1", "PASS" if ok else "FAIL", {**res, "command": "pytest tests/step0/test_t17_r1_theme_contrast.py",
                                                  "note": "offscreen 렌더. 실제 Windows DPI·사람의 식별성은 미검증"})
    assert ok, res
