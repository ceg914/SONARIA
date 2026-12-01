"""GUI 시험(offscreen): S1-08 응답성, S1-09 테마, S1-10 한국어, S1-11 엔진 연결, S1-12 진입점, S1-13 설정·단축키·도킹, S1-14 미구현 표시."""
from __future__ import annotations

import ast
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from .s1util import ROOT, record, wait_until

pytestmark = pytest.mark.gui


# ---------------------------------------------------------------- 도구
class GapMeter:
    """10 ms 타이머가 실제로 몇 ms 간격으로 불렸는지 기록한다(이벤트 루프 응답성)."""

    def __init__(self):
        from PySide6.QtCore import QTimer

        self.t = QTimer()
        self.t.setInterval(10)
        self.stamps: list[float] = []
        self.t.timeout.connect(lambda: self.stamps.append(time.perf_counter()))

    def start(self):
        self.stamps.clear()
        self.t.start()

    def stop(self) -> dict:
        self.t.stop()
        gaps = [(b - a) * 1000 for a, b in zip(self.stamps, self.stamps[1:])]
        if not gaps:
            return {"samples": 0, "p95_ms": None, "max_ms": None}
        gaps.sort()
        return {"samples": len(gaps), "p95_ms": round(gaps[int(0.95 * (len(gaps) - 1))], 1), "max_ms": round(gaps[-1], 1),
                "median_ms": round(statistics.median(gaps), 1)}


def _close_enough(c1, c2, tol=2) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(c1, c2))


def _rgb(qcolor):
    return (qcolor.red(), qcolor.green(), qcolor.blue())


def _hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


# ---------------------------------------------------------------- S1-08
MIN_WINDOW_S = 0.3  # 작업이 타이머 간격보다 빨리 끝나도 표본이 남도록 측정 창을 최소 300 ms로 잡는다


def _min_window(qapp, t0: float) -> None:
    while time.perf_counter() - t0 < MIN_WINDOW_S:
        qapp.processEvents()
        time.sleep(0.005)


def test_s1_08_responsiveness(qapp, make_window, tmp_path):
    from sonaria.model.factory import large_project
    from sonaria.storage.session import ProjectSession

    ctx, win = make_window(start_engine=True)
    win.show()
    s = ProjectSession.create(tmp_path, "대형", doc=large_project(100_000))
    s.close()
    win.open_project(str(s.root))
    assert wait_until(qapp, lambda: win.session is not None and not win._loading, 60)
    from sonaria.commands.edits import MoveNotes

    win.run_command(MoveNotes([next(iter(win.session.doc.notes))], 0, 1))
    res = {}
    m = GapMeter()
    all_stamps: dict[str, list[float]] = {}

    def measure(name, start_op, done, rounds):
        gaps, durations = [], []
        for _ in range(rounds):
            m.start()
            t0 = time.perf_counter()
            start_op()
            assert wait_until(qapp, done, 120)
            durations.append(round(time.perf_counter() - t0, 3))
            _min_window(qapp, t0)
            m.t.stop()
            gaps += [(b - a) * 1000 for a, b in zip(m.stamps, m.stamps[1:])]
        gaps.sort()
        res[name] = {"rounds": rounds, "durations_s": durations, "samples": len(gaps),
                     "p95_ms": round(gaps[int(0.95 * (len(gaps) - 1))], 1) if gaps else None,
                     "max_ms": round(gaps[-1], 1) if gaps else None,
                     "median_ms": round(statistics.median(gaps), 1) if gaps else None}

    ids = list(win.session.doc.notes)
    counter = [0]

    def do_save():
        counter[0] += 1
        nid = ids[counter[0]]
        win.run_command(MoveNotes([nid], 0, 1 if win.session.doc.notes[nid].pitch < 120 else -1))
        win.save()

    # (1) 백그라운드 저장 5회
    measure("save_100k", do_save, lambda: not win._saving, 5)
    # (2) 백그라운드 열기 3회
    root = str(win.session.root)

    def do_open():
        win.close_project()
        win.open_project(root)

    measure("open_100k", do_open, lambda: win.session is not None and not win._loading, 3)
    # (3) 엔진 브리지 스레드의 10초 오프라인 렌더 3회
    assert wait_until(qapp, lambda: ctx.engine.status.error_key != "engine.status.loading", 15)
    if ctx.engine.status.available:
        got = []
        ctx.engine.result.connect(lambda k, r: got.append((k, r)))
        rounds = 3
        gaps, durations = [], []
        for n in range(rounds):
            m.start()
            t0 = time.perf_counter()
            ctx.engine.render_test(10.0)
            assert wait_until(qapp, lambda: sum(1 for k, _ in got if k == "render_test") >= n + 1, 120)
            durations.append(round(time.perf_counter() - t0, 3))
            _min_window(qapp, t0)
            m.t.stop()
            gaps += [(b - a) * 1000 for a, b in zip(m.stamps, m.stamps[1:])]
        gaps.sort()
        res["engine_render_10s"] = {"rounds": rounds, "durations_s": durations, "samples": len(gaps),
                                    "p95_ms": round(gaps[int(0.95 * (len(gaps) - 1))], 1) if gaps else None,
                                    "max_ms": round(gaps[-1], 1) if gaps else None,
                                    "render": [r for k, r in got if k == "render_test"][-1]}
    else:
        res["engine_render_10s"] = "BLOCKED: 엔진 없음"
    checks = {k: (v["p95_ms"] is not None and v["p95_ms"] <= 30 and v["max_ms"] <= 250) for k, v in res.items() if isinstance(v, dict)}
    blocked = any(isinstance(v, str) for v in res.values())
    ok = all(checks.values())
    record("S1-08", ("PASS" if ok else "FAIL") if not blocked else ("BLOCKED" if ok else "FAIL"),
           {"measurements": res, "criterion": "각 작업 동안 10 ms 타이머 간격 p95 ≤ 30 ms, 최대 ≤ 250 ms"})
    assert ok, res


# ---------------------------------------------------------------- S1-09
def test_s1_09a_builtin_contrast(qapp, app_paths):
    from sonaria.themes.manager import ThemeManager
    from sonaria.themes.tokens import BUILTIN_IDS, contrast_problems

    tm = ThemeManager(app_paths.resources / "themes", app_paths.user_themes)
    res = {tid: contrast_problems(tm.get(tid)) for tid in BUILTIN_IDS}
    ok = all(not v for v in res.values())
    record("S1-09a", "PASS" if ok else "FAIL", {"problems": res})
    assert ok


def test_s1_09b_theme_switch_pixels(qapp, make_window, tmp_path):
    from PySide6.QtWidgets import QApplication

    ctx, win = make_window()
    win.resize(1280, 800)
    win.show()
    win.create_sample(tmp_path)
    qapp.processEvents()
    res = {}
    for tid in ("eclipse_cathedral", "lunar_cathedral", "obsidian_crown", "eclipse_cathedral"):
        win.set_theme(tid)
        qapp.processEvents()
        c = ctx.themes.get(tid)["colors"]
        tl = win.timeline.canvas
        img = tl.grab().toImage()
        panel = _rgb(img.pixelColor(img.width() - 5, img.height() - 5))
        win.bpm.setFocus()  # 초점을 템포 상자로 옮긴 뒤, 초점 없는 버튼의 경계와 템포 상자의 포커스 링을 본다
        qapp.processEvents()
        btn = win.start.btn_open
        assert not btn.hasFocus()
        b_img = btn.grab().toImage()
        border_unfocused = _rgb(b_img.pixelColor(0, b_img.height() // 2))
        sp = win.bpm.grab().toImage()
        ring = _rgb(sp.pixelColor(0, sp.height() // 2))
        res[tid] = {"panel": _close_enough(panel, _hex_rgb(c["panel"])),
                    "button_border": _close_enough(border_unfocused, _hex_rgb(c["interactive_border"])),
                    "focus_ring": _close_enough(ring, _hex_rgb(c["focus_ring"])) if win.bpm.hasFocus() else "no_focus"}
    before = len(QApplication.topLevelWidgets())
    for i in range(50):
        win.set_theme(("lunar_cathedral", "obsidian_crown", "eclipse_cathedral")[i % 3])
        qapp.processEvents()
    after = len(QApplication.topLevelWidgets())
    res["toplevel_widgets_stable"] = before == after
    ok = all(all(x is True for x in v.values()) if isinstance(v, dict) else v for v in res.values())
    record("S1-09b", "PASS" if ok else "FAIL", res)
    assert ok, res


def test_s1_09c_user_themes(qapp, app_paths, tmp_path):
    from sonaria.themes.manager import ThemeError, ThemeManager

    tm = ThemeManager(app_paths.resources / "themes", app_paths.user_themes)
    res = {}
    t = tm.create_from("lunar_cathedral", "my-theme", "나의 테마")
    tm.set_color("my-theme", "colors", "accent_primary", "#11AA22")
    tm2 = ThemeManager(app_paths.resources / "themes", app_paths.user_themes)
    res["save_reload"] = tm2.get("my-theme")["colors"]["accent_primary"] == "#11AA22"
    out = tmp_path / "exp.json"
    tm2.export_file("my-theme", out)
    imp, warns = tm2.import_file(out)
    res["export_import_tokens_equal"] = imp["colors"] == tm2.get("my-theme")["colors"] and imp["id"] != "my-theme"
    bad = tmp_path / "bad"
    bad.mkdir()
    cases = {}
    (bad / "json.json").write_text("{ 깨짐", encoding="utf-8")
    (bad / "color.json").write_text(json.dumps({"id": "c1", "name": "색", "colors": {"panel": "red"}}), encoding="utf-8")
    (bad / "unknown.json").write_text(json.dumps({"id": "c2", "name": "u", "colors": {"glow": "#FFFFFF"}}), encoding="utf-8")
    (bad / "big.json").write_text(json.dumps({"id": "c3", "pad": "x" * 300_000}), encoding="utf-8")
    (bad / "path.json").write_text(json.dumps({"id": "../../evil", "name": "e"}), encoding="utf-8")
    (bad / "contrast.json").write_text(json.dumps({"id": "c4", "name": "낮은 대비", "colors": {"focus_ring": "#1D1F27"}}),
                                       encoding="utf-8")
    for name in ("json", "color", "unknown", "big", "path", "contrast"):
        try:
            th, w = tm2.import_file(bad / f"{name}.json")
            codes = [k for k, _ in w]
            cases[name] = {"imported": True, "id": th["id"], "warnings": sorted(set(codes))}
            if name == "contrast":
                cases[name]["color_kept"] = th["colors"]["focus_ring"] == "#1D1F27"
        except ThemeError as e:
            cases[name] = {"imported": False, "error": e.code}
    files_ok = all("/" not in p.name and ".." not in p.name for p in app_paths.user_themes.iterdir())
    res["invalid_cases"] = cases
    expect = (not cases["json"]["imported"] and cases["json"]["error"] == "theme.error.bad_json"
              and "theme.warning.bad_color" in cases["color"]["warnings"]
              and "theme.warning.unknown_token" in cases["unknown"]["warnings"]
              and not cases["big"]["imported"] and cases["big"]["error"] == "theme.error.too_large"
              and cases["path"]["id"].startswith("user_theme") and "theme.warning.bad_id" in cases["path"]["warnings"]
              and "theme.warning.contrast" in cases["contrast"]["warnings"] and cases["contrast"]["color_kept"])
    res["files_inside_user_dir"] = files_ok
    ok = res["save_reload"] and res["export_import_tokens_equal"] and expect and files_ok
    record("S1-09c", "PASS" if ok else "FAIL", res)
    assert ok, res


def test_s1_09d_keyboard_focus(qapp, make_window, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QAbstractScrollArea, QWidget

    ctx, win = make_window()
    win.resize(1400, 860)
    win.show()
    win.activateWindow()
    win.create_sample(tmp_path)
    qapp.processEvents()
    ring = _hex_rgb(ctx.themes.get(ctx.settings.data.theme_id)["colors"]["focus_ring"])

    def candidates():
        out = []
        for w in win.findChildren(QWidget):
            # focusProxy가 있는 위젯(예: 스핀 상자 안의 편집 칸)은 바깥 컨트롤이 초점을 받으므로 따로 세지 않는다
            if (w.isVisible() and w.isEnabled() and (w.focusPolicy() & Qt.TabFocus) == Qt.TabFocus and w.window() is win
                    and w.focusProxy() is None and not (w.parent() is not None and w.parent().focusProxy() is None
                                                         and w.objectName() == "qt_spinbox_lineedit")):
                out.append(w)
        return out

    cands = candidates()
    win.timeline.canvas.setFocus()
    qapp.processEvents()
    seen, order = set(), []
    for _ in range(len(cands) * 3 + 10):
        fw = qapp.focusWidget()
        if fw is not None and id(fw) not in seen:
            seen.add(id(fw))
            order.append(fw)
        win.focusNextChild()
        qapp.processEvents()
    missed = [f"{type(w).__name__}:{w.objectName() or w.accessibleName()}" for w in cands if id(w) not in seen]
    no_ring = []
    for w in order:
        w.setFocus()
        qapp.processEvents()
        img = w.grab().toImage()
        found = False
        step = max(1, min(img.width(), img.height()) // 40)
        for x in range(0, img.width(), step):
            for y in (0, 1, img.height() // 2, img.height() - 2, img.height() - 1):
                if 0 <= y < img.height() and _close_enough(_rgb(img.pixelColor(x, y)), ring, 3):
                    found = True
                    break
            if found:
                break
        if not found:
            for y in range(0, img.height(), step):
                if _close_enough(_rgb(img.pixelColor(0, y)), ring, 3) or _close_enough(_rgb(img.pixelColor(1, y)), ring, 3):
                    found = True
                    break
        if not found:
            no_ring.append(f"{type(w).__name__}:{w.objectName() or w.accessibleName()}")
    ok = not missed and not no_ring
    record("S1-09d", "PASS" if ok else "FAIL", {"focusable_controls": len(cands), "reached": len(order), "missed": missed,
                                                "without_focus_ring": no_ring})
    assert ok, {"missed": missed, "no_ring": no_ring}


# ---------------------------------------------------------------- S1-10
HANGUL = re.compile(r"[가-힣]")
ALLOWED = ["SONARIA", "Eclipse Cathedral", "Lunar Cathedral", "Obsidian Crown", "BPM", "MIDI", "SF2", "SF3", "SFZ", "AI",
           "dB", "dBFS", "ms", "Hz", "tick", "STEP", "LUFS"]
NOTE = re.compile(r"\b[A-G](#|b)?-?\d?\b")


def _violates(text: str) -> bool:
    t = text.replace("&", "")
    if not t.strip() or HANGUL.search(t):
        return False
    for w in ALLOWED:
        t = t.replace(w, " ")
    t = NOTE.sub(" ", t)
    return bool(re.search(r"[A-Za-z]", t))


def _collect_texts(root) -> list[tuple[str, str]]:
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import (QAbstractButton, QComboBox, QDockWidget, QGroupBox, QLabel, QLineEdit, QListWidget,
                                   QMenu, QTableWidget, QWidget)

    out = []
    for w in [root] + root.findChildren(QWidget):
        if w.toolTip():
            out.append(("tooltip", w.toolTip()))
        if isinstance(w, QLabel):
            out.append(("label", w.text()))
        elif isinstance(w, QAbstractButton):
            out.append(("button", w.text()))
        elif isinstance(w, QDockWidget):
            out.append(("dock", w.windowTitle()))
        elif isinstance(w, QGroupBox):
            out.append(("group", w.title()))
        elif isinstance(w, QLineEdit):
            out.append(("placeholder", w.placeholderText()))
        elif isinstance(w, QComboBox):
            out += [("combo", w.itemText(i)) for i in range(w.count())]
        elif isinstance(w, QListWidget):
            out += [("list", w.item(i).text()) for i in range(w.count())]
        elif isinstance(w, QTableWidget):
            out += [("header", w.horizontalHeaderItem(i).text()) for i in range(w.columnCount()) if w.horizontalHeaderItem(i)]
            out += [("cell", w.item(r, 0).text()) for r in range(w.rowCount()) if w.item(r, 0)]
    for a in root.findChildren(QAction):
        out.append(("action", a.text()))
        if a.toolTip() and a.toolTip() != a.text().replace("&", ""):
            out.append(("action_tooltip", a.toolTip()))
    if root.windowTitle():
        out.append(("title", root.windowTitle()))
    return out


def test_s1_10a_korean_ui(qapp, make_window, tmp_path):
    from sonaria.ui.dialogs.editors import ShortcutsDialog, ThemeEditorDialog
    from sonaria.ui.dialogs.simple import (HistoryDialog, NewProjectDialog, SettingsDialog, TasksDialog, TextDialog,
                                           about_text)

    ctx, win = make_window(start_engine=True)
    win.show()
    wait_until(qapp, lambda: ctx.engine.status.error_key != "engine.status.loading", 10)
    texts = [("start", t) for t in _collect_texts(win)]
    win.create_sample(tmp_path)
    qapp.processEvents()
    texts += [("main", t) for t in _collect_texts(win)]
    dialogs = {"new": NewProjectDialog(str(tmp_path), win), "settings": SettingsDialog(ctx.settings.data, win),
               "shortcuts": ShortcutsDialog(ctx.shortcuts, win), "theme": ThemeEditorDialog(ctx.themes, "eclipse_cathedral", win),
               "tasks": TasksDialog(ctx.tasks, win), "history": HistoryDialog(win.session.history.entries, win),
               "about": TextDialog("정보", about_text(ctx.fonts), win)}
    for name, dlg in dialogs.items():
        texts += [(name, t) for t in _collect_texts(dlg)]
        dlg.deleteLater()
    from PySide6.QtWidgets import QMessageBox

    mb = QMessageBox(QMessageBox.Question, "확인", "저장할까요?", QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel
                     | QMessageBox.Yes | QMessageBox.No | QMessageBox.Ok, win)
    texts += [("qt_standard_buttons", ("button", b.text())) for b in mb.buttons()]
    mb.deleteLater()
    viol = sorted({(where, kind, txt) for where, (kind, txt) in texts if _violates(txt)})
    # 정보 대화 상자 본문의 라이선스 목록(제품·라이선스 고유 이름)은 줄 단위로 따로 검사
    ok = not viol
    record("S1-10a", "PASS" if ok else "FAIL", {"texts_checked": len(texts), "violations": [list(v) for v in viol][:50]})
    assert ok, viol[:20]


def _hangul_literals(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstrings.add(id(first.value))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            if HANGUL.search(node.value):
                out.append((node.lineno, node.value[:40]))
    return out


def test_s1_10b_strings_central(qapp):
    from sonaria.core import strings

    ui = ROOT / "src" / "sonaria" / "ui"
    lits = {str(p.relative_to(ROOT)): _hangul_literals(p) for p in ui.rglob("*.py")}
    lits = {k: v for k, v in lits.items() if v}
    keys = strings.all_keys()
    used = set()
    pat = re.compile(r"""(?<![A-Za-z0-9_])tr\(\s*["']([a-z0-9_.]+)["']""")
    for p in (ROOT / "src" / "sonaria").rglob("*.py"):
        used |= set(pat.findall(p.read_text(encoding="utf-8")))
    # 동적 키(f-문자열·코드 값)와 명령·동작 라벨 키
    from sonaria.model.timebase import MODES
    from sonaria.themes.tokens import COLOR_TOKENS, TRACK_TOKENS
    from sonaria.ui.actions import ACTIONS

    used |= {a.label_key for a in ACTIONS}
    used |= {f"track.kind.{k}" for k in ("instrument", "audio", "group", "return", "master")}
    used |= {f"track.category.{k}" for k in TRACK_TOKENS}
    used |= {f"theme.token.{k}" for k in COLOR_TOKENS + TRACK_TOKENS}
    used |= {f"key.mode.{m}" for m in MODES}
    used |= {f"history.action.{a}" for a in ("do", "undo", "redo")}
    used |= {f"tasks.state.{s}" for s in ("queued", "running", "done", "cancelled", "failed")}
    used |= {f"resource.kind.{k}" for k in ("instrument", "asset")}
    used |= {f"resource.reason.{r}" for r in ("missing", "hash_mismatch", "size_mismatch", "outside_project")}
    used |= {f"panel.{k}" for k in ("library", "inspector", "ai")}
    code_keys = set()
    kp = re.compile(r"""["']((?:error|cmd|theme)\.[a-z0-9_.]+)["']""")
    for p in (ROOT / "src" / "sonaria").rglob("*.py"):
        code_keys |= set(kp.findall(p.read_text(encoding="utf-8")))
    used |= code_keys
    missing = sorted(k for k in used if k not in keys)
    ok = not lits and not missing
    record("S1-10b", "PASS" if ok else "FAIL", {"hangul_literals_in_ui": lits, "missing_keys": missing, "keys_used": len(used),
                                                "keys_defined": len(keys)})
    assert ok, {"lits": lits, "missing": missing}


# ---------------------------------------------------------------- S1-11
def test_s1_11a_engine_status(qapp, make_window):
    ctx, win = make_window(start_engine=True)
    assert wait_until(qapp, lambda: ctx.engine.status.error_key != "engine.status.loading", 15)
    st = ctx.engine.status
    present = {"available": st.available, "label": win.lbl_engine.text(), "backends": st.backends,
               "actions_enabled": win.actions_["tools.engine_test"].isEnabled()}
    script = (
        "import os,sys,json,tempfile;sys.path.insert(0,%r);os.environ['QT_QPA_PLATFORM']='offscreen';"
        "from sonaria.core.paths import AppPaths;from sonaria.ui.app import build;import time;"
        "p=AppPaths.resolve(False,tempfile.mkdtemp());app,ctx,win=build([sys.argv[0]],p);"
        "end=time.time()+15\n"
        "while time.time()<end and ctx.engine.status.error_key=='engine.status.loading': app.processEvents(); time.sleep(0.01)\n"
        "print(json.dumps({'available':ctx.engine.status.available,'error':ctx.engine.status.error_key,"
        "'label':win.lbl_engine.text(),'engine_action':win.actions_['tools.engine_test'].isEnabled(),'window':win.isWindow()},ensure_ascii=False));"
        "ctx.shutdown()" % str(ROOT / "src"))
    env = dict(os.environ, SONARIA_BUILD=str(ROOT / "no-such-build-dir"))
    p = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=120, env=env)
    absent = json.loads([ln for ln in p.stdout.splitlines() if ln.startswith("{")][-1])
    ok_present = present["available"] and "연결됨" in present["label"] and present["actions_enabled"]
    ok_absent = (not absent["available"]) and absent["error"] == "engine.error.not_found" and "없음" in absent["label"] \
        and not absent["engine_action"]
    record("S1-11a", "PASS" if (ok_present and ok_absent) else "FAIL", {"with_engine": present, "without_engine": absent})
    assert ok_present and ok_absent


def test_s1_11b_thread_separation(qapp, make_window):
    ctx, win = make_window(start_engine=True)
    assert wait_until(qapp, lambda: ctx.engine.status.error_key != "engine.status.loading", 15)
    if not ctx.engine.status.available:
        record("S1-11b", "BLOCKED", {"reason": "엔진 없음"})
        pytest.skip("엔진 없음")
    main_id = threading.get_ident()
    delivered = []
    ctx.engine.result.connect(lambda k, r: delivered.append((k, r, threading.get_ident())))
    ctx.engine.render_test(1.0)
    from sonaria.model.timebase import TempoPoint

    ctx.engine.time_check([TempoPoint(tick=0, bpm=96.0), TempoPoint(tick=7680, bpm=88.0)], 48000, [0, 960, 7680, 9000])
    assert wait_until(qapp, lambda: len(delivered) >= 2, 30)
    calls = list(ctx.engine.worker.call_threads)
    res = {"engine_calls": len(calls), "calls_on_gui_thread": sum(1 for t in calls if t == main_id),
           "bridge_thread_distinct": all(t != main_id for t in calls),
           "results_delivered_on_gui_thread": all(t == main_id for _, _, t in delivered),
           "render_peak": next((r["peak"] for k, r, _ in delivered if k == "render_test"), None),
           "timecheck": next((r["samples"] for k, r, _ in delivered if k == "time_check"), None)}
    ok = res["calls_on_gui_thread"] == 0 and res["bridge_thread_distinct"] and res["results_delivered_on_gui_thread"] \
        and (res["render_peak"] or 0) > 0
    record("S1-11b", "PASS" if ok else "FAIL", res)
    assert ok, res


# ---------------------------------------------------------------- S1-12
def test_s1_12_entry_point(tmp_path):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), QT_QPA_PLATFORM="offscreen")
    v = subprocess.run([sys.executable, "-m", "sonaria", "--version"], capture_output=True, text=True, env=env, timeout=60)
    t0 = time.monotonic()
    s = subprocess.run([sys.executable, "-m", "sonaria", "--smoke-test", "--data-dir", str(tmp_path / "d")],
                       capture_output=True, text=True, env=env, timeout=120)
    elapsed = time.monotonic() - t0
    line = [ln for ln in s.stdout.splitlines() if ln.startswith("{")]
    res = {"version_output": v.stdout.strip(), "version_rc": v.returncode, "smoke_rc": s.returncode, "elapsed_s": round(elapsed, 1),
           "smoke": json.loads(line[-1]) if line else s.stderr[-500:]}
    ok = v.returncode == 0 and v.stdout.startswith("SONARIA ") and s.returncode == 0 and elapsed <= 30
    record("S1-12", "PASS" if ok else "FAIL", res)
    assert ok, res


# ---------------------------------------------------------------- S1-13
def test_s1_13_settings_shortcuts_docking(qapp, make_window, app_paths):
    from PySide6.QtCore import Qt

    from sonaria.core.settings import SettingsManager
    from sonaria.core.shortcuts import ShortcutManager
    from sonaria.ui.actions import shortcut_actions
    from sonaria.ui.dialogs.editors import ShortcutsDialog

    res = {}
    # 손상 설정
    app_paths.ensure()
    app_paths.settings_file.write_text("{ 손상", encoding="utf-8")
    sm = SettingsManager(app_paths.settings_file)
    backups = list(app_paths.data.glob("settings.json.corrupt-*"))
    res["corrupt_settings"] = {"warning": sm.warnings == ["settings.warning.corrupt"], "backup_kept": len(backups) == 1,
                               "defaults": sm.data.autosave_interval_s == 60}
    sm.save()
    # 단축키 충돌
    mgr = ShortcutManager(shortcut_actions())
    try:
        mgr.set("file.save", "Ctrl+O")
        res["conflict_rejected"] = False
    except ValueError:
        res["conflict_rejected"] = mgr.get("file.save") == "Ctrl+S"
    dlg = ShortcutsDialog(mgr)
    from PySide6.QtGui import QKeySequence

    dlg.edits["track.add"].setKeySequence(QKeySequence("Ctrl+S"))
    dlg._apply()
    res["dialog_conflict_blocks"] = dlg.result() == 0 and "Ctrl+S" in dlg.message.text() and mgr.get("track.add") == "Ctrl+T"
    dlg.edits["track.add"].setKeySequence(QKeySequence("Ctrl+Alt+T"))
    dlg._apply()
    res["dialog_valid_applies"] = mgr.get("track.add") == "Ctrl+Alt+T"
    # 도킹 배치 복원
    ctx, win = make_window()
    win.resize(760, 620)  # offscreen 가상 화면(800×800) 안에 들어가는 크기. Qt는 복원한 창을 화면 안에 맞춘다
    win.show()
    qapp.processEvents()
    win.addDockWidget(Qt.RightDockWidgetArea, win.docks["library"])
    win.docks["ai"].hide()
    win.split.setSizes([200, 600])
    qapp.processEvents()
    win.close()
    qapp.processEvents()
    ctx2, win2 = make_window()
    win2.show()
    qapp.processEvents()
    res["dock_restore"] = {"library_right": win2.dockWidgetArea(win2.docks["library"]) == Qt.RightDockWidgetArea,
                           "ai_hidden": not win2.docks["ai"].isVisible(), "size": (win2.width(), win2.height()) == (760, 620)}
    flat = []
    for v in res.values():
        flat += list(v.values()) if isinstance(v, dict) else [v]
    ok = all(flat)
    record("S1-13", "PASS" if ok else "FAIL", res)
    assert ok, res


# ---------------------------------------------------------------- S1-14
def test_s1_14_planned_marked(qapp, make_window, tmp_path):
    from PySide6.QtCore import SIGNAL
    from PySide6.QtWidgets import QPushButton

    from sonaria.ui.actions import ACTIONS

    ctx, win = make_window(start_engine=True)
    wait_until(qapp, lambda: ctx.engine.status.error_key != "engine.status.loading", 10)
    win.create_sample(tmp_path)
    win.timeline.canvas.sel_track = win.session.doc.track_order[0]
    win._on_track_selected(win.session.doc.track_order[0])
    planned_ids = {a.id for a in ACTIONS if a.planned_step}
    bad = []
    for aid, a in win.actions_.items():
        if aid in planned_ids:
            if a.isEnabled() or "예정" not in a.text() or "개발 예정" not in a.toolTip():
                bad.append(("planned_not_marked", aid))
        else:
            n = a.receivers(SIGNAL("triggered(bool)")) + a.receivers(SIGNAL("triggered()"))
            if a.isEnabled() and n == 0:
                bad.append(("enabled_without_handler", aid))
    buttons = [b for b in win.findChildren(QPushButton) if b.toolTip() and "개발 예정" in b.toolTip()]
    for b in buttons:
        if b.isEnabled():
            bad.append(("planned_button_enabled", b.text()))
    for b in win.findChildren(QPushButton):
        if b.isEnabled() and b.receivers(SIGNAL("clicked(bool)")) + b.receivers(SIGNAL("clicked()")) == 0:
            bad.append(("button_without_handler", b.text()))
    ok = not bad
    record("S1-14", "PASS" if ok else "FAIL", {"planned_actions": sorted(planned_ids), "planned_buttons": len(buttons),
                                               "problems": bad})
    assert ok, bad
