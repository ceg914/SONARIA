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

from ..model.articulation import shape_of, support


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
    """names: 음표 ID → 음표에 적은 연주법. 음원의 키스위치도 없고 SONARIA가 만들 수도 없으면 알린다. 흉내만 내는 주법도 알린다.
    음원을 읽지 못했으면 미확인이다."""
    by: dict[str, list[str]] = {}
    for nid, a in names.items():
        by.setdefault(a, []).append(nid)
    sw = [(k, n) for k, n in (caps or {}).get("keyswitches", ()) if n]
    unnamed = caps is None or any(not n for _, n in caps.get("keyswitches", ())) or caps.get("key_low") is None
    out = []
    for a, ids in sorted(by.items()):
        how = support(a, sw)
        if how in ("none", "approx"):
            code = "articulation_approx" if how == "approx" else "articulation_unknown" if unnamed else "articulation"
            out.append(NoteIssue(code, "warning" if code == "articulation" else "info", tuple(ids), {"count": len(ids), "name": a}))
    return out


def check_gestures(notes, names: dict[str, str], caps: dict | None, bend_lane: set[str]) -> list[NoteIssue]:
    """피치 벤드로 만드는 주법의 한계. 벤드는 트랙 전체에 걸리므로 겹친 음이 함께 휜다. 벤드 레인이 있는 클립의 음(bend_lane)은 레인이 이긴다."""
    sw = [(k, n) for k, n in (caps or {}).get("keyswitches", ()) if n]
    moving = {nid for nid, a in names.items() if (s := shape_of(a, sw)) is not None and s.gesture}
    lane = tuple(n[0] for n in notes if n[0] in moving and n[0] in bend_lane)
    out = [NoteIssue("gesture_lane", "warning", lane, {"count": len(lane)})] if lane else []
    moving -= bend_lane
    hit: dict[str, None] = {}
    live: list = []
    for n in sorted(notes, key=lambda n: (n[2], n[3])) if moving else ():
        live = [x for x in live if x[3] > n[2]]
        for x in live:
            if x[0] in moving or n[0] in moving:
                hit.update({x[0]: None} if x[0] in moving else {}, **({n[0]: None} if n[0] in moving else {}))
        live.append(n)
    return out + ([NoteIssue("gesture_overlap", "warning", tuple(hit), {"count": len(hit)})] if hit else [])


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
