"""STEP 5: 휴머나이즈, 스트럼, 믹서 자동화, 신시사이저 음색. 원본 음표(음높이·위치·길이·세기)는 바꾸지 않는다."""
from __future__ import annotations

import hashlib
import math

from ..model.document import ProjectDocument
from ..model.automation import value_range
from ..model.entities import AutomationLane, AutomationPoint, Instrument, new_id
from ..model.synth import SynthPatch
from .arrange import SetExpressions
from .base import Command, Tx


def _gauss(seed: int, note_id: str, what: str) -> float:
    """씨앗과 음표 ID로 정해지는 표준정규 값(±2로 자름). 고른 순서나 함께 고른 음에 영향받지 않는다."""
    h = hashlib.sha256(f"{seed}:{note_id}:{what}".encode()).digest()
    u, v = (int.from_bytes(h[:8], "big") + 1) / 2**64, int.from_bytes(h[8:16], "big") / 2**64
    return max(-2.0, min(2.0, math.sqrt(-2.0 * math.log(u)) * math.cos(2 * math.pi * v)))


class _PerNote(SetExpressions):
    """음마다 다른 값을 넣는 표현 편집. 검증과 기록은 SetExpressions와 같다."""

    def __init__(self, note_ids: list[str]):
        super().__init__(note_ids, {})

    def _values(self, doc, note_id: str) -> dict:
        raise NotImplementedError

    def _new(self, doc, i: str):
        if i in doc.notes:
            self.values = self._values(doc, i)
        return super()._new(doc, i)


class HumanizeNotes(_PerNote):
    """시간·세기·길이를 조금씩 흩는다. 같은 음에 같은 씨앗이면 결과가 같다. 앞서 넣은 시간·세기·길이 표현은 새 값으로 바뀌고 쌓이지 않는다.
    amount는 0~1이고, 1이면 시간 ±20 ms, 세기 ±16, 길이 ±10%가 상한이다(표준편차는 그 절반)."""
    label_key = "cmd.humanize"

    def __init__(self, note_ids: list[str], seed: int, amount: float = 0.5, *, timing: bool = True, velocity: bool = True, length: bool = True):
        super().__init__(note_ids)
        self.seed, self.amount = int(seed), float(amount)
        self.timing, self.velocity, self.length = timing, velocity, length

    def validate(self, doc, policy):
        if not (0.0 < self.amount <= 1.0 and 0 <= self.seed < 2**31 and (self.timing or self.velocity or self.length)):
            return [("error.cmd.expression", {})]
        return super().validate(doc, policy)

    def _values(self, doc, i):
        n = doc.notes[i]
        out: dict = {"humanize_seed": self.seed}
        if self.timing:
            ms = round(10.0 * self.amount * _gauss(self.seed, i, "t"), 2)
            floor = -doc.tempo_map.tick_to_seconds(doc.absolute_tick(n)) * 1000.0      # 곡 시작보다 앞으로 가지 않는다
            out["timing_offset_ms"] = max(ms, math.ceil(floor * 100) / 100)
        if self.velocity:
            out["velocity"] = max(1, min(127, n.velocity + round(8.0 * self.amount * _gauss(self.seed, i, "v"))))
        if self.length:
            out["length_scale"] = round(1.0 + 0.05 * self.amount * _gauss(self.seed, i, "l"), 4)
        return out

    def summary(self):
        return {"type": "HumanizeNotes", "count": len(self.note_ids), "seed": self.seed, "amount": self.amount}


class StrumNotes(_PerNote):
    """함께 시작하는 음을 낮은 음부터(down) 또는 높은 음부터 차례로 늦춘다. ms는 이웃한 두 음의 간격이고 0이면 시간 밀기를 지운다."""
    label_key = "cmd.strum"

    def __init__(self, note_ids: list[str], ms: float, down: bool = True):
        super().__init__(note_ids)
        self.ms, self.down, self._order = float(ms), down, None

    def validate(self, doc, policy):
        if not 0.0 <= self.ms <= 80.0:
            return [("error.cmd.expression", {})]
        chords: dict[int, list] = {}
        for i in self.note_ids:
            if i in doc.notes:
                n = doc.notes[i]
                chords.setdefault(doc.absolute_tick(n), []).append(n)
        self._order = {n.id: k for ns in chords.values() for k, n in enumerate(sorted(ns, key=lambda n: (n.pitch, n.id), reverse=not self.down))}
        return super().validate(doc, policy)

    def _values(self, doc, i):
        return {"timing_offset_ms": round(min(500.0, self._order[i] * self.ms), 3)}

    def summary(self):
        return {"type": "StrumNotes", "count": len(self.note_ids), "ms": self.ms, "down": self.down}


class SetAutomation(Command):
    """트랙의 음량 또는 팬 자동화를 통째로 바꾼다. 지점이 없으면 레인을 지운다. 믹서의 값은 그대로 둔다."""
    label_key = "cmd.set_automation"

    def __init__(self, track_id: str | None, parameter: str, points: dict[int, float], linear: bool = True):
        self.track_id, self.parameter, self.points, self.linear, self.id = track_id, parameter, dict(points), linear, new_id()

    def _old(self, doc) -> AutomationLane | None:
        return lane_of(doc, self.track_id, self.parameter)

    def _lane(self, doc) -> AutomationLane:
        old = self._old(doc)
        return AutomationLane(id=old.id if old else self.id, track_id=self.track_id, parameter=self.parameter, interpolation="linear" if self.linear else "step",
                              points=tuple(AutomationPoint(tick=t, value=v) for t, v in sorted(self.points.items())))

    def validate(self, doc, policy):
        t = doc.tracks.get(self.track_id) if self.track_id is not None else None
        if t is None and self.track_id is not None:
            return [("error.cmd.track_missing", {"id": self.track_id})]
        if t is not None and t.protected and not policy.allow_protected:
            return [("error.cmd.track_protected", {"name": t.name})]
        lo, hi = value_range(doc, self.track_id, self.parameter) or (0, 0)
        if lo == hi or len(self.points) > 20000 or any(k < 0 or not lo <= v <= hi for k, v in self.points.items()):
            return [("error.model.automation_range", {"id": self.parameter})]
        return []

    def run(self, doc, tx: Tx):
        old = self._old(doc)
        if self.points:
            lane = self._lane(doc)
            tx.put_in("automation", lane.id, lane)
        elif old is not None:
            tx.put_in("automation", old.id, None)

    def summary(self):
        return {"type": "SetAutomation", "track_id": self.track_id, "parameter": self.parameter, "points": len(self.points)}


def lane_of(doc: ProjectDocument, track_id: str | None, parameter: str) -> AutomationLane | None:
    return next((a for a in sorted(doc.automation.values(), key=lambda a: a.id) if a.track_id == track_id and a.parameter == parameter), None)


class SetSynth(Command):
    """트랙의 신시사이저 음색. 신시사이저가 아닌 트랙이면 새 신시사이저로 바꾼다. 다른 트랙이 함께 쓰는 악기는 건드리지 않고 새로 만든다."""
    label_key = "cmd.set_synth"

    def __init__(self, track_id: str, patch: SynthPatch, name: str):
        self.track_id, self.patch, self.name, self.id = track_id, patch, name[:128], new_id()

    def validate(self, doc, policy):
        t = doc.tracks.get(self.track_id)
        if t is None:
            return [("error.cmd.track_missing", {"id": self.track_id})]
        if t.kind != "instrument":
            return [("error.cmd.not_instrument_track", {"name": t.name})]
        if t.protected and not policy.allow_protected:
            return [("error.cmd.track_protected", {"name": t.name})]
        return []

    def run(self, doc, tx: Tx):
        t = doc.tracks[self.track_id]
        old = doc.instruments.get(t.instrument_id or "")
        shared = any(x.instrument_id == t.instrument_id for x in doc.tracks.values() if x.id != t.id)
        if old is not None and old.engine == "synth" and not shared:
            new = old.model_copy(update={"synth": self.patch, "name": self.name})
        else:
            new = Instrument(id=self.id, name=self.name, engine="synth", synth=self.patch)
        tx.put_in("instruments", new.id, new)
        if t.instrument_id != new.id:
            tx.replace_track(t.model_copy(update={"instrument_id": new.id}))

    def summary(self):
        return {"type": "SetSynth", "track_id": self.track_id, "name": self.name}
