"""앱을 띄워 재생·내보내기·프리즈·저장을 겹쳐 놓고 창을 닫는다. 별도 프로세스에서 돈다. 인자: 작업 폴더, 닫기까지의 시간(ms)."""
import json
import os
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]


def main(work: Path, delay_ms: int) -> int:
    from PySide6.QtWidgets import QMessageBox

    from sonaria.audio.render import RenderSettings
    from sonaria.commands.edits import AddClip, AddNotes, AddTrack, AssignInstrument
    from sonaria.core.paths import AppPaths
    from sonaria.model.entities import Clip, Instrument, Note, Track
    from sonaria.ui.app import build, finish

    # 닫기 직전에 프리즈가 끝나 문서가 바뀌면 저장할지 묻는다. 버린다고 답한다
    QMessageBox.question = QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Discard)
    app, ctx, w = build([sys.argv[0]], AppPaths.resolve(False, work / "data"))
    w.show()

    def wait(ok, sec=20):
        end = time.monotonic() + sec
        while not ok():
            app.processEvents()
            assert time.monotonic() < end
            time.sleep(0.002)

    wait(lambda: w.audio.active)
    h = w.create_project(work, "바쁜 곡").history
    for t in "abcd":
        h.execute(AddTrack(Track(id=t, name=t)))
        h.execute(AssignInstrument(t, Instrument(id=f"i{t}", name="펄스", engine="testpulse")))
        h.execute(AddClip(Clip(id=f"c{t}", track_id=t, name="", start_tick=0, length_tick=960 * 400)))
        h.execute(AddNotes([Note(id=f"{t}{k}", clip_id=f"c{t}", pitch=60, start_tick=960 * k, length_tick=300, velocity=90) for k in range(400)]))
    w.save()
    wait(lambda: not w._saving)
    state, root = w.session.doc.state_hash(), w.session.root
    w.audio.play_pause()
    w.audio.export_audio()
    w.audio.render_dialog.start_requested.emit(RenderSettings(path=work / "out.wav", stems=True))
    w.mixing.freeze("a")
    w.save()
    end = time.monotonic() + delay_ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.001)
    t0 = time.monotonic()
    closed = w.close()
    wait(lambda: not w.isVisible(), 30)
    code = finish(ctx, 0)
    print(json.dumps({"state": state, "root": str(root), "closed": closed, "seconds": round(time.monotonic() - t0, 2)}), flush=True)
    return code


if __name__ == "__main__":
    try:
        rc = main(Path(sys.argv[1]), int(sys.argv[2]))
    except BaseException:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(70)            # 준비하다 실패하면 도는 엔진을 기다리지 않는다
    sys.exit(rc)
