"""기타·베이스 튜닝과 현/프렛 자리(STEP 4 4-07).

음표는 음높이만 갖는다. 연주자가 고른 현은 표현 레이어(NoteExpression.string)에, 트랙의 튜닝은 작곡 도구 상태에 둔다.
고르지 않은 음의 현은 저장하지 않고 assign()으로 그때그때 정한다. 1번 현이 가장 높은(가는) 현이다.
"""
from __future__ import annotations

import re

from ..model.document import check_expression
from ..model.entities import Note, NoteExpression
from .base import Command, Problems, Tx
from .edits import AddNotes, _protected_note

MAX_FRET, MAX_STRINGS = 24, 12
TUNINGS = {"guitar": (40, 45, 50, 55, 59, 64), "drop_d": (38, 45, 50, 55, 59, 64), "half_down": (39, 44, 49, 54, 58, 63),
           "dadgad": (38, 45, 50, 55, 57, 62), "open_g": (38, 43, 50, 55, 59, 62), "guitar7": (35, 40, 45, 50, 55, 59, 64),
           "bass": (28, 33, 38, 43), "bass_drop_d": (26, 33, 38, 43), "bass5": (23, 28, 33, 38, 43), "ukulele": (67, 60, 64, 69)}
_NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def tuning_of(doc, track_id: str) -> tuple[int, ...]:
    """트랙의 튜닝(굵은 현부터). 정한 적이 없으면 GM 베이스 음색은 4현 베이스, 나머지는 표준 기타."""
    t = doc.extensions.composition.tunings.get(track_id)
    if t is not None:
        return t
    tr = doc.tracks.get(track_id)
    i = doc.instruments.get(tr.instrument_id) if tr is not None and tr.instrument_id else None
    return TUNINGS["bass" if i is not None and i.engine == "fluidsynth" and i.bank == 0 and 32 <= i.program <= 39 else "guitar"]


def parse_pitch(text: str) -> int | None:
    """'C#4'나 '61'. 읽을 수 없거나 0~127 밖이면 None."""
    t = text.strip()
    m = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d)", t)
    if m is not None:
        p = _NAMES[m[1].upper()] + {"#": 1, "b": -1, "": 0}[m[2]] + 12 * (int(m[3]) + 1)
    elif re.fullmatch(r"[0-9]{1,3}", t):
        p = int(t)
    else:
        return None
    return p if 0 <= p <= 127 else None


def parse_tuning(text: str) -> tuple[int, ...] | None:
    """'E2 A2 D3 G3 B3 E4'(굵은 현부터). 읽을 수 없으면 None."""
    out = [None if w.isdigit() else parse_pitch(w) for w in text.replace(",", " ").split()]
    return tuple(out) if 1 <= len(out) <= MAX_STRINGS and None not in out else None


def fret_on(pitch: int, string: int, tuning) -> int | None:
    """그 현에서 이 음을 내는 프렛. 낼 수 없으면 None."""
    if not 1 <= string <= len(tuning):
        return None
    f = pitch - tuning[len(tuning) - string]
    return f if 0 <= f <= MAX_FRET else None


def assign(notes, tuning, chosen: dict[str, int] | None = None) -> dict[str, tuple[int, int]]:
    """음표 → (현, 프렛). 함께 시작하는 음은 서로 다른 현에 놓는다. 놓을 현이 없는 음은 결과에 없다.

    고른 현(chosen)이 먼저다. 나머지는 손가락이 벌어지는 폭, 앞 자리와의 거리, 아직 울리는 현을 피하는 정도로 고른다.
    """
    chosen = chosen or {}
    out: dict[str, tuple[int, int]] = {}
    busy: dict[int, int] = {}
    pos, ns, i = 0.0, sorted(notes, key=lambda n: (n.start_tick, n.pitch, n.id)), 0
    while i < len(ns):
        j = i
        while j < len(ns) and ns[j].start_tick == ns[i].start_tick:
            j += 1
        group, tick, i = ns[i:j], ns[i].start_tick, j
        got: dict[str, tuple[int, int]] = {}
        for n in group:
            s = chosen.get(n.id)
            if s is not None and (f := fret_on(n.pitch, s, tuning)) is not None and s not in {x for x, _ in got.values()}:
                got[n.id] = (s, f)
        rest = [(n, [(s, f) for s in range(1, len(tuning) + 1) if (f := fret_on(n.pitch, s, tuning)) is not None]) for n in group if n.id not in got]
        rest = sorted((r for r in rest if r[1]), key=lambda r: (len(r[1]), r[0].pitch))[:len(tuning) - len(got)]
        got |= _fit(rest, dict(got), pos, {s for s, e in busy.items() if e > tick})
        fretted = [f for _, f in got.values() if f]
        if fretted:
            pos = sum(fretted) / len(fretted)
        for n in group:
            if n.id in got:
                busy[got[n.id][0]] = tick + n.length_tick
        out |= got
    return out


def _fit(rest, fixed, pos, ringing) -> dict[str, tuple[int, int]]:
    """rest의 음마다 현을 하나씩 고르는 값이 가장 작은 조합."""
    best: list = [float("inf"), {}]
    used0 = {s for s, _ in fixed.values()}
    fr0 = [f for _, f in fixed.values() if f]

    def go(k, used, lo, hi, cost, acc):
        if cost >= best[0]:
            return
        if k == len(rest):
            best[:] = [cost, dict(acc)]
            return
        n, opts = rest[k]
        for s, f in sorted(opts, key=lambda o: abs(o[1] - pos) if o[1] else 0):
            if s in used:
                continue
            a, b = (min(lo, f), max(hi, f)) if f else (lo, hi)
            wide = 20 * (max(0, b - a - 4) - max(0, hi - lo - 4)) + 2 * ((b - a if b >= a else 0) - (hi - lo if hi >= lo else 0))
            acc[n.id] = (s, f)
            go(k + 1, used | {s}, a, b, cost + wide + (0.6 * abs(f - pos) + 0.3 * f if f else 0) + (6 if s in ringing else 0), acc)
            del acc[n.id]
        go(k + 1, used, lo, hi, cost + 1000, acc)      # 이 음은 놓지 않는다

    go(0, used0, min(fr0, default=99), max(fr0, default=-1), 0.0, {})
    return best[1]


def layout(doc, clip_id: str) -> dict[str, tuple[int, int]]:
    ns = doc.notes_in_clip(clip_id)
    chosen = {n.id: e.string for n in ns if (e := doc.expressions.get(n.id)) is not None and e.string is not None}
    return assign(ns, tuning_of(doc, doc.clips[clip_id].track_id), chosen)


REACH = 5   # 한 손 모양으로 닿는 프렛 폭


def technique_issues(doc, clip_id: str) -> dict[str, list[str]]:
    """주법과 운지가 맞지 않는 음. 문제 이름 → 음표 ID. 소리는 그대로 나고 알리기만 한다.
    해머온은 같은 현에서 바로 앞의 낮은 프렛, 풀오프는 높은 프렛이 있어야 하고 닿는 거리여야 한다. 개방현은 벤드할 수 없다."""
    ns = sorted(doc.notes_in_clip(clip_id), key=lambda n: (n.start_tick, n.pitch))
    names = {n.id: e.articulation for n in ns if (e := doc.expressions.get(n.id)) is not None and e.articulation in ("hammer_on", "pull_off", "bend")}
    out: dict[str, list[str]] = {}
    if not names:
        return out
    where, last = layout(doc, clip_id), {}
    for n in ns:
        at = where.get(n.id)
        if at is None:
            continue
        kind, (string, fret), prev = names.get(n.id), at, last.get(at[0])
        if kind == "bend" and fret == 0:
            out.setdefault("open_bend", []).append(n.id)
        elif kind in ("hammer_on", "pull_off"):
            step = None if prev is None or n.start_tick - prev[1] > 240 else fret - prev[0]      # 앞 음이 32분음표 넘게 끊겼으면 이어지지 않는다
            if step is None or (step <= 0 if kind == "hammer_on" else step >= 0):
                out.setdefault(kind, []).append(n.id)
            elif abs(step) > REACH and min(fret, prev[0]) > 0:
                out.setdefault("reach", []).append(n.id)
        last[string] = (fret, n.start_tick + n.length_tick)
    return out


def _with_string(doc, note_id: str, string: int | None) -> NoteExpression | None:
    e = (doc.expressions.get(note_id) or NoteExpression(note_id=note_id)).model_copy(update={"string": string})
    return None if e == NoteExpression(note_id=note_id) else e


class SetTuning(Command):
    """트랙의 튜닝. 음높이는 그대로 두고 프렛 자리만 새로 읽는다. None이면 기본값으로 돌린다."""
    label_key = "cmd.set_tuning"

    def __init__(self, track_id: str, tuning: tuple[int, ...] | None):
        self.track_id, self.tuning = track_id, None if tuning is None else tuple(tuning)

    def validate(self, doc, policy) -> Problems:
        t = doc.tracks.get(self.track_id)
        if t is None:
            return [("error.cmd.track_missing", {"id": self.track_id})]
        if t.protected and not policy.allow_protected:
            return [("error.cmd.track_protected", {"id": t.id})]
        ok = self.tuning is None or (1 <= len(self.tuning) <= MAX_STRINGS and all(0 <= p <= 127 for p in self.tuning))
        return [] if ok else [("error.cmd.tuning", {})]

    def run(self, doc, tx: Tx):
        set_tuning(doc, tx, self.track_id, self.tuning)


def set_tuning(doc, tx: Tx, track_id: str, tuning) -> None:
    st = doc.extensions.composition
    d = {k: v for k, v in st.tunings.items() if k != track_id}
    if tuning is not None:
        d[track_id] = tuning
    tx.set_attr("extensions", doc.extensions.model_copy(update={"composition": st.model_copy(update={"tunings": d})}))


class SetStrings(Command):
    """음마다 칠 현을 정한다. None이면 자동으로 돌린다. 음높이는 그대로다."""
    label_key = "cmd.set_strings"

    def __init__(self, strings: dict[str, int | None]):
        self.strings = dict(strings)

    def label_params(self):
        return {"count": len(self.strings)}

    def validate(self, doc, policy) -> Problems:
        P: Problems = [p for i in self.strings for p in _protected_note(doc, i, policy)]
        if P:
            return P[:20]
        for i, s in self.strings.items():
            n = doc.notes[i]
            if s is not None and fret_on(n.pitch, s, tuning_of(doc, doc.clips[n.clip_id].track_id)) is None:
                P.append(("error.cmd.fret_range", {"string": s}))
        return P[:20]

    def run(self, doc, tx: Tx):
        for i, s in self.strings.items():
            if (e := _with_string(doc, i, s)) != doc.expressions.get(i):
                tx.set_expression(i, e)


class MoveToFret(Command):
    """음 하나를 그 현과 프렛으로 옮긴다. 음높이가 함께 바뀐다."""
    label_key = "cmd.move_to_fret"

    def __init__(self, note_id: str, string: int, fret: int):
        self.note_id, self.string, self.fret = note_id, int(string), int(fret)

    def _pitch(self, doc) -> int | None:
        tun = tuning_of(doc, doc.clips[doc.notes[self.note_id].clip_id].track_id)
        ok = 1 <= self.string <= len(tun) and 0 <= self.fret <= MAX_FRET
        return tun[len(tun) - self.string] + self.fret if ok else None

    def validate(self, doc, policy) -> Problems:
        if (P := _protected_note(doc, self.note_id, policy)):
            return P
        p = self._pitch(doc)
        return [("error.cmd.fret_range", {"string": self.string})] if p is None or p > 127 else []

    def run(self, doc, tx: Tx):
        tx.put_note(doc.notes[self.note_id].model_copy(update={"pitch": self._pitch(doc)}))
        tx.set_expression(self.note_id, _with_string(doc, self.note_id, self.string))


class AddFretNote(AddNotes):
    """프렛보드에서 넣은 음. 고른 현을 함께 기록한다."""

    def __init__(self, note: Note, string: int):
        super().__init__([note])
        self.string = int(string)

    def validate(self, doc, policy) -> Problems:
        n = self.notes[0]
        if (P := super().validate(doc, policy)):
            return P
        if fret_on(n.pitch, self.string, tuning_of(doc, doc.clips[n.clip_id].track_id)) is None:
            return [("error.cmd.fret_range", {"string": self.string})]
        return check_expression(doc, n, NoteExpression(note_id=n.id, string=self.string))

    def run(self, doc, tx: Tx):
        super().run(doc, tx)
        tx.set_expression(self.notes[0].id, _with_string(doc, self.notes[0].id, self.string))
