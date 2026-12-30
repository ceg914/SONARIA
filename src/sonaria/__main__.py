"""실행 진입점.

  python -m sonaria                      일반 모드(사용자 데이터: %APPDATA%\\SONARIA 또는 ~/.local/share/sonaria)
  python -m sonaria --dev                개발 모드(저장소 .sonaria-dev/, 자세한 로그, 콘솔 출력)
  python -m sonaria --project <경로>     시작하면서 프로젝트 열기
  python -m sonaria --version
  python -m sonaria --smoke-test         창 생성 → 예제 프로젝트 저장·다시 열기 → 종료(시험 S1-12)
  python -m sonaria --self-test <폴더>   소리 내기, 저장·복원, 내보내기 점검(설치본 확인용)
  python -m sonaria --screenshots <디렉터리>   기본 테마 3종 실행 화면 저장
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from . import __version__


def _parse(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="sonaria", description="SONARIA")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--dev", action="store_true")
    ap.add_argument("--data-dir")
    ap.add_argument("--project")
    ap.add_argument("--smoke-test", action="store_true")
    ap.add_argument("--screenshots")
    ap.add_argument("--self-test", metavar="DIR")
    return ap.parse_args(argv)


def _process(app, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def _wait(app, cond, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def smoke_test(paths) -> int:
    from .ui.app import build, finish

    t0 = time.monotonic()
    work = Path(tempfile.mkdtemp(prefix="sonaria-smoke-"))
    app, ctx, win = build([sys.argv[0]], paths)
    win.show()
    s = win.create_sample(work)
    assert s is not None
    h1 = s.doc.state_hash()
    root = s.root
    win.save()
    ok_save = _wait(app, lambda: not win._saving, 20)
    win.close_project()
    win.open_project(str(root))
    ok_open = _wait(app, lambda: win.session is not None and not win._loading, 20)
    same = ok_open and win.session.doc.state_hash() == h1
    engine_ok = _wait(app, lambda: ctx.engine is not None and ctx.engine.status.error_key != "engine.status.loading", 10)
    result = {"save": ok_save, "open": ok_open, "same_state": same, "engine_available": bool(engine_ok and ctx.engine.status.available),
              "elapsed_s": round(time.monotonic() - t0, 2), "project": str(root)}
    win.close()
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return finish(ctx, 0 if (ok_save and ok_open and same) else 1)


def screenshots(paths, out_dir: str) -> int:
    from .ui.app import build, finish

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="sonaria-shots-"))
    app, ctx, win = build([sys.argv[0]], paths)
    win.resize(1600, 960)
    win.show()
    _wait(app, lambda: ctx.engine is None or ctx.engine.status.error_key != "engine.status.loading", 10)
    win.set_theme("eclipse_cathedral")
    win.start.set_recent(ctx.settings.data.recent_projects)
    _process(app, 0.3)
    win.grab().save(str(out / "start_eclipse_cathedral.png"))
    s = win.create_sample(work)
    doc = s.doc
    flute = doc.track_order[1]
    clip = doc.clips_in_track(flute)[0].id
    win.timeline.canvas.sel_track = flute
    win._on_track_selected(flute)
    win.timeline.canvas.sel_clip = clip
    win._open_clip(clip)
    first = sorted(doc.notes_in_clip(clip), key=lambda n: n.start_tick)[1]
    win.piano.canvas.selected = {first.id}
    win._on_notes_selected([first.id])
    saved = []
    for tid in ("eclipse_cathedral", "lunar_cathedral", "obsidian_crown"):
        win.set_theme(tid)
        _process(app, 0.3)
        p = out / f"main_{tid}.png"
        win.grab().save(str(p))
        saved.append(str(p))
    win.set_theme("eclipse_cathedral")
    win.session.history.mark_saved()
    win.close()
    print(json.dumps({"saved": saved, "fonts": {"ui": ctx.fonts.ui_family, "missing": ctx.fonts.missing}}, ensure_ascii=False), flush=True)
    return finish(ctx, 0)


def main(argv: list[str] | None = None) -> int:
    if getattr(sys, "frozen", False):           # 묶은 실행 파일은 PYTHONUTF8을 따르지 않아, 출력을 파이프로 받으면 한글에서 멈춘다
        for f in (sys.stdout, sys.stderr):
            if f is not None and not f.isatty():
                f.reconfigure(encoding="utf-8", errors="backslashreplace")
    a = _parse(sys.argv[1:] if argv is None else argv)
    if a.version:
        print(f"SONARIA {__version__}")
        return 0
    from .core.paths import AppPaths

    dev = a.dev or os.environ.get("SONARIA_DEV") == "1"
    if a.smoke_test or a.screenshots or a.self_test:
        data_dir = a.data_dir or tempfile.mkdtemp(prefix="sonaria-data-")
        paths = AppPaths.resolve(dev, data_dir)
        if a.self_test:
            from .self_test import run

            return run(paths, Path(a.self_test))
        return smoke_test(paths) if a.smoke_test else screenshots(paths, a.screenshots)
    paths = AppPaths.resolve(dev, a.data_dir)
    from .ui.app import run

    return run(sys.argv[:1], paths, a.project)


if __name__ == "__main__":
    sys.exit(main())
