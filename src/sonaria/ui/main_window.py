"""메인 창: 메뉴, 재생 컨트롤 영역, 악기 라이브러리·인스펙터·AI 도크, 타임라인·피아노 롤, 상태 표시줄, 시작 화면.

프로젝트 열기·저장·자동 저장은 작업 관리자 스레드에서 하고, 문서 변경(편집 명령)은 GUI 스레드에서만 한다.
"""
from __future__ import annotations

import gc
import logging
import time
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (QComboBox, QDockWidget, QTabBar, QDoubleSpinBox, QFileDialog, QLabel, QMainWindow, QMessageBox,
                               QSplitter, QStackedWidget, QToolBar, QVBoxLayout, QWidget)

from ..commands.base import CompositeCommand
from ..commands.harmony import MoveInScale
from ..commands.edits import AddClip, AddNotes, AddTrack, DeleteNotes, DeleteTrack, MoveNotes, MoveTrack, ResizeNotes, SetTiming
from ..core.diagnostics import as_text, collect
from ..core.errors import ProjectLocked, SchemaTooNew, SonariaError, ValidationFailed
from ..core.memtrim import release_free_memory
from ..core.strings import tr
from ..model.document import new_document
from ..model.entities import Clip, Note, Timing, Track, new_id
from ..model.factory import sample_project
from ..model.timebase import KeyPoint, MeterPoint, TempoPoint, format_bbt
from ..storage.session import OpenResult, ProjectSession
from ..storage.store import MANIFEST
from .actions import ACTIONS, spec
from .audio_ui import AudioController
from .editor_ui import EditorController
from .library_ui import LibraryController
from .ai_ui import AIController
from .analysis_ui import AnalysisController
from .midi_ui import MidiController
from .mixing_ui import MixingController
from .game_ui import GameController
from .score_ui import ScoreController
from .workspace_ui import WorkspaceController
from .context import AppContext
from .dialogs.editors import ShortcutsDialog, ThemeEditorDialog
from .dialogs.simple import (METERS, HistoryDialog, NewProjectDialog, SettingsDialog, TasksDialog, TextDialog,
                             about_text, mode_label)
from .panels.keyboard import KeyboardPanel
from .panels.mixer import MixerPanel
from .panels.piano_roll import PianoRollPanel
from .panels.side import AIPanel, InspectorPanel, LibraryPanel
from .dialogs.synth import SynthDialog
from .panels.express import AutomationStrip
from .panels.timeline import TimelinePanel
from .start_page import StartPage
from .theme_apply import apply_theme

log = logging.getLogger("sonaria.ui.main")


def _yield():
    time.sleep(0)


class MainWindow(QMainWindow):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.session: ProjectSession | None = None
        self.sel_track: str | None = None
        self.sel_clip: str | None = None
        self.sel_notes: list[str] = []
        self._saving = False
        self._loading = False
        self._close_after_save = False
        self.setObjectName("main_window")
        self.setWindowTitle(tr("app.title"))
        self.resize(1440, 900)
        self.actions_: dict[str, QAction] = {}
        self.audio = AudioController(self)
        self.library_ui = LibraryController(self)
        self.editor = EditorController(self)
        self.midi = MidiController(self)
        self.analysis = AnalysisController(self)
        self.ai_ui = AIController(self)
        self._build_central()
        self._build_docks()
        self._build_actions()
        self._build_menus()
        self._build_transport()
        self._build_status()
        self._apply_shortcuts()
        self._restore_layout()
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self._autosave_tick)
        self.autosave_timer.start(ctx.settings.data.autosave_interval_s * 1000)
        ctx.tasks.task_changed.connect(self._on_task_changed)
        if ctx.engine is not None:
            ctx.engine.status_changed.connect(self._on_engine_status)
            ctx.engine.result.connect(self._on_engine_result)
            self._on_engine_status(ctx.engine.status)
        else:
            self._on_engine_status(None)
        self._set_session(None)
        for w in ctx.settings.warnings:
            self.statusBar().showMessage(tr(w), 8000)

    # ------------------------------------------------------------ 구성
    def _build_central(self):
        self.stack = QStackedWidget()
        self.start = StartPage()
        self.start.new_requested.connect(self.new_project)
        self.start.open_requested.connect(self.open_dialog)
        self.start.sample_requested.connect(self.sample_dialog)
        self.start.workspace_requested.connect(lambda: self.workspace.show())
        self.start.recent_requested.connect(self.open_project)
        self.start.recent_remove_requested.connect(self._remove_recent)
        self.timeline = TimelinePanel(self.ctx.palette)
        self.piano = PianoRollPanel(self.ctx.palette)
        self.split = QSplitter(Qt.Vertical)
        self.split.setObjectName("workspace_splitter")
        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(0)
        self.automation = AutomationStrip(self.timeline)
        self.automation.edit_requested.connect(self.run_command)
        self.automation.hide()
        tv.addWidget(self.timeline)
        tv.addWidget(self.automation)
        self.split.addWidget(top)
        self.split.addWidget(self.piano.box)
        self.split.setSizes([320, 520])
        self.stack.addWidget(self.start)
        self.stack.addWidget(self.split)
        self.setCentralWidget(self.stack)
        tl, pr = self.timeline.canvas, self.piano.canvas
        tl.track_selected.connect(self._on_track_selected)
        tl.clip_selected.connect(self._on_clip_selected)
        tl.clip_opened.connect(self._open_clip)
        pr.selection_changed.connect(self._on_notes_selected)
        pr.edit_requested.connect(self._on_piano_edit)
        tl.clip_edit_requested.connect(lambda k, v: self.editor.clip_edit(k, v))
        tl.seek_requested.connect(lambda t: self.audio.seek(t))
        pr.preview_requested.connect(self._preview_note)

    def _build_docks(self):
        self.library = LibraryPanel()
        self.library.open_manager.connect(lambda: self.library_ui.show())
        self.inspector = InspectorPanel()
        self.inspector.edit_requested.connect(self.run_command)
        self.inspector.message.connect(lambda m: self.statusBar().showMessage(m, 6000))
        self.ai = AIPanel()
        self.ai.open_requested.connect(lambda: self.ai_ui.show())
        self.mixer = MixerPanel(self.ctx.palette)
        self.mixer.changed.connect(lambda tid, f, v, c: self.audio.mixer_changed(tid, f, v, c))
        self.keyboard = KeyboardPanel(self.ctx.palette)
        self.keyboard.keys.note.connect(lambda p, v, on: self.audio.keyboard_note(p, v, on))
        self.docks = {}
        for key, widget, area in (("library", self.library, Qt.LeftDockWidgetArea),
                                  ("inspector", self.inspector, Qt.RightDockWidgetArea),
                                  ("ai", self.ai, Qt.RightDockWidgetArea),
                                  ("mixer", self.mixer, Qt.BottomDockWidgetArea),
                                  ("keyboard", self.keyboard, Qt.BottomDockWidgetArea)):
            d = QDockWidget(tr(f"panel.{key}"), self)
            d.setObjectName(f"dock_{key}")
            d.setWidget(widget)
            d.setAllowedAreas(Qt.AllDockWidgetAreas)
            self.addDockWidget(area, d)
            self.docks[key] = d
        self.tabifyDockWidget(self.docks["inspector"], self.docks["ai"])
        self.tabifyDockWidget(self.docks["mixer"], self.docks["keyboard"])
        self.docks["inspector"].raise_()
        self.docks["mixer"].raise_()
        self.mixing = MixingController(self)
        self.workspace = WorkspaceController(self)
        self.game = GameController(self)
        self.score = ScoreController(self)
        self._default_state = self.saveState()
        self._tabbar_timer = QTimer(self)
        self._tabbar_timer.setSingleShot(True)
        self._tabbar_timer.setInterval(30)  # Qt가 배치를 마친 뒤
        self._tabbar_timer.timeout.connect(self._hide_stale_tabbars)
        for d in self.docks.values():
            d.dockLocationChanged.connect(lambda _a: self._tabbar_timer.start())
            d.topLevelChanged.connect(lambda _f: self._tabbar_timer.start())
            d.visibilityChanged.connect(lambda _v: self._tabbar_timer.start())
            d.installEventFilter(self)  # 분할선으로 도크 크기를 바꿀 때도(Resize·Move)

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Resize, QEvent.Move) and obj in self.docks.values():
            self._tabbar_timer.start()
        return super().eventFilter(obj, ev)

    def _hide_stale_tabbars(self) -> None:
        """Qt(PySide6 6.12)는 같은 영역에 나란히 둔 도크를 탭으로 묶거나 배치를 복원할 때 쓰지 않는 탭 줄을 남기고,
        창이 보일 때 그것도 함께 보인다. 남은 탭 줄이 도크 내용(가상 건반 안내 문구) 위에 겹쳐 그려졌다(STEP 2 S2-11i 화면).
        쓰는 탭 줄은 묶인 도크 바로 아래에 같은 너비로 붙어 있으므로, 그 자리에 있지 않은 탭 줄을 숨긴다.
        Qt가 그 탭 줄을 다시 쓰면 스스로 보이게 한다."""
        docks = [d for d in self.docks.values() if d.isVisible() and not d.isFloating()]
        for tb in self.findChildren(QTabBar, options=Qt.FindDirectChildrenOnly):
            if not tb.isVisible():
                continue
            g = tb.geometry()
            used = any(abs(g.left() - d.geometry().left()) <= 2 and abs(g.width() - d.geometry().width()) <= 2
                       and abs(g.top() - d.geometry().bottom() - 1) <= 3 for d in docks)
            if not used:
                tb.hide()

    def showEvent(self, ev):
        super().showEvent(ev)
        # 창이 보이는 순간 바로 한 번 정리한다(이때는 배치가 끝나 있다). 타이머로만 하면 창을 띄운 직후
        # 초점 순서를 세는 시험(S1-09d)이 숨겨지기 전의 탭 줄을 후보로 세었다(STEP 2 Linux CI).
        self._hide_stale_tabbars()
        self._tabbar_timer.start()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._tabbar_timer.start()

    def _act(self, aid: str, slot=None, checkable: bool = False) -> QAction:
        s = spec(aid)
        a = QAction(tr(s.label_key), self)
        a.setObjectName(f"action:{aid}")
        if s.planned_step is not None:
            a.setText(tr(s.label_key) + "  " + tr("planned.suffix", step=s.planned_step))
            a.setToolTip(tr("planned.tooltip", step=s.planned_step))
            a.setStatusTip(tr("planned.tooltip", step=s.planned_step))
            a.setEnabled(False)
            a.setProperty("planned_step", s.planned_step)
        elif slot is not None:
            a.triggered.connect(slot)
        a.setCheckable(checkable)
        self.actions_[aid] = a
        return a

    def _build_actions(self):
        A = self._act
        A("file.new", self.new_project)
        A("file.open", self.open_dialog)
        A("file.save", self.save)
        A("file.save_as", self.save_as)
        A("tools.game", lambda: self.game.show())
        A("file.workspace", lambda: self.workspace.show())
        A("file.close", self.close_project)
        A("file.sample", self.sample_dialog)
        A("file.import_midi", lambda: self.midi.import_dialog())
        A("file.import_audio", lambda: self.analysis.import_dialog())
        A("tools.analysis", lambda: self.analysis.show())
        A("file.export_midi", lambda: self.midi.export_dialog())
        A("file.import_score", lambda: self.score.import_dialog())
        A("file.export_score", lambda: self.score.export_dialog())
        A("file.export_audio", lambda: self.audio.export_audio())
        A("file.quit", self.close)
        A("edit.undo", self.undo)
        A("edit.redo", self.redo)
        A("edit.delete", self.delete_selection)
        A("edit.select_all", lambda: self.piano.canvas.select_all())
        A("edit.duplicate", lambda: self.editor.duplicate())
        A("edit.quantize", lambda: self.editor.quantize())
        A("edit.split", lambda: self.editor.split())
        A("edit.join", lambda: self.editor.join())
        A("edit.history", self.show_history)
        A("edit.chords", lambda: self.editor.chords_dialog())
        A("edit.chord_notes", lambda: self.editor.insert_chords())
        A("edit.patterns", lambda: self.editor.patterns_dialog())
        A("edit.fit_scale", lambda: self.editor.fit_to_scale())
        A("track.synth", self.show_synth)
        A("view.automation", lambda: self.automation.setVisible(self.actions_["view.automation"].isChecked()))
        self.actions_["view.automation"].setCheckable(True)
        A("view.simple", lambda: self.set_simple(self.actions_["view.simple"].isChecked()))
        self.actions_["view.simple"].setCheckable(True)
        self.actions_["view.simple"].setChecked(self.ctx.settings.data.simple_mode)
        self.inspector.set_simple(self.ctx.settings.data.simple_mode)
        A("edit.timing", lambda: self.editor.timing_dialog())
        A("track.add", self.add_track)
        A("track.delete", self.delete_track)
        A("track.up", lambda: self.move_track(-1))
        A("track.down", lambda: self.move_track(1))
        A("track.add_clip", self.add_clip)
        A("transport.play", lambda: self.audio.play_pause())
        A("transport.stop", lambda: self.audio.stop())
        A("transport.rewind", lambda: self.audio.rewind())
        A("transport.loop", checkable=True).toggled.connect(lambda on: self.audio.set_loop(on))
        met = A("transport.metronome", checkable=True)
        met.setChecked(self.ctx.settings.data.metronome)
        met.toggled.connect(lambda on: self.audio.set_metronome(on))
        A("transport.panic", lambda: self.audio.panic())
        A("view.reset_layout", self.reset_layout)
        A("view.score", lambda: self.score.show())
        A("tools.settings", self.show_settings)
        A("tools.shortcuts", self.show_shortcuts)
        A("tools.theme_editor", self.show_theme_editor)
        A("tools.tasks", self.show_tasks)
        A("tools.diagnostics", self.show_diagnostics)
        A("tools.audio_settings", lambda: self.audio.show_settings())
        A("tools.effect_chain", lambda: self.audio.show_effect_chain())
        A("tools.engine_test", self.engine_test)
        A("tools.engine_timecheck", self.engine_timecheck)
        A("tools.library_manager", lambda: self.library_ui.show())
        A("tools.ai", lambda: self.ai_ui.show())
        A("help.about", self.show_about)
        for aid in ("edit.delete", "edit.select_all"):  # 피아노 롤에 초점이 있을 때만 동작
            a = self.actions_[aid]
            a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            self.piano.canvas.addAction(a)

    def _build_menus(self):
        mb = self.menuBar()
        a = self.actions_
        m = mb.addMenu(tr("menu.file"))
        for aid in ("file.new", "file.open"):
            m.addAction(a[aid])
        self.recent_menu = m.addMenu(tr("menu.recent"))
        for aid in ("file.save", "file.save_as", "file.close"):
            m.addAction(a[aid])
        m.addSeparator()
        m.addAction(a["file.workspace"])
        m.addAction(a["file.sample"])
        m.addAction(a["file.import_midi"])
        m.addAction(a["file.import_audio"])
        m.addAction(a["file.export_audio"])
        m.addAction(a["file.export_midi"])
        m.addAction(a["file.import_score"])
        m.addAction(a["file.export_score"])
        m.addSeparator()
        m.addAction(a["file.quit"])
        m = mb.addMenu(tr("menu.edit"))
        for aid in ("edit.undo", "edit.redo"):
            m.addAction(a[aid])
        m.addSeparator()
        for aid in ("edit.delete", "edit.select_all", "edit.duplicate", "edit.quantize", "edit.split", "edit.join", "edit.fit_scale", "edit.timing", "edit.chords", "edit.chord_notes", "edit.patterns",
                    "edit.history"):
            m.addAction(a[aid])
        m = mb.addMenu(tr("menu.track"))
        for aid in ("track.add", "track.add_clip", "track.synth", "track.delete", "track.up", "track.down"):
            m.addAction(a[aid])
        m = mb.addMenu(tr("menu.transport"))
        for aid in ("transport.play", "transport.stop", "transport.rewind", "transport.loop", "transport.metronome"):
            m.addAction(a[aid])
        m.addSeparator()
        m.addAction(a["transport.panic"])
        m = mb.addMenu(tr("menu.view"))
        for d in self.docks.values():
            t = d.toggleViewAction()
            t.setText(d.windowTitle())
            m.addAction(t)
        m.addSeparator()
        self.theme_menu = m.addMenu(tr("menu.theme"))
        self.theme_group = QActionGroup(self)
        self._fill_theme_menu()
        m.addAction(a["view.reset_layout"])
        m.addAction(a["view.automation"])
        m.addAction(a["view.simple"])
        m.addAction(a["view.score"])
        m = mb.addMenu(tr("menu.tools"))
        for aid in ("tools.settings", "tools.audio_settings", "tools.shortcuts", "tools.theme_editor", "tools.tasks",
                    "tools.diagnostics"):
            m.addAction(a[aid])
        m.addSeparator()
        for aid in ("tools.analysis", "tools.engine_test", "tools.engine_timecheck", "tools.effect_chain", "tools.library_manager",
                    "tools.game", "tools.ai"):
            m.addAction(a[aid])
        m = mb.addMenu(tr("menu.help"))
        m.addAction(a["help.about"])

    def _fill_theme_menu(self):
        self.theme_menu.clear()
        for act in list(self.theme_group.actions()):
            self.theme_group.removeAction(act)
        cur = self.ctx.settings.data.theme_id
        for tid in self.ctx.themes.ids():
            t = self.ctx.themes.get(tid)
            act = QAction(t["name"], self, checkable=True)
            act.setObjectName(f"theme:{tid}")
            act.setChecked(tid == cur)
            act.triggered.connect(lambda _=False, x=tid: self.set_theme(x))
            self.theme_group.addAction(act)
            self.theme_menu.addAction(act)

    def _build_transport(self):
        tb = QToolBar(tr("toolbar.transport"))
        tb.setObjectName("toolbar_transport")
        tb.setMovable(False)
        for aid in ("transport.rewind", "transport.play", "transport.stop", "transport.loop", "transport.metronome"):
            tb.addAction(self.actions_[aid])
        self.count_in = QComboBox()
        for bars in range(0, 3):
            self.count_in.addItem(tr("transport.count_in_bars", bars=bars) if bars else tr("transport.count_in_off"), bars)
        self.count_in.setCurrentIndex(max(0, self.count_in.findData(self.ctx.settings.data.count_in_bars)))
        self.count_in.setAccessibleName(tr("transport.count_in"))
        self.count_in.setToolTip(tr("transport.count_in"))
        self.count_in.activated.connect(lambda _i: self.audio.set_count_in(int(self.count_in.currentData())))
        tb.addWidget(self.count_in)
        tb.addSeparator()
        tb.addWidget(QLabel(tr("transport.position")))
        self.pos_label = QLabel("1:1:000")
        self.pos_label.setObjectName("mono")
        self.pos_label.setMinimumWidth(90)
        tb.addWidget(self.pos_label)
        self.time_label = QLabel("00:00.000")
        self.time_label.setObjectName("mono")
        tb.addWidget(self.time_label)
        tb.addSeparator()
        tb.addWidget(QLabel(tr("transport.tempo")))
        self.bpm = QDoubleSpinBox()
        self.bpm.setRange(20.0, 400.0)
        self.bpm.setDecimals(2)
        self.bpm.setKeyboardTracking(False)
        self.bpm.setAccessibleName(tr("transport.tempo"))
        self.bpm.setToolTip(tr("transport.tempo_tip"))
        self.bpm.valueChanged.connect(self._tempo_edited)
        tb.addWidget(self.bpm)
        tb.addWidget(QLabel(tr("transport.meter")))
        self.meter = QComboBox()
        for n, d in METERS:
            self.meter.addItem(f"{n}/{d}", f"{n}/{d}")
        self.meter.setAccessibleName(tr("transport.meter"))
        self.meter.activated.connect(self._meter_edited)
        tb.addWidget(self.meter)
        tb.addWidget(QLabel(tr("transport.key")))
        self.key = QComboBox()
        from ..model.timebase import MODES, TONICS

        for tonic in TONICS:
            for mode in ("major", "minor", "dorian", "lydian", "mixolydian", "phrygian", "aeolian", "locrian"):
                if mode in MODES:
                    self.key.addItem(f"{tonic} {mode_label(mode)}", f"{tonic}|{mode}")
        self.key.setAccessibleName(tr("transport.key"))
        self.key.activated.connect(self._key_edited)
        tb.addWidget(self.key)
        self.addToolBar(Qt.TopToolBarArea, tb)
        self.transport = tb

    def _build_status(self):
        sb = self.statusBar()
        self.lbl_engine = QLabel()
        self.lbl_device = QLabel(tr("status.device_none"))
        self.lbl_buffer = QLabel(tr("status.buffer_none"))
        self.lbl_tasks = QLabel(tr("status.tasks", count=0))
        self.lbl_save = QLabel("")
        self.lbl_issues = QLabel("")   # 편집 중인 트랙의 음원·악기 검사 요약(STEP 3)
        for w in (self.lbl_issues, self.lbl_engine, self.lbl_device, self.lbl_buffer, self.lbl_tasks, self.lbl_save):
            sb.addPermanentWidget(w)

    def _apply_shortcuts(self):
        for aid, a in self.actions_.items():
            seq = self.ctx.shortcuts.get(aid)
            a.setShortcut(QKeySequence(seq) if seq else QKeySequence())

    # ------------------------------------------------------------ 배치 저장
    def _restore_layout(self):
        s = self.ctx.settings.data
        if s.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(s.window_geometry.encode()))
        if s.window_state:
            self.restoreState(QByteArray.fromBase64(s.window_state.encode()))
            self._tabbar_timer.start()
        if s.splitter_state:
            self.split.restoreState(QByteArray.fromBase64(s.splitter_state.encode()))

    def save_layout(self):
        self.ctx.settings.update(window_geometry=bytes(self.saveGeometry().toBase64()).decode(),
                                 window_state=bytes(self.saveState().toBase64()).decode(),
                                 splitter_state=bytes(self.split.saveState().toBase64()).decode())

    def reset_layout(self):
        self.restoreState(self._default_state)
        self._tabbar_timer.start()
        for d in self.docks.values():
            d.setFloating(False)
            d.show()
        self.split.setSizes([320, 520])

    # ------------------------------------------------------------ 세션
    def _set_session(self, s: ProjectSession | None):
        self.session = s
        self.sel_track = self.sel_clip = None
        self.sel_notes = []
        doc = s.doc if s else None
        if s is not None:
            s.doc.listeners.append(self._on_doc_changed)
            s.history.listeners.append(self._update_edit_actions)
        self.timeline.canvas.set_document(doc)
        self.timeline.canvas.set_loop(doc.loop if doc else None, False)
        self.actions_["transport.loop"].blockSignals(True)
        self.actions_["transport.loop"].setChecked(False)
        self.actions_["transport.loop"].blockSignals(False)
        self.piano.canvas.set_document(doc)
        self.library.set_document(doc)
        self.mixer.set_document(doc)
        self.audio.on_session(s)
        self.mixing.on_session()
        self.analysis.on_session()
        self.ai_ui.on_session()
        self.game.on_session()
        self.score.on_session()
        self.workspace.on_doc_changed()
        self.ai.button.setEnabled(s is not None)
        self.inspector.show_selection(doc, None, None, [])
        self.stack.setCurrentWidget(self.split if s else self.start)
        self.start.set_recent(self.ctx.settings.data.recent_projects)
        self._fill_recent_menu()
        if s is not None and s.doc.track_order:
            first = s.doc.track_order[0]
            clips = s.doc.clips_in_track(first)
            self._on_track_selected(first)
            self.timeline.canvas.sel_track = first
            if clips:
                self.timeline.canvas.sel_clip = clips[0].id
                self._open_clip(clips[0].id)
        self._sync_transport()
        self._update_edit_actions()
        self._update_title()

    def _bind_doc(self):
        """자동 저장 복구처럼 세션의 문서가 바뀌었을 때 다시 연결."""
        self._set_session(self.session)

    def _update_title(self):
        if self.session is None:
            self.setWindowTitle(tr("app.title"))
            self.lbl_save.setText("")
            return
        mod = self.session.history.is_modified
        self.setWindowTitle(tr("app.title_project", name=self.session.doc.info.name, modified="*" if mod else ""))
        txt = tr("status.unsaved") if mod else tr("status.saved")
        if self.session.last_autosave_at:
            txt += "  " + tr("status.autosaved", time=time.strftime("%H:%M:%S", time.localtime(self.session.last_autosave_at)))
        self.lbl_save.setText(txt)

    def _update_edit_actions(self):
        s = self.session
        has = s is not None
        busy = self._saving or self._loading
        a = self.actions_
        for aid in ("file.save", "file.save_as", "file.close", "track.add", "edit.history", "edit.timing", "edit.chords", "edit.patterns", "file.import_midi", "file.import_audio", "file.export_midi", "file.import_score", "file.export_score", "view.score", "tools.analysis", "tools.game", "tools.ai"):
            a[aid].setEnabled(has and not busy)
        for aid in ("file.new", "file.open", "file.sample"):
            a[aid].setEnabled(not busy)
        a["track.delete"].setEnabled(has and self.sel_track is not None)
        a["track.up"].setEnabled(has and self.sel_track is not None)
        a["track.down"].setEnabled(has and self.sel_track is not None)
        a["track.add_clip"].setEnabled(has and self.sel_track is not None)
        a["edit.delete"].setEnabled(has and bool(self.sel_notes))
        a["edit.quantize"].setEnabled(has and bool(self.sel_notes))
        a["edit.fit_scale"].setEnabled(has and bool(self.sel_notes))
        a["edit.chord_notes"].setEnabled(has and self.sel_clip is not None)
        a["edit.duplicate"].setEnabled(has and (bool(self.sel_notes) or self.sel_clip is not None))
        for aid in ("edit.split", "edit.join"):
            a[aid].setEnabled(has and self.sel_clip is not None)
        a["edit.select_all"].setEnabled(has and self.sel_clip is not None)
        un = s.history.next_undo_label() if s else None
        re = s.history.next_redo_label() if s else None
        a["edit.undo"].setEnabled(un is not None)
        a["edit.redo"].setEnabled(re is not None)
        a["edit.undo"].setText(tr("action.edit.undo_label", label=tr(un[0], **un[1])) if un else tr("action.edit.undo"))
        a["edit.redo"].setText(tr("action.edit.redo_label", label=tr(re[0], **re[1])) if re else tr("action.edit.redo"))
        for w in (self.bpm, self.meter, self.key):
            w.setEnabled(has)
        self.update_audio_actions()
        self._update_title()

    def update_audio_actions(self):
        ok = self.audio.active and self.session is not None and not self._loading
        for aid in ("transport.play", "transport.stop", "transport.rewind", "transport.loop", "transport.metronome",
                    "transport.panic", "file.export_audio"):
            a = self.actions_[aid]
            a.setEnabled(ok)
            a.setToolTip("" if ok else tr("audio.needs_engine"))
        self.actions_["tools.audio_settings"].setEnabled(self.audio.active)
        self.actions_["tools.effect_chain"].setEnabled(self.session is not None)
        self.count_in.setEnabled(ok)

    def _sync_transport(self):
        doc = self.session.doc if self.session else None
        for w in (self.bpm, self.meter, self.key):
            w.blockSignals(True)
        if doc is None:  # 프로젝트가 없으면 값 대신 빈칸(—)을 보인다
            self.bpm.setSpecialValueText("—")
            self.bpm.setValue(self.bpm.minimum())
            self.meter.setCurrentIndex(-1)
            self.key.setCurrentIndex(-1)
        else:
            self.bpm.setSpecialValueText("")
            self.bpm.setValue(doc.timing.tempo[0].bpm)
            m = doc.timing.meter[0]
            i = self.meter.findData(f"{m.numerator}/{m.denominator}")
            if i < 0:
                self.meter.addItem(f"{m.numerator}/{m.denominator}", f"{m.numerator}/{m.denominator}")
                i = self.meter.count() - 1
            self.meter.setCurrentIndex(i)
            k = doc.timing.key[0]
            j = self.key.findData(f"{k.tonic}|{k.mode}")
            if j >= 0:
                self.key.setCurrentIndex(j)
        for w in (self.bpm, self.meter, self.key):
            w.blockSignals(False)
        self._update_position()

    def _update_position(self):
        if self.audio.active and self.session is not None:
            return  # 재생 서비스가 있으면 위치 표시는 트랜스포트 위치(AudioController._tick)
        doc = self.session.doc if self.session else None
        if doc is None:
            self.pos_label.setText("1:1:000")
            self.time_label.setText("00:00.000")
            return
        tick = 0
        if self.sel_notes and self.sel_notes[0] in doc.notes:
            tick = doc.absolute_tick(doc.notes[self.sel_notes[0]])
        elif self.sel_clip and self.sel_clip in doc.clips:
            tick = doc.clips[self.sel_clip].start_tick
        sec = doc.tempo_map.tick_to_seconds(tick)
        self.pos_label.setText(format_bbt(doc.meter_map, tick))
        self.time_label.setText(f"{int(sec // 60):02d}:{sec % 60:06.3f}")

    # ------------------------------------------------------------ 문서 변경
    def _on_doc_changed(self, cs):
        self.timeline.canvas.updateGeometry()
        self.timeline.canvas.update()
        self.piano.canvas.refresh(cs)
        self.automation.refresh()
        self.game.on_doc_changed()
        self.score.on_doc_changed()
        if cs.other:
            self.workspace.on_doc_changed()
        if self._synth is not None:
            self._synth.refresh()
        self.library_ui.schedule_check()
        self.sel_notes = sorted(self.piano.canvas.selected)
        if self.sel_track and self.sel_track not in self.session.doc.tracks:
            self.sel_track = None
            self.timeline.canvas.sel_track = None
        if self.sel_clip and self.sel_clip not in self.session.doc.clips:
            self.sel_clip = None
            self.timeline.canvas.sel_clip = None
            self.piano.canvas.set_clip(None)
        self.inspector.show_selection(self.session.doc, self.sel_track, self.sel_clip, self.sel_notes)
        if cs.timing:
            self._sync_transport()
        self.mixer.refresh_values(self.session.doc)
        if self.session.doc.loop is not None or cs.other:
            self.timeline.canvas.set_loop(self.session.doc.loop, self.audio.loop_enabled)
        self.audio.doc_changed(cs)
        self.analysis.on_doc_changed()
        self.ai_ui.on_doc_changed()
        self._update_position()
        self._update_edit_actions()

    def run_command(self, cmd) -> bool:
        if self.session is None:
            return False
        try:
            self.session.history.execute(cmd)
            return True
        except ValidationFailed as e:
            self.statusBar().showMessage(tr("status.rejected", reason=e.messages()[0]), 6000)
            log.info(tr("log.command_rejected", problems=str(e.problems[:3])))
            return False

    def undo(self):
        if self.session and self.session.history.can_undo():
            self.session.history.undo()

    def redo(self):
        if self.session and self.session.history.can_redo():
            try:
                self.session.history.redo()
            except ValidationFailed as e:
                self.statusBar().showMessage(tr("status.rejected", reason=e.messages()[0]), 6000)

    # ------------------------------------------------------------ 선택
    def _preview_note(self, pitch: int, velocity: int):
        doc = self.session.doc if self.session else None
        c = doc.clips.get(self.sel_clip) if (doc and self.sel_clip) else None
        if c is not None:
            self.audio.preview(c.track_id, pitch, velocity)

    def _on_track_selected(self, tid: str):
        self.sel_track = tid
        self.library_ui.refresh()
        if self.session is not None and tid in self.session.doc.tracks:
            self.keyboard.keys.release_all()
            self.keyboard.set_target(self.session.doc.tracks[tid].name)
        self.inspector.show_selection(self.session.doc if self.session else None, tid, None, [])
        self.automation.refresh()
        self._update_edit_actions()

    _synth = None

    def show_synth(self) -> None:
        """고른 트랙의 신시사이저 음색 창. 창을 열기만 해서는 트랙의 악기가 바뀌지 않는다."""
        if self.session is None or self.sel_track not in self.session.doc.tracks or self.session.doc.tracks[self.sel_track].kind != "instrument":
            self.statusBar().showMessage(tr("synth.no_track"), 6000)
            return
        if self._synth is not None:
            self._synth.close()
        self._synth = SynthDialog(self, self.sel_track)
        self._synth.show()

    def set_simple(self, on: bool) -> None:
        """초보자·전문가 모드. 보이는 조절만 바뀌고 프로젝트는 바뀌지 않는다."""
        self.ctx.settings.update(simple_mode=on)
        self.inspector.set_simple(on)

    def _on_clip_selected(self, cid: str):
        self.sel_clip = cid
        self.piano.canvas.set_clip(cid)
        self.library_ui.schedule_check()
        self.piano.center_on_notes()
        self.inspector.show_selection(self.session.doc, self.sel_track, cid, [])
        self._update_position()
        self._update_edit_actions()

    def _open_clip(self, cid: str):
        self._on_clip_selected(cid)
        self.piano.focus_editor()

    def _on_notes_selected(self, ids: list):
        self.sel_notes = list(ids)
        if self.session:
            self.inspector.show_selection(self.session.doc, self.sel_track, self.sel_clip, self.sel_notes)
        self._update_position()
        self._update_edit_actions()

    def _on_piano_edit(self, kind: str, value):
        if kind == "move":
            ids, dt, dp = value
            self.run_command((MoveInScale if self.piano.toggles["lock"].isChecked() else MoveNotes)(ids, dt, dp))
        elif kind == "command":           # 드럼·프렛보드 화면이 만든 명령
            self.run_command(value)
        elif kind in ("velocity", "velocities"):
            self.editor.notes_edit(kind, value)
        elif kind == "resize":
            ids, dl = value
            self.run_command(ResizeNotes(ids, delta_tick=dl))
        elif kind == "delete":
            self.run_command(DeleteNotes(value))
        elif kind == "add" and self.sel_clip:
            pitch, start, length = value
            pitch = self.editor.locked_pitch(pitch, start)
            nid = new_id()
            if self.run_command(AddNotes([Note(id=nid, clip_id=self.sel_clip, pitch=pitch, start_tick=start,
                                               length_tick=length, velocity=96)])):
                self.piano.canvas.selected = {nid}
                self._on_notes_selected([nid])

    def delete_selection(self):
        if self.sel_notes:
            self.run_command(DeleteNotes(self.sel_notes))

    # ------------------------------------------------------------ 트랙·클립
    def add_track(self):
        if self.session is None:
            return
        doc = self.session.doc
        t = Track(id=new_id(), name=tr("track.default_name", n=len(doc.track_order) + 1), category="keys")
        bar = doc.meter_map.ticks_per_bar(doc.meter_map.points[0])
        c = Clip(id=new_id(), track_id=t.id, name="", start_tick=0, length_tick=bar * 8)
        idx = doc.track_order.index(self.sel_track) + 1 if self.sel_track in doc.track_order else None
        if self.run_command(CompositeCommand([AddTrack(t, idx), AddClip(c)], "cmd.add_track", name=t.name)):
            self.timeline.canvas.sel_track = t.id
            self.timeline.canvas.sel_clip = c.id
            self._on_track_selected(t.id)
            self._on_clip_selected(c.id)

    def add_clip(self):
        if self.session is None or self.sel_track is None:
            return
        doc = self.session.doc
        clips = doc.clips_in_track(self.sel_track)
        start = max((c.start_tick + c.length_tick for c in clips), default=0)
        bar = doc.meter_map.ticks_per_bar(doc.meter_map.at(start))
        c = Clip(id=new_id(), track_id=self.sel_track, name="", start_tick=start, length_tick=bar * 4)
        if self.run_command(AddClip(c)):
            self.timeline.canvas.sel_clip = c.id
            self._on_clip_selected(c.id)

    def delete_track(self):
        if self.session and self.sel_track:
            name = self.session.doc.tracks[self.sel_track].name
            if QMessageBox.question(self, tr("action.track.delete"), tr("confirm.delete_track", name=name)) == QMessageBox.Yes:
                self.run_command(DeleteTrack(self.sel_track))

    def move_track(self, delta: int):
        if self.session and self.sel_track:
            order = self.session.doc.track_order
            i = order.index(self.sel_track) + delta
            if 0 <= i < len(order):
                self.run_command(MoveTrack(self.sel_track, i))

    # ------------------------------------------------------------ 시간 맵(재생 컨트롤 영역)
    def _timing_with(self, **changes) -> Timing:
        tm = self.session.doc.timing
        return tm.model_copy(update=changes)

    def _tempo_edited(self, bpm: float):
        if self.session is None:
            return
        tempo = list(self.session.doc.timing.tempo)
        if abs(tempo[0].bpm - bpm) < 1e-9:
            return
        tempo[0] = TempoPoint(tick=0, bpm=round(bpm, 2))
        if not self.run_command(SetTiming(self._timing_with(tempo=tuple(tempo)))):
            self._sync_transport()

    def _meter_edited(self, _i: int):
        if self.session is None:
            return
        n, d = (int(x) for x in self.meter.currentData().split("/"))
        meter = list(self.session.doc.timing.meter)
        meter[0] = MeterPoint(tick=0, numerator=n, denominator=d)
        if not self.run_command(SetTiming(self._timing_with(meter=tuple(meter)))):
            self._sync_transport()

    def _key_edited(self, _i: int):
        if self.session is None:
            return
        tonic, mode = self.key.currentData().split("|")
        keys = list(self.session.doc.timing.key)
        keys[0] = KeyPoint(tick=0, tonic=tonic, mode=mode)
        if not self.run_command(SetTiming(self._timing_with(key=tuple(keys)))):
            self._sync_transport()

    # ------------------------------------------------------------ 파일
    def _default_dir(self) -> str:
        s = self.ctx.settings.data
        if s.last_open_dir and Path(s.last_open_dir).is_dir():
            return s.last_open_dir
        docs = Path.home() / "Documents"
        return str((docs if docs.is_dir() else Path.home()) / "SONARIA")

    def _confirm_discard(self) -> bool:
        if self.session is None or not self.session.history.is_modified:
            return True
        r = QMessageBox.question(self, tr("dialog.unsaved"), tr("confirm.unsaved", name=self.session.doc.info.name),
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            try:
                self.session.save("close")
            except (OSError, SonariaError) as e:
                self._error(tr("error.save_failed"), e)
                return False
        return True

    def _release_session(self):
        old = self.session
        self._set_session(None)  # 화면이 옛 문서를 놓게 한 뒤
        if old is not None:
            old.close()  # 잠금은 바로 풀고
            # 메모리는 작업 스레드에서 조금씩 정리(큰 프로젝트를 닫을 때 GUI 멈춤 방지)
            def release(tok, prog):
                old.dispose(_yield)
                release_free_memory()  # 비운 메모리를 OS에 돌려준다(glibc). core/memtrim.py 참고

            self.ctx.tasks.submit("task.release", release)

    def close_project(self):
        if self._confirm_discard():
            self._release_session()

    def new_project(self):
        if not self._confirm_discard():
            return
        dlg = NewProjectDialog(self._default_dir(), self)
        if dlg.exec() != NewProjectDialog.Accepted:
            return
        v = dlg.values()
        if not v["name"]:
            return
        timing = Timing(tempo=(TempoPoint(tick=0, bpm=v["bpm"]),),
                        meter=(MeterPoint(tick=0, numerator=v["meter"][0], denominator=v["meter"][1]),),
                        key=(KeyPoint(tick=0, tonic=v["tonic"], mode=v["mode"]),))
        self.create_project(Path(v["dir"]), v["name"], new_document(v["name"], timing=timing))

    def create_project(self, parent: Path, name: str, doc=None) -> ProjectSession | None:
        self._release_session()
        try:
            parent.mkdir(parents=True, exist_ok=True)
            s = ProjectSession.create(parent, name, doc=doc, revisions_keep=self.ctx.settings.data.revisions_keep,
                                      undo_limit=self.ctx.settings.data.undo_limit)
        except (OSError, SonariaError) as e:
            self._error(tr("error.create_failed"), e)
            return None
        self.ctx.settings.update(last_open_dir=str(parent))
        self.ctx.settings.add_recent(str(s.root), s.doc.info.name)
        self._set_session(s)
        self.statusBar().showMessage(tr("status.created", path=str(s.root)), 6000)
        return s

    def sample_dialog(self):
        if not self._confirm_discard():
            return
        d = QFileDialog.getExistingDirectory(self, tr("dialog.choose_folder"), self._default_dir())
        if d:
            self.create_sample(Path(d))

    def create_sample(self, parent: Path) -> ProjectSession | None:
        doc = sample_project(tr("sample.project_name"))
        name = doc.info.name
        n = 2
        while (parent / name).exists():
            name = f"{doc.info.name} {n}"
            n += 1
        doc.info = doc.info.model_copy(update={"name": name})
        return self.create_project(parent, name, doc)

    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("action.file.open"), self._default_dir(),
                                              tr("file.filter_project", manifest=MANIFEST))
        if path:
            self.open_project(path)

    def open_project(self, path: str, force: bool = False):
        if self._loading or not self._confirm_discard():
            return
        self._release_session()
        self._loading = True
        self._update_edit_actions()
        s = self.ctx.settings.data

        def work(token, progress):
            # 읽는 동안 순환 GC를 멈추고(10만 개 객체를 만드는 중 전체 수집이 GIL을 수십~수백 ms 잡음),
            # 다 읽은 뒤 freeze로 문서 객체를 이후 수집 대상에서 뺀다. 프로젝트 객체에는 순환 참조가 없다.
            gc.disable()
            try:
                res = ProjectSession.open(Path(path), force=force, revisions_keep=s.revisions_keep,
                                          undo_limit=s.undo_limit, yield_fn=_yield)
            finally:
                gc.enable()
            gc.freeze()
            return res

        self.ctx.tasks.submit("task.open", work, on_done=lambda h: self._open_done(h, path))

    def _open_done(self, h, path: str):
        self._loading = False
        if h.state != "done":
            self._update_edit_actions()
            self._open_failed(path, h)
            return
        res: OpenResult = h.result
        s = res.session
        self.ctx.settings.data.last_open_dir = str(Path(path).parent)
        self.ctx.settings.add_recent(str(s.root), s.doc.info.name)  # 설정 파일은 한 번만 쓴다
        if res.autosave_available or res.crash_detected:
            when = res.autosave_available.get("saved_at") if res.autosave_available else None
            if res.autosave_available:
                box = QMessageBox(QMessageBox.Warning, tr("dialog.recovery"),
                                  tr("recovery.question", time=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(when))),
                                  parent=self)
                b_restore = box.addButton(tr("recovery.restore"), QMessageBox.AcceptRole)
                box.addButton(tr("recovery.keep_saved"), QMessageBox.RejectRole)
                box.exec()
                if box.clickedButton() is b_restore:
                    s.restore_autosave()
                    self.statusBar().showMessage(tr("status.recovered"), 8000)
            else:
                self.statusBar().showMessage(tr("status.crash_no_autosave"), 8000)
        self._set_session(s)
        notes = []
        if res.report.skipped:
            notes.append(tr("open.skipped", count=len(res.report.skipped), revision=res.report.loaded_revision or "-"))
        if res.report.manifest_recovered:
            notes.append(tr("open.manifest_recovered"))
        if res.report.migrated:
            notes.append(tr("open.migrated", source=res.report.migrated.get("from_schema", "")))
        if res.path_changed:
            notes.append(tr("open.path_changed"))
        if res.missing:
            lines = [tr("open.missing_item", kind=tr(f"resource.kind.{m.kind}"), path=m.path, reason=tr(f"resource.reason.{m.reason}"))
                     for m in res.missing[:10]]
            notes.append(tr("open.missing", count=len(res.missing)) + "\n" + "\n".join(lines) + "\n" + tr("open.missing_relink"))
        if notes:
            QMessageBox.information(self, tr("dialog.open_report"), "\n\n".join(notes))

    def _open_failed(self, path: str, h):
        e = h.exception
        if isinstance(e, ProjectLocked):
            if e.code == "error.lock.other_host":
                if QMessageBox.question(self, tr("dialog.locked"), e.message + "\n\n" + tr("lock.force_question")) \
                        == QMessageBox.Yes:
                    self.open_project(path, force=True)
                return
            QMessageBox.warning(self, tr("dialog.locked"), e.message)
        elif isinstance(e, ValidationFailed):
            QMessageBox.warning(self, tr("error.open_failed"), "\n".join(e.messages()[:5]))
        elif isinstance(e, (SchemaTooNew, SonariaError)):
            QMessageBox.warning(self, tr("error.open_failed"), e.message)
        elif isinstance(e, OSError):
            QMessageBox.warning(self, tr("error.open_failed"), tr("error.os", detail=type(e).__name__))
        elif h.state == "cancelled":
            self.statusBar().showMessage(tr("tasks.state.cancelled"), 4000)
        else:
            QMessageBox.warning(self, tr("error.open_failed"), tr("error.unknown"))

    def _remove_recent(self, path: str):
        self.ctx.settings.remove_recent(path)
        self.start.set_recent(self.ctx.settings.data.recent_projects)
        self._fill_recent_menu()

    def _fill_recent_menu(self):
        self.recent_menu.clear()
        items = self.ctx.settings.data.recent_projects
        for r in items:
            a = self.recent_menu.addAction(tr("start.recent_item", name=r.name or Path(r.path).name, path=r.path))
            a.triggered.connect(lambda _=False, p=r.path: self.open_project(p))
        if not items:
            a = self.recent_menu.addAction(tr("menu.recent_empty"))
            a.setEnabled(False)

    def save(self):
        if self.session is None or self._saving:
            return
        snap, token = self.session.snapshot()
        self._saving = True
        self._update_edit_actions()
        sess = self.session
        self.ctx.tasks.submit("task.save", lambda tok, prog: sess.save_snapshot(snap, token, "save", _yield),
                              on_done=self._save_done)

    def _save_done(self, h):
        self._saving = False
        if h.state == "done":
            self.statusBar().showMessage(tr("status.saved_revision", revision=h.result), 5000)
        else:
            QMessageBox.warning(self, tr("error.save_failed"), tr("error.save_detail", detail=h.error or "-"))
        self._update_edit_actions()
        if self._close_after_save and h.state == "done":
            self.close()

    def save_as(self):
        if self.session is None:
            return
        d = QFileDialog.getExistingDirectory(self, tr("dialog.choose_folder"), self._default_dir())
        if not d:
            return
        from PySide6.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, tr("action.file.save_as"), tr("field.project_name"),
                                        text=tr("project.copy_name", name=self.session.doc.info.name))
        if ok and name.strip():
            self.save_as_to(Path(d), name.strip())

    def save_as_to(self, parent: Path, name: str) -> ProjectSession | None:
        try:
            new = self.session.save_as(parent, name)
        except (OSError, SonariaError) as e:
            self._error(tr("error.save_failed"), e)
            return None
        self.session.close()
        self.ctx.settings.add_recent(str(new.root), new.doc.info.name)
        self._set_session(new)
        self.statusBar().showMessage(tr("status.saved_as", path=str(new.root)), 6000)
        return new

    def _autosave_tick(self):
        s = self.session
        if s is None or self._saving or not s.needs_autosave():
            return
        snap = s.doc.snapshot()
        self.ctx.tasks.submit("task.autosave", lambda tok, prog: s.autosave_snapshot(snap, _yield),
                              on_done=lambda h: self._update_title())

    # ------------------------------------------------------------ 작업·엔진
    def _on_task_changed(self, _h):
        n = self.ctx.tasks.manager.active_count()
        self.lbl_tasks.setText(tr("status.tasks", count=n))

    def _on_engine_status(self, st):
        if st is None:
            self.lbl_engine.setText(tr("status.engine.disabled"))
            ok = False
        elif st.available:
            self.lbl_engine.setText(tr("status.engine.ok", backends=", ".join(st.backends)))
            self.lbl_engine.setToolTip(tr("status.engine.path", path=st.path))
            ok = True
        else:
            self.lbl_engine.setText(tr("status.engine.missing") if st.error_key != "engine.status.loading"
                                    else tr("engine.status.loading"))
            self.lbl_engine.setToolTip(tr(st.error_key) if st.error_key else "")
            ok = False
        for aid in ("tools.engine_test", "tools.engine_timecheck"):
            self.actions_[aid].setEnabled(ok)
            self.actions_[aid].setToolTip("" if ok else tr("engine.needs_engine"))
        if ok and self.ctx.engine is not None:
            self.audio.attach(self.ctx.engine.worker.module)
        self.update_audio_actions()

    def engine_test(self):
        if self.ctx.engine is not None:
            self._render_pending = True
            self.statusBar().showMessage(tr("engine.test_running"), 3000)
            self.ctx.engine.render_test(2.0)

    def engine_timecheck(self):
        if self.ctx.engine is None or self.session is None:
            return
        doc = self.session.doc
        ticks = sorted({p.tick for p in doc.timing.tempo} | {doc.absolute_tick(n) for n in list(doc.notes.values())[:2000]})
        self._timecheck_expect = {t: doc.tempo_map.tick_to_sample(t) for t in ticks}
        self._timecheck_pending = True
        self.ctx.engine.time_check(doc.timing.tempo, doc.timing.sample_rate, ticks)

    def _on_engine_result(self, kind: str, r: dict):
        """이 창이 요청한 엔진 작업의 결과만 표시한다(다른 곳에서 부른 엔진 작업에는 반응하지 않음)."""
        flag = {"render_test": "_render_pending", "time_check": "_timecheck_pending"}.get(kind)
        if not flag or not getattr(self, flag, False):
            return
        setattr(self, flag, False)
        if not r.get("ok"):
            self.statusBar().showMessage(tr(r.get("error_key", "engine.error.call")), 6000)
            return
        if kind == "render_test":
            import math

            db = 20 * math.log10(r["peak"]) if r["peak"] > 0 else -240.0
            self.statusBar().showMessage(tr("engine.test_done", seconds=r["seconds"], peak=f"{db:.1f}",
                                            elapsed=f"{r['elapsed']:.2f}"), 8000)
        elif kind == "time_check":
            exp = getattr(self, "_timecheck_expect", {})
            same = sum(1 for t, v in zip(r["ticks"], r["samples"]) if exp.get(t) == v)
            QMessageBox.information(self, tr("action.tools.engine_timecheck"),
                                    tr("engine.timecheck_result", same=same, total=len(r["ticks"])))

    # ------------------------------------------------------------ 대화 상자
    def show_settings(self):
        dlg = SettingsDialog(self.ctx.settings.data, self)
        if dlg.exec() == SettingsDialog.Accepted:
            v = dlg.values()
            self.ctx.settings.update(**v)
            self.autosave_timer.start(v["autosave_interval_s"] * 1000)
            if self.session:
                self.session.history.limit = v["undo_limit"]
                self.session.store.revisions_keep = v["revisions_keep"]

    def show_shortcuts(self):
        dlg = ShortcutsDialog(self.ctx.shortcuts, self)
        if dlg.exec() == ShortcutsDialog.Accepted:
            self.ctx.settings.update(shortcut_overrides=dict(self.ctx.shortcuts.overrides))
            self._apply_shortcuts()

    def show_theme_editor(self):
        dlg = ThemeEditorDialog(self.ctx.themes, self.ctx.settings.data.theme_id, self)
        dlg.theme_applied.connect(self.set_theme)
        dlg.exec()
        self._fill_theme_menu()

    def show_tasks(self):
        TasksDialog(self.ctx.tasks, self).exec()

    def show_history(self):
        if self.session:
            saved = self.session.edit_log.read()
            fresh = [e for e in self.session.history.entries if e.seq > self.session.history.logged_seq]
            HistoryDialog(fresh, self, saved).exec()

    def diagnostics_text(self) -> str:
        extra = {"log_file": self.ctx.log_file}
        if self.session:
            extra["project"] = {"revision": self.session.current_revision, "notes": len(self.session.doc.notes),
                                "tracks": len(self.session.doc.tracks), "modified": self.session.history.is_modified}
        return as_text(collect(self.ctx.paths, self.ctx.engine.status if self.ctx.engine else None, self.ctx.fonts,
                               self.ctx.settings.warnings, extra))

    def show_diagnostics(self):
        TextDialog(tr("dialog.diagnostics"), self.diagnostics_text(), self).exec()

    def show_about(self):
        TextDialog(tr("dialog.about"), about_text(self.ctx.fonts), self).exec()

    def set_theme(self, theme_id: str):
        theme = self.ctx.themes.get(theme_id)
        self.ctx.palette = apply_theme(self.ctx.app, theme, self.ctx.fonts)
        self.timeline.canvas.set_palette(self.ctx.palette)
        self.piano.canvas.set_palette(self.ctx.palette)
        self.mixer.set_palette(self.ctx.palette)
        self.keyboard.keys.set_palette(self.ctx.palette)
        self.ctx.settings.update(theme_id=theme["id"])
        for act in self.theme_group.actions():
            act.setChecked(act.objectName() == f"theme:{theme['id']}")

    def _error(self, title: str, e: Exception):
        msg = e.message if isinstance(e, SonariaError) else tr("error.os", detail=f"{type(e).__name__}")
        log.warning(tr("log.error_dialog", title=title, detail=repr(e)))
        QMessageBox.warning(self, title, msg)

    # ------------------------------------------------------------ 종료
    def closeEvent(self, ev):
        if self._saving:
            self._close_after_save = True
            ev.ignore()
            return
        if not self._confirm_discard():
            ev.ignore()
            return
        self.save_layout()
        self.audio.shutdown()
        if self.session is not None:
            self.session.close()
        ev.accept()
