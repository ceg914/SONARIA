"""MIDI 가져오기·내보내기 화면. 파일 읽기와 쓰기는 작업 관리자 스레드에서, 문서 변경은 GUI 스레드에서 한다."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QLabel, QMessageBox, QPlainTextEdit, QVBoxLayout

from ..core.errors import SonariaError
from ..core.strings import tr
from ..interchange.midi import ImportSong, MidiImport, read_midi, save_midi
from ..interchange.smf import MAX_BYTES


def losses_text(losses) -> str:
    return "\n".join("· " + tr(k, **p) for k, p in losses) or tr("midi.no_loss")


class MidiDialog(QDialog):
    """요약, 선택 상자, 달라지는 것의 목록."""

    def __init__(self, title: str, summary: str, checks: dict[str, tuple[str, bool]], losses_title: str, losses, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        lb = QLabel(summary)
        lb.setWordWrap(True)
        v.addWidget(lb)
        self.checks: dict[str, QCheckBox] = {}
        for k, (text, on) in checks.items():
            c = self.checks[k] = QCheckBox(text)
            c.setChecked(on)
            v.addWidget(c)
        self.losses = None
        if losses is not None:
            v.addWidget(QLabel(losses_title))
            self.losses = QPlainTextEdit(losses_text(losses))
            self.losses.setReadOnly(True)
            self.losses.setAccessibleName(losses_title)
            v.addWidget(self.losses)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def value(self, key: str) -> bool:
        return key in self.checks and self.checks[key].isChecked()


class MidiController:
    def __init__(self, window):
        self.w = window

    def _failed(self, title: str, h) -> bool:
        """작업이 끝나지 않았으면 이유를 보이고 True."""
        if h.state == "done":
            return False
        e = h.exception
        if e is not None:
            QMessageBox.warning(self.w, title, e.message if isinstance(e, SonariaError) else tr("error.midi.failed", reason=type(e).__name__))
        return True

    # ------------------------------------------------------------ 가져오기
    def import_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.w, tr("midi.import.title"), self.w._default_dir(), tr("midi.filter"))
        if path:
            self.import_file(Path(path))

    def import_file(self, path: Path) -> None:
        s = self.w.session

        def work(token, progress):
            with open(path, "rb") as f:
                data = f.read(MAX_BYTES + 1)
            return read_midi(data)

        def done(h):
            if not self._failed(tr("midi.import.title"), h) and self.w.session is s and s is not None:   # 읽는 동안 프로젝트가 바뀌면 버린다
                self._confirm(path, h.result)
        self.w.ctx.tasks.submit("task.midi_import", work, on_done=done)

    def _confirm(self, path: Path, imp: MidiImport) -> None:
        doc = self.w.session.doc
        checks = {"timing": (tr("midi.import.timing"), not doc.notes)}
        if imp.has_pedal:
            checks["pedal"] = (tr("midi.import.pedal"), True)
        d = MidiDialog(tr("midi.import.title"),
                       tr("midi.import.summary", file=path.name, tracks=len(imp.tracks), notes=imp.note_count, tempo=len(imp.tempo),
                          meter=len(imp.meter), markers=len(imp.markers)),
                       checks, tr("midi.import.losses"), imp.warnings, self.w)
        if d.exec() != QDialog.Accepted or self.w.session is None:
            return
        cmd = ImportSong(imp, use_timing=d.value("timing"), pedal=d.value("pedal"), timing=doc.timing)
        if self.w.run_command(cmd):
            self.w.timeline.canvas.sel_track = cmd.tracks[0].id
            self.w._on_track_selected(cmd.tracks[0].id)
            self.w.editor._select_clips([cmd.clips[0].id])
            self.w.statusBar().showMessage(tr("midi.import.done", tracks=len(cmd.tracks), notes=len(cmd.notes)), 8000)

    # ------------------------------------------------------------ 내보내기
    def export_dialog(self) -> None:
        s = self.w.session
        if s is None:
            return
        d = MidiDialog(tr("midi.export.title"), tr("midi.export.hint"), {"expressive": (tr("midi.export.expressive"), True)}, "", None, self.w)
        if d.exec() != QDialog.Accepted:
            return
        name = "".join(ch for ch in s.doc.info.name if ch not in '\\/:*?"<>|') or "sonaria"
        path, _ = QFileDialog.getSaveFileName(self.w, tr("midi.export.title"), str(Path(self.w._default_dir()) / f"{name}.mid"), tr("midi.filter"))
        if path:
            self.export_file(Path(path), d.value("expressive"))

    def export_file(self, path: Path, expressive: bool) -> None:
        if self.w.session is None:
            return
        if path.suffix.lower() not in (".mid", ".midi"):
            path = path.with_name(path.name + ".mid")
            if path.exists():                                   # 확장자를 붙인 이름은 파일 대화 상자가 덮어쓰기를 묻지 않았다
                self.w.statusBar().showMessage(tr("error.midi.exists", file=path.name), 8000)
                return
        snap = self.w.session.doc.snapshot()

        def done(h):
            if self._failed(tr("midi.export.title"), h):
                return
            text = tr("midi.export.done", file=path.name)
            if h.result:
                text += "\n\n" + tr("midi.export.losses") + "\n" + losses_text(h.result)
            QMessageBox.information(self.w, tr("midi.export.title"), text)
        self.w.ctx.tasks.submit("task.midi_export", lambda token, progress: save_midi(path, snap, expressive=expressive), on_done=done)
