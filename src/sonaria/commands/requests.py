"""선언형 편집 요청(JSON) → 검증 → 명령. 사용자 편집 도구와 AI 제안(STEP 7)이 같이 쓰는 검증 계층.

요청은 스키마(형식·범위·알 수 없는 필드 금지)로 먼저 거르고, 문서 기준 검증(참조·보호·위치)은 명령의 validate가 한다.
base_version이 있으면 문서 버전과 같아야 한다(오래된 제안 거부).
"""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from ..core.errors import ValidationFailed
from ..model.document import ProjectDocument
from ..model.entities import Id, Note, NoteExpression, Track, TrackCategory, TrackKind, new_id
from .base import CompositeCommand, EditPolicy
from .edits import AddNotes, AddTrack, DeleteNotes, DeleteTrack, MoveNotes, MoveTrack, ResizeNotes, SetExpression


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class AddNoteOp(_Op):
    op: Literal["add_note"]
    note_id: Id | None = None
    clip_id: Id
    pitch: int = Field(ge=0, le=127)
    start_tick: int = Field(ge=0)
    length_tick: int = Field(gt=0)
    velocity: int = Field(default=96, ge=1, le=127)


class DeleteNoteOp(_Op):
    op: Literal["delete_note"]
    note_id: Id


class MoveNoteOp(_Op):
    op: Literal["move_note"]
    note_id: Id
    delta_tick: int = Field(default=0, ge=-100_000_000, le=100_000_000)
    delta_pitch: int = Field(default=0, ge=-127, le=127)


class ResizeNoteOp(_Op):
    op: Literal["resize_note"]
    note_id: Id
    length_tick: int = Field(gt=0, le=100_000_000)


class SetExpressionOp(_Op):
    op: Literal["set_expression"]
    note_id: Id
    timing_offset_ms: float = Field(default=0.0, ge=-500.0, le=500.0)
    length_scale: float = Field(default=1.0, gt=0.0, le=4.0)
    velocity: int | None = Field(default=None, ge=1, le=127)
    articulation: str | None = Field(default=None, max_length=64)


class AddTrackOp(_Op):
    op: Literal["add_track"]
    track_id: Id | None = None
    name: str = Field(min_length=1, max_length=128)
    kind: TrackKind = "instrument"
    category: TrackCategory = "keys"
    index: int | None = Field(default=None, ge=0)


class DeleteTrackOp(_Op):
    op: Literal["delete_track"]
    track_id: Id


class MoveTrackOp(_Op):
    op: Literal["move_track"]
    track_id: Id
    index: int = Field(ge=0)


Operation = Annotated[Union[AddNoteOp, DeleteNoteOp, MoveNoteOp, ResizeNoteOp, SetExpressionOp, AddTrackOp,
                            DeleteTrackOp, MoveTrackOp], Field(discriminator="op")]


class EditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
    schema_version: Literal[1] = 1
    base_version: int | None = None
    source: Literal["user", "ai"] = "user"
    operations: list[Operation] = Field(min_length=1, max_length=10_000)


_REQ = TypeAdapter(EditRequest)


def parse_request(data: bytes | str | dict) -> EditRequest:
    try:
        if isinstance(data, dict):
            return _REQ.validate_python(data)
        return _REQ.validate_json(data)
    except ValidationError as e:
        problems = [("error.request.schema", {"where": ".".join(map(str, err["loc"]))[:120], "detail": err["type"]})
                    for err in e.errors()[:20]]
        raise ValidationFailed(problems) from None


def build_command(doc: ProjectDocument, req: EditRequest, policy: EditPolicy | None = None,
                  id_factory=new_id) -> CompositeCommand:
    """요청을 복합 명령 하나로 바꾼다. 새 ID는 여기서 정한다(다시 실행 때 같은 결과)."""
    policy = policy or EditPolicy(source=req.source)
    if req.base_version is not None and req.base_version != doc.version:
        raise ValidationFailed([("error.request.stale", {"base": req.base_version, "current": doc.version})])
    if len(req.operations) > policy.max_operations:
        raise ValidationFailed([("error.cmd.too_many", {"count": len(req.operations), "limit": policy.max_operations})])
    children = []
    for op in req.operations:
        if isinstance(op, AddNoteOp):
            children.append(AddNotes([Note(id=op.note_id or id_factory(), clip_id=op.clip_id, pitch=op.pitch,
                                           start_tick=op.start_tick, length_tick=op.length_tick, velocity=op.velocity)]))
        elif isinstance(op, DeleteNoteOp):
            children.append(DeleteNotes([op.note_id]))
        elif isinstance(op, MoveNoteOp):
            children.append(MoveNotes([op.note_id], op.delta_tick, op.delta_pitch))
        elif isinstance(op, ResizeNoteOp):
            children.append(ResizeNotes([op.note_id], length_tick=op.length_tick))
        elif isinstance(op, SetExpressionOp):
            children.append(SetExpression(op.note_id, NoteExpression(
                note_id=op.note_id, timing_offset_ms=op.timing_offset_ms, length_scale=op.length_scale,
                velocity=op.velocity, articulation=op.articulation)))
        elif isinstance(op, AddTrackOp):
            children.append(AddTrack(Track(id=op.track_id or id_factory(), name=op.name, kind=op.kind,
                                           category=op.category), op.index))
        elif isinstance(op, DeleteTrackOp):
            children.append(DeleteTrack(op.track_id))
        elif isinstance(op, MoveTrackOp):
            children.append(MoveTrack(op.track_id, op.index))
    return CompositeCommand(children, "cmd.request", count=len(children))


def preview(doc: ProjectDocument, cmd: CompositeCommand, policy: EditPolicy) -> list[tuple[str, dict]]:
    """문서를 바꾸지 않고 요청 전체를 검증한다(적용해 보고 되돌림). 문제 목록을 돌려준다."""
    from .base import Tx

    tx = Tx(doc)
    tx.policy = policy
    try:
        problems = cmd.validate(doc, policy)
        if problems:
            return problems
        cmd.run(doc, tx)
        return []
    except ValidationFailed as e:
        return e.problems
    finally:
        tx.rollback()
