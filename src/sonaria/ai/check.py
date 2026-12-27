"""제안의 로컬 검증과 미리 적용. 문서는 잠깐 고쳤다가 반드시 되돌리고, 고친 모습은 스냅샷(임시 분기)으로 남긴다.

검사: 스키마 버전·역할·리비전·범위 일치, 역할별 권한, 있는 개체인지, 고친 뒤에도 구간 안인지, 보호 음표·트랙, 음원이 낼 수 있는 음·주법,
MIDI 값과 길이, 보내기 순환, 작업량. 하나라도 어긋나면 제안 전체를 거부한다. 오래된 제안은 사용자가 다시 검사를 골랐을 때만
그사이 바뀐 것에 닿는 항목을 빼고 남은 것을 보여 준다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..commands.arrange import DuplicateClips, MoveClips, SetExpressions
from ..commands.base import Command, CompositeCommand, EditPolicy, Tx
from ..commands.edits import (AddClip, AddNotes, AddTrack, AssignInstrument, DeleteNotes, MoveNotes, ResizeNotes, SetChannelStrip, SetSend)
from ..core.errors import ValidationFailed
from ..core.strings import tr
from ..model.articulation import support as articulation_support
from ..model.document import Snapshot
from ..model.entities import Clip, Instrument, Note, Track, new_id
from .context import Context, current, is_stale
from .schema import MAX_OPERATIONS, PERMISSIONS, Suggestion

POLICY = EditPolicy(source="ai", allow_protected=False, max_operations=MAX_OPERATIONS * 2)
REF_FIELDS = ("note", "clip", "track", "target")


class ApplySuggestion(CompositeCommand):
    """제안 하나를 한 단계로 적용한다. 되돌리기 한 번에 모두 돌아온다."""

    def __init__(self, children, proposal_id: str, mode: str, count: int):
        super().__init__(children, "cmd.ai_apply", count=count)
        self.proposal_id, self.mode = proposal_id, mode

    def summary(self):
        return {**super().summary(), "type": "ApplySuggestion", "proposal": self.proposal_id, "mode": self.mode}


@dataclass
class Change:
    index: int                       # 제안 안의 순서
    op: str
    depends: frozenset[int]          # 이 항목이 쓰는 새 클립·트랙을 만드는 항목
    before: tuple | None = None      # 음표면 (트랙 ID, 절대 tick, 길이, 음높이, 세기)
    after: tuple | None = None
    text: dict = field(default_factory=dict)


@dataclass
class Checked:
    changes: list[Change]
    command: ApplySuggestion
    branch: Snapshot                 # 제안을 적용한 모습. 원본 문서와 따로다
    dropped: list[int] = field(default_factory=list)
    timing_changed: bool = False


def _deps(sug: Suggestion) -> tuple[list[frozenset[int]], list]:
    made: dict[str, int] = {}
    out, bad = [], []
    for i, o in enumerate(sug.operations):
        d = {made[r] for f in REF_FIELDS if (r := getattr(o, f, None)) in made}
        out.append(frozenset(d))
        if (r := getattr(o, "ref", None)) is not None:
            if r in made:
                bad.append((i, "error.ai.ref_twice", {"ref": r}))
            made[r] = i
    return out, bad


def closure(depends: list[frozenset[int]], chosen: set[int]) -> set[int]:
    """고른 항목이 쓰는 클립·트랙을 만드는 항목까지."""
    out, todo = set(), list(chosen)
    while todo:
        i = todo.pop()
        if i not in out:
            out.add(i)
            todo.extend(depends[i])
    return out


class _Builder:
    def __init__(self, doc, ctx: Context):
        self.doc, self.ctx = doc, ctx
        self.new: dict[str, tuple[str, str]] = {}
        self.reprogrammed: set[str] = set()
        self.a, self.b = ctx.target.start_tick, ctx.target.end_tick

    def find(self, alias: str, kind: str) -> str:
        k, oid = self.new.get(alias) or self.ctx.aliases.get(alias) or ("", "")
        if k != kind:
            raise ValidationFailed([("error.ai.unknown_ref", {"ref": alias})])
        return oid

    def inside(self, start: int, length: int = 1) -> None:
        if not (self.a <= start and start + length <= self.b):
            raise ValidationFailed([("error.ai.out_of_scope", {})])

    def playable(self, clip_id: str, pitch: int) -> None:
        c = self.doc.clips.get(clip_id)
        s = self.support(c.track_id) if c else None
        if s and s.get("key_low") is not None and not s["key_low"] <= pitch <= s["key_high"]:
            raise ValidationFailed([("error.ai.unplayable", {"pitch": pitch, "low": s["key_low"], "high": s["key_high"]})])
        if s and pitch in s.get("switch_keys", ()):
            raise ValidationFailed([("error.ai.switch_key", {"pitch": pitch})])

    def support(self, track_id: str) -> dict | None:
        a = next((a for a, (k, oid) in self.ctx.aliases.items() if k == "track" and oid == track_id), None)
        t = self.doc.tracks.get(track_id)
        # 이 제안 안에서 음색을 바꾼 트랙은 앞 음원의 지원 범위를 쓰지 않는다
        return self.ctx.support.get(a) if a and t and track_id not in self.reprogrammed else None

    def _note(self, nid: str) -> tuple | None:
        n = self.doc.notes.get(nid)
        if n is None:
            return None
        e = self.doc.expressions.get(nid)
        return (self.doc.clips[n.clip_id].track_id, self.doc.absolute_tick(n), n.length_tick, n.pitch, (e.velocity if e else None) or n.velocity)

    def build(self, i: int, o) -> tuple[list[Command], str | None, dict]:
        """(명령들, 전후를 견줄 음표, 표시할 값)"""
        d = self.doc
        k = o.op
        if k in ("update_expression", "delete_note", "move_note", "resize_note"):
            nid = self.find(o.note, "note")
            n = d.notes.get(nid)
            if n is None:
                raise ValidationFailed([("error.cmd.note_missing", {"id": o.note})])
            at = d.absolute_tick(n)
            if k == "delete_note":
                return [DeleteNotes([nid])], nid, {}
            if k == "resize_note":
                self.inside(at, o.length_tick)
                return [ResizeNotes([nid], length_tick=o.length_tick)], nid, {}
            if k == "move_note":
                to, pitch = at if o.start_tick is None else o.start_tick, n.pitch if o.pitch is None else o.pitch
                if to != at:
                    self.inside(to, n.length_tick)
                if pitch != n.pitch:
                    self.playable(n.clip_id, pitch)
                return [MoveNotes([nid], to - at, pitch - n.pitch)], nid, {}
            v = {f: x for f in ("timing_offset_ms", "length_scale", "velocity") if (x := getattr(o, f)) is not None}
            if o.articulation is not None:
                v["articulation"] = o.articulation or None
                s = self.support(d.clips[n.clip_id].track_id)
                if o.articulation and articulation_support(o.articulation, [(0, a) for a in (s or {}).get("articulations", ())]) == "none":
                    raise ValidationFailed([("error.ai.articulation", {"name": o.articulation})])
            return [SetExpressions([nid], v)], nid, {f: x for f, x in v.items() if f != "velocity"}
        if k == "add_note":
            cid = self.find(o.clip, "clip")
            c = d.clips.get(cid)
            if c is None:
                raise ValidationFailed([("error.cmd.clip_missing", {"id": o.clip})])
            self.inside(o.start_tick, o.length_tick)
            self.playable(cid, o.pitch)
            if not c.start_tick <= o.start_tick < c.start_tick + c.length_tick:
                raise ValidationFailed([("error.model.note_outside_clip", {"id": f"#{i + 1}"})])
            nid = new_id()
            return [AddNotes([Note(id=nid, clip_id=cid, pitch=o.pitch, start_tick=o.start_tick - c.start_tick, length_tick=o.length_tick, velocity=o.velocity)])], nid, {}
        if k == "add_clip":
            self.inside(o.start_tick, o.length_tick)
            cid = new_id()
            cmd = AddClip(Clip(id=cid, track_id=self.find(o.track, "track"), name=o.name, start_tick=o.start_tick, length_tick=o.length_tick))
            self.name(o.ref, "clip", cid)
            return [cmd], None, {"name": o.name, "start_tick": o.start_tick}
        if k in ("move_clip", "copy_clip"):
            cid = self.find(o.clip, "clip")
            c = d.clips.get(cid)
            if c is None:
                raise ValidationFailed([("error.cmd.clip_missing", {"id": o.clip})])
            self.inside(c.start_tick if k == "move_clip" else o.start_tick, c.length_tick)
            self.inside(o.start_tick, c.length_tick)
            cmd = (MoveClips if k == "move_clip" else DuplicateClips)([cid], o.start_tick - c.start_tick)
            return [cmd], None, {"name": c.name, "start_tick": o.start_tick}
        if k == "add_track":
            tid = new_id()
            self.name(o.ref, "track", tid)
            return [AddTrack(Track(id=tid, name=o.name, category=o.category))], None, {"name": o.name}
        tid = self.find(o.track, "track")
        t = d.tracks.get(tid)
        if t is None:
            raise ValidationFailed([("error.cmd.track_missing", {"id": o.track})])
        if t.protected:
            raise ValidationFailed([("error.cmd.track_protected", {"id": t.name})])
        if k == "set_program":
            self.reprogrammed.add(tid)
            inst = Instrument(id=new_id(), engine="fluidsynth", source_kind="library", source="fluidr3.gm", program=o.program, name=tr("midi.instrument_name", program=o.program + 1))
            return [AssignInstrument(tid, inst)], None, {"name": t.name, "program": o.program + 1}
        if k == "set_mix":
            if o.gain_db is None and o.pan is None:
                raise ValidationFailed([("error.ai.empty_op", {})])
            return [SetChannelStrip(tid, o.gain_db, o.pan)], None, {"name": t.name, **({"gain_db": o.gain_db} if o.gain_db is not None else {}), **({"pan": o.pan} if o.pan is not None else {})}
        return [SetSend(tid, self.find(o.target, "track"), o.level_db)], None, {"name": t.name}

    def name(self, ref: str, kind: str, oid: str) -> None:
        if ref in self.new or ref in self.ctx.aliases:
            raise ValidationFailed([("error.ai.ref_twice", {"ref": ref})])
        self.new[ref] = (kind, oid)


def check(doc, ctx: Context, sug: Suggestion, proposal_id: str, chosen: set[int] | None = None, recheck: bool = False) -> Checked:
    """맞지 않으면 ValidationFailed. 문서는 어느 경우에도 그대로다. chosen은 적용할 항목(기본은 전부)."""
    t = ctx.target
    scope = sug.scope.model_dump()
    P = []
    if sug.mode != t.mode:
        P.append(("error.ai.mode_mismatch", {}))
    if sug.base_revision != ctx.revision:
        P.append(("error.ai.revision_mismatch", {}))
    if {**scope, "tracks": sorted(scope["tracks"])} != {**ctx.scope(), "tracks": sorted(ctx.scope()["tracks"])}:
        P.append(("error.ai.scope_mismatch", {}))
    allowed = PERMISSIONS[t.mode]
    P += [("error.ai.not_allowed", {"op": x}) for x in sorted({o.op for o in sug.operations} - allowed)]
    if P:
        raise ValidationFailed(P)
    depends, bad = _deps(sug)
    if bad:
        raise ValidationFailed([(c, p) for _, c, p in bad])
    use = set(range(len(sug.operations))) if chosen is None else closure(depends, {i for i in chosen if 0 <= i < len(sug.operations)})
    dropped: list[int] = []
    timing = False
    if is_stale(doc, ctx):
        if not recheck:
            raise ValidationFailed([("error.ai.stale", {})])
        rows, header = current(doc, t, ctx.aliases)
        moved = {a for a, r in rows.items() if r != ctx.rows[a]}
        timing = header != ctx.header
        # 클립이 옮겨졌거나 트랙이 바뀌었으면 그 안의 음표도 바뀐 것으로 본다
        moved |= {a for a, (k, _) in ctx.aliases.items() if k == "clip" and ctx.rows[a][0] in moved}
        moved |= {a for a, (k, _) in ctx.aliases.items() if k == "note" and ctx.rows[a][0] in moved}
        hit = {i for i, o in enumerate(sug.operations) if any(getattr(o, f, None) in moved for f in REF_FIELDS)}
        while more := {i for i in range(len(depends)) if depends[i] & hit} - hit:
            hit |= more
        dropped = sorted(hit & use)
        use -= hit
    if not use and (dropped or chosen is not None):
        raise ValidationFailed([("error.ai.nothing_left", {})])
    b = _Builder(doc, ctx)
    tx = Tx(doc)
    tx.policy = POLICY
    commands: list[Command] = []
    changes: list[Change] = []
    problems: list[tuple[str, dict]] = []
    try:
        for i in sorted(use):
            o = sug.operations[i]
            try:
                cmds, nid, text = b.build(i, o)
                before = b._note(nid) if nid else None
                for c in cmds:
                    if p := c.validate(doc, POLICY):
                        raise ValidationFailed(p)
                    c.run(doc, tx)
            except ValidationFailed as e:
                problems += [("error.ai.op", {"index": i + 1, "op": o.op, "reason": m}) for m in e.messages()[:1]]
                if len(problems) >= 20:
                    break
                continue
            commands += cmds
            changes.append(Change(i, o.op, depends[i], before, b._note(nid) if nid else None, text))
        if problems:
            raise ValidationFailed(problems)
        branch = doc.snapshot()
    finally:
        tx.rollback()
    return Checked(changes, ApplySuggestion(commands, proposal_id, t.mode, len(changes)), branch, dropped, timing)
