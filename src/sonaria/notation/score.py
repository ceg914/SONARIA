"""연주 데이터 → 악보. 읽기만 한다. 원본 음의 시점과 길이, 표현, 자동화는 그대로 두고 적는 위치만 따로 계산한다.

- 격자: 4분음표 길이의 창마다 32분음표 격자와 셋잇단 격자(8분·16분) 가운데 음에 가까운 것을 고른다. 겹박자(6/8, 9/8, 12/8)는 셋잇단을 쓰지 않는다.
- 성부: 시작과 끝이 같은 음은 화음이다. 겹치는 음은 다른 성부로 나누고 보표마다 넷까지 쓴다. 넘치면 먼저 울리던 음을 짧게 적고 센다.
- 마디와 박에 맞춰 나눈 조각은 붙임줄로 잇는다.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field

from ..interchange.keys import MODE_SHIFT, SHARPS
from ..model.entities import TrackNotation
from ..model.timebase import PPQ, MeterMap, MeterPoint

FINE = PPQ // 8                 # 32분음표
TRIPLET = PPQ // 6              # 16분 셋잇단
TRIPLET_COST = 30               # 셋잇단은 이만큼은 더 잘 맞아야 고른다
SHORT_COST = 35                 # 32분음표나 16분 셋잇단의 자리는 이만큼 더 잘 맞아야 고른다
VOICES = 4
STRAIGHT = ((7680, "breve", 0), (5760, "whole", 1), (3840, "whole", 0), (2880, "half", 1), (1920, "half", 0), (1440, "quarter", 1), (960, "quarter", 0),
            (720, "eighth", 1), (480, "eighth", 0), (360, "16th", 1), (240, "16th", 0), (120, "32nd", 0))
TUPLET = ((640, "quarter"), (320, "eighth"), (160, "16th"))
STEPS = "CDEFGAB"
STEP_PC = (0, 2, 4, 5, 7, 9, 11)
FIFTH_ORDER = "FCGDAEB"


@dataclass
class Head:
    note_id: str
    pitch: int                  # 들리는 음높이
    velocity: int
    tie_from: bool = False
    tie_to: bool = False


@dataclass
class Symbol:
    """음표(화음) 또는 쉼표 하나. heads가 비면 쉼표다."""
    tick: int
    ticks: int
    kind: str                   # quarter, eighth…
    dots: int = 0
    tuplet: bool = False
    tuplet_start: bool = False
    tuplet_stop: bool = False
    full_bar: bool = False
    heads: list[Head] = field(default_factory=list)


@dataclass
class Bar:
    number: int                 # 못갖춘마디는 0
    start: int
    end: int
    meter: MeterPoint
    fifths: int                 # 적는 조표(이조를 적용한 것)
    concert_fifths: int
    mode: str
    voices: dict[tuple[int, int], list[Symbol]] = field(default_factory=dict)     # (보표, 성부) → 기호


@dataclass
class TrackScore:
    track_id: str
    clefs: tuple[str, ...]      # 보표마다 treble, bass, alto, tenor, percussion
    transpose: int              # 들리는 음 - 적는 음(반음)
    bars: list[Bar]
    moved: int = 0              # 적는 자리가 연주한 자리와 다른 음
    max_shift: int = 0          # 가장 크게 다른 시작 위치(tick)
    cut: int = 0                # 성부가 모자라 짧게 적은 음
    merged: int = 0             # 같은 자리의 같은 음이라 하나로 적은 음


# ---------------------------------------------------------------- 조표와 이조
def fifths_of(tonic: str, mode: str) -> int:
    f = SHARPS[tonic] + MODE_SHIFT[mode]
    return f + 12 if f < -7 else f - 12 if f > 7 else f


def written_shift(transpose: int) -> int:
    """들리는 조에서 적는 조로 갈 때 조표가 움직이는 수."""
    up = -transpose % 12
    return next(k for k in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6) if (7 * k - up) % 12 == 0)


def diatonic_of(transpose: int) -> int:
    """이조의 음이름 수(MusicXML transpose/diatonic)."""
    octaves = -transpose // 12
    return -(7 * octaves + 4 * written_shift(transpose) % 7)


def written_fifths(fifths: int, transpose: int) -> int:
    f = fifths + written_shift(transpose)
    return f + 12 if f < -7 else f - 12 if f > 7 else f


def spell(pitch: int, fifths: int, mode: str = "major") -> tuple[str, int, int]:
    """(음이름, 변화표, 옥타브). 조표에 가까운 이름을 고른다. 단조는 이끎음(가단조의 G#)이 들어가도록 한 칸 올려 고른다."""
    pc = pitch % 12
    lo = fifths - (3 if mode in ("minor", "aeolian") else 4)
    k = next(k for k in range(lo, lo + 12) if (7 * k) % 12 == pc)
    letter = FIFTH_ORDER[(k + 1) % 7]
    alter = (k + 1) // 7
    return letter, alter, (pitch - alter - STEP_PC[STEPS.index(letter)]) // 12 - 1


# ---------------------------------------------------------------- 마디
def bars_of(src, last: int, transpose: int) -> list[Bar]:
    mm = MeterMap(list(src.timing.meter))
    keys = src.timing.key
    pickup = has_pickup(src)
    out, n = [], 1
    while not out or out[-1].end < last:
        a, b = mm.bar_start_tick(n), mm.bar_start_tick(n + 1)
        k = keys[bisect.bisect_right([p.tick for p in keys], a) - 1]
        f = fifths_of(k.tonic, k.mode)
        out.append(Bar(n - pickup, a, b, mm.at(a), written_fifths(f, transpose), f, k.mode))
        n += 1
    return out


def has_pickup(src) -> bool:
    """첫 마디를 못갖춘마디로 적을 수 있는지. 첫 박자표가 한 마디만 이어지고 다음보다 짧아야 한다."""
    m = src.timing.meter
    if not src.extensions.notation.pickup or len(m) < 2:
        return False
    first, nxt = (PPQ * 4 // p.denominator * p.numerator for p in m[:2])
    return m[1].tick == first < nxt


def _compound(m: MeterPoint) -> bool:
    return m.denominator >= 8 and m.numerator % 3 == 0 and m.numerator > 3


# ---------------------------------------------------------------- 격자
class _Grid:
    """마디 안의 창마다 고른 격자."""

    def __init__(self, bars: list[Bar], spans):
        self.starts, self.ends, self.triplet = [], [], []
        for b in bars:
            t = b.start
            while t < b.end:
                e = t + PPQ if t + PPQ <= b.end and not _compound(b.meter) else b.end
                self.starts.append(t)
                self.ends.append(e)
                self.triplet.append(False)
                t = e
        cost = [[0.0, 0.0] for _ in self.starts]
        for a, b in spans:
            for t, w in ((a, 1.0), (b, 0.25)):      # 끝은 연주마다 들쭉날쭉해 덜 본다
                i = self.index(t)
                if self.ends[i] - self.starts[i] != PPQ:
                    continue
                r = t - self.starts[i]
                for k, unit in enumerate((FINE, TRIPLET)):
                    n = round(r / unit)
                    cost[i][k] += w * (abs(r - n * unit) + (n % 2) * SHORT_COST)
        for i, (s, t) in enumerate(cost):
            self.triplet[i] = self.ends[i] - self.starts[i] == PPQ and t + TRIPLET_COST < s

    def index(self, t: int) -> int:
        return min(len(self.starts) - 1, max(0, bisect.bisect_right(self.starts, t) - 1))

    def snap(self, t: int) -> int:
        i = self.index(t)
        unit = TRIPLET if self.triplet[i] else FINE
        return min(self.ends[i], self.starts[i] + (2 * (t - self.starts[i]) + unit) // (2 * unit) * unit)

    def after(self, t: int) -> int:
        """t 다음 격자점."""
        i = self.index(t)
        return min(self.ends[i], t + (TRIPLET if self.triplet[i] else FINE))


def _split(a: int, b: int, bar: Bar, grid: _Grid) -> list[tuple[int, int, str, int, bool]]:
    """한 마디 안의 [a, b)를 적을 수 있는 길이로 나눈다: (시작, 길이, 종류, 점, 셋잇단)."""
    out = []
    beat = 1440 if _compound(bar.meter) else PPQ if bar.meter.denominator <= 4 else PPQ * 4 // bar.meter.denominator
    while a < b:
        i = grid.index(a)
        ws, we = grid.starts[i], grid.ends[i]
        if grid.triplet[i] and not (a == ws and b >= we):
            left = min(b, we) - a
            d, kind = next((d, k) for d, k in TUPLET if d <= left and (d != 640 or (a - ws) % 320 == 0))
            out.append((a, d, kind, 0, True))
        else:
            left = b - a
            for j in range(i + 1, len(grid.starts)):        # 일부만 차지하는 셋잇단 창 앞에서 끊는다
                if grid.starts[j] >= b:
                    break
                if grid.triplet[j] and b < grid.ends[j]:
                    left = grid.starts[j] - a
            off = (a - bar.start) % beat
            if off:
                left = min(left, beat - off)
            d, kind, dots = next((x for x in STRAIGHT if x[0] <= left), (left, "32nd", 0))
            out.append((a, d, kind, dots, False))
        a += d
    return out


def _voices(chords, score: TrackScore) -> list[list]:
    """겹치지 않게 성부로 나눈다. chords: [시작, 끝, {음높이: 음}]. 높은 음이 앞 성부에 온다."""
    voices: list[list] = []
    for c in sorted(chords, key=lambda c: (c[0], -max(c[2]))):
        v = next((v for v in voices if v[-1][1] <= c[0]), None)
        if v is None and len(voices) < VOICES:
            voices.append(v := [])
        if v is None:
            v = min(voices, key=lambda v: (v[-1][0] == c[0], v[-1][1]))
            last = v[-1]
            score.cut += 1
            if last[0] == c[0]:             # 같이 시작한 음은 한 화음으로 적는다
                last[2].update({p: n for p, n in c[2].items() if p not in last[2]})
                continue
            last[1] = c[0]
        v.append(c)
    return voices


def track_score(src, track_id: str, last: int | None = None, check=lambda: None) -> TrackScore:
    """트랙 하나의 악보. last는 이 tick까지 마디를 만든다(여러 트랙의 길이를 맞출 때). check는 취소됐으면 예외를 낸다."""
    st = next((x for x in src.extensions.notation.tracks if x.track_id == track_id), TrackNotation(track_id=track_id))
    clips = {c.id: c for c in src.clips.values() if c.track_id == track_id}
    notes = [(clips[n.clip_id].start_tick + n.start_tick, n) for n in src.notes.values() if n.clip_id in clips]
    # 클립 끝을 넘는 부분은 울리지 않는다
    spans = [(a, min(a + n.length_tick, clips[n.clip_id].start_tick + clips[n.clip_id].length_tick), n) for a, n in notes
             if n.start_tick < clips[n.clip_id].length_tick]
    end = max([last or 0, *(b for _, b, _ in spans)])
    track = src.tracks[track_id]
    drum = track.category == "percussion" and st.clef == "auto"
    transpose = 0 if drum else st.transpose
    bars = bars_of(src, max(end, 1), transpose)
    clefs = _clefs(st.clef, track, [n.pitch - transpose for _, _, n in spans], drum)
    score = TrackScore(track_id, clefs, transpose, bars)
    grid = _Grid(bars, [(a, b) for a, b, _ in spans])
    staves: list[dict] = [{} for _ in clefs]
    for a, b, n in sorted(spans, key=lambda x: (x[0], x[2].pitch, x[2].id)):
        check()
        qa = grid.snap(a)
        qb = max(grid.snap(b), grid.after(qa))
        if qa >= bars[-1].end:              # 마지막 마디의 끝에 붙은 음
            qa, qb = bars[-1].end - FINE, bars[-1].end
        score.moved += qa != a or qb != b
        score.max_shift = max(score.max_shift, abs(qa - a))
        staff = 1 if len(clefs) == 2 and n.pitch - transpose < 60 else 0
        chord = staves[staff].setdefault((qa, min(qb, bars[-1].end)), {})
        if n.pitch in chord:
            score.merged += 1
        chord.setdefault(n.pitch, n)
    for s, groups in enumerate(staves):
        voices = _voices([[a, b, d] for (a, b), d in groups.items()], score) or [[]]
        for v, chords in enumerate(voices):
            check()
            _write(bars, grid, chords, (s, v))
    return score


@dataclass
class Measured:
    """배치에 쓰는 값. 창 너비와 무관해서 작업 스레드에서 미리 구할 수 있다."""
    bars: list[tuple[list[int], list[float], float]]        # 마디마다 (자리, 자리의 가로 위치, 너비)
    ids: set[str]


def measure(score: TrackScore, check=lambda: None) -> Measured:
    out, ids = [], set()
    for b in score.bars:
        check()
        wide: dict[int, float] = {}
        for v in b.voices.values():
            for s in v:
                ids.update(h.note_id for h in s.heads)
                marked = any(spell(h.pitch - score.transpose, b.fifths, b.mode)[1] for h in s.heads)
                wide[s.tick] = max(wide.get(s.tick, 0.0), 10.0 if marked else 0.0)
        ticks, xs, at = sorted(wide), [], 0.0
        for t, n in zip(ticks, ticks[1:] + [b.end]):
            at += wide[t]
            xs.append(at)
            at += 16 + min(44.0, 9.0 * ((n - t) / 240) ** 0.6)
        out.append((ticks, xs, max(56.0, at + 6)))
    return Measured(out, ids)


def _clefs(want: str, track, pitches, drum: bool) -> tuple[str, ...]:
    if drum:
        return ("percussion",)
    if want == "grand" or (want == "auto" and track.category == "keys"):
        return ("treble", "bass")
    if want != "auto":
        return (want,)
    ps = sorted(pitches) or [60]
    return ("bass",) if ps[len(ps) // 2] < 57 else ("treble",)


def _write(bars, grid, chords, key) -> None:
    """성부 하나를 마디마다 기호로 적는다. 첫 성부가 아니면 음이 없는 마디는 비운다."""
    i = 0
    for bar in bars:
        out: list[Symbol] = []
        t = bar.start
        while i < len(chords) and chords[i][1] <= bar.start:
            i += 1
        j = i
        has = False
        while t < bar.end:
            if j < len(chords) and chords[j][0] < bar.end:
                a, b, d = chords[j]
            else:
                a, b, d = bar.end, bar.end, {}
            if a > t:
                if t == bar.start and a == bar.end:
                    out.append(Symbol(t, a - t, "whole", full_bar=True))
                else:
                    out += [Symbol(x, n, kind, dots, tup) for x, n, kind, dots, tup in _split(t, a, bar, grid)]
                t = a
                continue
            has = True
            e = min(b, bar.end)
            for x, n, kind, dots, tup in _split(t, e, bar, grid):
                out.append(Symbol(x, n, kind, dots, tup, heads=[Head(nt.id, p, nt.velocity, x > a, x + n < b) for p, nt in sorted(d.items())]))
            t = e
            j += 1
        for k, s in enumerate(out):
            if s.tuplet:
                w = grid.index(s.tick)
                s.tuplet_start = k == 0 or not out[k - 1].tuplet or grid.index(out[k - 1].tick) != w
                s.tuplet_stop = k == len(out) - 1 or not out[k + 1].tuplet or grid.index(out[k + 1].tick) != w
        if has or key[1] == 0:
            bar.voices[key] = out
