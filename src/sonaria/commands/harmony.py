"""코드 트랙과 패턴(STEP 4 4-06). 코드와 패턴은 확장 정보에 두고, 음표로 넣으면 보통 음표가 된다."""
from __future__ import annotations

import re

from ..model.entities import CHORDS, ChordPoint, Clip, Note, Pattern, PatternNote, new_id
from ..model.timebase import TONICS, KeyPoint, MeterMap
from .base import Command, Problems
from .edits import MoveNotes, _protected_note

_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SCALES = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10), "aeolian": (0, 2, 3, 5, 7, 8, 10), "dorian": (0, 2, 3, 5, 7, 9, 10),
          "phrygian": (0, 1, 3, 5, 7, 8, 10), "lydian": (0, 2, 4, 6, 7, 9, 11), "mixolydian": (0, 2, 4, 5, 7, 9, 10), "locrian": (0, 1, 3, 5, 6, 8, 10)}
_ALIAS = {"M": "", "maj": "", "min": "m", "-": "m", "M7": "maj7", "min7": "m7", "-7": "m7", "°": "dim", "+": "aug", "ø": "m7b5", "sus": "sus4"}
MAX_CHORDS, MAX_PATTERNS, MAX_PATTERN_NOTES = 5000, 500, 5000


def pitch_class(name: str) -> int:
    return (_PC[name[0]] + (1 if name.endswith("#") else -1 if name.endswith("b") else 0)) % 12


def scale_pcs(tonic: str, mode: str) -> set[int]:
    """조성의 음이름 번호(0~11)."""
    return {(pitch_class(tonic) + d) % 12 for d in SCALES[mode]}


def to_scale(pitch: int, pcs: set[int], up: bool = False) -> int:
    """가장 가까운 조성 음. 같은 거리면 아래(up이면 위)."""
    return min((p for p in range(max(0, pitch - 6), min(127, pitch + 6) + 1) if p % 12 in pcs), key=lambda p: (abs(p - pitch), -p if up else p))


def key_at(doc, tick: int) -> KeyPoint:
    return [k for k in doc.timing.key if k.tick <= tick][-1]


# ---------------------------------------------------------------- 코드
def chord_name(c: ChordPoint) -> str:
    return "N.C." if c.root is None else c.root + c.quality + (f"/{c.bass}" if c.bass else "")


def parse_chord(text: str, tick: int = 0) -> ChordPoint | None:
    """'C#m7b5/G' 같은 이름. 읽을 수 없으면 None. 'N.C.'는 코드 없음."""
    t = text.strip()
    if t.upper().rstrip(".") in ("N.C", "NC"):
        return ChordPoint(tick=tick)
    m = re.fullmatch(r"([A-G][#b]?)([^/]*)(?:/([A-G][#b]?))?", t)
    if m is None:
        return None
    q = _ALIAS.get(m[2], m[2])
    if q not in CHORDS or m[1] not in TONICS or (m[3] and m[3] not in TONICS):
        return None
    return ChordPoint(tick=tick, root=m[1], quality=q, bass=m[3])


def voicing(c: ChordPoint, low: int, prev: list[int] | None = None) -> list[int]:
    """low 이상에서 시작하는 음들. prev가 있으면 자리바꿈 가운데 가장 적게 움직이는 것을 고른다. 베이스 음은 맨 아래에 둔다."""
    if c.root is None:
        return []
    root = low + (pitch_class(c.root) - low) % 12
    tones = [root + d for d in CHORDS[c.quality]]
    forms = [tones]
    for _ in tones[1:]:
        forms.append(sorted(forms[-1][1:] + [forms[-1][0] + 12]))
    forms += [[p - 12 for p in f] for f in forms if f[0] - 12 >= low - 5]
    if prev:
        mid = sum(prev) / len(prev)
        tones = min(forms, key=lambda f: (sum(min(abs(p - q) for q in prev) for p in f), abs(sum(f) / len(f) - mid), f))
    if c.bass:
        b = tones[0] - 1 - (tones[0] - 1 - pitch_class(c.bass)) % 12
        tones = [b, *tones]
    return [p for p in tones if 0 <= p <= 127]


def chord_notes(doc, clip: Clip, low: int = 60, velocity: int = 80) -> list[Note]:
    """클립과 겹치는 코드를 음표로 만든다. 다음 코드나 클립 끝까지 이어진다."""
    cs = doc.extensions.composition.chords
    out, prev, end = [], None, clip.start_tick + clip.length_tick
    for i, c in enumerate(cs):
        a, b = max(c.tick, clip.start_tick), min(cs[i + 1].tick if i + 1 < len(cs) else end, end)
        if a >= b or c.root is None:
            continue
        ps = voicing(c, low, prev)
        prev = ps[1:] if c.bass else ps
        out += [Note(id=new_id(), clip_id=clip.id, pitch=p, start_tick=a - clip.start_tick, length_tick=b - a, velocity=velocity) for p in ps]
    return out


def chords_text(chords, meter: MeterMap) -> str:
    out = []
    for c in chords:
        bar, beat, t = meter.tick_to_bbt(c.tick)
        out.append(f"{bar}{f':{beat}' if beat > 1 or t else ''}{f':{t}' if t else ''} {chord_name(c)}")
    return "\n".join(out)


class _SetComposition(Command):
    def _new(self, doc):
        raise NotImplementedError

    def run(self, doc, tx):
        tx.set_attr("extensions", doc.extensions.model_copy(update={"composition": self._new(doc.extensions.composition)}))


class SetChords(_SetComposition):
    label_key = "cmd.set_chords"

    def __init__(self, chords):
        self.chords = tuple(chords)

    def validate(self, doc, policy) -> Problems:
        ts = [c.tick for c in self.chords]
        return [("error.cmd.chords", {})] if ts != sorted(set(ts)) or len(ts) > MAX_CHORDS else []

    def _new(self, st):
        return st.model_copy(update={"chords": self.chords})


# ---------------------------------------------------------------- 패턴
def make_pattern(doc, note_ids, name: str, grid: int = 960) -> Pattern:
    """고른 음표를 첫 음이 있는 박부터의 패턴으로 만든다. 길이는 grid의 배수로 올린다."""
    ns = [doc.notes[i] for i in note_ids]
    a = min(n.start_tick for n in ns) // grid * grid
    end = max(n.start_tick + n.length_tick for n in ns) - a
    return Pattern(id=new_id(), name=name, length_tick=max(1, -(-end // grid)) * grid,
                   notes=tuple(sorted((PatternNote(pitch=n.pitch, start_tick=n.start_tick - a, length_tick=n.length_tick, velocity=n.velocity) for n in ns),
                                      key=lambda n: (n.start_tick, n.pitch))))


def pattern_notes(p: Pattern, clip: Clip, at: int, repeats: int = 1, transpose: int = 0) -> tuple[list[Note], int]:
    """클립 기준 at부터 repeats번. (음표, 넣지 못한 수): 클립 밖에서 시작하거나 음높이가 0~127을 벗어나는 음은 넣지 않는다."""
    out, lost = [], 0
    for k in range(repeats):
        for n in p.notes:
            s, pitch = at + k * p.length_tick + n.start_tick, n.pitch + transpose
            if 0 <= s < clip.length_tick and 0 <= pitch <= 127:
                out.append(Note(id=new_id(), clip_id=clip.id, pitch=pitch, start_tick=s, length_tick=n.length_tick, velocity=n.velocity))
            else:
                lost += 1
    return out, lost


class SavePattern(_SetComposition):
    label_key = "cmd.save_pattern"

    def __init__(self, pattern: Pattern):
        self.pattern = pattern

    def validate(self, doc, policy) -> Problems:
        ps = doc.extensions.composition.patterns
        if len(ps) >= MAX_PATTERNS or not 1 <= len(self.pattern.notes) <= MAX_PATTERN_NOTES:
            return [("error.cmd.pattern_limit", {"limit": MAX_PATTERN_NOTES})]
        return [("error.cmd.id_exists", {"id": self.pattern.id})] if any(p.id == self.pattern.id for p in ps) else []

    def _new(self, st):
        return st.model_copy(update={"patterns": (*st.patterns, self.pattern)})


class DeletePattern(_SetComposition):
    label_key = "cmd.delete_pattern"

    def __init__(self, pattern_id: str):
        self.pattern_id = pattern_id

    def validate(self, doc, policy) -> Problems:
        return [] if any(p.id == self.pattern_id for p in doc.extensions.composition.patterns) else [("error.cmd.pattern_missing", {})]

    def _new(self, st):
        return st.model_copy(update={"patterns": tuple(p for p in st.patterns if p.id != self.pattern_id)})


class FitToScale(Command):
    """고른 음표의 높이를 그 자리 조성의 가장 가까운 음으로 옮긴다."""
    label_key = "cmd.fit_to_scale"

    def __init__(self, note_ids: list[str]):
        self.note_ids = list(dict.fromkeys(note_ids))

    def label_params(self):
        return {"count": len(self.note_ids)}

    def validate(self, doc, policy) -> Problems:
        return [p for i in self.note_ids for p in _protected_note(doc, i, policy)][:20]

    def run(self, doc, tx):
        for i in self.note_ids:
            n = doc.notes[i]
            k = key_at(doc, doc.absolute_tick(n))
            p = to_scale(n.pitch, scale_pcs(k.tonic, k.mode))
            if p != n.pitch:
                tx.put_note(n.model_copy(update={"pitch": p}))


class MoveInScale(MoveNotes):
    """음계 잠금을 켠 채 높이를 옮긴다. 조성 밖에 떨어지면 옮기던 방향의 조성 음으로 간다. 시작 위치만 옮길 때는 높이를 바꾸지 않는다."""

    def validate(self, doc, policy):
        self._doc = doc
        return super().validate(doc, policy)

    def run(self, doc, tx):
        self._doc = doc
        super().run(doc, tx)

    def _moved(self, n):
        m = super()._moved(n)
        if self.delta_pitch == 0 or not 0 <= m.pitch <= 127:
            return m
        k = key_at(self._doc, max(0, self._doc.clips[n.clip_id].start_tick + m.start_tick))
        return m.model_copy(update={"pitch": to_scale(m.pitch, scale_pcs(k.tonic, k.mode), up=self.delta_pitch > 0)})
