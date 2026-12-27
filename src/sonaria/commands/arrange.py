"""STEP 4 편집 명령: 클립 이동·길이·분할·병합·복제, 음표 퀀타이즈·복제·세기.

모두 기존 명령·실행 취소 체계를 쓴다. 새 개체의 ID는 명령을 만들 때 정해 다시 실행해도 같은 ID가 나온다.
"""
from __future__ import annotations

from ..audio.compile import CONTROL_REST
from ..model.document import ProjectDocument, check_controls, check_expression
from ..model.entities import Clip, ControlLane, ControlPoint, NoteExpression, new_id
from .base import Command, Problems, Tx
from .edits import MoveNotes, _protected_note


def _protected_clip(doc: ProjectDocument, clip_id: str, policy, content: bool = False) -> Problems:
    """content: 클립 안의 음표도 바뀌는 편집이면 보호 음표도 본다."""
    c = doc.clips.get(clip_id)
    if c is None:
        return [("error.cmd.clip_missing", {"id": clip_id})]
    if policy.allow_protected:
        return []
    if doc.tracks[c.track_id].protected:
        return [("error.cmd.track_protected", {"id": c.track_id})]
    if content:
        for n in doc.notes_in_clip(clip_id):
            if n.protected:
                return [("error.cmd.note_protected", {"id": n.id})]
    return []


def split_controls(lanes, at: int) -> tuple[tuple, tuple]:
    """at(클립 기준)에서 나눈다. 뒤쪽은 그때의 값에서 시작한다."""
    left, right = [], []
    for x in lanes:
        a, b = [p for p in x.points if p.tick < at], [ControlPoint(tick=p.tick - at, value=p.value) for p in x.points if p.tick >= at]
        if a and (not b or b[0].tick > 0):
            b.insert(0, ControlPoint(tick=0, value=a[-1].value))
        left += [ControlLane(target=x.target, points=tuple(a))] if a else []
        right += [ControlLane(target=x.target, points=tuple(b))] if b else []
    return tuple(left), tuple(right)


def join_controls(clips) -> tuple:
    """시간순 클립들의 레인을 첫 클립 기준으로 잇는다. 클립이 끝난 자리에는 쉬는 값을 넣어 나뉘어 있을 때와 같은 소리를 낸다."""
    first, out = clips[0], {}
    for c in clips:
        off = c.start_tick - first.start_tick
        for x in c.controls:
            d, ps = out.setdefault(x.target, {}), [p for p in x.points if p.tick < c.length_tick]
            if ps:
                end = off + c.length_tick
                if x.target in CONTROL_REST and c is not clips[-1]:
                    d[end] = CONTROL_REST[x.target]
                d.update({off + p.tick: p.value for p in ps})
    return tuple(ControlLane(target=t, points=tuple(ControlPoint(tick=k, value=v) for k, v in sorted(d.items()))) for t, d in out.items() if d)


class MoveClips(Command):
    """클립을 tick만큼 옮긴다. track_id를 주면 그 트랙으로 옮긴다. 안의 음표는 클립 기준 위치라 그대로다."""
    label_key = "cmd.move_clips"

    def __init__(self, clip_ids: list[str], delta_tick: int = 0, track_id: str | None = None):
        self.clip_ids = list(dict.fromkeys(clip_ids))
        self.delta_tick, self.track_id = int(delta_tick), track_id

    def label_params(self):
        return {"count": len(self.clip_ids)}

    def validate(self, doc, policy):
        P: Problems = []
        dst = doc.tracks.get(self.track_id) if self.track_id else None
        if self.track_id and dst is None:
            return [("error.cmd.track_missing", {"id": self.track_id})]
        if dst is not None and dst.protected and not policy.allow_protected:
            return [("error.cmd.track_protected", {"id": dst.id})]
        for i in self.clip_ids:
            P += _protected_clip(doc, i, policy, content=True)
            c = doc.clips.get(i)
            if c is not None and c.start_tick + self.delta_tick < 0:
                P.append(("error.cmd.clip_negative", {}))
            if c is not None and dst is not None and doc.tracks[c.track_id].kind != dst.kind:
                P.append(("error.cmd.clip_track_kind", {}))
        return P[:20]

    def run(self, doc, tx: Tx):
        for i in self.clip_ids:
            c = doc.clips[i]
            tx.put_clip(c.model_copy(update={"start_tick": c.start_tick + self.delta_tick, "track_id": self.track_id or c.track_id}))

    def summary(self):
        return {"type": "MoveClips", "count": len(self.clip_ids), "dt": self.delta_tick}


class ResizeClip(Command):
    """클립의 끝을 옮긴다. 새 끝 뒤에서 시작하는 음표가 있으면 거절한다(음표를 말없이 지우지 않는다)."""
    label_key = "cmd.resize_clip"

    def __init__(self, clip_id: str, length_tick: int):
        self.clip_id, self.length_tick = clip_id, int(length_tick)

    def validate(self, doc, policy):
        P = _protected_clip(doc, self.clip_id, policy)
        if P:
            return P
        if self.length_tick <= 0:
            return [("error.cmd.clip_length", {})]
        out = sum(n.start_tick >= self.length_tick for n in doc.notes_in_clip(self.clip_id))
        return [("error.cmd.clip_cuts_notes", {"count": out})] if out else []

    def run(self, doc, tx: Tx):
        tx.put_clip(doc.clips[self.clip_id].model_copy(update={"length_tick": self.length_tick}))

    def summary(self):
        return {"type": "ResizeClip", "length": self.length_tick}


class SplitClip(Command):
    """절대 tick에서 둘로 나눈다. 앞쪽이 원래 ID를 갖는다. 자른 자리에 걸친 음표는 앞쪽에 남고 거기서 소리가 끝난다.

    길이 값은 줄이지 않으므로 다시 합치면 원래대로 이어진다.
    """
    label_key = "cmd.split_clip"

    def __init__(self, clip_id: str, at_tick: int, right_id: str | None = None):
        self.clip_id, self.at_tick, self.right_id = clip_id, int(at_tick), right_id or new_id()

    def crossing(self, doc) -> int:
        at = self.at_tick - doc.clips[self.clip_id].start_tick
        return sum(n.start_tick < at < n.start_tick + n.length_tick for n in doc.notes_in_clip(self.clip_id))

    def validate(self, doc, policy):
        P = _protected_clip(doc, self.clip_id, policy, content=True)
        if P:
            return P
        c = doc.clips[self.clip_id]
        if not c.start_tick < self.at_tick < c.start_tick + c.length_tick:
            return [("error.cmd.split_outside", {})]
        return [("error.cmd.id_exists", {"id": self.right_id})] if self.right_id in doc.clips else []

    def run(self, doc, tx: Tx):
        c = doc.clips[self.clip_id]
        at = self.at_tick - c.start_tick
        left, right = split_controls(c.controls, at)
        change = {"id": self.right_id, "controls": right, "start_tick": self.at_tick, "length_tick": c.length_tick - at}
        if c.asset_id is not None:
            tm = doc.tempo_map
            change["source_offset_s"] = c.source_offset_s + tm.tick_to_seconds(self.at_tick) - tm.tick_to_seconds(c.start_tick)
        tx.put_clip(Clip.model_validate({**c.model_dump(), **change}))
        for n in [n for n in doc.notes_in_clip(c.id) if n.start_tick >= at]:
            tx.put_note(n.model_copy(update={"clip_id": self.right_id, "start_tick": n.start_tick - at}))
        tx.put_clip(c.model_copy(update={"length_tick": at, "controls": left}))

    def summary(self):
        return {"type": "SplitClip", "at": self.at_tick}


class JoinClips(Command):
    """한 트랙의 음표 클립을 가장 앞 클립으로 합친다. 앞 클립의 끝에서 잘리던 긴 음은 합친 뒤 더 이어질 수 있다."""
    label_key = "cmd.join_clips"

    def __init__(self, clip_ids: list[str]):
        self.clip_ids = list(dict.fromkeys(clip_ids))

    def validate(self, doc, policy):
        P: Problems = []
        for i in self.clip_ids:
            P += _protected_clip(doc, i, policy, content=True)
        if P:
            return P[:20]
        cs = [doc.clips[i] for i in self.clip_ids]
        if len(cs) < 2 or len({c.track_id for c in cs}) != 1 or any(c.asset_id for c in cs):
            return [("error.cmd.join_clips", {})]
        return []

    def run(self, doc, tx: Tx):
        cs = sorted((doc.clips[i] for i in self.clip_ids), key=lambda c: (c.start_tick, c.id))
        first, end = cs[0], max(c.start_tick + c.length_tick for c in cs)
        tx.put_clip(first.model_copy(update={"length_tick": end - first.start_tick, "controls": join_controls(cs)}))
        for c in cs[1:]:
            for n in doc.notes_in_clip(c.id):
                tx.put_note(n.model_copy(update={"clip_id": first.id, "start_tick": n.start_tick + c.start_tick - first.start_tick}))
            tx.del_clip(c.id)

    def summary(self):
        return {"type": "JoinClips", "count": len(self.clip_ids)}


class DuplicateClips(Command):
    """클립을 음표·표현과 함께 복제해 delta_tick 뒤에 놓는다. 모든 개체가 새 ID를 갖고, 보호 표시는 옮기지 않는다."""
    label_key = "cmd.duplicate_clips"

    def __init__(self, clip_ids: list[str], delta_tick: int):
        self.clip_ids, self.delta_tick = list(dict.fromkeys(clip_ids)), int(delta_tick)
        self.ids: dict[str, str] = {}

    def label_params(self):
        return {"count": len(self.clip_ids)}

    def _new(self, old: str) -> str:
        return self.ids.setdefault(old, new_id())

    def validate(self, doc, policy):
        P: Problems = []
        for i in self.clip_ids:
            P += _protected_clip(doc, i, policy)
            if i in doc.clips and doc.clips[i].start_tick + self.delta_tick < 0:
                P.append(("error.cmd.clip_negative", {}))
        return P[:20]

    def run(self, doc, tx: Tx):
        for i in self.clip_ids:
            c = doc.clips[i]
            tx.put_clip(c.model_copy(update={"id": self._new(i), "start_tick": c.start_tick + self.delta_tick}))
            for n in sorted(doc.notes_in_clip(i), key=lambda n: (n.start_tick, n.pitch, n.id)):
                _copy_note(doc, tx, n, self._new(n.id), clip_id=self._new(i))

    def summary(self):
        return {"type": "DuplicateClips", "count": len(self.clip_ids), "dt": self.delta_tick}


def _copy_note(doc, tx: Tx, n, nid: str, **change) -> None:
    tx.put_note(n.model_copy(update={"id": nid, "protected": False, **change}))
    if (e := doc.expressions.get(n.id)) is not None:
        tx.set_expression(nid, e.model_copy(update={"note_id": nid}))


class DuplicateNotes(Command):
    """고른 음표를 같은 클립 안에 표현과 함께 복제한다."""
    label_key = "cmd.duplicate_notes"

    def __init__(self, note_ids: list[str], delta_tick: int, delta_pitch: int = 0):
        self.move = MoveNotes(note_ids, delta_tick, delta_pitch)
        self.ids = {i: new_id() for i in self.move.note_ids}

    def label_params(self):
        return self.move.label_params()

    def validate(self, doc, policy):
        # 원본은 바뀌지 않으므로 보호 음표도 복제할 수 있다. 보호 트랙에는 넣지 않는다
        for i in self.move.note_ids:
            n = doc.notes.get(i)
            if n is None:
                return [("error.cmd.note_missing", {"id": i})]
            if (P := _protected_clip(doc, n.clip_id, policy)):
                return P
        return self.move.validate(doc, type(policy)(source=policy.source, allow_protected=True))

    def run(self, doc, tx: Tx):
        for i, nid in self.ids.items():
            m = self.move._moved(doc.notes[i])
            _copy_note(doc, tx, doc.notes[i], nid, start_tick=m.start_tick, pitch=m.pitch)

    def summary(self):
        return {"type": "DuplicateNotes", "count": len(self.ids)}


def quantize_target(tick: int, grid: int, swing: float) -> int:
    """마디 시작을 0으로 본 tick에서 가장 가까운 격자. swing 1이면 짝수째 칸이 셋잇단 자리(칸의 1/3 뒤)로 간다. 가운데는 앞 칸."""
    k = tick // grid
    shift = int(round(swing * grid / 3))
    cand = [j * grid + (shift if j % 2 else 0) for j in range(k - 1, k + 3)]
    return min(cand, key=lambda t: (abs(t - tick), t))


class QuantizeNotes(Command):
    """음표 시작을 마디 기준 격자로 옮긴다. 박자가 바뀌는 자리마다 격자를 새로 센다. 표현의 미세 타이밍은 건드리지 않는다."""
    label_key = "cmd.quantize_notes"

    def __init__(self, note_ids: list[str], grid: int, strength: float = 1.0, swing: float = 0.0, ends: bool = False):
        self.note_ids = list(dict.fromkeys(note_ids))
        self.grid, self.strength, self.swing, self.ends = int(grid), float(strength), float(swing), bool(ends)

    def label_params(self):
        return {"count": len(self.note_ids)}

    def _snap(self, doc, abs_tick: int) -> int:
        meter = doc.meter_map
        start = meter.bar_start_tick(meter.tick_to_bbt(abs_tick)[0])
        t = start + quantize_target(abs_tick - start, self.grid, self.swing)
        nxt = meter.bar_start_tick(meter.tick_to_bbt(abs_tick)[0] + 1)
        t = min((max(0, min(t, nxt)), nxt), key=lambda x: (abs(x - abs_tick), x))   # 다음 마디의 첫 박도 격자다. 격자로 나누어떨어지지 않는 마디에서 필요하다
        return abs_tick + int(round((t - abs_tick) * self.strength))

    def _placed(self, doc, n):
        c = doc.clips[n.clip_id]
        s = self._snap(doc, c.start_tick + n.start_tick) - c.start_tick
        if not 0 <= s < c.length_tick:
            s = n.start_tick                        # 격자가 클립 밖이면 그 음표는 그대로 둔다
        length = n.length_tick
        if self.ends:
            length = max(self.grid // 4, 1, self._snap(doc, c.start_tick + n.start_tick + length) - c.start_tick - s)
        return n.model_copy(update={"start_tick": s, "length_tick": length})

    def validate(self, doc, policy):
        if not (15 <= self.grid <= 3840 * 4 and 0 <= self.strength <= 1 and 0 <= self.swing <= 1):
            return [("error.cmd.quantize", {})]
        P: Problems = []
        for i in self.note_ids:
            p = _protected_note(doc, i, policy)
            if not p and i in doc.expressions:
                p = check_expression(doc, self._placed(doc, doc.notes[i]), doc.expressions[i])
            P += p
            if len(P) > 20:
                break
        return P

    def run(self, doc, tx: Tx):
        for i in self.note_ids:
            n = doc.notes[i]
            if (q := self._placed(doc, n)) != n:
                tx.put_note(q)

    def summary(self):
        return {"type": "QuantizeNotes", "count": len(self.note_ids), "grid": self.grid, "strength": self.strength, "swing": self.swing}


class SetVelocity(Command):
    """고른 음표의 세기. value면 같은 값으로, delta면 차이를 지키며 1~127 안에서 바꾼다."""
    label_key = "cmd.set_velocity"

    def __init__(self, note_ids: list[str], value: int | None = None, delta: int = 0):
        self.note_ids, self.value, self.delta = list(dict.fromkeys(note_ids)), value, int(delta)

    def label_params(self):
        return {"count": len(self.note_ids)}

    def validate(self, doc, policy):
        P = [p for i in self.note_ids for p in _protected_note(doc, i, policy)][:20]
        if self.value is not None and not 1 <= self.value <= 127:
            P.append(("error.cmd.velocity", {}))
        return P

    def run(self, doc, tx: Tx):
        for i in self.note_ids:
            n = doc.notes[i]
            v = self.value if self.value is not None else max(1, min(127, n.velocity + self.delta))
            if v != n.velocity:
                tx.put_note(n.model_copy(update={"velocity": v}))

    def summary(self):
        return {"type": "SetVelocity", "count": len(self.note_ids)}


class SetVelocities(Command):
    """음표마다 다른 세기(벨로시티 레인)."""
    label_key = "cmd.set_velocity"

    def __init__(self, values: dict[str, int]):
        self.values = dict(values)

    def label_params(self):
        return {"count": len(self.values)}

    def validate(self, doc, policy):
        P = [p for i in self.values for p in _protected_note(doc, i, policy)][:20]
        if any(not 1 <= v <= 127 for v in self.values.values()):
            P.append(("error.cmd.velocity", {}))
        return P

    def run(self, doc, tx: Tx):
        for i, v in self.values.items():
            if doc.notes[i].velocity != v:
                tx.put_note(doc.notes[i].model_copy(update={"velocity": v}))

    def summary(self):
        return {"type": "SetVelocities", "count": len(self.values)}


class SetNotes(Command):
    """음표 값을 직접 정한다(인스펙터). pitch·length_tick·velocity 가운데 준 것만 바꾼다."""
    label_key = "cmd.set_notes"
    LIMITS = {"pitch": (0, 127, "error.cmd.pitch"), "velocity": (1, 127, "error.cmd.velocity"), "length_tick": (1, 2**31, "error.cmd.length")}

    def __init__(self, note_ids: list[str], **values: int):
        self.note_ids, self.values = list(dict.fromkeys(note_ids)), {k: int(v) for k, v in values.items()}
        if not self.values or set(self.values) - set(self.LIMITS):
            raise ValueError(f"바꿀 수 없는 값: {values}")

    def label_params(self):
        return {"count": len(self.note_ids)}

    def validate(self, doc, policy):
        P = [p for i in self.note_ids for p in _protected_note(doc, i, policy)][:20]
        P += [(code, {}) for k, (lo, hi, code) in self.LIMITS.items() if k in self.values and not lo <= self.values[k] <= hi]
        if P:
            return P
        return [p for i in self.note_ids if (e := doc.expressions.get(i)) is not None
                for p in check_expression(doc, doc.notes[i].model_copy(update=self.values), e)][:20]

    def run(self, doc, tx: Tx):
        for i in self.note_ids:
            if (n := doc.notes[i].model_copy(update=self.values)) != doc.notes[i]:
                tx.put_note(n)

    def summary(self):
        return {"type": "SetNotes", "count": len(self.note_ids), "fields": sorted(self.values)}


class SetExpressions(Command):
    """여러 음표의 연주 표현 값을 함께 바꾼다. 원본 음표는 그대로다. 모두 기본값이 되면 표현을 지운다."""
    label_key = "cmd.set_expressions"
    RESET = {k: f.default for k, f in NoteExpression.model_fields.items() if k not in ("note_id", "string")}   # 고른 현은 자리 정보라 남긴다

    def __init__(self, note_ids: list[str], values: dict):
        self.note_ids, self.values = list(dict.fromkeys(note_ids)), dict(values)

    def label_params(self):
        return {"count": len(self.note_ids)}

    def _new(self, doc, i: str) -> NoteExpression | None:
        e = doc.expressions.get(i) or NoteExpression(note_id=i)
        e = NoteExpression.model_validate({**e.model_dump(), **self.values})
        return None if e == NoteExpression(note_id=i) else e

    def validate(self, doc, policy):
        P = [p for i in self.note_ids for p in _protected_note(doc, i, policy)][:20]
        if P:
            return P
        try:
            es = [(i, self._new(doc, i)) for i in self.note_ids]
        except ValueError:
            return [("error.cmd.expression", {})]
        return [p for i, e in es if e is not None for p in check_expression(doc, doc.notes[i], e)][:20]

    def run(self, doc, tx: Tx):
        for i in self.note_ids:
            if (e := self._new(doc, i)) != doc.expressions.get(i):
                tx.set_expression(i, e)

    def summary(self):
        return {"type": "SetExpressions", "count": len(self.note_ids), "fields": sorted(self.values)}


class SetControl(Command):
    """클립의 컨트롤러 레인 하나를 통째로 바꾼다. 지점이 없으면 레인을 지운다."""
    label_key = "cmd.set_control"

    def __init__(self, clip_id: str, target: str, points: dict[int, int]):
        self.clip_id, self.target, self.points = clip_id, target, dict(points)

    def label_params(self):
        return {"target": self.target.upper()}

    def _lanes(self, doc) -> tuple:
        new = [ControlLane(target=self.target, points=tuple(ControlPoint(tick=t, value=v) for t, v in sorted(self.points.items())))] if self.points else []
        return tuple(sorted([x for x in doc.clips[self.clip_id].controls if x.target != self.target] + new, key=lambda x: x.target))

    def validate(self, doc, policy):
        if (P := _protected_clip(doc, self.clip_id, policy)):
            return P
        try:
            return check_controls(self._lanes(doc))
        except ValueError:
            return [("error.model.controls", {"target": self.target})]

    def run(self, doc, tx: Tx):
        tx.put_clip(doc.clips[self.clip_id].model_copy(update={"controls": self._lanes(doc)}))

    def summary(self):
        return {"type": "SetControl", "target": self.target, "points": len(self.points)}
