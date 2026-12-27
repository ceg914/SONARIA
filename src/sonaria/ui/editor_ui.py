"""STEP 4 편집 동작: 클립 분할·병합·복제·이동, 음표 복제·퀀타이즈. 화면의 선택을 명령으로 바꾼다."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QSpinBox

from ..commands.arrange import DuplicateClips, DuplicateNotes, JoinClips, MoveClips, QuantizeNotes, ResizeClip, SetVelocities, SetVelocity, SplitClip
from ..commands.base import CompositeCommand
from ..commands.edits import AddNotes, DeleteClip, SetTiming
from ..commands.harmony import (DeletePattern, FitToScale, SavePattern, SetChords, chord_notes, key_at, make_pattern, pattern_notes, scale_pcs,
                                to_scale)
from ..core.strings import tr
from .dialogs.harmony import ChordsDialog, PatternsDialog
from .dialogs.timing import TimingDialog

GRIDS = (("1/4", 960), ("1/8", 480), ("1/8T", 320), ("1/16", 240), ("1/16T", 160), ("1/32", 120))


class QuantizeDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("quantize.title"))
        f = QFormLayout(self)
        self.grid = QComboBox()
        for name, t in GRIDS:
            self.grid.addItem(tr("quantize.triplet", name=name[:-1]) if name.endswith("T") else name, t)
        self.grid.setCurrentIndex(3)
        self.strength, self.swing = QSpinBox(), QSpinBox()
        for w, v in ((self.strength, 100), (self.swing, 0)):
            w.setRange(0, 100)
            w.setValue(v)
            w.setSuffix(" %")
        self.ends = QCheckBox(tr("quantize.ends"))
        for key, w in (("grid", self.grid), ("strength", self.strength), ("swing", self.swing)):
            w.setAccessibleName(tr(f"quantize.{key}"))
            f.addRow(tr(f"quantize.{key}"), w)
        f.addRow(self.ends)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self) -> dict:
        return {"grid": self.grid.currentData(), "strength": self.strength.value() / 100, "swing": self.swing.value() / 100, "ends": self.ends.isChecked()}


class EditorController:
    def __init__(self, window):
        self.w = window

    @property
    def doc(self):
        return self.w.session.doc if self.w.session else None

    def _clips(self) -> list[str]:
        tl = self.w.timeline.canvas
        return [i for i in tl.selection() if self.doc and i in self.doc.clips]

    def _select_clips(self, ids: list[str]) -> None:
        tl = self.w.timeline.canvas
        tl.sel_clips, tl.sel_clip = set(ids), ids[0] if ids else None
        self.w._on_clip_selected(tl.sel_clip)
        tl.update()

    # ------------------------------------------------------------ 음표
    def notes_edit(self, kind: str, value) -> bool:
        if kind == "velocity":
            return self.w.run_command(SetVelocity(value[0], delta=value[1]))
        if kind == "velocities":
            return self.w.run_command(SetVelocities(value))
        return False

    def timing_dialog(self) -> None:
        """템포·박자·조성 지점. 새 지점은 재생 위치에 놓는다."""
        if self.doc is None:
            return
        d = TimingDialog(self.doc.timing, self._playhead(), self.w)
        if d.exec() == QDialog.Accepted and self.doc is not None and d.result_timing != self.doc.timing:
            self.w.run_command(SetTiming(d.result_timing))

    # ------------------------------------------------------------ 코드·음계·패턴
    def chords_dialog(self) -> None:
        if self.doc is None:
            return
        old = self.doc.extensions.composition.chords
        d = ChordsDialog(old, self.doc.meter_map, self.w)
        if d.exec() == QDialog.Accepted and self.doc is not None and tuple(d.chords) != old:
            self.w.run_command(SetChords(d.chords))

    def _add(self, notes) -> bool:
        """음표를 더하고 고른다."""
        if not notes or not self.w.run_command(AddNotes(notes)):
            return False
        self.w.piano.canvas.selected = {n.id for n in notes}
        self.w._on_notes_selected(sorted(n.id for n in notes))
        self.w.piano.canvas.update()
        return True

    def insert_chords(self) -> None:
        """고른 클립에 코드 트랙의 화음을 음표로 넣는다."""
        c = self.doc.clips.get(self.w.sel_clip) if self.doc else None
        if c is not None:
            ns = chord_notes(self.doc, c)
            if not ns:
                self.w.statusBar().showMessage(tr("status.no_chords"), 6000)
            self._add(ns)

    def fit_to_scale(self) -> None:
        if self.w.sel_notes:
            self.w.run_command(FitToScale(self.w.sel_notes))

    def locked_pitch(self, pitch: int, start: int) -> int:
        """음계 잠금이 켜져 있으면 새 음을 조성의 음으로 옮긴다."""
        if not self.w.piano.toggles["lock"].isChecked():
            return pitch
        k = key_at(self.doc, self.doc.clips[self.w.sel_clip].start_tick + start)
        return to_scale(pitch, scale_pcs(k.tonic, k.mode))

    def patterns_dialog(self) -> None:
        if self.doc is not None:
            PatternsDialog(self, self.w).exec()

    def save_pattern(self) -> None:
        if self.w.sel_notes:
            n = len(self.doc.extensions.composition.patterns) + 1
            self.w.run_command(SavePattern(make_pattern(self.doc, self.w.sel_notes, tr("patterns.default_name", n=n))))

    def insert_pattern(self, pattern_id: str, repeats: int = 1, transpose: int = 0) -> None:
        """재생 위치가 클립 안이면 거기에, 아니면 클립 처음에 넣는다."""
        c = self.doc.clips.get(self.w.sel_clip)
        p = next((p for p in self.doc.extensions.composition.patterns if p.id == pattern_id), None)
        if c is None or p is None:
            return
        at = self._playhead() - c.start_tick
        ns, lost = pattern_notes(p, c, at if 0 <= at < c.length_tick else 0, repeats, transpose)
        self._add(ns)
        if lost:
            self.w.statusBar().showMessage(tr("status.pattern_lost", count=lost), 8000)

    def delete_pattern(self, pattern_id: str) -> None:
        self.w.run_command(DeletePattern(pattern_id))

    def _playhead(self) -> int:
        sv, at = self.w.audio.service, self.w.timeline.canvas.playhead
        return int((sv.position_tick() if at is None and hasattr(sv, "position_tick") else at) or 0)

    def quantize(self) -> None:
        if self.w.sel_notes:
            d = QuantizeDialog(self.w)
            if d.exec() == QDialog.Accepted:
                self.w.run_command(QuantizeNotes(self.w.sel_notes, **d.values()))

    def duplicate(self) -> None:
        """음표를 골랐으면 음표를, 아니면 클립을 바로 뒤에 복제하고 사본을 고른다."""
        if self.doc is None:
            return
        if self.w.sel_notes:
            ns = [self.doc.notes[i] for i in self.w.sel_notes]
            first, end = min(n.start_tick for n in ns), max(n.start_tick + n.length_tick for n in ns)
            snap = self.w.piano.canvas.snap
            cmd = DuplicateNotes(self.w.sel_notes, max(snap, -(-(end - first) // snap) * snap))
            if self.w.run_command(cmd):
                self.w.piano.canvas.selected = set(cmd.ids.values())
                self.w._on_notes_selected(sorted(cmd.ids.values()))
        elif ids := self._clips():
            cs = [self.doc.clips[i] for i in ids]
            cmd = DuplicateClips(ids, max(c.start_tick + c.length_tick for c in cs) - min(c.start_tick for c in cs))
            if self.w.run_command(cmd):
                self._select_clips([cmd.ids[i] for i in ids])

    # ------------------------------------------------------------ 클립
    def split(self) -> None:
        """재생 위치에서 고른 클립을 나눈다."""
        self.split_at(self._playhead())

    def split_at(self, tick: int) -> bool:
        ids = [i for i in self._clips() if (c := self.doc.clips[i]).start_tick < tick < c.start_tick + c.length_tick]
        if not ids:
            self.w.statusBar().showMessage(tr("error.cmd.split_outside"), 6000)
            return False
        cmds = [SplitClip(i, tick) for i in ids]
        cut = sum(c.crossing(self.doc) for c in cmds)
        if not self.w.run_command(cmds[0] if len(cmds) == 1 else CompositeCommand(cmds, "cmd.split_clip")):
            return False
        if cut:
            self.w.statusBar().showMessage(tr("status.split_crossing", count=cut), 8000)
        return True

    def join(self) -> None:
        ids = self._clips()
        if len(ids) >= 2 and self.w.run_command(JoinClips(ids)):
            self._select_clips([i for i in ids if i in self.doc.clips])

    def delete_clips(self) -> None:
        if ids := self._clips():
            if self.w.run_command(DeleteClip(ids[0]) if len(ids) == 1 else CompositeCommand([DeleteClip(i) for i in ids], "cmd.delete_clip")):
                self._select_clips([])

    def clip_edit(self, kind: str, value) -> None:
        if kind == "move":
            self.w.run_command(MoveClips(*value))
        elif kind == "resize":
            self.w.run_command(ResizeClip(*value))
        elif kind == "delete":
            self.delete_clips()
