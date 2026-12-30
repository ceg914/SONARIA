"""동작(메뉴·단축키) 정의. 구현되지 않은 동작은 planned_step을 적고 비활성으로 만든다(동작하는 척하지 않음)."""
from __future__ import annotations

from dataclasses import dataclass

from ..core.shortcuts import ShortcutAction


@dataclass(frozen=True)
class ActionSpec:
    id: str
    label_key: str
    shortcut: str = ""
    planned_step: int | None = None  # 개발 예정 단계. None이면 구현됨
    context: str = "window"


ACTIONS: list[ActionSpec] = [
    # 파일
    ActionSpec("file.new", "action.file.new", "Ctrl+N"),
    ActionSpec("file.open", "action.file.open", "Ctrl+O"),
    ActionSpec("file.save", "action.file.save", "Ctrl+S"),
    ActionSpec("file.save_as", "action.file.save_as", "Ctrl+Shift+S"),
    ActionSpec("file.close", "action.file.close", "Ctrl+W"),
    ActionSpec("file.sample", "action.file.sample"),
    ActionSpec("file.import_score", "action.file.import_score"),
    ActionSpec("file.export_score", "action.file.export_score"),
    ActionSpec("file.workspace", "action.file.workspace"),
    ActionSpec("file.import_midi", "action.file.import_midi", "Ctrl+Shift+I"),
    ActionSpec("file.import_audio", "action.file.import_audio"),
    ActionSpec("file.export_midi", "action.file.export_midi"),
    ActionSpec("file.export_audio", "action.file.export_audio", "Ctrl+E"),
    ActionSpec("file.quit", "action.file.quit", "Ctrl+Q"),
    # 편집
    ActionSpec("edit.undo", "action.edit.undo", "Ctrl+Z"),
    ActionSpec("edit.redo", "action.edit.redo", "Ctrl+Y"),
    ActionSpec("edit.delete", "action.edit.delete", "Delete", context="editor"),
    ActionSpec("edit.select_all", "action.edit.select_all", "Ctrl+A", context="editor"),
    ActionSpec("edit.duplicate", "action.edit.duplicate", "Ctrl+D"),
    ActionSpec("edit.quantize", "action.edit.quantize", "Ctrl+U"),
    ActionSpec("edit.split", "action.edit.split", "Ctrl+K"),
    ActionSpec("edit.join", "action.edit.join", "Ctrl+J"),
    ActionSpec("edit.timing", "action.edit.timing", "Ctrl+Shift+T"),
    ActionSpec("edit.chords", "action.edit.chords", "Ctrl+Shift+H"),
    ActionSpec("edit.chord_notes", "action.edit.chord_notes"),
    ActionSpec("edit.patterns", "action.edit.patterns", "Ctrl+Shift+B"),
    ActionSpec("edit.fit_scale", "action.edit.fit_scale"),
    ActionSpec("edit.history", "action.edit.history", "Ctrl+H"),
    # 트랙
    ActionSpec("track.add", "action.track.add", "Ctrl+T"),
    ActionSpec("track.delete", "action.track.delete", "Ctrl+Shift+Delete"),
    ActionSpec("track.up", "action.track.up", "Alt+Up"),
    ActionSpec("track.down", "action.track.down", "Alt+Down"),
    ActionSpec("track.add_clip", "action.track.add_clip", "Ctrl+Shift+N"),
    ActionSpec("track.synth", "action.track.synth"),
    # 재생(STEP 2)
    ActionSpec("transport.play", "action.transport.play", "Space"),
    ActionSpec("transport.stop", "action.transport.stop", "Ctrl+Space"),
    ActionSpec("transport.rewind", "action.transport.rewind", "Home"),
    ActionSpec("transport.loop", "action.transport.loop", "L"),
    ActionSpec("transport.metronome", "action.transport.metronome", "Ctrl+M"),
    ActionSpec("transport.panic", "action.transport.panic", "Ctrl+Shift+P"),
    # 보기
    ActionSpec("view.reset_layout", "action.view.reset_layout"),
    ActionSpec("view.automation", "action.view.automation"),
    ActionSpec("view.simple", "action.view.simple"),
    ActionSpec("view.score", "action.view.score"),
    # 도구
    ActionSpec("tools.settings", "action.tools.settings", "Ctrl+,"),
    ActionSpec("tools.shortcuts", "action.tools.shortcuts"),
    ActionSpec("tools.theme_editor", "action.tools.theme_editor"),
    ActionSpec("tools.tasks", "action.tools.tasks"),
    ActionSpec("tools.diagnostics", "action.tools.diagnostics"),
    ActionSpec("tools.audio_settings", "action.tools.audio_settings"),
    ActionSpec("tools.effect_chain", "action.tools.effect_chain"),
    ActionSpec("tools.engine_test", "action.tools.engine_test"),
    ActionSpec("tools.engine_timecheck", "action.tools.engine_timecheck"),
    ActionSpec("tools.library_manager", "action.tools.library_manager"),
    ActionSpec("tools.analysis", "action.tools.analysis", "Ctrl+Shift+A"),
    ActionSpec("tools.game", "action.tools.game"),
    ActionSpec("tools.ai", "action.tools.ai", "Ctrl+Shift+G"),
    # 도움말
    ActionSpec("help.about", "action.help.about", "F1"),
]


def shortcut_actions() -> list[ShortcutAction]:
    return [ShortcutAction(a.id, a.label_key, a.shortcut, a.context) for a in ACTIONS]


def spec(action_id: str) -> ActionSpec:
    for a in ACTIONS:
        if a.id == action_id:
            return a
    raise KeyError(action_id)
