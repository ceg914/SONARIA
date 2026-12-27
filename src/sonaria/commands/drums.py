"""드럼 패턴 편집(STEP 4 4-07). 타격은 보통 음표다. 스텝은 화면이 음표를 읽는 격자일 뿐이라 따로 저장하지 않는다."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass

from ..model.entities import Clip, Note, new_id
from .base import Command, Problems, Tx
from .edits import _protected_note

GM_DRUMS = range(35, 82)
DEFAULT_ROWS = (49, 51, 46, 44, 42, 50, 47, 43, 39, 37, 38, 36)   # 화면 위에서 아래로. 킥이 맨 아래
GHOST, NORMAL, ACCENT = 40, 90, 120


@dataclass(frozen=True)
class Step:
    tick: int       # 스윙을 넣은 자리(클립 기준)
    plain: int      # 스윙을 넣지 않은 자리
    index: int      # 마디 안의 순서. 홀수가 스윙으로 밀린다
    beat: bool      # 박의 첫 스텝


def swing_shift(grid: int, swing: float) -> int:
    """QuantizeNotes와 같은 규칙: 1이면 칸의 1/3만큼 늦춘다."""
    return int(round(swing * grid / 3))


def make_steps(doc, clip: Clip, grid: int, swing: float = 0.0) -> list[Step]:
    """클립에 걸친 스텝. 마디마다 새로 센다."""
    meter, out, end = doc.meter_map, [], clip.start_tick + clip.length_tick
    bar, shift = meter.tick_to_bbt(clip.start_tick)[0], swing_shift(grid, swing)
    a = meter.bar_start_tick(bar)
    while a < end:
        b, tpb = meter.bar_start_tick(bar + 1), meter.ticks_per_beat(meter.at(a))
        for i, t in enumerate(range(a, b, grid)):
            s = t + (shift if i % 2 else 0)
            if clip.start_tick <= t and s < end:
                out.append(Step(s - clip.start_tick, t - clip.start_tick, i, (t - a) % tpb == 0))
        a, bar = b, bar + 1
    return out


def step_of(steps: list[Step], tick: int) -> int:
    """가장 가까운 스텝의 순번. 같은 거리면 앞."""
    k = bisect_left(steps, tick, key=lambda s: s.tick)
    return min((j for j in (k - 1, k) if 0 <= j < len(steps)), key=lambda j: (abs(steps[j].tick - tick), j))


def rows_for(notes) -> list[int]:
    """기본 타격 악기에 클립에서 쓴 음높이를 더한 행. 기본 행의 순서를 지키고 나머지는 위에 높은음부터."""
    extra = sorted({n.pitch for n in notes} - set(DEFAULT_ROWS), reverse=True)
    return [*extra, *DEFAULT_ROWS]


def infer_swing(notes, steps: list[Step], grid: int) -> float:
    """홀수째 스텝에 놓인 음들이 가장 많이 밀린 정도(0~1). 그런 음이 없으면 0."""
    count: dict[int, int] = {}
    odd = [s for s in steps if s.index % 2]
    if not odd:
        return 0.0
    for n in notes:
        k = bisect_left(odd, n.start_tick + 1, key=lambda s: s.plain) - 1
        if k >= 0 and 0 <= (d := n.start_tick - odd[k].plain) <= swing_shift(grid, 1.0):
            count[d] = count.get(d, 0) + 1
    if not count:
        return 0.0
    d = max(count, key=lambda x: (count[x], -x))
    return min(1.0, round(d * 300 / grid) / 100)


def hit(clip: Clip, pitch: int, step: Step, grid: int, velocity: int) -> Note:
    return Note(id=new_id(), clip_id=clip.id, pitch=pitch, start_tick=step.tick, length_tick=grid, velocity=velocity)


class SetSwing(Command):
    """홀수째 스텝에 정확히 놓인 음만 새 스윙 자리로 옮긴다. 손으로 옮겨 둔 음은 그대로 둔다."""
    label_key = "cmd.set_swing"

    def __init__(self, clip_id: str, grid: int, old: float, new: float):
        self.clip_id, self.grid, self.old, self.new = clip_id, int(grid), float(old), float(new)

    def label_params(self):
        return {"percent": round(self.new * 100)}

    def moves(self, doc) -> dict[str, int]:
        c = doc.clips[self.clip_id]
        a, b = swing_shift(self.grid, self.old), swing_shift(self.grid, self.new)
        # 새 자리가 클립 끝을 넘는 음은 옮기지 않는다
        at = {s.plain + a: s.plain + b for s in make_steps(doc, c, self.grid) if s.index % 2 and s.plain + b < c.length_tick}
        return {n.id: at[n.start_tick] for n in doc.notes_in_clip(c.id) if at.get(n.start_tick, n.start_tick) != n.start_tick}

    def validate(self, doc, policy) -> Problems:
        if self.clip_id not in doc.clips:
            return [("error.cmd.clip_missing", {"id": self.clip_id})]
        return [p for i in self.moves(doc) for p in _protected_note(doc, i, policy)][:20]

    def run(self, doc, tx: Tx):
        for i, t in self.moves(doc).items():
            tx.put_note(doc.notes[i].model_copy(update={"start_tick": t}))

    def summary(self):
        return {"type": "SetSwing", "swing": self.new}
