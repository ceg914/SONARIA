"""AI 응답의 공통 스키마와 역할별 권한. 공급자가 스키마를 지켰다고 해도 여기서 다시 거르고, 문서 기준 검증은 check.py가 한다.

- 개체는 짧은 별칭(t1, c1, n1)으로 주고받는다. 별칭 표는 요청마다 새로 만들고 로컬에만 둔다(모르는 별칭은 거부).
- 위치는 곡 처음부터의 절대 tick, 4분음표는 960 tick이다. 클립 기준 위치로는 로컬에서 바꾼다.
- 선택 필드를 두지 않는다. 바꾸지 않을 값은 null이다. OpenAI의 strict는 모든 필드가 required여야 하고,
  Anthropic은 선택 필드가 많으면 스키마 컴파일이 거부될 수 있다.
- 근거로 읽은 문서의 주소·날짜·해시는 docs/step7_evidence/api_docs_sha256.txt에 있다.
"""
from __future__ import annotations

import copy
import json
import math
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from ..core.errors import ValidationFailed
from ..model.entities import TrackCategory

SCHEMA_VERSION = 1
MAX_OPERATIONS = 2000            # 응답 하나의 작업량 상한
MAX_RESPONSE_BYTES = 2_000_000
MAX_TICK = 100_000_000
Mode = Literal["teacher", "performer", "arranger", "composer", "director"]
MODES: tuple[str, ...] = ("teacher", "performer", "arranger", "composer", "director")

Ref = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_]*$")]
Tick = Annotated[int, Field(ge=0, le=MAX_TICK)]
Length = Annotated[int, Field(ge=1, le=MAX_TICK)]
Pitch = Annotated[int, Field(ge=0, le=127)]
Velocity = Annotated[int, Field(ge=1, le=127)]


class _M(BaseModel):
    # strict: "96"을 96으로, 1을 True로 바꿔 받아들이지 않는다
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True, strict=True)


class UpdateExpression(_M):
    op: Literal["update_expression"]
    note: Ref
    timing_offset_ms: Annotated[float, Field(ge=-500.0, le=500.0)] | None
    length_scale: Annotated[float, Field(ge=0.05, le=4.0)] | None
    velocity: Velocity | None
    articulation: Annotated[str, Field(max_length=64)] | None


class AddNote(_M):
    op: Literal["add_note"]
    clip: Ref
    pitch: Pitch
    start_tick: Tick
    length_tick: Length
    velocity: Velocity


class DeleteNote(_M):
    op: Literal["delete_note"]
    note: Ref


class MoveNote(_M):
    op: Literal["move_note"]
    note: Ref
    start_tick: Tick | None
    pitch: Pitch | None


class ResizeNote(_M):
    op: Literal["resize_note"]
    note: Ref
    length_tick: Length


class AddClip(_M):
    op: Literal["add_clip"]
    ref: Ref                      # 이 응답 안에서 새 클립을 부를 이름
    track: Ref
    name: Annotated[str, Field(max_length=128)]
    start_tick: Tick
    length_tick: Length


class MoveClip(_M):
    op: Literal["move_clip"]
    clip: Ref
    start_tick: Tick


class CopyClip(_M):
    op: Literal["copy_clip"]
    clip: Ref
    start_tick: Tick


class AddTrack(_M):
    op: Literal["add_track"]
    ref: Ref
    name: Annotated[str, Field(min_length=1, max_length=128)]
    category: TrackCategory


class SetProgram(_M):
    op: Literal["set_program"]
    track: Ref
    program: Annotated[int, Field(ge=0, le=127)]


class SetMix(_M):
    op: Literal["set_mix"]
    track: Ref
    gain_db: Annotated[float, Field(ge=-96.0, le=12.0)] | None
    pan: Annotated[float, Field(ge=-1.0, le=1.0)] | None


class SetSend(_M):
    """리턴 트랙으로 보내기. 소리에 연결되는 STEP 8 전까지 어느 역할에도 허용하지 않는다. 순환 검증만 먼저 둔다."""
    op: Literal["set_send"]
    track: Ref
    target: Ref
    level_db: Annotated[float, Field(ge=-96.0, le=12.0)]


OPS: dict[str, type[_M]] = {m.model_fields["op"].annotation.__args__[0]: m for m in (
    UpdateExpression, AddNote, DeleteNote, MoveNote, ResizeNote, AddClip, MoveClip, CopyClip, AddTrack, SetProgram, SetMix, SetSend)}
Operation = Annotated[Union[tuple(OPS.values())], Field(discriminator="op")]

_NOTES = {"add_note", "delete_note", "move_note", "resize_note"}
_ARRANGE = _NOTES | {"update_expression", "add_clip", "move_clip", "copy_clip", "add_track", "set_program"}
PERMISSIONS: dict[str, frozenset[str]] = {
    "teacher": frozenset(),                                    # 설명만. 프로젝트를 바꾸지 않는다
    "performer": frozenset({"update_expression"}),             # 표현 레이어만. 원본 음높이·리듬은 그대로
    "arranger": frozenset(_ARRANGE),
    "composer": frozenset(_NOTES | {"add_clip", "add_track", "set_program"}),
    "director": frozenset(_ARRANGE | {"set_mix"}),
}


class Scope(_M):
    tracks: list[Ref] = Field(max_length=256)
    start_tick: Tick
    end_tick: Length


class Suggestion(_M):
    schema_version: Literal[1]
    base_revision: Annotated[str, Field(max_length=64)]
    mode: Mode
    scope: Scope
    operations: list[Operation] = Field(max_length=MAX_OPERATIONS)
    reason: Annotated[str, Field(max_length=8000)]
    warnings: list[Annotated[str, Field(max_length=1000)]] = Field(max_length=50)


_ADAPTER = TypeAdapter(Suggestion)


def _no_duplicates(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError("같은 키가 두 번 나옴")
    return d


def _no_constant(name):
    raise ValueError(f"유한하지 않은 수 {name}")


def load_json(text: str) -> dict:
    """같은 키가 두 번 나오거나 NaN·Infinity가 있거나 너무 크거나 깊으면 거부한다."""
    if len(text.encode("utf-8", "surrogatepass")) > MAX_RESPONSE_BYTES:
        raise ValidationFailed([("error.ai.too_large", {"limit": MAX_RESPONSE_BYTES})])
    try:
        v = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except (ValueError, RecursionError):
        raise ValidationFailed([("error.ai.not_json", {})]) from None
    if not isinstance(v, dict):
        raise ValidationFailed([("error.ai.not_json", {})])
    return v


def parse_suggestion(raw: dict | str) -> Suggestion:
    raw = load_json(raw) if isinstance(raw, str) else raw
    v = raw.get("schema_version")
    if type(v) is not int or v != SCHEMA_VERSION:
        raise ValidationFailed([("error.ai.schema_version", {"found": str(v)[:20], "want": SCHEMA_VERSION})])
    ops = raw.get("operations")
    if isinstance(ops, list) and len(ops) > MAX_OPERATIONS:
        raise ValidationFailed([("error.cmd.too_many", {"count": len(ops), "limit": MAX_OPERATIONS})])
    try:
        return _ADAPTER.validate_python(raw)
    except ValidationError as e:
        raise ValidationFailed([("error.request.schema", {"where": ".".join(map(str, x["loc"]))[:120], "detail": x["type"]})
                                for x in e.errors(include_input=False, include_url=False)[:20]]) from None


# ---------------------------------------------------------------- 공급자에 넘길 스키마
_DROP = {"default", "title", "discriminator", "minLength", "maxLength", "description"}
_NUMERIC = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "maxItems", "minItems"}


def provider_schema(provider: str, mode: str) -> dict:
    """역할에 허용된 명령만 남긴 스키마. 공급자가 거부하는 키워드는 뺀다. 빠진 제약은 parse_suggestion이 검사한다."""
    ops = [OPS[k] for k in OPS if k in PERMISSIONS[mode]]
    if not ops:
        raise ValueError("이 역할은 편집 스키마를 쓰지 않는다")
    src = copy.deepcopy(Suggestion.model_json_schema())
    allowed = {m.__name__ for m in ops}
    names = {m.__name__ for m in OPS.values()}
    src["$defs"] = {k: v for k, v in src["$defs"].items() if k not in names or k in allowed}
    src["properties"]["operations"]["items"] = {"anyOf": [{"$ref": f"#/$defs/{m.__name__}"} for m in ops]}
    src["properties"]["mode"] = {"type": "string", "enum": [mode]}
    drop = _DROP | (_NUMERIC if provider == "anthropic" else {"exclusiveMinimum", "exclusiveMaximum", "multipleOf"})

    def conv(n, props=False):
        if isinstance(n, list):
            return [conv(x) for x in n]
        if not isinstance(n, dict):
            return n
        out = {k: conv(v, k in ("properties", "$defs")) for k, v in n.items() if props or k not in drop}
        if not props:
            if "oneOf" in out:
                out["anyOf"] = out.pop("oneOf")
            if "const" in out:
                out["enum"] = [out.pop("const")]
        return out
    return conv(src)


def schema_violations(schema: dict, provider: str) -> list[str]:
    """문서에 적힌 공급자 제한을 어긴 곳(시험용)."""
    bad = {"oneOf", "not", "discriminator", "default"} | (_NUMERIC if provider == "anthropic" else set())
    out: list[str] = []

    def walk(n, path, props=False):
        if isinstance(n, list):
            for i, x in enumerate(n):
                walk(x, f"{path}[{i}]")
        elif isinstance(n, dict):
            if not props:
                out.extend(f"{path}: {k}" for k in bad & set(n))
                if "anyOf" in n and ("type" in n or "properties" in n):
                    out.append(f"{path}: anyOf와 type을 함께 씀")
                if n.get("type") == "object" and (n.get("additionalProperties") is not False or set(n.get("required", [])) != set(n["properties"])):
                    out.append(f"{path}: 모든 필드가 required여야 하고 additionalProperties는 false여야 함")
            for k, v in n.items():
                walk(v, f"{path}.{k}", k in ("properties", "$defs"))
    walk(schema, "$")
    if schema.get("type") != "object" or "anyOf" in schema:
        out.append("$: 최상위는 object여야 함")
    return out


def finite(x) -> bool:
    if isinstance(x, float):
        return math.isfinite(x)
    if isinstance(x, dict):
        return all(map(finite, x.values()))
    return all(map(finite, x)) if isinstance(x, (list, tuple)) else True
