"""명령 기반 편집의 바탕: 트랜잭션 기록(Tx), 명령, 복합 명령, 실행 취소 기록, 변경 내역.

원칙
- 명령은 만들 때 모든 값을 정한다(새 ID 포함). 같은 상태에서 다시 적용하면 같은 결과가 나와야 다시 실행이 정확하다.
- 문서는 `Tx`를 거쳐서만 바꾼다. Tx는 바꾸기 전 값을 기록하므로, 적용 도중 예외가 나도 기록을 거꾸로 되돌려
  원래 상태로 돌아간다. 실행 취소도 같은 기록을 되돌린다.
- 검증(validate)은 문서를 바꾸지 않는다. 검증에 걸리면 문서와 실행 취소 기록은 그대로다.
"""
from __future__ import annotations

import itertools
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..core.errors import ValidationFailed
from ..model.document import ChangeSet, ProjectDocument

log = logging.getLogger("sonaria.commands")

Problems = list[tuple[str, dict]]


@dataclass
class EditPolicy:
    """편집 권한. 사용자 직접 편집과 AI 제안(STEP 7)이 같은 검증 계층을 쓰고 정책만 다르다."""
    source: str = "user"           # user / ai
    allow_protected: bool = False  # 보호 음표·트랙 수정 허용
    max_operations: int = 1_000_000


class Tx:
    """문서 변경 기록. 각 기본 조작은 되돌리는 방법을 남긴다."""

    def __init__(self, doc: ProjectDocument):
        self.doc = doc
        self.log: list[tuple[str, Any, Any]] = []
        self.cs = ChangeSet()

    # 음표
    def put_note(self, n):
        old = self.doc.put_note(n)
        self.log.append(("note", n.id, old))
        self.cs.notes.add(n.id)
        self.cs.clips.add(n.clip_id)
        if old is not None:
            self.cs.clips.add(old.clip_id)

    def del_note(self, note_id: str):
        old = self.doc.pop_note(note_id)
        self.log.append(("note", note_id, old))
        self.cs.notes.add(note_id)
        self.cs.clips.add(old.clip_id)
        return old

    # 표현
    def set_expression(self, note_id: str, e):
        old = self.doc.expressions.get(note_id)
        if e is None:
            self.doc.expressions.pop(note_id, None)
        else:
            self.doc.expressions[note_id] = e
        self.log.append(("expr", note_id, old))
        self.cs.notes.add(note_id)

    # 클립
    def put_clip(self, c):
        old = self.doc.put_clip(c)
        self.log.append(("clip", c.id, old))
        self.cs.clips.add(c.id)
        self.cs.tracks.add(c.track_id)

    def del_clip(self, clip_id: str):
        old = self.doc.pop_clip(clip_id)
        self.log.append(("clip", clip_id, old))
        self.cs.clips.add(clip_id)
        self.cs.tracks.add(old.track_id)
        return old

    # 트랙
    def insert_track(self, t, index: int):
        self.doc.insert_track(t, index)
        self.log.append(("track_ins", t.id, None))
        self.cs.tracks.add(t.id)

    def remove_track(self, track_id: str):
        t, idx = self.doc.remove_track_entry(track_id)
        self.log.append(("track_rm", track_id, (t, idx)))
        self.cs.tracks.add(track_id)
        return t, idx

    def replace_track(self, t):
        old = self.doc.tracks[t.id]
        self.doc.tracks[t.id] = t
        self.log.append(("track_rep", t.id, old))
        self.cs.tracks.add(t.id)

    def move_track(self, track_id: str, new_index: int):
        old_index = self.doc.track_order.index(track_id)
        self.doc.track_order.pop(old_index)
        self.doc.track_order.insert(new_index, track_id)
        self.log.append(("track_mv", track_id, old_index))
        self.cs.tracks.add(track_id)

    # 사전형 개체(믹스·자동화·악기·마커)
    def put_in(self, attr: str, key: str, value):
        d = getattr(self.doc, attr)
        old = d.get(key)
        if value is None:
            d.pop(key, None)
        else:
            d[key] = value
        self.log.append(("dict", (attr, key), old))
        self.cs.other = True

    # 단일 값(시간 맵·마스터·루프·확장)
    def set_attr(self, attr: str, value):
        old = getattr(self.doc, attr)
        if attr == "timing":
            self.doc.set_timing(value)
            self.cs.timing = True
        else:
            setattr(self.doc, attr, value)
            self.cs.other = True
        self.log.append(("attr", attr, old))

    def rollback(self) -> ChangeSet:
        doc = self.doc
        for kind, key, old in reversed(self.log):
            if kind == "note":
                if old is None:
                    doc.pop_note(key)
                else:
                    if key in doc.notes:
                        doc.pop_note(key)
                    doc.put_note(old)
            elif kind == "expr":
                if old is None:
                    doc.expressions.pop(key, None)
                else:
                    doc.expressions[key] = old
            elif kind == "clip":
                if old is None:
                    doc.pop_clip(key)
                else:
                    if key in doc.clips:
                        doc.pop_clip(key)
                    doc.put_clip(old)
            elif kind == "track_ins":
                doc.remove_track_entry(key)
            elif kind == "track_rm":
                t, idx = old
                doc.insert_track(t, idx)
            elif kind == "track_rep":
                doc.tracks[key] = old
            elif kind == "track_mv":
                doc.track_order.remove(key)
                doc.track_order.insert(old, key)
            elif kind == "dict":
                attr, k = key
                d = getattr(doc, attr)
                if old is None:
                    d.pop(k, None)
                else:
                    d[k] = old
            elif kind == "attr":
                if key == "timing":
                    doc.set_timing(old)
                else:
                    setattr(doc, key, old)
        self.log.clear()
        return self.cs


class Command:
    """명령의 바탕 클래스. 하위 클래스는 validate와 run을 구현한다."""
    label_key = "cmd.generic"

    def label_params(self) -> dict:
        return {}

    def validate(self, doc: ProjectDocument, policy: EditPolicy) -> Problems:
        return []

    def run(self, doc: ProjectDocument, tx: Tx) -> None:
        raise NotImplementedError

    def summary(self) -> dict:
        return {"type": type(self).__name__}


class CompositeCommand(Command):
    """하위 명령을 순서대로 검증·적용한다. 하나라도 실패하면 이미 적용한 것까지 모두 되돌린다."""
    label_key = "cmd.composite"

    def __init__(self, children: list[Command], label_key: str | None = None, **label_params):
        self.children = list(children)
        if label_key:
            self.label_key = label_key
        self._params = label_params

    def label_params(self) -> dict:
        return self._params or {"count": len(self.children)}

    def validate(self, doc, policy) -> Problems:
        if len(self.children) > policy.max_operations:
            return [("error.cmd.too_many", {"count": len(self.children), "limit": policy.max_operations})]
        return []  # 하위 명령은 앞 명령이 적용된 상태에서 run 중에 검증한다

    def run(self, doc, tx: Tx) -> None:
        policy = getattr(tx, "policy", EditPolicy())
        for child in self.children:
            problems = child.validate(doc, policy)
            if problems:
                raise ValidationFailed(problems)
            child.run(doc, tx)

    def summary(self) -> dict:
        kinds: dict[str, int] = {}
        for c in self.children:
            kinds[type(c).__name__] = kinds.get(type(c).__name__, 0) + 1
        return {"type": "CompositeCommand", "children": kinds}


@dataclass
class HistoryEntry:
    seq: int
    at: float
    action: str  # do / undo / redo
    label_key: str
    label_params: dict
    summary: dict
    doc_version: int


@dataclass
class _Done:
    token: int
    command: Command
    tx: Tx
    size: int = 0


ENTRY_BYTES = 1000   # 바뀐 개체 하나의 이전·새 객체와 기록. 음표 10만 개 이동 한 번이 97 MB였다(S2-09f)


class CommandHistory:
    """실행·실행 취소·다시 실행과 변경 내역."""

    def __init__(self, doc: ProjectDocument, limit: int = 1000, log_limit: int = 5000, byte_limit: int = 256 * 1024 * 1024):
        self.doc = doc
        self.byte_limit = byte_limit   # 되돌리기에 쓰는 메모리의 어림 한도. 가장 최근 단계는 한도를 넘어도 남긴다
        self.bytes = 0
        self.dropped = 0
        self.limit = limit
        self.log_limit = log_limit
        self.undo_stack: list[_Done] = []
        self.redo_stack: list[Command] = []
        self.entries: list[HistoryEntry] = []
        self._seq = itertools.count(1)
        self._tokens = itertools.count(1)
        self._base_token = 0  # 기록 맨 아래의 상태
        self._saved_token: int | None = 0  # 0 = 처음 상태가 저장된 상태
        self.listeners: list = []
        self.logged_seq = 0   # 파일에 적은 마지막 번호(storage/edit_log.py)

    # ---- 저장 상태
    def _top_token(self) -> int:
        return self.undo_stack[-1].token if self.undo_stack else self._base_token

    def mark_saved(self) -> None:
        self._saved_token = self._top_token()

    def mark_unsaved(self) -> None:
        self._saved_token = None

    @property
    def is_modified(self) -> bool:
        return self._saved_token != self._top_token()

    # ---- 실행
    def _apply(self, cmd: Command, policy: EditPolicy) -> Tx:
        problems = cmd.validate(self.doc, policy)
        if problems:
            raise ValidationFailed(problems)
        tx = Tx(self.doc)
        tx.policy = policy  # 복합 명령의 하위 검증에 쓴다
        try:
            cmd.run(self.doc, tx)
        except BaseException:
            tx.rollback()  # 원본 보존: 도중에 실패해도 적용 전 상태로
            raise
        return tx

    def _push(self, cmd: Command, tx: Tx) -> None:
        size = ENTRY_BYTES * (len(tx.log) + 2)
        self.undo_stack.append(_Done(next(self._tokens), cmd, tx, size))
        self.bytes += size
        while len(self.undo_stack) > max(1, self.limit) or (self.bytes > self.byte_limit and len(self.undo_stack) > 1):
            old = self.undo_stack.pop(0)
            self.bytes -= old.size
            self.dropped += 1
            if self._saved_token == self._base_token:
                self._saved_token = None  # 저장 시점이 기록 밖으로 밀려남
            self._base_token = old.token  # 이제 여기까지만 되돌릴 수 있다. 처음 상태(0)와 같다고 보면 저장 안 한 변경을 놓친다

    def execute(self, cmd: Command, policy: EditPolicy | None = None) -> None:
        tx = self._apply(cmd, policy or EditPolicy())
        self._push(cmd, tx)
        self.redo_stack.clear()
        self._record("do", cmd)
        self.doc.touch(tx.cs)
        self._notify()

    def can_undo(self) -> bool:
        return bool(self.undo_stack)

    def can_redo(self) -> bool:
        return bool(self.redo_stack)

    def undo(self) -> Command | None:
        if not self.undo_stack:
            return None
        done = self.undo_stack.pop()
        self.bytes -= done.size
        cs = done.tx.rollback()
        self.redo_stack.append(done.command)
        self._record("undo", done.command)
        self.doc.touch(cs)
        self._notify()
        return done.command

    def redo(self) -> Command | None:
        if not self.redo_stack:
            return None
        cmd = self.redo_stack.pop()
        try:
            tx = self._apply(cmd, EditPolicy(allow_protected=True))  # 이미 한 번 허용된 명령
        except Exception:
            self.redo_stack.append(cmd)
            raise
        self._push(cmd, tx)
        self._record("redo", cmd)
        self.doc.touch(tx.cs)
        self._notify()
        return cmd

    def clear(self) -> None:
        self.undo_stack.clear()
        self.bytes = 0
        self.redo_stack.clear()
        self._base_token = self._saved_token = 0
        self._notify()

    def next_undo_label(self) -> tuple[str, dict] | None:
        if not self.undo_stack:
            return None
        c = self.undo_stack[-1].command
        return c.label_key, c.label_params()

    def next_redo_label(self) -> tuple[str, dict] | None:
        if not self.redo_stack:
            return None
        c = self.redo_stack[-1]
        return c.label_key, c.label_params()

    def _record(self, action: str, cmd: Command) -> None:
        self.entries.append(HistoryEntry(next(self._seq), time.time(), action, cmd.label_key, cmd.label_params(),
                                         cmd.summary(), self.doc.version + 1))
        if len(self.entries) > self.log_limit:
            del self.entries[: len(self.entries) - self.log_limit]
        log.debug("편집 %s: %s", action, cmd.label_key)

    def note(self, action: str, label_key: str, **label_params) -> None:
        """명령이 아닌 일(자동 저장본 복구, 버전으로 되돌리기)을 내역에 적는다."""
        self.entries.append(HistoryEntry(next(self._seq), time.time(), action, label_key, label_params, {}, self.doc.version))

    def _notify(self) -> None:
        for fn in list(self.listeners):
            fn()
