"""게임 음악 창과 문서, 내보내기를 잇는다."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..audio import compile as C
from ..audio.game import GameSettings, export_game
from ..audio.render import _safe_name
from ..commands.edits import SetLoop
from ..commands.game import SetGame, segments_from_loop
from ..core.errors import SonariaError
from ..core.strings import tr
from ..model.entities import GameLayer, GameMetadata, GameSegment, GameTransition, LoopRange
from ..model.timebase import TimeMapError, format_bbt, parse_position
from .audio_ui import _EitherCancel
from .dialogs.game import GameDialog

SEAM_LEAD_S = 3.0       # 반복해 듣기는 이음매의 이만큼 앞에서 시작한다


class GameController(QObject):
    progress = Signal(float)

    def __init__(self, window):
        super().__init__(window)
        self.w, self.ctx = window, window.ctx
        self.dlg: GameDialog | None = None
        self.cancel = threading.Event()
        self.running = False
        self.result = None
        self.progress.connect(self._progress)

    # ------------------------------------------------------------ 창
    @property
    def doc(self):
        return self.w.session.doc if self.w.session is not None else None

    def show(self) -> GameDialog | None:
        if self.doc is None:
            return None
        if self.dlg is None:
            self.dlg = GameDialog(self.w)
            self.dlg.act.connect(lambda name: self._try(getattr(self, "do_" + name)))
            # 고친 칸의 신호가 끝난 뒤에 읽는다. 신호 안에서 표를 다시 채우면 쓰이던 칸이 지워진다
            self.dlg.edited.connect(self._edited, Qt.QueuedConnection)
        self.refresh()
        self.dlg.show()
        self.dlg.raise_()
        return self.dlg

    def on_doc_changed(self) -> None:
        if self.dlg is None:
            return
        if self.doc is None:
            self.dlg.hide()
        elif self.dlg.isVisible():
            self.refresh()

    def on_session(self) -> None:
        self.cancel.set()       # 다른 곡을 열면 앞 곡의 내보내기를 멈춘다
        self.on_doc_changed()

    def refresh(self) -> None:
        doc, g = self.doc, self.doc.extensions.game
        mm = doc.meter_map
        layer = {t: y.name for y in g.layers for t in y.tracks}
        self.dlg.fill(g.cue_name, g.usage, [(s.name, format_bbt(mm, s.start_tick), format_bbt(mm, s.end_tick), s.loop) for s in g.segments],
                      [(t, doc.tracks[t].name, layer.get(t, "")) for t in doc.track_order if doc.tracks[t].kind not in ("group", "return")],
                      [(r.source, r.target, r.sync, r.fade_ms, r.via) for r in g.transitions])
        self.dlg.buttons["from_loop"].setEnabled(doc.loop is not None)
        for b in ("seg_remove", "audition"):
            self.dlg.buttons[b].setEnabled(bool(g.segments))
        self.dlg.buttons["rule_add"].setEnabled(bool(g.segments))
        self.dlg.buttons["rule_remove"].setEnabled(bool(g.transitions))

    def _say(self, text: str) -> None:
        self.dlg.status.setText(text)

    def _try(self, fn) -> None:
        """넣을 수 없는 값은 이유를 적고 문서의 값으로 되돌린다."""
        if self.doc is None:
            return
        self._say("")
        try:
            fn()
        except SonariaError as e:
            self._say(e.messages()[0] if hasattr(e, "messages") else e.message)
            self.refresh()
        except TimeMapError as e:
            self._say(tr(e.code, **e.params))
            self.refresh()

    def _edited(self) -> None:
        self._try(self._read)

    def _set(self, **changes) -> None:
        g = self.doc.extensions.game
        new = GameMetadata.model_validate({**{k: getattr(g, k) for k in GameMetadata.model_fields}, **changes})
        if new != g:
            self.w.session.history.execute(SetGame(new))

    # ------------------------------------------------------------ 편집
    def _read(self) -> None:
        g, mm = self.doc.extensions.game, self.doc.meter_map
        segs, rows = [], self.dlg.segment_rows()
        if len(rows) != len(g.segments):        # 그 사이 문서가 바뀌었다
            return self.refresh()
        for r, (name, a, b, loop) in enumerate(rows):
            old = g.segments[r]
            if not name or len(name) > 40:
                raise SonariaError("error.game.name")
            # 고치지 않은 자리는 tick을 그대로 둔다
            pos = [t if text == format_bbt(mm, t) else parse_position(text, mm) for text, t in ((a, old.start_tick), (b, old.end_tick))]
            if pos[1] <= pos[0]:
                raise SonariaError("error.game.segment_range", name=name)
            segs.append(GameSegment(name=name, start_tick=pos[0], end_tick=pos[1], loop=loop))
        renamed = {o.name: n.name for o, n in zip(g.segments, segs)}
        layers: dict[str, list[str]] = {}
        for tid, name in self.dlg.layer_rows():
            if len(name) > 40:
                raise SonariaError("error.game.name")
            if name:
                layers.setdefault(name, []).append(tid)
        rules = [GameTransition(source=renamed[a], target=renamed[b], sync=sync, fade_ms=fade, via=renamed.get(via))
                 for a, b, sync, fade, via in self.dlg.rule_rows()]
        self._set(cue_name=self.dlg.cue.text().strip(), usage=self.dlg.usage.currentData(), segments=tuple(segs),
                  layers=tuple(GameLayer(name=n, tracks=tuple(t)) for n, t in layers.items()), transitions=tuple(rules))

    def _keep_rules(self, segs) -> tuple:
        names = {s.name for s in segs}
        return tuple(r for r in self.doc.extensions.game.transitions if {r.source, r.target} <= names and (r.via is None or r.via in names))

    def do_from_loop(self) -> None:
        names = tuple(tr(f"game.name.{k}") for k in ("intro", "loop", "outro"))
        segs = segments_from_loop(self.doc.loop, C.song_end_tick(self.doc.snapshot()), names)
        self._set(segments=segs, transitions=self._keep_rules(segs))

    def do_seg_add(self) -> None:
        g, mm = self.doc.extensions.game, self.doc.meter_map
        start = max((s.end_tick for s in g.segments), default=0)
        used, k = {s.name for s in g.segments}, len(g.segments) + 1
        while (name := tr("game.name.new", n=k)) in used:
            k += 1
        self._set(segments=(*g.segments, GameSegment(name=name, start_tick=start, end_tick=start + 4 * mm.ticks_per_bar(mm.at(start)))))
        self.dlg.segs.setCurrentCell(self.dlg.segs.rowCount() - 1, 0)

    def do_seg_remove(self) -> None:
        r = self.dlg.segs.currentRow()
        segs = tuple(s for i, s in enumerate(self.doc.extensions.game.segments) if i != r)
        self._set(segments=segs, transitions=self._keep_rules(segs))

    def do_rule_add(self) -> None:
        g = self.doc.extensions.game
        r = max(0, self.dlg.segs.currentRow())
        self._set(transitions=(*g.transitions, GameTransition(source=g.segments[r].name, target=g.segments[(r + 1) % len(g.segments)].name)))
        self.dlg.rules.setCurrentCell(self.dlg.rules.rowCount() - 1, 0)

    def do_rule_remove(self) -> None:
        r = self.dlg.rules.currentRow()
        self._set(transitions=tuple(x for i, x in enumerate(self.doc.extensions.game.transitions) if i != r))

    def do_audition(self) -> None:
        """고른 구간을 곡의 반복 구간으로 삼고 이음매 바로 앞부터 재생한다."""
        sv = self.w.audio.service
        if sv is None:
            raise SonariaError("error.game.no_engine")
        s = self.doc.extensions.game.segments[max(0, self.dlg.segs.currentRow())]
        want = LoopRange(start_tick=s.start_tick, end_tick=s.end_tick)
        if self.doc.loop != want:
            self.w.session.history.execute(SetLoop(want))
        if not self.w.actions_["transport.loop"].isChecked():
            self.w.actions_["transport.loop"].trigger()
        else:
            self.w.audio.set_loop(True)
        tm = self.doc.tempo_map
        sv.seek_tick(max(s.start_tick, int(tm.seconds_to_tick(max(0.0, tm.tick_to_seconds(s.end_tick) - SEAM_LEAD_S)))))
        sv.play()

    # ------------------------------------------------------------ 내보내기
    def do_export(self) -> None:
        if self.running:
            return
        if self.w.audio.module is None:
            raise SonariaError("error.game.no_engine")
        if not self.doc.extensions.game.segments:
            raise SonariaError("error.game.no_segments")
        base = self.ctx.settings.data.last_render_dir or str(Path.home())
        parent = QFileDialog.getExistingDirectory(self.dlg, tr("game.ask.folder"), base)
        if not parent:
            return
        g = self.doc.extensions.game
        folder = Path(parent) / _safe_name(g.cue_name or self.doc.info.name)
        if folder.exists() and QMessageBox.question(self.dlg, tr("game.title"), tr("game.ask.overwrite", path=str(folder))) != QMessageBox.Yes:
            return
        self.ctx.settings.update(last_render_dir=parent)
        self.export(folder)

    def export(self, folder: Path) -> None:
        d, snap, root, sv = self.dlg, self.doc.snapshot(), self.w.session.root, self.w.audio.service
        fmt, bits = d.format.currentData()
        gs = GameSettings(folder=folder, format=fmt, bit_depth=bits, sample_rate=int(snap.timing.sample_rate), layers=d.with_layers.isChecked(),
                          previews=d.previews.isChecked())
        dirs = {"search_dirs": sv.search_dirs, "profile_dirs": sv.profile_dirs} if sv else {}
        self.cancel = cancel = threading.Event()
        self.running = True
        d.set_running(True)
        self._say(tr("game.running"))

        def work(token, _progress):
            return export_game(self.w.audio.module, snap, root, gs, progress=self.progress.emit, cancel=_EitherCancel(cancel, token), **dirs)
        self.ctx.tasks.submit("task.game_export", work, on_done=self._done)

    def do_cancel(self) -> None:
        self.cancel.set()

    def _progress(self, f: float) -> None:
        if self.running and self.dlg is not None:
            self.dlg.progress.setValue(int(100 * f))

    def _done(self, h) -> None:
        self.running = False
        self.result = r = h.result if h.state == "done" else None
        self.dlg.set_running(False)
        if r is None:
            self._say(tr("render.result.failed", reason=type(h.exception).__name__ if h.exception else "-"))
        elif r.status == "cancelled":
            self._say(tr("render.result.cancelled"))
        elif r.status == "failed":
            self._say(tr("render.result.failed", reason=tr(r.error_key, detail=r.error_detail)))
        else:
            self.dlg.progress.setValue(100)
            self._say("\n".join([tr("game.done", files=len(r.files), path=str(r.files[0].parent)), *(tr(k, **p) for k, p in r.warnings)]))
