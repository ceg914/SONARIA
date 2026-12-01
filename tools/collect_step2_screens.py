#!/usr/bin/env python3
"""STEP 2 실행 화면(S2-11i): 테마 3종에서 재생 중 메인 창(트랜스포트·재생 헤드·믹서 미터), 가상 건반,
오디오 환경 설정, 렌더 대화 상자. 가상 장치(null)로 실제 엔진을 돌리며 찍는다(소리는 나지 않음).

  QT_QPA_PLATFORM=offscreen python tools/collect_step2_screens.py docs/step2_evidence/ui
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("SONARIA_AUDIO_DEVICE", "null")


def _process(app, seconds: float):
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


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "docs" / "step2_evidence" / "ui")
    out.mkdir(parents=True, exist_ok=True)
    from sonaria.core.paths import AppPaths
    from sonaria.ui.app import build

    paths = AppPaths.resolve(False, tempfile.mkdtemp(prefix="sonaria-shots2-"))
    app, ctx, win = build([sys.argv[0]], paths)
    win.resize(1600, 1000)
    win.show()
    _wait(app, lambda: ctx.engine is None or ctx.engine.status.error_key != "engine.status.loading", 15)
    _wait(app, lambda: win.audio.active, 10)
    s = win.create_sample(Path(tempfile.mkdtemp(prefix="sonaria-shots2-p-")))
    _wait(app, lambda: bool(win.audio.last_sync), 30)
    doc = s.doc
    harp = doc.track_order[0]
    clip = doc.clips_in_track(harp)[0].id
    win.timeline.canvas.sel_track = harp
    win._on_track_selected(harp)
    win.timeline.canvas.sel_clip = clip
    win._open_clip(clip)
    win.docks["mixer"].raise_()
    win.actions_["transport.metronome"].setChecked(True)
    win.audio.play_pause()
    _process(app, 3.0)
    saved = []
    for tid in ("eclipse_cathedral", "lunar_cathedral", "obsidian_crown"):
        win.set_theme(tid)
        _process(app, 0.6)
        p = out / f"playing_{tid}.png"
        win.grab().save(str(p))
        saved.append(p.name)
    win.set_theme("eclipse_cathedral")
    win.docks["keyboard"].raise_()
    win.keyboard.keys.down = {60, 64, 67}
    win.keyboard.keys.update()
    _process(app, 0.4)
    p = out / "keyboard_eclipse_cathedral.png"
    win.grab().save(str(p))
    saved.append(p.name)
    win.keyboard.keys.down = set()
    win.audio.stop()
    _process(app, 0.3)
    win.audio.show_settings()
    _process(app, 0.6)
    dlg = win.audio.settings_dialog
    if dlg is not None:
        p = out / "audio_settings_eclipse_cathedral.png"
        dlg.grab().save(str(p))
        saved.append(p.name)
        dlg.reject()
    win.audio.export_audio()
    _process(app, 0.3)
    rd = win.audio.render_dialog
    if rd is not None:
        rd.path.setText(str(Path(tempfile.mkdtemp(prefix="sonaria-shots2-r-")) / "달빛 숲의 테마.wav"))
        rd.stems.setChecked(True)
        rd._start()
        _wait(app, lambda: not rd.running, 120)
        _process(app, 0.3)
        p = out / "render_done_eclipse_cathedral.png"
        rd.grab().save(str(p))
        saved.append(p.name)
        rd.reject()
    st = win.audio.service.stats()
    win.session.history.mark_saved()
    win.close()
    ctx.shutdown()
    print(json.dumps({"saved": saved, "device": (st.get("device") or {}).get("device_name"),
                      "callbacks": (st.get("device") or {}).get("callbacks"),
                      "note_ons": st["engine"]["note_ons_sent"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
