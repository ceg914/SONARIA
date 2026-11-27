"""STEP 0 AI 편집 명령 PoC: 공통 스키마 → 로컬 검증 → 임시 사본 적용 → 승인 후 커밋.

- 공급자 응답(OpenAI/Anthropic/Gemini)은 adapters.py에서 이 공통 형식으로 바꾼다.
- 스키마 통과 ≠ 적용 가능. 존재 ID, 리비전, 범위, 보호, 값, 악기 지원 기능, 작업량을 따로 검사한다.
- 어떤 실패든 원본 프로젝트는 바뀌지 않는다. 임의 코드/셸/파일 조작 명령은 스키마에 존재하지 않는다.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from project_store import Note, PerformanceOverride, Project

MAX_OPERATIONS = 200
Mode = Literal["teacher", "performer", "arranger", "composer", "director"]


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class UpdatePerformance(_Op):
    type: Literal["update_performance"]
    note_id: str
    velocity: int | None = Field(default=None, ge=1, le=127)
    timing_offset_ms: float | None = Field(default=None, ge=-500, le=500)
    duration_scale: float | None = Field(default=None, gt=0, le=4)
    articulation: str | None = None


class AddNote(_Op):
    type: Literal["add_note"]
    track_id: str
    pitch: int = Field(ge=0, le=127)
    start_tick: int = Field(ge=0)
    length_tick: int = Field(gt=0)
    velocity: int = Field(ge=1, le=127)


class DeleteNote(_Op):
    type: Literal["delete_note"]
    note_id: str


class MoveNote(_Op):
    type: Literal["move_note"]
    note_id: str
    start_tick: int | None = Field(default=None, ge=0)
    pitch: int | None = Field(default=None, ge=0, le=127)


class SetTrackGain(_Op):
    type: Literal["set_track_gain"]
    track_id: str
    gain_db: float = Field(ge=-96, le=12)


Operation = Annotated[Union[UpdatePerformance, AddNote, DeleteNote, MoveNote, SetTrackGain], Field(discriminator="type")]


class Scope(_Op):
    track_ids: list[str]
    start_tick: int = Field(ge=0)
    end_tick: int = Field(gt=0)


class Suggestion(_Op):
    schema_version: Literal[1]
    base_revision: str
    mode: Mode
    scope: Scope
    operations: list[Operation] = Field(max_length=10_000)  # 작업량 상한은 아래 로컬 검증에서 별도 적용
    reason: str = Field(max_length=4000)
    warnings: list[str] = []


# 역할별 허용 명령(MASTER_SPEC 7장). 교사는 프로젝트를 바꾸지 않는다.
MODE_PERMISSIONS: dict[str, set[str]] = {
    "teacher": set(),
    "performer": {"update_performance"},
    "arranger": {"update_performance", "add_note", "delete_note", "move_note"},
    "composer": {"update_performance", "add_note", "delete_note", "move_note"},
    "director": {"update_performance", "add_note", "delete_note", "move_note", "set_track_gain"},
}


def suggestion_json_schema() -> dict:
    """공급자의 구조화 출력/도구 입력 스키마로 넘길 JSON Schema."""
    return Suggestion.model_json_schema()


class Rejected(Exception):
    def __init__(self, errors: list[dict]):
        super().__init__("; ".join(e["code"] for e in errors))
        self.errors = errors


def project_digest(p: Project) -> str:
    return hashlib.sha256(json.dumps(p.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


def parse(raw: dict | str) -> Suggestion:
    try:
        return Suggestion.model_validate_json(raw) if isinstance(raw, str) else Suggestion.model_validate(raw)
    except ValidationError as e:
        raise Rejected([{"code": "schema", "detail": err["msg"], "loc": list(err["loc"])} for err in e.errors()]) from None


def validate(s: Suggestion, project: Project, current_revision: str, capabilities: dict[str, dict]) -> None:
    """로컬 검증. capabilities: 트랙 ID → PatchCapabilities 요약(예: {"articulations": [...]})."""
    errs: list[dict] = []

    def err(code, **kw):
        errs.append({"code": code, **kw})

    if s.base_revision != current_revision:
        err("stale_revision", base=s.base_revision, current=current_revision)
    allowed = MODE_PERMISSIONS[s.mode]
    if len(s.operations) > MAX_OPERATIONS:
        err("too_many_operations", count=len(s.operations), max=MAX_OPERATIONS)
    tracks = {t.id: t for t in project.tracks}
    notes = {n.id: n for n in project.notes}
    if s.scope.end_tick <= s.scope.start_tick:
        err("bad_scope")
    for tid in s.scope.track_ids:
        if tid not in tracks:
            err("unknown_track_in_scope", track_id=tid)

    def in_scope(track_id: str, start: int, end: int) -> bool:
        return track_id in s.scope.track_ids and start >= s.scope.start_tick and end <= s.scope.end_tick

    for i, op in enumerate(s.operations):
        if op.type not in allowed:
            err("operation_not_allowed_for_mode", index=i, type=op.type, mode=s.mode)
            continue
        if op.type in ("update_performance", "delete_note", "move_note"):
            n = notes.get(op.note_id)
            if n is None:
                err("unknown_note", index=i, note_id=op.note_id)
                continue
            if n.protected or tracks[n.track_id].protected:
                err("protected_note", index=i, note_id=op.note_id)
                continue
            if not in_scope(n.track_id, n.start_tick, n.start_tick + n.length_tick):
                err("out_of_scope", index=i, note_id=op.note_id)
                continue
            if op.type == "update_performance":
                # 표현 결과가 음수 위치/길이 0이 되지 않는지(템포 맵의 첫 템포로 ms→tick 근사)
                if op.timing_offset_ms is not None:
                    ticks_per_ms = project.ppq * project.tempo_map[0].bpm / 60000.0
                    if n.start_tick + op.timing_offset_ms * ticks_per_ms < 0:
                        err("negative_position_after_offset", index=i, note_id=op.note_id)
                if op.duration_scale is not None and round(n.length_tick * op.duration_scale) < 1:
                    err("zero_length_after_scale", index=i, note_id=op.note_id)
                if op.articulation is not None:
                    supported = capabilities.get(n.track_id, {}).get("articulations", [])
                    if op.articulation not in supported:
                        err("unsupported_expression", index=i, articulation=op.articulation, supported=supported)
            if op.type == "move_note":
                new_start = op.start_tick if op.start_tick is not None else n.start_tick
                if not in_scope(n.track_id, new_start, new_start + n.length_tick):
                    err("out_of_scope_after_move", index=i, note_id=op.note_id)
        elif op.type == "add_note":
            if op.track_id not in tracks:
                err("unknown_track", index=i, track_id=op.track_id)
            elif tracks[op.track_id].protected:
                err("protected_track", index=i, track_id=op.track_id)
            elif not in_scope(op.track_id, op.start_tick, op.start_tick + op.length_tick):
                err("out_of_scope", index=i, track_id=op.track_id)
            else:
                rng = capabilities.get(op.track_id, {}).get("key_range")
                if rng and not (rng[0] <= op.pitch <= rng[1]):
                    err("pitch_outside_patch_range", index=i, pitch=op.pitch, key_range=rng)
        elif op.type == "set_track_gain":
            if op.track_id not in tracks:
                err("unknown_track", index=i, track_id=op.track_id)
    if errs:
        raise Rejected(errs)


def apply_to_copy(s: Suggestion, project: Project, id_seed: str) -> Project:
    """검증된 제안을 깊은 사본에 적용한다. 원본은 그대로 둔다. 결과도 Project 검증을 다시 통과해야 한다."""
    d = copy.deepcopy(project.model_dump())
    notes = {n["id"]: n for n in d["notes"]}
    perf = {p["note_id"]: p for p in d["performance"]}
    for i, op in enumerate(s.operations):
        if op.type == "update_performance":
            p = perf.setdefault(op.note_id, PerformanceOverride(note_id=op.note_id).model_dump())
            for f in ("velocity", "timing_offset_ms", "duration_scale", "articulation"):
                v = getattr(op, f)
                if v is not None:
                    p[f] = v
        elif op.type == "add_note":
            nid = f"ai-{hashlib.sha1(f'{id_seed}:{i}'.encode()).hexdigest()[:10]}"  # 결정적 새 ID
            d["notes"].append(Note(id=nid, track_id=op.track_id, pitch=op.pitch, start_tick=op.start_tick,
                                   length_tick=op.length_tick, velocity=op.velocity).model_dump())
        elif op.type == "delete_note":
            d["notes"] = [n for n in d["notes"] if n["id"] != op.note_id]
            perf.pop(op.note_id, None)
        elif op.type == "move_note":
            n = notes[op.note_id]
            if op.start_tick is not None:
                n["start_tick"] = op.start_tick
            if op.pitch is not None:
                n["pitch"] = op.pitch
        elif op.type == "set_track_gain":
            for t in d["tracks"]:
                if t["id"] == op.track_id:
                    t["gain_db"] = op.gain_db
    d["performance"] = list(perf.values())
    return Project.model_validate(d)


class SuggestionSession:
    """임시 분기 → 차이 확인 → 승인 시 커밋. 프로젝트가 바뀌면 오래된 제안은 stale."""

    def __init__(self, project: Project, revision: str, capabilities: dict):
        self.project = project
        self.revision = revision
        self.capabilities = capabilities
        self.pending: dict[str, tuple[Suggestion, Project]] = {}

    def propose(self, sid: str, raw) -> Project:
        s = parse(raw)
        validate(s, self.project, self.revision, self.capabilities)
        candidate = apply_to_copy(s, self.project, sid)
        self.pending[sid] = (s, candidate)
        return candidate

    def approve(self, sid: str, new_revision: str) -> Project:
        s, cand = self.pending.pop(sid)
        validate(s, self.project, self.revision, self.capabilities)  # 승인 시점 재검증
        self.project, self.revision = cand, new_revision
        for k in list(self.pending):  # 남은 제안은 base가 달라졌으므로 폐기
            self.pending.pop(k)
        return self.project

    def reject(self, sid: str) -> None:
        self.pending.pop(sid, None)


def diff(a: Project, b: Project) -> dict:
    na, nb = {n.id: n for n in a.notes}, {n.id: n for n in b.notes}
    pa, pb = {p.note_id: p for p in a.performance}, {p.note_id: p for p in b.performance}
    return {"added_notes": sorted(set(nb) - set(na)), "removed_notes": sorted(set(na) - set(nb)),
            "changed_notes": sorted(k for k in set(na) & set(nb) if na[k] != nb[k]),
            "changed_performance": sorted(k for k in set(pa) | set(pb) if pa.get(k) != pb.get(k)),
            "changed_tracks": sorted(t.id for t, u in zip(a.tracks, b.tracks) if t != u)}


def all_finite(x) -> bool:
    if isinstance(x, float):
        return math.isfinite(x)
    if isinstance(x, dict):
        return all(all_finite(v) for v in x.values())
    if isinstance(x, list):
        return all(all_finite(v) for v in x)
    return True


OPERATION_ADAPTER = TypeAdapter(Operation)
