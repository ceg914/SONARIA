"""T17: 테마 3종 색상 일치·재시작 없는 전환·사용자 테마/fallback. T18: 한국어 UI 표시."""
import json
import os
import re
from pathlib import Path

import pytest

import step0_common as C
import theme_poc as T

# MASTER_SPEC 10장 표(정답)
SPEC = {
    "lunar_cathedral": ["#101116", "#1C1E26", "#30333F", "#A5B4CF", "#C6C4D2", "#EBEDF4"],
    "obsidian_crown": ["#101010", "#1B1B1D", "#303034", "#D0B47A", "#888994", "#E7E5E0"],
    "eclipse_cathedral": ["#101116", "#1C1E26", "#30333F", "#A5B4CF", "#D0B47A", "#EBEDF4"],
}
ROLES = ["background", "panel", "border_selection", "accent_primary", "accent_secondary", "text_primary"]
COMMON = {"success": "#88B59B", "warning": "#D6A66C", "error": "#CC727B", "info": "#8DA9CC", "ai_suggestion": "#B29AD6"}
TRACKS = {"keys": "#CDC7BA", "strings": "#C5A477", "woodwinds": "#8EAF9F", "brass": "#C9AD67", "music_box": "#9DADD0",
          "percussion": "#BB8580", "choir": "#AC9AC9", "synth": "#80AEBE", "ambience": "#89909F", "source_audio": "#A4A8B2"}


@pytest.fixture(scope="module")
def qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    return app


def pixel(win, widget, x, y):
    img = widget.grab().toImage()
    return img.pixelColor(x, y).name().upper()


def test_t17_themes(qt, tmp_path):
    res = {"token_match": {}, "contrast": {}, "switch": {}}
    ok = True
    for tid, vals in SPEC.items():
        th = T.load_builtin(tid)
        got = [th["colors"][r] for r in ROLES]
        m = got == vals and all(th["colors"][k] == v for k, v in COMMON.items()) and th["track_colors"] == TRACKS
        res["token_match"][tid] = m
        ok &= m
        res["contrast"][tid] = T.contrast_report(th)
    res["default_is_eclipse"] = T.load_builtin("eclipse_cathedral")["is_default"] and not any(
        T.load_builtin(t)["is_default"] for t in ("lunar_cathedral", "obsidian_crown"))
    ok &= res["default_is_eclipse"]

    # 재시작 없는 전환: 같은 창에서 QSS만 바꾸고 패널 픽셀 색이 토큰과 같은지 확인
    fonts = T.register_fonts()
    win = T.make_window(T.load_builtin("eclipse_cathedral"), fonts)
    win.show()
    shots = C.ARTIFACTS / "ui"
    shots.mkdir(parents=True, exist_ok=True)
    for tid in ("eclipse_cathedral", "obsidian_crown", "lunar_cathedral", "eclipse_cathedral"):
        th = T.load_builtin(tid)
        T.apply_theme(qt, win, th, fonts)
        qt.processEvents()
        bg = pixel(win, win.centralWidget(), 3, 3)
        panel = pixel(win, win._top, win._top.width() // 2, 3)
        roll = pixel(win, win._roll, 3, 3)
        res["switch"][tid] = {"background_px": bg, "panel_px": panel, "roll_px": roll,
                              "ok": bg == th["colors"]["background"] and roll == th["colors"]["panel"]}
        ok &= res["switch"][tid]["ok"]
        win.grab().save(str(shots / f"theme_{tid}.png"))

    # 사용자 테마: 잘못된 토큰 fallback, 알 수 없는 토큰 무시, 파일 손상 시 기본 테마
    user = {"id": "my_theme", "name": "나의 테마",
            "colors": {"background": "#000000", "panel": "not-a-color", "accent_primary": "#12345", "unknown_token": "#FFFFFF"}}
    p = tmp_path / "user_theme.json"
    p.write_text(json.dumps(user, ensure_ascii=False), encoding="utf-8")
    th, warns = T.load_theme(p)
    fb = {"background": th["colors"]["background"], "panel": th["colors"]["panel"], "accent_primary": th["colors"]["accent_primary"],
          "warnings": warns}
    ok &= th["colors"]["background"] == "#000000" and th["colors"]["panel"] == "#1C1E26" and th["colors"]["accent_primary"] == "#A5B4CF"
    broken = tmp_path / "broken.json"
    broken.write_text("{ 이건 JSON이 아님", encoding="utf-8")
    th2, w2 = T.load_theme(broken)
    ok &= th2["id"] == "eclipse_cathedral" and bool(w2)
    # 내보내기 → 다시 가져오기 동일
    exp = tmp_path / "export.json"
    exp.write_text(json.dumps(th, ensure_ascii=False), encoding="utf-8")
    th3, w3 = T.load_theme(exp)
    roundtrip = th3["colors"] == th["colors"]
    ok &= roundtrip
    T.apply_theme(qt, win, th, fonts)
    qt.processEvents()
    res["user_theme"] = {"fallback": fb, "broken_file": {"used": th2["id"], "warnings": w2}, "export_import_equal": roundtrip,
                         "applied_background_px": pixel(win, win.centralWidget(), 3, 3)}
    win.close()
    failing_contrast = {tid: [f"{r['fg']}/{r['bg']} {r['ratio']}:1 < {r['target']}" for r in rows if not r["meets"]]
                        for tid, rows in res["contrast"].items()}
    C.record("T17", "PASS" if ok else "FAIL", {**res, "contrast_below_target": failing_contrast,
                                               "screenshots": sorted(str(x) for x in shots.glob("theme_*.png")),
                                               "note": "대비 미달 항목은 실패 조건이 아니라 측정 결과로 기록(디자인 결정 필요)",
                                               "command": "pytest tests/step0/test_t17_t18_theme_ui.py"})
    assert ok, res


def test_t18_korean_ui(qt):
    S = T.load_strings()
    fonts = T.register_fonts()
    hangul = re.compile(r"[가-힣]")
    # UI 문자열: 모든 값에 한글 포함(고유명 BPM/MIDI 등 병기 허용), 영어 전용 문자열 없음
    english_only = [k for k, v in S.items() if not hangul.search(v)]
    repo = Path(__file__).resolve().parents[2]
    strings_dirs = sorted(p.name for p in (repo / "resources" / "strings").iterdir())
    no_other_locale = strings_dirs == ["ko"]
    win = T.make_window(T.load_builtin("eclipse_cathedral"), fonts)
    T.apply_theme(qt, win, T.load_builtin("eclipse_cathedral"), fonts)
    win.show()
    qt.processEvents()
    title_ok = hangul.search(win.windowTitle()) is not None
    # 사용자 텍스트 입력 왕복
    txt = "모티프: 은빛 강의 노래 — 오카리나, 6/8"
    win._edit.setText(txt)
    edit_ok = win._edit.text() == txt
    shots = C.ARTIFACTS / "ui"
    win.grab().save(str(shots / "korean_ui.png"))
    # DPI 후보: 1.5배 배율 렌더 크기 확인
    dpr = win.devicePixelRatioF()
    win.close()
    hangul_glyphs = all(fonts["hangul_supported"].values())
    ok = not english_only and no_other_locale and title_ok and edit_ok and hangul_glyphs
    C.record("T18", "PASS" if ok else "FAIL", {
        "string_count": len(S), "english_only_keys": english_only, "strings_locales": strings_dirs,
        "fonts": fonts, "window_title": win.windowTitle(), "user_text_roundtrip": edit_ok,
        "device_pixel_ratio": dpr, "screenshot": str(shots / "korean_ui.png"),
        "limits": "헤드리스 offscreen 렌더. 실제 Windows DPI 배율(125/150/200%)과 사람의 가독성 확인은 미검증",
        "command": "pytest tests/step0/test_t17_t18_theme_ui.py"})
    assert ok
