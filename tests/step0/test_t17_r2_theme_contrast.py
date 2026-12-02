"""T17-R2(STEP 2, 사용자 승인): T17-R1과 같은 화면·같은 기준(픽셀 색 = 토큰 색, 완전 일치)으로 다시 잰다.
바뀐 것은 selection_bg 표본 위치 하나뿐이다: 글자가 걸리지 않는 곳(선택 항목 사각형 오른쪽 끝에서 4픽셀 안쪽, 세로 중앙).
T17-R1 시험과 기록(Linux CI FAIL, TD-19)은 그대로 둔다. 기준: docs/STEP_2_TEST_PLAN.md S2-02."""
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


def test_t17_r2(qt, tmp_path):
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
        sel_bg_px = px(lst.viewport(), rect.right() - 4, rect.center().y())  # T17-R2: 글자 없는 위치
        c = th["colors"]
        got = {"interactive_border": border_px, "focus_ring": focus_px, "selection_border": sel_border_px, "selection_bg": sel_bg_px}
        match = {k: got[k] == c[k] for k in got}
        res["pixels"][tid] = {"got": got, "expected": {k: c[k] for k in got}, "match": match}
        ok &= all(match.values())
        w.grab().save(str(C.ARTIFACTS / "ui" / f"t17r2_{tid}.png"))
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
    C.record("T17_R2", "PASS" if ok else "FAIL", {**res, "command": "pytest tests/step0/test_t17_r2_theme_contrast.py",
                                                  "sample_position": {"selection_bg": "항목 사각형 오른쪽 끝 - 4픽셀, 세로 중앙(T17-R1: 왼쪽 + 3픽셀)"},
                                                  "note": "offscreen 렌더. 실제 Windows DPI·사람의 식별성은 미검증. T17-R1 기록은 보존"})
    assert ok, res
