"""구체 명령: 음표(추가·삭제·이동·길이), 연주 표현, 클립, 트랙(추가·삭제·순서), 시간 맵, 이름, 믹서·인서트 체인."""
from __future__ import annotations

import math

from ..model.document import ProjectDocument, check_expression, route_cycle
from ..model.effects_registry import EFFECT_REGISTRY, MAX_CHAIN_EFFECTS, clamp_range
from ..model.entities import ChannelStrip, Clip, EffectInstance, Instrument, Note, NoteExpression, ProjectMemory, Send, Timing, Track
from ..model.timebase import MeterMap, TempoMap, TimeMapError
from .base import Command, EditPolicy, Problems, Tx


def _protected_note(doc: ProjectDocument, note_id: str, policy: EditPolicy) -> Problems:
    n = doc.notes.get(note_id)
    if n is None:
        return [("error.cmd.note_missing", {"id": note_id})]
    if not policy.allow_protected:
        if n.protected:
            return [("error.cmd.note_protected", {"id": note_id})]
        clip = doc.clips.get(n.clip_id)
        if clip is not None and doc.tracks.get(clip.track_id) and doc.tracks[clip.track_id].protected:
            return [("error.cmd.track_protected", {"id": clip.track_id})]
    return []


def _note_fits(doc: ProjectDocument, n: Note) -> Problems:
    c = doc.clips.get(n.clip_id)
    if c is None:
        return [("error.cmd.clip_missing", {"id": n.clip_id})]
    if n.start_tick >= c.length_tick:
        return [("error.model.note_outside_clip", {"id": n.id})]
    e = doc.expressions.get(n.id)
    if e is not None:
        return check_expression(doc, n, e)
    return []


# ---------------------------------------------------------------- 음표
class AddNotes(Command):
    label_key = "cmd.add_notes"

    def __init__(self, notes: list[Note]):
        self.notes = list(notes)

    def label_params(self):
        return {"count": len(self.notes)}

    def validate(self, doc, policy):
        P: Problems = []
        seen = set()
        for n in self.notes:
            if n.id in doc.notes or n.id in seen or n.id in doc.clips or n.id in doc.tracks:
                P.append(("error.cmd.id_exists", {"id": n.id}))
            seen.add(n.id)
            c = doc.clips.get(n.clip_id)
            if c is not None and not policy.allow_protected and doc.tracks[c.track_id].protected:
                P.append(("error.cmd.track_protected", {"id": c.track_id}))
            P += _note_fits(doc, n)
            if len(P) > 20:
                break
        return P

    def run(self, doc, tx: Tx):
        for n in self.notes:
            tx.put_note(n)

    def summary(self):
        return {"type": "AddNotes", "count": len(self.notes)}


class DeleteNotes(Command):
    label_key = "cmd.delete_notes"

    def __init__(self, note_ids: list[str]):
        self.note_ids = list(dict.fromkeys(note_ids))

    def label_params(self):
        return {"count": len(self.note_ids)}

    def validate(self, doc, policy):
        P: Problems = []
        for i in self.note_ids:
            P += _protected_note(doc, i, policy)
            if len(P) > 20:
                break
        return P

    def run(self, doc, tx: Tx):
        for i in self.note_ids:
            if i in doc.expressions:
                tx.set_expression(i, None)  # 표현 레이어도 함께(실행 취소 때 함께 복원)
            tx.del_note(i)

    def summary(self):
        return {"type": "DeleteNotes", "count": len(self.note_ids)}


class MoveNotes(Command):
    """음표를 tick·음높이만큼 옮긴다(클립 안에서). 클립을 바꾸지 않는다."""
    label_key = "cmd.move_notes"

    def __init__(self, note_ids: list[str], delta_tick: int = 0, delta_pitch: int = 0):
        self.note_ids = list(dict.fromkeys(note_ids))
        self.delta_tick = int(delta_tick)
        self.delta_pitch = int(delta_pitch)

    def label_params(self):
        return {"count": len(self.note_ids)}

    def _moved(self, n: Note) -> Note:
        return n.model_copy(update={"start_tick": n.start_tick + self.delta_tick, "pitch": n.pitch + self.delta_pitch})

    def validate(self, doc, policy):
        P: Problems = []
        for i in self.note_ids:
            p = _protected_note(doc, i, policy)
            if p:
                P += p
                continue
            n = doc.notes[i]
            st, pt = n.start_tick + self.delta_tick, n.pitch + self.delta_pitch
            if st < 0:
                P.append(("error.cmd.negative_position", {"id": i}))
            elif st >= doc.clips[n.clip_id].length_tick:
                P.append(("error.model.note_outside_clip", {"id": i}))
            if not 0 <= pt <= 127:
                P.append(("error.cmd.pitch_range", {"id": i, "pitch": pt}))
            if not P and i in doc.expressions:
                P += check_expression(doc, self._moved(n), doc.expressions[i])
            if len(P) > 20:
                break
        return P

    def run(self, doc, tx: Tx):
        for i in self.note_ids:
            tx.put_note(self._moved(doc.notes[i]))

    def summary(self):
        return {"type": "MoveNotes", "count": len(self.note_ids), "dt": self.delta_tick, "dp": self.delta_pitch}


class ResizeNotes(Command):
    """길이 변경. length_tick을 주면 그 값으로, delta_tick을 주면 그만큼 더한다."""
    label_key = "cmd.resize_notes"

    def __init__(self, note_ids: list[str], *, length_tick: int | None = None, delta_tick: int | None = None):
        if (length_tick is None) == (delta_tick is None):
            raise ValueError("length_tick과 delta_tick 중 하나만 지정")
        self.note_ids = list(dict.fromkeys(note_ids))
        self.length_tick = length_tick
        self.delta_tick = delta_tick

    def label_params(self):
        return {"count": len(self.note_ids)}

    def _new_len(self, n: Note) -> int:
        return self.length_tick if self.length_tick is not None else n.length_tick + self.delta_tick

    def validate(self, doc, policy):
        P: Problems = []
        for i in self.note_ids:
            p = _protected_note(doc, i, policy)
            if p:
                P += p
                continue
            n = doc.notes[i]
            ln = self._new_len(n)
            if ln < 1:
                P.append(("error.cmd.length_range", {"id": i}))
            elif i in doc.expressions:
                P += check_expression(doc, n.model_copy(update={"length_tick": ln}), doc.expressions[i])
            if len(P) > 20:
                break
        return P

    def run(self, doc, tx: Tx):
        for i in self.note_ids:
            n = doc.notes[i]
            tx.put_note(n.model_copy(update={"length_tick": self._new_len(n)}))


class SetExpression(Command):
    """연주 표현 레이어 변경. 원본 음표(작곡 데이터)는 바꾸지 않는다. expression=None이면 표현 제거."""
    label_key = "cmd.set_expression"

    def __init__(self, note_id: str, expression: NoteExpression | None):
        if expression is not None and expression.note_id != note_id:
            raise ValueError("note_id 불일치")
        self.note_id = note_id
        self.expression = expression

    def validate(self, doc, policy):
        p = _protected_note(doc, self.note_id, policy)
        if p or self.expression is None:
            return p
        return check_expression(doc, doc.notes[self.note_id], self.expression)

    def run(self, doc, tx: Tx):
        tx.set_expression(self.note_id, self.expression)


# ---------------------------------------------------------------- 클립
class AddClip(Command):
    label_key = "cmd.add_clip"

    def __init__(self, clip: Clip):
        self.clip = clip

    def validate(self, doc, policy):
        c = self.clip
        P: Problems = []
        if c.id in doc.clips or c.id in doc.notes or c.id in doc.tracks:
            P.append(("error.cmd.id_exists", {"id": c.id}))
        t = doc.tracks.get(c.track_id)
        if t is None:
            P.append(("error.cmd.track_missing", {"id": c.track_id}))
        elif t.protected and not policy.allow_protected:
            P.append(("error.cmd.track_protected", {"id": t.id}))
        return P

    def run(self, doc, tx: Tx):
        tx.put_clip(self.clip)


class DeleteClip(Command):
    label_key = "cmd.delete_clip"

    def __init__(self, clip_id: str):
        self.clip_id = clip_id

    def validate(self, doc, policy):
        c = doc.clips.get(self.clip_id)
        if c is None:
            return [("error.cmd.clip_missing", {"id": self.clip_id})]
        if not policy.allow_protected:
            if doc.tracks[c.track_id].protected:
                return [("error.cmd.track_protected", {"id": c.track_id})]
            if any(doc.notes[i].protected for i in doc.notes_by_clip.get(c.id, ())):
                return [("error.cmd.clip_has_protected", {"id": c.id})]
        return []

    def run(self, doc, tx: Tx):
        for nid in sorted(doc.notes_by_clip.get(self.clip_id, ())):
            if nid in doc.expressions:
                tx.set_expression(nid, None)
            tx.del_note(nid)
        tx.del_clip(self.clip_id)


# ---------------------------------------------------------------- 트랙
class AddTrack(Command):
    label_key = "cmd.add_track"

    def __init__(self, track: Track, index: int | None = None, strip: ChannelStrip | None = None):
        self.track = track
        self.index = index
        self.strip = strip or ChannelStrip(track_id=track.id)

    def label_params(self):
        return {"name": self.track.name}

    def validate(self, doc, policy):
        P: Problems = []
        t = self.track
        if t.id in doc.tracks or t.id in doc.clips or t.id in doc.notes:
            P.append(("error.cmd.id_exists", {"id": t.id}))
        if t.instrument_id is not None and t.instrument_id not in doc.instruments:
            P.append(("error.cmd.instrument_missing", {"id": t.instrument_id}))
        if self.index is not None and not 0 <= self.index <= len(doc.track_order):
            P.append(("error.cmd.index_range", {"index": self.index}))
        if self.strip.track_id != t.id:
            P.append(("error.cmd.strip_mismatch", {}))
        return P

    def run(self, doc, tx: Tx):
        tx.insert_track(self.track, len(doc.track_order) if self.index is None else self.index)
        tx.put_in("mix", self.track.id, self.strip)


def drop_lanes(doc, tx: Tx, track_id: str | None, gone) -> None:
    """대상이 없어진 자동화를 지운다(실행 취소하면 함께 돌아온다)."""
    for k in sorted(k for k, a in doc.automation.items() if a.track_id == track_id and gone(a.parameter)):
        tx.put_in("automation", k, None)


class DeleteTrack(Command):
    """트랙과 그 클립·음표·표현·믹스 설정·자동화를 함께 지운다. 다른 트랙에서 이 트랙(리턴)으로 가는 송신도 뗀다."""
    label_key = "cmd.delete_track"

    def __init__(self, track_id: str):
        self.track_id = track_id

    def validate(self, doc, policy):
        t = doc.tracks.get(self.track_id)
        if t is None:
            return [("error.cmd.track_missing", {"id": self.track_id})]
        if not policy.allow_protected:
            if t.protected:
                return [("error.cmd.track_protected", {"id": t.id})]
            for cid in doc.clips_by_track.get(t.id, ()):
                if any(doc.notes[i].protected for i in doc.notes_by_clip.get(cid, ())):
                    return [("error.cmd.clip_has_protected", {"id": cid})]
        return []

    def run(self, doc, tx: Tx):
        tid = self.track_id
        for cid in sorted(doc.clips_by_track.get(tid, ())):
            for nid in sorted(doc.notes_by_clip.get(cid, ())):
                if nid in doc.expressions:
                    tx.set_expression(nid, None)
                tx.del_note(nid)
            tx.del_clip(cid)
        for lane_id in sorted(k for k, a in doc.automation.items() if a.track_id == tid or a.parameter == f"send:{tid}"):
            tx.put_in("automation", lane_id, None)
        for other_id, s in sorted(doc.mix.items()):
            if other_id != tid and (s.output == tid or any(snd.target_track_id == tid for snd in s.sends)):
                tx.put_in("mix", other_id, s.model_copy(update={"sends": tuple(x for x in s.sends if x.target_track_id != tid),
                                                                "output": None if s.output == tid else s.output}))
        if tid in doc.mix:
            tx.put_in("mix", tid, None)
        st = doc.extensions.composition
        if tid in st.tunings:
            left = st.model_copy(update={"tunings": {k: v for k, v in st.tunings.items() if k != tid}})
            tx.set_attr("extensions", doc.extensions.model_copy(update={"composition": left}))
        tx.remove_track(tid)


class MoveTrack(Command):
    label_key = "cmd.move_track"

    def __init__(self, track_id: str, new_index: int):
        self.track_id = track_id
        self.new_index = int(new_index)

    def validate(self, doc, policy):
        if self.track_id not in doc.tracks:
            return [("error.cmd.track_missing", {"id": self.track_id})]
        if not 0 <= self.new_index < len(doc.track_order):
            return [("error.cmd.index_range", {"index": self.new_index})]
        return []

    def run(self, doc, tx: Tx):
        if doc.track_order.index(self.track_id) != self.new_index:
            tx.move_track(self.track_id, self.new_index)


class RenameTrack(Command):
    label_key = "cmd.rename_track"

    def __init__(self, track_id: str, name: str):
        self.track_id = track_id
        self.name = name

    def validate(self, doc, policy):
        t = doc.tracks.get(self.track_id)
        if t is None:
            return [("error.cmd.track_missing", {"id": self.track_id})]
        if not 1 <= len(self.name) <= 128:
            return [("error.cmd.name_length", {})]
        return []

    def run(self, doc, tx: Tx):
        tx.replace_track(doc.tracks[self.track_id].model_copy(update={"name": self.name}))


# ---------------------------------------------------------------- 시간 맵
class SetTiming(Command):
    """템포·박자·조성 맵 교체. 바꾼 뒤에도 모든 표현 레이어가 유효해야 한다."""
    label_key = "cmd.set_timing"

    def __init__(self, timing: Timing):
        self.timing = timing

    def validate(self, doc, policy):
        try:
            tm = TempoMap(list(self.timing.tempo), self.timing.sample_rate, self.timing.ppq)
            MeterMap(list(self.timing.meter), self.timing.ppq)
        except TimeMapError as e:
            return [(e.code, e.params)]
        keys = [k.tick for k in self.timing.key]
        if not keys or keys[0] != 0 or keys != sorted(set(keys)):
            return [("error.time.not_increasing", {"tick": "key"})]
        P: Problems = []
        for nid, e in doc.expressions.items():
            if e.timing_offset_ms < 0:  # 앞당기는 표현만 음수 위치 위험이 있다
                P += check_expression(doc, doc.notes[nid], e, tm)
        return P

    def run(self, doc, tx: Tx):
        tx.set_attr("timing", self.timing)


# ---------------------------------------------------------------- 믹서·반복 구간(STEP 2)
class SetChannelStrip(Command):
    """트랙 볼륨·팬·뮤트·솔로. 바꾸지 않을 값은 None."""
    label_key = "cmd.set_mix"

    def __init__(self, track_id: str, gain_db: float | None = None, pan: float | None = None, mute: bool | None = None,
                 solo: bool | None = None):
        self.track_id = track_id
        self.changes = {k: v for k, v in (("gain_db", gain_db), ("pan", pan), ("mute", mute), ("solo", solo)) if v is not None}

    def _new(self, doc) -> ChannelStrip:
        cur = doc.mix.get(self.track_id) or ChannelStrip(track_id=self.track_id)
        return ChannelStrip.model_validate({**cur.model_dump(), **self.changes})

    def validate(self, doc, policy):
        if self.track_id not in doc.tracks:
            return [("error.cmd.track_missing", {"id": self.track_id})]
        try:
            self._new(doc)
        except ValueError:
            return [("error.cmd.mix_value", {})]
        return []

    def run(self, doc, tx: Tx):
        tx.put_in("mix", self.track_id, self._new(doc))


send_cycle = route_cycle


class SetSend(Command):
    """리턴 트랙으로 보내는 양. None이면 보내기를 없앤다. 되돌아오는 경로는 만들지 못하게 막는다."""
    label_key = "cmd.set_send"

    def __init__(self, track_id: str, target_id: str, level_db: float | None, pre_fader: bool = False):
        self.track_id, self.target_id, self.level_db, self.pre_fader = track_id, target_id, level_db, pre_fader

    def _new(self, doc) -> ChannelStrip:
        cur = doc.mix.get(self.track_id) or ChannelStrip(track_id=self.track_id)
        new = [] if self.level_db is None else [Send(target_track_id=self.target_id, level_db=self.level_db, pre_fader=self.pre_fader)]
        at = next((i for i, s in enumerate(cur.sends) if s.target_track_id == self.target_id), len(cur.sends))
        rest = [*cur.sends[:at], *new, *cur.sends[at + 1:]]      # 양만 바꾸면 순서는 그대로 둔다
        return ChannelStrip.model_validate({**cur.model_dump(), "sends": [s.model_dump() for s in rest]})

    def validate(self, doc, policy):
        for i in (self.track_id, self.target_id):
            if i not in doc.tracks:
                return [("error.cmd.track_missing", {"id": i})]
        if doc.tracks[self.target_id].kind != "return":
            return [("error.cmd.send_target", {})]
        if self.level_db is not None and send_cycle(doc, (self.track_id, self.target_id)):
            return [("error.cmd.send_cycle", {})]
        try:
            self._new(doc)
        except ValueError:
            return [("error.cmd.mix_value", {})]
        return []

    def run(self, doc, tx: Tx):
        if self.level_db is None:
            drop_lanes(doc, tx, self.track_id, lambda p: p == f"send:{self.target_id}")
        tx.put_in("mix", self.track_id, self._new(doc))


class SetOutput(Command):
    """트랙의 소리를 그룹 트랙에 모은다. None이면 마스터로 바로 보낸다."""
    label_key = "cmd.set_output"

    def __init__(self, track_id: str, group_id: str | None):
        self.track_id, self.group_id = track_id, group_id

    def validate(self, doc, policy):
        for i in (self.track_id, self.group_id):
            if i is not None and i not in doc.tracks:
                return [("error.cmd.track_missing", {"id": i})]
        if self.group_id is not None and doc.tracks[self.group_id].kind != "group":
            return [("error.cmd.output_target", {})]
        if self.group_id is not None and send_cycle(doc, (self.track_id, self.group_id)):
            return [("error.cmd.send_cycle", {})]
        return []

    def run(self, doc, tx: Tx):
        cur = doc.mix.get(self.track_id) or ChannelStrip(track_id=self.track_id)
        tx.put_in("mix", self.track_id, cur.model_copy(update={"output": self.group_id}))


class SetMemory(Command):
    """프로젝트 기억 고치기."""
    label_key = "cmd.set_memory"

    def __init__(self, memory: ProjectMemory):
        self.memory = memory

    def run(self, doc, tx: Tx):
        tx.set_attr("extensions", doc.extensions.model_copy(update={"memory": self.memory}))


class SetLoop(Command):
    """반복 구간 설정(None이면 해제)."""
    label_key = "cmd.set_loop"

    def __init__(self, loop):
        self.loop = loop

    def validate(self, doc, policy):
        if self.loop is not None and self.loop.end_tick <= self.loop.start_tick:
            return [("error.cmd.loop_range", {})]
        return []

    def run(self, doc, tx: Tx):
        tx.set_attr("loop", self.loop)


class SetMaster(Command):
    """마스터 게인 등 마스터 값. 바꾸지 않을 값은 넘기지 않는다."""
    label_key = "cmd.set_master"

    def __init__(self, **changes):
        self.changes = changes

    def _new(self, doc):
        from ..model.entities import Master

        return Master.model_validate({**doc.master.model_dump(), **self.changes})

    def validate(self, doc, policy):
        try:
            self._new(doc)
        except ValueError:
            return [("error.cmd.mix_value", {})]
        return []

    def run(self, doc, tx: Tx):
        tx.set_attr("master", self._new(doc))


# ---------------------------------------------------------------- 인서트 이펙터 체인(STEP 2 ADDENDUM)
def _effects_owner(doc, track_id: str | None):
    """(현재 insert_effects, 그대로 두고 복제할 틀 객체). track_id가 None이면 마스터."""
    if track_id is None:
        return doc.master.insert_effects, doc.master
    strip = doc.mix.get(track_id) or ChannelStrip(track_id=track_id)
    return strip.insert_effects, strip


def _put_effects(tx: Tx, track_id: str | None, owner, new_effects: tuple) -> None:
    new_owner = owner.model_copy(update={"insert_effects": new_effects})
    if track_id is None:
        tx.set_attr("master", new_owner)
    else:
        tx.put_in("mix", track_id, new_owner)


def _track_problem(doc, track_id: str | None) -> Problems:
    if track_id is not None and track_id not in doc.tracks:
        return [("error.cmd.track_missing", {"id": track_id})]
    return []


class AddEffect(Command):
    """체인 끝에 effect를 추가한다(track_id=None이면 마스터). instance_id는 호출자가 미리 정한다
    (new_id(), AddTrack/AddClip과 같은 원칙: 명령은 만들 때 모든 값이 정해져 있어야 다시 실행이 정확하다)."""
    label_key = "cmd.effect_add"

    def __init__(self, track_id: str | None, effect: EffectInstance):
        self.track_id = track_id
        self.effect = effect

    def validate(self, doc, policy):
        P = _track_problem(doc, self.track_id)
        if P:
            return P
        effects, _ = _effects_owner(doc, self.track_id)
        if self.effect.instance_id in {fx.instance_id for fx in effects}:
            return [("error.cmd.id_exists", {"id": self.effect.instance_id})]
        if self.effect.type_id not in EFFECT_REGISTRY:
            return [("error.cmd.effect_unknown_type", {"type_id": self.effect.type_id})]
        if len(effects) >= MAX_CHAIN_EFFECTS:
            return [("error.cmd.effect_chain_full", {"max": MAX_CHAIN_EFFECTS})]
        return []

    def run(self, doc, tx: Tx):
        effects, owner = _effects_owner(doc, self.track_id)
        _put_effects(tx, self.track_id, owner, effects + (self.effect,))


class RemoveEffect(Command):
    label_key = "cmd.effect_remove"

    def __init__(self, track_id: str | None, instance_id: str):
        self.track_id = track_id
        self.instance_id = instance_id

    def validate(self, doc, policy):
        P = _track_problem(doc, self.track_id)
        if P:
            return P
        effects, _ = _effects_owner(doc, self.track_id)
        if not any(fx.instance_id == self.instance_id for fx in effects):
            return [("error.cmd.effect_missing", {"id": self.instance_id})]
        return []

    def run(self, doc, tx: Tx):
        effects, owner = _effects_owner(doc, self.track_id)
        drop_lanes(doc, tx, self.track_id, lambda p: p.startswith(f"fx:{self.instance_id}:"))
        _put_effects(tx, self.track_id, owner, tuple(fx for fx in effects if fx.instance_id != self.instance_id))


class ReorderEffect(Command):
    """instance_id를 체인에서 new_index 위치로 옮긴다(0 = 맨 앞)."""
    label_key = "cmd.effect_reorder"

    def __init__(self, track_id: str | None, instance_id: str, new_index: int):
        self.track_id = track_id
        self.instance_id = instance_id
        self.new_index = new_index

    def validate(self, doc, policy):
        P = _track_problem(doc, self.track_id)
        if P:
            return P
        effects, _ = _effects_owner(doc, self.track_id)
        if not any(fx.instance_id == self.instance_id for fx in effects):
            return [("error.cmd.effect_missing", {"id": self.instance_id})]
        if not (0 <= self.new_index < len(effects)):
            return [("error.cmd.effect_index", {})]
        return []

    def run(self, doc, tx: Tx):
        effects, owner = _effects_owner(doc, self.track_id)
        lst = list(effects)
        i = next(k for k, fx in enumerate(lst) if fx.instance_id == self.instance_id)
        lst.insert(self.new_index, lst.pop(i))
        _put_effects(tx, self.track_id, owner, tuple(lst))


class SetEffectParam(Command):
    """파라미터 값 변경(엔진은 인스턴스를 다시 만들지 않고 원자값만 바꾼다, 12.1). 모르는 type_id의
    파라미터는 범위를 모르므로 유한값이면 통과시킨다(엔진이 바이패스하므로 값은 그대로 보존될 뿐)."""
    label_key = "cmd.effect_param"

    def __init__(self, track_id: str | None, instance_id: str, name: str, value: float):
        self.track_id = track_id
        self.instance_id = instance_id
        self.name = name
        self.value = value

    def validate(self, doc, policy):
        P = _track_problem(doc, self.track_id)
        if P:
            return P
        if not math.isfinite(self.value):
            return [("error.cmd.mix_value", {})]
        effects, _ = _effects_owner(doc, self.track_id)
        fx = next((f for f in effects if f.instance_id == self.instance_id), None)
        if fx is None:
            return [("error.cmd.effect_missing", {"id": self.instance_id})]
        ok, _ = clamp_range(fx.type_id, self.name, self.value)
        if not ok:
            return [("error.cmd.effect_param_range", {"name": self.name})]
        return []

    def run(self, doc, tx: Tx):
        effects, owner = _effects_owner(doc, self.track_id)
        new_effects = tuple(
            fx.model_copy(update={"params": {**fx.params, self.name: self.value}}) if fx.instance_id == self.instance_id
            else fx for fx in effects)
        _put_effects(tx, self.track_id, owner, new_effects)


class SetEffectEnabled(Command):
    label_key = "cmd.effect_enabled"

    def __init__(self, track_id: str | None, instance_id: str, enabled: bool):
        self.track_id = track_id
        self.instance_id = instance_id
        self.enabled = enabled

    def validate(self, doc, policy):
        P = _track_problem(doc, self.track_id)
        if P:
            return P
        effects, _ = _effects_owner(doc, self.track_id)
        if not any(fx.instance_id == self.instance_id for fx in effects):
            return [("error.cmd.effect_missing", {"id": self.instance_id})]
        return []

    def run(self, doc, tx: Tx):
        effects, owner = _effects_owner(doc, self.track_id)
        new_effects = tuple(
            fx.model_copy(update={"enabled": self.enabled}) if fx.instance_id == self.instance_id else fx
            for fx in effects)
        _put_effects(tx, self.track_id, owner, new_effects)


# ---------------------------------------------------------------- 악기(STEP 3)
def _with_profile(doc, instrument_id: str, profile_id: str):
    lib = doc.extensions.library
    p = {k: v for k, v in lib.profiles.items() if k != instrument_id}
    if profile_id:
        p[instrument_id] = profile_id
    return doc.extensions.model_copy(update={"library": lib.model_copy(update={"profiles": p})})


class AssignInstrument(Command):
    """트랙에 악기를 배정한다. 같은 음색이 프로젝트에 있으면 그 악기를 쓰고, 없으면 넣는다. 음표와 표현은 건드리지 않는다."""
    label_key = "cmd.assign_instrument"

    def __init__(self, track_id: str, instrument: Instrument, profile_id: str = ""):
        self.track_id, self.instrument, self.profile_id = track_id, instrument, profile_id

    def label_params(self):
        return {"name": self.instrument.name}

    def validate(self, doc, policy):
        t = doc.tracks.get(self.track_id)
        if t is None:
            return [("error.cmd.track_missing", {"id": self.track_id})]
        if t.kind != "instrument":
            return [("error.cmd.not_instrument_track", {"name": t.name})]
        if t.protected and not policy.allow_protected:
            return [("error.cmd.track_protected", {"name": t.name})]
        old = doc.instruments.get(self.instrument.id)
        if old is not None and old != self.instrument:
            return [("error.cmd.id_exists", {"id": self.instrument.id})]
        return []

    def run(self, doc, tx: Tx):
        key = ("engine", "source_kind", "source", "bank", "program", "sha256", "synth")
        same = next((i for i in sorted(doc.instruments.values(), key=lambda i: i.id)
                     if all(getattr(i, k) == getattr(self.instrument, k) for k in key)), None)
        inst = same or self.instrument
        if same is None:
            tx.put_in("instruments", inst.id, inst)
        elif self.instrument.keyswitches and same.keyswitches != self.instrument.keyswitches:   # STEP 5 전에 넣은 악기에 주법 스위치를 채운다
            inst = same.model_copy(update={"keyswitches": self.instrument.keyswitches})
            tx.put_in("instruments", inst.id, inst)
        tx.replace_track(doc.tracks[self.track_id].model_copy(update={"instrument_id": inst.id}))
        if self.profile_id != doc.extensions.library.profiles.get(inst.id, ""):
            tx.set_attr("extensions", _with_profile(doc, inst.id, self.profile_id))


class RelinkInstrument(Command):
    """악기의 음원 파일을 다시 잇는다. ID·이름·지연 보정·트랙 배정은 그대로다."""
    label_key = "cmd.relink_instrument"

    def __init__(self, instrument_id: str, source: str, sha256: str):
        self.instrument_id, self.source, self.sha256 = instrument_id, source, sha256

    def validate(self, doc, policy):
        if self.instrument_id not in doc.instruments:
            return [("error.cmd.instrument_missing", {"id": self.instrument_id})]
        return []

    def run(self, doc, tx: Tx):
        old = doc.instruments[self.instrument_id]
        new = Instrument.model_validate({**old.model_dump(), "source_kind": "file", "source": self.source, "sha256": self.sha256})
        tx.put_in("instruments", new.id, new)


class SetComposeMode(Command):
    label_key = "cmd.compose_mode"

    def __init__(self, mode: str):
        self.mode = mode

    def validate(self, doc, policy):
        return [] if self.mode in ("realistic", "free") else [("error.cmd.compose_mode", {})]

    def run(self, doc, tx: Tx):
        lib = doc.extensions.library.model_copy(update={"compose_mode": self.mode})
        tx.set_attr("extensions", doc.extensions.model_copy(update={"library": lib}))
