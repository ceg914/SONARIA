"""참고 음원 불러오기와 분석의 진행. 무거운 일은 작업 관리자 스레드에서, 문서 변경은 GUI 스레드에서 명령으로 한다."""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..analysis import engine, poly
from ..analysis.result import ALGORITHM, AnalysisResult
from ..commands.analysis import EDIT_KEYS, ApplyOptions, ImportAudio, PutAnalysis, RemoveAnalysis, build_apply, clean_edits
from ..commands.base import CompositeCommand
from ..core.errors import SonariaError
from ..core.strings import tr
from ..interchange.analysis_json import read_exchange, write_exchange
from ..model.entities import AnalysisItem, Asset, new_id
from .dialogs.analysis import AnalysisDialog, read_peaks
from .midi_ui import losses_text


def copy_source(path: Path, root: Path, check=lambda: None) -> tuple[Asset, float]:
    """원본은 읽기만 하고 프로젝트의 assets/에 복사한다. 같은 내용이 이미 있으면 다시 쓰지 않는다."""
    import soundfile as sf

    try:
        with sf.SoundFile(str(path)) as f:
            seconds = f.frames / f.samplerate
    except (sf.LibsndfileError, RuntimeError) as e:
        raise SonariaError("error.analysis.decode") from e
    if seconds <= 0:
        raise SonariaError("error.analysis.decode")
    d = root / "assets"
    d.mkdir(exist_ok=True)
    tmp = d / f".import.{os.getpid()}.{new_id()[:8]}.part"
    try:
        with open(path, "rb") as src, open(tmp, "wb") as dst:
            while b := src.read(1 << 20):
                check()
                dst.write(b)
            dst.flush()
            os.fsync(dst.fileno())
        sha = engine.file_sha256(tmp, check)                  # 복사한 것의 해시라 읽는 중에 원본이 바뀌어도 어긋나지 않는다
        out = d / f"{sha[:24]}{path.suffix.lower()[:8]}"
        if not out.exists() or engine.file_sha256(out, check) != sha:
            os.replace(tmp, out)
        return Asset(id=new_id(), path=f"assets/{out.name}", kind="audio", sha256=sha, size=out.stat().st_size), seconds
    finally:
        tmp.unlink(missing_ok=True)


class AnalysisController:
    def __init__(self, window):
        self.w = window
        self.dialog: AnalysisDialog | None = None
        self.task = None

    @property
    def doc(self):
        return self.w.session.doc if self.w.session else None

    @property
    def dir(self) -> Path:
        return self.w.session.root / "analysis"

    def items(self, asset_id: str | None) -> list[AnalysisItem]:
        return [a for a in self.doc.extensions.analysis if a.kind == "reference" and a.asset_id == asset_id] if self.doc else []

    def item(self, item_id) -> AnalysisItem | None:
        return next((a for a in self.doc.extensions.analysis if a.id == item_id), None) if self.doc else None

    def result(self, item: AnalysisItem) -> AnalysisResult | None:
        return engine.load_result(self.dir, item.params.get("cache", ""))

    def state(self, item: AnalysisItem) -> str:
        """ok / old(분석기가 바뀜) / source(음원이 없거나 바뀜) / gone(결과 파일이 없음)"""
        if not engine.cache_file(self.dir, item.params.get("cache", "")).is_file():
            return "gone"
        if item.asset_id is None:
            return "ok"
        a = self.doc.assets.get(item.asset_id)
        try:
            if a is None or (self.w.session.root / a.path).stat().st_size != a.size:
                return "source"
        except OSError:
            return "source"
        return "ok" if item.params.get("algorithm", "").split("+")[0] == ALGORITHM else "old"

    # ------------------------------------------------------------ 화면
    def show(self) -> None:
        if self.w.session is None:
            return
        if self.dialog is None:
            self.dialog = AnalysisDialog(self, self.w)
        c = self.doc.clips.get(self.w.sel_clip) if self.w.sel_clip else None
        self.dialog.refresh(asset_id=c.asset_id if c else None)
        self.dialog.show()
        self.dialog.raise_()

    def on_session(self) -> None:
        self.cancel()
        if self.dialog is not None:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None

    def on_doc_changed(self) -> None:
        if self.dialog is not None and self.dialog.isVisible():
            self.dialog.refresh()

    def waveform(self, path: Path, put) -> None:
        d = self.dialog
        self.w.ctx.tasks.submit("task.waveform", lambda tok, prog: read_peaks(path, tok.check),
                                on_done=lambda h: put(h.result) if h.state == "done" and self.dialog is d else None)

    def _failed(self, h) -> bool:
        if h.state == "done":
            return False
        e = h.exception
        if e is not None:
            QMessageBox.warning(self.dialog or self.w, tr("analysis.title"), e.message if isinstance(e, SonariaError) else tr("error.analysis.failed", reason=type(e).__name__))
        return True

    # ------------------------------------------------------------ 음원
    def import_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.w, tr("analysis.import"), self.w._default_dir(), tr("analysis.audio_filter"))
        if path:
            self.import_audio(Path(path))

    def import_audio(self, path: Path) -> None:
        s = self.w.session
        if s is None:
            return

        def done(h):
            if self._failed(h) or self.w.session is not s:
                return
            asset, seconds = h.result
            same = next((a for a in s.doc.assets.values() if a.sha256 == asset.sha256), None)
            cmd = ImportAudio(same or asset, path.stem, seconds)
            if self.w.run_command(cmd) and self.dialog is not None:
                self.dialog.refresh(asset_id=cmd.asset.id)
        self.w.ctx.tasks.submit("task.audio_import", lambda tok, prog: copy_source(path, s.root, tok.check), on_done=done)

    # ------------------------------------------------------------ 분석
    def analyze(self, asset_id: str, start_s: float, end_s: float | None, melody: str) -> None:
        s = self.w.session
        a = s.doc.assets.get(asset_id) if s else None
        if a is None or (self.task is not None and self.task.active):
            return
        name = next((c.name for c in s.doc.clips.values() if c.asset_id == asset_id and c.name), Path(a.path).name)
        python = self.w.ctx.settings.data.analysis_python

        def work(tok, prog):
            rt = poly.probe(python, tok.check) if melody == "poly" else None
            req = engine.Request(s.root / a.path, a.sha256, name, start_s, end_s, melody, rt)
            r, cached = engine.run(req, s.root / "analysis", tok.check, lambda v: prog(v, ""))
            return req, r, cached

        def done(h):
            if self.task is h:
                self.task = None
            if self.dialog is not None:
                self.dialog.set_running(None)
            if self._failed(h) or self.w.session is not s:
                return
            req, r, cached = h.result
            key = req.cache_key()
            it = next((x for x in self.items(asset_id) if x.params.get("cache") == key), None)
            if it is None:
                it = AnalysisItem(id=new_id(), asset_id=asset_id, kind="reference", created_at=time.time(), result_path=f"analysis/{key}.json",
                                  params={"cache": key, "algorithm": req.algorithm, "start": f"{r.start_s:.3f}", "end": f"{r.end_s:.3f}", "melody": melody})
                if not self.w.run_command(PutAnalysis(it)):
                    return
            if self.dialog is not None:
                self.dialog.refresh(asset_id=asset_id, item_id=it.id)
            self.w.statusBar().showMessage(tr("analysis.cached" if cached else "analysis.done"), 8000)
        self.task = self.w.ctx.tasks.submit("task.analysis", work, on_done=done)
        if self.dialog is not None and self.task is not None:
            self.dialog.set_running(self.task)

    def cancel(self) -> None:
        if self.task is not None:
            self.task.token.cancel()

    # ------------------------------------------------------------ 고치기·적용
    def with_edits(self, item: AnalysisItem, edits: dict[str, str]) -> AnalysisItem:
        p = {k: v for k, v in item.params.items() if k not in EDIT_KEYS}
        return item.model_copy(update={"params": {**p, **clean_edits(edits)}})

    def save_edits(self, item: AnalysisItem, edits: dict[str, str]) -> None:
        new = self.with_edits(item, edits)
        if new != item:
            self.w.run_command(PutAnalysis(new))

    def plan(self, item: AnalysisItem, edits: dict[str, str], o: ApplyOptions):
        r = self.result(item)
        if r is None:
            return None, [("error.analysis.gone", {})]
        return build_apply(self.doc, item, r, edits, o, track_name=tr("analysis.melody_track"), instrument_name=tr("midi.instrument_name", program=1))

    def apply(self, item: AnalysisItem, edits: dict[str, str], o: ApplyOptions) -> bool:
        cmd, _ = self.plan(item, edits, o)
        if cmd is None:
            return False
        new = self.with_edits(item, edits)
        if new != item:
            cmd = CompositeCommand([PutAnalysis(new), *cmd.children], cmd.label_key)
        ok = self.w.run_command(cmd)
        if ok:
            self.w.statusBar().showMessage(tr("analysis.applied"), 8000)
        return ok

    def remove(self, item: AnalysisItem) -> None:
        self.w.run_command(RemoveAnalysis(item.id))

    def clear_cache(self) -> int:
        """지금 문서와 되돌리기 이력이 쓰지 않는 결과만 지운다."""
        h = self.w.session.history
        if h.next_undo_label() or h.next_redo_label():
            return -1
        return engine.prune(self.dir, {a.params.get("cache", "") for a in self.doc.extensions.analysis})

    # ------------------------------------------------------------ 교환 파일
    def export_file(self, item: AnalysisItem, path: Path) -> None:
        r = self.result(item)
        if r is None:
            return
        self.w.ctx.tasks.submit("task.analysis_export", lambda tok, prog: write_exchange(path, r, {k: v for k, v in item.params.items() if k in EDIT_KEYS}),
                                on_done=lambda h: self._failed(h) or self.w.statusBar().showMessage(tr("analysis.exported", file=path.name), 8000))

    def import_file(self, path: Path) -> None:
        s = self.w.session

        def work(tok, prog):
            r, losses = read_exchange(path)
            edits, r = clean_edits(r.edits), r.model_copy(update={"edits": {}})
            import hashlib
            key = hashlib.sha256(b"import" + r.model_dump_json().encode()).hexdigest()
            engine.save_result(s.root / "analysis", key, r)
            return r, key, edits, losses

        def done(h):
            if self._failed(h) or self.w.session is not s:
                return
            r, key, edits, losses = h.result
            a = next((a.id for a in s.doc.assets.values() if a.sha256 == r.source_sha256), None)   # 같은 음원이 있으면 그 음원의 결과로 붙인다
            it = AnalysisItem(id=new_id(), asset_id=a, kind="reference", created_at=time.time(), result_path=f"analysis/{key}.json",
                              params={"cache": key, "algorithm": r.algorithm, "start": f"{r.start_s:.3f}", "end": f"{r.end_s:.3f}", "melody": r.melody.method, "imported": "1", **edits})
            if self.w.run_command(PutAnalysis(it)):
                if self.dialog is not None:
                    self.dialog.refresh(asset_id=a, item_id=it.id, force=True)
                if losses:
                    QMessageBox.information(self.dialog or self.w, tr("analysis.title"), tr("analysis.import_losses") + "\n" + losses_text(losses))
        self.w.ctx.tasks.submit("task.analysis_import", work, on_done=done)
