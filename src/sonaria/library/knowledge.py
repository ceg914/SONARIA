"""악기 지식(승인된 IKE 배포 데이터)과 음원의 실제 범위로 음표를 검사한다.

두 가지를 섞지 않는다.
- 음원 문제(소리가 나지 않는 건반, 키스위치와 겹치는 음)는 어느 모드에서나 알린다.
- 악기 지식(실제 악기의 음역, 동시에 낼 수 있는 음)은 현실 모드에서만 알린다. 막지 않고 음표를 고치지 않는다.
근거가 '한계가 아님'이라고 적은 값은 한계로 말하지 않고 '확인된 범위 밖'으로 알린다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class NoteIssue:
    code: str                 # 문자열 키 library.issue.<code>
    level: str                # warning / info
    note_ids: tuple[str, ...]
    params: dict = field(default_factory=dict)
    conditions: tuple[str, ...] = ()


class KnowledgeBase:
    def __init__(self, resources: Path):
        d = json.loads((Path(resources) / "instrument_knowledge.json").read_text(encoding="utf-8"))
        if d.get("schema") != "sonaria.instrument_knowledge.v1":
            raise ValueError(d.get("schema"))
        self.profiles: dict[str, dict] = {p["id"]: p for p in d["profiles"]}


def _pick(rows: list[dict], low: bool) -> dict | None:
    """조건에 따라 값이 여럿이면 가장 넓은 값을 쓴다. 좁은 값으로 잘못 경고하지 않는다."""
    return (min if low else max)(rows, key=lambda r: r["midi"], default=None)


def check_articulations(names: dict[str, str], caps: dict | None) -> list[NoteIssue]:
    """names: 음표 ID → 음표에 적은 연주법. 음원이 이름을 붙인 키스위치에 없으면 알린다. 음원을 읽지 못했으면 미확인이다."""
    by: dict[str, list[str]] = {}
    for nid, a in names.items():
        by.setdefault(a, []).append(nid)
    have = {n.casefold() for _, n in (caps or {}).get("keyswitches", ()) if n}
    unnamed = caps is None or any(not n for _, n in caps.get("keyswitches", ())) or caps.get("key_low") is None
    return [NoteIssue("articulation_unknown" if unnamed else "articulation", "info" if unnamed else "warning", tuple(ids),
                      {"count": len(ids), "name": a}) for a, ids in sorted(by.items()) if a.casefold() not in have]


def check_notes(notes, caps: dict | None, profile: dict | None, mode: str) -> list[NoteIssue]:
    """notes: (id, pitch, 시작 tick, 끝 tick)의 목록."""
    notes = list(notes)
    out: list[NoteIssue] = []

    def add(code, level, ids, conditions=(), **params):
        if ids:
            out.append(NoteIssue(code, level, tuple(ids), {"count": len(ids), **params}, tuple(conditions)))

    if caps:
        lo, hi = caps.get("key_low"), caps.get("key_high")
        if lo is not None and hi is not None:
            add("patch_range", "warning", [n[0] for n in notes if not lo <= n[1] <= hi], low=lo, high=hi)
        sw = {k for k, _ in caps.get("keyswitches", ())}
        add("keyswitch", "warning", [n[0] for n in notes if n[1] in sw])
    if mode != "realistic" or not profile:
        return out
    lo, hi = _pick(profile["range_low"], True), _pick(profile["range_high"], False)
    for end, ids in ((lo, [n[0] for n in notes if lo and n[1] < lo["midi"]]), (hi, [n[0] for n in notes if hi and n[1] > hi["midi"]])):
        if end:
            side = "low" if end is lo else "high"
            add(f"instrument_{side}" + ("" if end["is_limit"] else "_unconfirmed"), "warning" if end["is_limit"] else "info", ids,
                end["conditions"], midi=end["midi"], name=profile["name"])
    for p in profile["polyphony"][:1]:
        ev = sorted([(n[2], 1, n[0]) for n in notes] + [(n[3], 0, n[0]) for n in notes])  # 같은 tick이면 끝을 먼저
        on: dict[str, None] = {}
        over: dict[str, None] = {}
        for _, start, nid in ev:
            if start:
                on[nid] = None
                if len(on) > p["value"]:
                    over.update(on)
            else:
                on.pop(nid, None)
        add("polyphony" if p["is_limit"] else "polyphony_unconfirmed", "warning" if p["is_limit"] else "info", list(over),
            p["conditions"], limit=p["value"], name=profile["name"])
    return out
