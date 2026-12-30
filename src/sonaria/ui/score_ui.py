"""악보 창과 MusicXML 가져오기·내보내기. 파일 작업은 작업 관리자 스레드에서, 문서 변경은 GUI 스레드에서 명령으로 한다."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSpinBox, QToolButton,
                               QVBoxLayout)

from ..commands.edits import AddNotes, DeleteNotes, MoveNotes
from ..commands.notation import SetNotation
from ..core.errors import SonariaError
from ..core.strings import tr
from ..interchange.musicxml import MAX_XML, ImportScore, export_losses, make_scores, read_musicxml, save_musicxml, score_tracks
from ..model.entities import Note, TrackNotation, new_id
from ..notation.score import has_pickup, measure, track_score
from .midi_ui import MidiDialog
from .score_canvas import ScoreCanvas, has_font

CLEFS = ("auto", "treble", "bass", "alto", "tenor", "grand")
SYNC_NOTES = 1500                   # 음이 이보다 많은 트랙은 작업 스레드에서 계산한다(TD-96)
LENGTHS = (3840, 1920, 960, 480, 240, 120, 320)


class ScoreDialog(QDialog):
    def __init__(self, c: "ScoreController", parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("score.title"))
        self.resize(940, 560)
        self._filling = False
        v = QVBoxLayout(self)
        h = QHBoxLayout()
        self.track = self._combo(h, "score.track")
        self.clef = self._combo(h, "score.clef", [(tr(f"score.clef.{x}"), x) for x in CLEFS])
        h.addWidget(lb := QLabel(tr("score.transpose")))
        self.transpose = QSpinBox(minimum=-36, maximum=36, suffix=tr("score.semitones"))
        self.transpose.setKeyboardTracking(False)
        self.transpose.setToolTip(tr("score.transpose.tip"))
        self.transpose.setAccessibleName(tr("score.transpose"))
        lb.setBuddy(self.transpose)
        h.addWidget(self.transpose)
        self.pickup = QCheckBox(tr("score.pickup"))
        self.pickup.setToolTip(tr("score.pickup.tip"))
        h.addWidget(self.pickup)
        h.addStretch(1)
        v.addLayout(h)
        h = QHBoxLayout()
        self.insert = QToolButton(text=tr("score.insert"), checkable=True)
        h.addWidget(self.insert)
        self.length = self._combo(h, "score.length", [(tr(f"score.length.{x}"), x) for x in LENGTHS])
        self.length.setCurrentIndex(LENGTHS.index(480))
        h.addStretch(1)
        self.imp, self.exp = QPushButton(tr("score.import"), autoDefault=False), QPushButton(tr("score.export"), autoDefault=False)
        h.addWidget(self.imp)
        h.addWidget(self.exp)
        v.addLayout(h)
        self.canvas = ScoreCanvas(c.w.ctx.palette)
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setWidget(self.canvas)
        v.addWidget(self.scroll, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.insert.toggled.connect(lambda on: setattr(self.canvas, "inserting", on))
        self.length.currentIndexChanged.connect(lambda _i: setattr(self.canvas, "step", self.length.currentData()))
        self.track.currentIndexChanged.connect(lambda _i: self._filling or c.refresh())
        self.clef.currentIndexChanged.connect(lambda _i: self._filling or c.set_track())
        self.transpose.valueChanged.connect(lambda _v: self._filling or c.set_track())
        self.pickup.toggled.connect(lambda on: self._filling or c.set_pickup(on))
        self.canvas.insert_requested.connect(c.insert)
        self.canvas.key_edit.connect(c.edit)
        self.canvas.selection_changed.connect(c.show_status)
        self.imp.clicked.connect(c.import_dialog)
        self.exp.clicked.connect(c.export_dialog)

    def _combo(self, h, key: str, items=()) -> QComboBox:
        w = QComboBox()
        for text, data in items:
            w.addItem(text, data)
        w.setAccessibleName(tr(key))
        lb = QLabel(tr(key))
        lb.setBuddy(w)
        h.addWidget(lb)
        h.addWidget(w)
        return w

    def fill(self, tracks, current, st: TrackNotation, pickup: bool, can_pickup: bool) -> None:
        self._filling = True
        try:
            self.track.clear()
            for tid, name in tracks:
                self.track.addItem(name, tid)
            self.track.setCurrentIndex(max(0, self.track.findData(current)) if tracks else -1)
            self.clef.setCurrentIndex(CLEFS.index(st.clef))
            self.transpose.setValue(st.transpose)
            self.pickup.setChecked(pickup)
            self.pickup.setEnabled(can_pickup)
            for w in (self.clef, self.transpose, self.insert, self.exp):
                w.setEnabled(bool(tracks))
        finally:
            self._filling = False


class ScoreController(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.w = window
        self.dlg: ScoreDialog | None = None
        self.score = None
        self._shown = None          # 화면에 있는 악보의 트랙
        self._job = None            # 계산 중인 작업
        self._timer = QTimer(self, singleShot=True, interval=100)
        self._timer.timeout.connect(self.refresh)

    @property
    def doc(self):
        return self.w.session.doc if self.w.session is not None else None

    # ------------------------------------------------------------ 창
    def show(self) -> ScoreDialog | None:
        if self.doc is None:
            return None
        if self.dlg is None:
            self.dlg = ScoreDialog(self, self.w)
        self.refresh(self.w.timeline.canvas.sel_track)
        self.dlg.show()
        self.dlg.raise_()
        return self.dlg

    def on_session(self) -> None:
        self._drop_job()
        self.score = self._shown = None
        if self.dlg is not None:
            self.dlg.canvas.set_score(None)
            self.dlg.canvas.selection.clear()
            self.dlg.hide()

    def on_doc_changed(self) -> None:
        if self.dlg is not None and self.dlg.isVisible():
            self._timer.start()

    def _tracks(self) -> list[str]:
        d = self.doc
        with_clip = {c.track_id for c in d.clips.values() if c.asset_id is None}
        return [t for t in d.track_order if t in with_clip and d.tracks[t].kind not in ("audio", "group", "return")]

    def refresh(self, track: str | None = None) -> None:
        d = self.doc
        if self.dlg is None or d is None:
            return
        self.dlg.canvas.pal = self.w.ctx.palette
        ids = self._tracks()
        now = track if track in ids else self.dlg.track.currentData()
        now = now if now in ids else (ids[0] if ids else None)
        n = d.extensions.notation
        st = next((t for t in n.tracks if t.track_id == now), TrackNotation(track_id=now or "-"))
        m = d.timing.meter
        on = d.extensions.model_copy(update={"notation": n.model_copy(update={"pickup": True})})
        can = has_pickup(_View(d.timing, on))
        self.dlg.fill([(t, d.tracks[t].name) for t in ids], now, st, n.pickup and can, can)
        snap = d.snapshot()
        end = max((c.start_tick + c.length_tick for c in d.clips.values() if c.track_id == now), default=0)
        show = {0: (m[1].numerator, m[1].denominator)} if has_pickup(snap) else {}
        self._drop_job()
        if now and sum(len(d.notes_by_clip.get(c, ())) for c in d.clips_by_track.get(now, ())) > SYNC_NOTES:
            if now != self._shown:          # 다른 트랙의 악보를 새 이름 아래에 두지 않는다
                self._show(now, None, {}, None)

            def work(token, progress):
                s = track_score(snap, now, end, token.check)
                return s, measure(s, token.check)

            def done(h):
                if self._job is h:
                    self._job = None
                    if h.state == "done":
                        self._show(now, h.result[0], show, h.result[1])
                    else:
                        self.show_status()
            self._job = self.w.ctx.tasks.submit("task.score_layout", work, on_done=done)
            self.show_status()
            return
        score = track_score(snap, now, end) if now else None
        self._show(now, score, show, measure(score) if score else None)

    def _show(self, track, score, meters, measured) -> None:
        self._shown, self.score = track, score
        self.dlg.canvas.set_score(score, meters, measured)
        self.show_status()

    def _drop_job(self) -> None:
        if self._job is not None:
            self._job.token.cancel()
            self._job = None

    def show_status(self) -> None:
        s, k = self.score, len(self.dlg.canvas.selection)
        text = [] if has_font() else [tr("score.no_font")]
        if self._job is not None:
            text.append(tr("score.busy"))
        if s is not None and s.moved:
            text.append(tr("score.status.moved", count=s.moved))
        if s is not None and s.cut:
            text.append(tr("score.loss.cut", count=s.cut))
        if k:
            text.append(tr("score.status.selected", count=k))
        self.dlg.status.setText(" ".join(text) or tr("score.hint"))

    # ------------------------------------------------------------ 편집
    def set_track(self) -> None:
        if (tid := self.dlg.track.currentData()) is not None:
            self.w.run_command(SetNotation(track=TrackNotation(track_id=tid, transpose=self.dlg.transpose.value(), clef=self.dlg.clef.currentData())))
            self.refresh()

    def set_pickup(self, on: bool) -> None:
        self.w.run_command(SetNotation(pickup=on))
        self.refresh()

    def insert(self, tick: int, written: int) -> None:
        """누른 자리의 클립에 음을 넣는다. 클립이 없는 자리에는 넣지 않는다."""
        tid, d, n = self.dlg.track.currentData(), self.doc, self.dlg.canvas.step
        if self.score is None:
            return
        c = next((c for c in d.clips.values() if c.track_id == tid and c.asset_id is None and c.start_tick <= tick < c.start_tick + c.length_tick), None)
        pitch = written + self.score.transpose
        if c is None or not 0 <= pitch <= 127:
            self.dlg.status.setText(tr("score.no_clip" if c is None else "score.no_pitch"))
            return
        note = Note(id=new_id(), clip_id=c.id, pitch=pitch, start_tick=tick - c.start_tick, length_tick=min(n, c.start_tick + c.length_tick - tick), velocity=90)
        if self.w.run_command(AddNotes([note])):
            self.dlg.canvas.selection = {note.id}
            self.refresh()

    def edit(self, what: str, value: int) -> None:
        ids = [n for n in self.dlg.canvas.selection if n in self.doc.notes]
        if not ids:
            return
        self.w.run_command(DeleteNotes(ids) if what == "delete" else MoveNotes(ids, delta_pitch=value))
        self.refresh()

    # ------------------------------------------------------------ 가져오기
    def import_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.w, tr("score.import.title"), self.w._default_dir(), tr("score.filter.open"))
        if path:
            self.import_file(Path(path))

    def import_file(self, path: Path) -> None:
        s = self.w.session

        def work(token, progress):
            with open(path, "rb") as f:
                return read_musicxml(f.read(MAX_XML + 1))

        def done(h):
            if not self._failed(tr("score.import.title"), h) and self.w.session is s and s is not None:
                self._confirm(path, *h.result)
        self.w.ctx.tasks.submit("task.score_import", work, on_done=done)

    def _failed(self, title: str, h) -> bool:
        if h.state == "done":
            return False
        e = h.exception
        if e is not None:
            QMessageBox.warning(self.w, title, e.message if isinstance(e, SonariaError) else tr("error.score.failed", reason=type(e).__name__))
        return True

    def _confirm(self, path: Path, imp, notation) -> None:
        doc = self.w.session.doc
        d = MidiDialog(tr("score.import.title"), tr("score.import.summary", file=path.name, tracks=len(imp.tracks), notes=imp.note_count),
                       {"timing": (tr("midi.import.timing"), not doc.notes)}, tr("midi.import.losses"), imp.warnings, self.w)
        if d.exec() != QDialog.Accepted or self.w.session is None:
            return
        cmd = ImportScore(imp, notation, use_timing=d.value("timing"), timing=doc.timing)
        if self.w.run_command(cmd):
            self.w.timeline.canvas.sel_track = cmd.tracks[0].id
            self.w._on_track_selected(cmd.tracks[0].id)
            self.w.statusBar().showMessage(tr("midi.import.done", tracks=len(cmd.tracks), notes=len(cmd.notes)), 8000)
            if self.dlg is not None and self.dlg.isVisible():
                self.refresh(cmd.tracks[0].id)

    # ------------------------------------------------------------ 내보내기
    def export_dialog(self) -> None:
        """잃는 것을 먼저 보이고 저장할 자리를 묻는다."""
        s = self.w.session
        if s is None:
            return
        snap = s.doc.snapshot()

        def done(h):
            if self._failed(tr("score.export.title"), h) or self.w.session is not s:
                return
            d = MidiDialog(tr("score.export.title"), tr("score.export.summary", tracks=len(score_tracks(snap))), {}, tr("score.export.losses"), h.result, self.w)
            if d.exec() != QDialog.Accepted:
                return
            name = "".join(ch for ch in snap.info.name if ch not in '\\/:*?"<>|') or "score"
            path, _ = QFileDialog.getSaveFileName(self.w, tr("score.export.title"), str(Path(self.w._default_dir()) / f"{name}.musicxml"), tr("score.filter.save"))
            if path:
                self.export_file(Path(path), snap)
        self.w.ctx.tasks.submit("task.score_export", lambda token, progress: export_losses(snap, make_scores(snap)), on_done=done)

    def export_file(self, path: Path, snap) -> None:
        if path.suffix.lower() not in (".musicxml", ".mxl", ".xml"):
            path = path.with_name(path.name + ".musicxml")
            if path.exists():               # 확장자를 붙인 이름은 파일 대화 상자가 덮어쓰기를 묻지 않았다
                self.w.statusBar().showMessage(tr("error.midi.exists", file=path.name), 8000)
                return

        def done(h):
            if not self._failed(tr("score.export.title"), h):
                self.w.statusBar().showMessage(tr("score.export.done", file=path.name), 8000)
        self.w.ctx.tasks.submit("task.score_export", lambda token, progress: save_musicxml(path, snap), on_done=done)


class _View:
    def __init__(self, timing, extensions):
        self.timing, self.extensions = timing, extensions
