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
    """공통 JSON Schema(Pydantic 생성 원본). 공급자에 넘길 때는 strict_schema(provider)를 쓴다."""
    return Suggestion.model_json_schema()


# 공급자 문서(2026-12-01 확인)에 맞춘 strict 스키마 변환. 로컬 검증(validate)은 변환과 무관하게 원본 규칙을 그대로 적용한다.
_DROP_COMMON = {"default", "title", "discriminator"}
_DROP = {
    # OpenAI Structured Outputs/strict: 모든 필드 required, 선택 필드는 null 허용 타입으로, additionalProperties false 필수,
    # oneOf 대신 anyOf, 문자열은 pattern/format만 지원(minLength/maxLength 미지원)
    "openai": _DROP_COMMON | {"minLength", "maxLength"},
    # Gemini: minLength/maxLength/minProperties/maxProperties는 무시된다고 명시, exclusiveMinimum/Maximum은 목록에 없음
    "gemini": _DROP_COMMON | {"minLength", "maxLength", "exclusiveMinimum", "exclusiveMaximum"},
    # Anthropic(structured outputs·strict tool use 공통 제한): oneOf·not·재귀 불가, 숫자 제약(minimum/maximum/multipleOf),
    # 문자열 길이, minItems 0/1 밖의 배열 제약 미지원, additionalProperties는 false만. 선택 필드는 required에서 빼서 표현
    "anthropic": _DROP_COMMON | {"minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
                                 "multipleOf", "maxItems", "minItems"},
}


def strict_schema(provider: str) -> dict:
    import copy as _copy

    src = _copy.deepcopy(Suggestion.model_json_schema())
    drop = _DROP[provider]

    def conv(node):
        if isinstance(node, list):
            return [conv(n) for n in node]
        if not isinstance(node, dict):
            return node
        node = {k: conv(v) for k, v in node.items() if k not in drop}
        if "oneOf" in node:
            node["anyOf"] = node.pop("oneOf")
        if provider == "gemini":
            for k, lo in (("exclusiveMinimum", "minimum"), ("exclusiveMaximum", "maximum")):
                pass  # 이미 제거됨(로컬 검증이 gt/lt를 강제)
        if node.get("type") == "object" and "properties" in node:
            req = set(node.get("required", []))
            props = {}
            for name, sch in node["properties"].items():
                if name not in req and provider == "openai":
                    # 선택 필드 → null 허용으로 바꾸고 required에 넣는다(OpenAI 문서 권장 방식)
                    if "anyOf" in sch and not any(x.get("type") == "null" for x in sch["anyOf"]):
                        sch = {**sch, "anyOf": sch["anyOf"] + [{"type": "null"}]}
                    elif "type" in sch and sch["type"] != "null" and "anyOf" not in sch:
                        sch = {**sch, "type": [sch["type"], "null"]} if isinstance(sch["type"], str) else sch
                props[name] = sch
            node["properties"] = props
            if provider == "openai":
                node["required"] = list(props)
            node["additionalProperties"] = False
        return node

    return conv(src)


def check_strict_rules(schema: dict, provider: str) -> list[str]:
    """문서 규칙 위반 목록(빈 목록이면 통과)."""
    errs = []

    def walk(n, path="$"):
        if isinstance(n, list):
            for i, x in enumerate(n):
                walk(x, f"{path}[{i}]")
            return
        if not isinstance(n, dict):
            return
        if "oneOf" in n:
            errs.append(f"{path}: oneOf 사용")
        if n.get("type") == "object" and "properties" in n:
            if n.get("additionalProperties") is not False:
                errs.append(f"{path}: additionalProperties false 아님")
            if provider == "openai" and set(n.get("required", [])) != set(n["properties"]):
                errs.append(f"{path}: 모든 필드가 required가 아님")
        for k in _DROP[provider]:
            if k in n and k not in ("title",):
                errs.append(f"{path}: 미지원 키워드 {k}")
        for k, v in n.items():
            walk(v, f"{path}.{k}")

    walk(schema)
    if provider == "anthropic":
        optional = []

        def count(n):
            if isinstance(n, dict):
                if n.get("type") == "object" and "properties" in n:
                    optional.extend(k for k in n["properties"] if k not in n.get("required", []))
                for v in n.values():
                    count(v)
            elif isinstance(n, list):
                for v in n:
                    count(v)

        count(schema)
        if len(optional) > 24:
            errs.append(f"$: 선택 파라미터 {len(optional)}개 > 24(Anthropic strict 복잡도 한도)")
    if schema.get("type") != "object" or "anyOf" in schema:
        errs.append("$: 최상위는 object여야 하며 anyOf일 수 없음")
    return errs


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
