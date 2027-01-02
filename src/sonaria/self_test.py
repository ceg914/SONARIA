"""설치본 자체 점검: 엔진으로 소리를 만들고, 저장·복원·내보내기를 한다. 결과를 JSON 한 줄로 낸다(STEP 12)."""
from __future__ import annotations

import json
import math
import os
import sys
import time
import traceback
from pathlib import Path


def _instruments(work: Path) -> list[tuple[str, str]]:
    """(엔진, 파일). 작은 사인파로 SFZ, SF2, SF3를 만든다. SF3는 묶음에 든 FluidSynth와 libsndfile을 함께 확인한다."""
    import numpy as np
    import soundfile as sf

    from .testtone import make_sf2, make_sf3

    d = work / "음원"
    d.mkdir(exist_ok=True)
    t = np.arange(48000) / 48000
    sf.write(d / "sine.wav", (0.4 * np.sin(2 * math.pi * 440 * t)).astype("float32"), 48000, subtype="PCM_16")
    (d / "sine.sfz").write_text("<region> sample=sine.wav key=69 lokey=0 hikey=127 loop_mode=loop_continuous loop_start=0 loop_end=47999\n", encoding="utf-8")
    make_sf2(d / "sine.sf2")
    make_sf3(d / "sine.sf3")
    return [("testpulse", ""), ("sfizz", str(d / "sine.sfz")), ("fluidsynth", str(d / "sine.sf2")), ("fluidsynth", str(d / "sine.sf3"))]


def run(paths, work: Path) -> int:
    try:
        return _run(paths, work)
    except Exception as e:  # noqa: BLE001 - 이유를 남기고 끝낸다. 도는 엔진 스레드를 기다리면 프로세스가 끝나지 않는다
        traceback.print_exc()
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False), flush=True)
        os._exit(1)


def _run(paths, work: Path) -> int:
    from PySide6.QtGui import QFontDatabase

    from .audio.render import RenderSettings, render_project
    from .commands.edits import AddClip, AddNotes, AddTrack, AssignInstrument
    from .interchange.musicxml import read_musicxml, save_musicxml
    from .model.entities import Clip, Instrument, Note, Track
    from .storage.session import ProjectSession
    from .ui.app import build, finish

    work.mkdir(parents=True, exist_ok=True)
    app, ctx, win = build([sys.argv[0]], paths)
    win.show()
    got: dict = {"platform": app.platformName(), "resources": str(paths.resources)}
    ok: dict[str, bool] = {}
    end = time.monotonic() + 30
    while not (ctx.engine is not None and win.audio.active) and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    mod = win.audio.module
    ok["engine"] = mod is not None
    got["engine"] = {"path": ctx.engine.status.path, "backends": ctx.engine.status.backends, "error": ctx.engine.status.error_detail} if ctx.engine else None
    fam = set(QFontDatabase.families())
    ok["fonts"] = {"Pretendard", "Bravura"} <= fam
    ok["licenses"] = any((paths.resources.parent / "licenses").glob("**/*")) if getattr(sys, "frozen", False) else True

    s = win.create_project(work, "자체 점검")
    kinds = _instruments(work)
    for i, (eng, path) in enumerate(kinds):
        s.history.execute(AddTrack(Track(id=f"t{i}", name=Path(path).name or eng)))
        s.history.execute(AssignInstrument(f"t{i}", Instrument(id=f"i{i}", name=eng, engine=eng, source_kind="file", source=path)))
        s.history.execute(AddClip(Clip(id=f"c{i}", track_id=f"t{i}", name="", start_tick=0, length_tick=3840)))
        s.history.execute(AddNotes([Note(id=f"n{i}{k}", clip_id=f"c{i}", pitch=60 + k, start_tick=960 * k, length_tick=900, velocity=100) for k in range(4)]))
    s.save()
    state, root = s.doc.state_hash(), s.root
    snap = s.doc.snapshot()
    if mod is not None:
        import numpy as np
        import soundfile as sf

        r = render_project(mod, snap, root, RenderSettings(path=work / "내보내기.wav", stems=True))
        got["render"] = {"status": r.status, "error": r.error_key, "problems": [str(p) for p in r.problems], "files": len(r.files)}
        peaks = [round(float(np.abs(sf.read(f)[0]).max()), 4) for f in r.files]
        got["render"]["peaks"] = peaks
        ok["render"] = r.status == "done" and len(r.files) >= len(kinds) and min(peaks) > 0.001
    else:
        ok["render"] = False
    save_musicxml(work / "악보.musicxml", snap)
    ok["musicxml"] = read_musicxml((work / "악보.musicxml").read_bytes())[0].note_count == 4 * len(kinds)
    win.close_project()
    again = ProjectSession.open(root)
    ok["restore"] = again.session.doc.state_hash() == state and not again.report.skipped
    again.session.close()
    win.close()
    print(json.dumps({"ok": all(ok.values()), "checks": ok, **got}, ensure_ascii=False), flush=True)
    return finish(ctx, 0 if all(ok.values()) else 1)
