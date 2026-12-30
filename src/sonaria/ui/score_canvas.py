"""오선보 그리기와 고르기. 기호는 Bravura(SMuFL) 글꼴로 그린다. 문서를 직접 바꾸지 않고 신호만 보낸다."""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core.strings import tr
from ..notation.score import FIFTH_ORDER, STEP_PC, STEPS, Measured, TrackScore, measure, spell

FONT = "Bravura"
SP = 8.0                    # 오선 한 칸
MARGIN = 16.0
STAFF_GAP = 9 * SP          # 큰보표의 위아래 보표 사이
SYSTEM_GAP = 9 * SP
CLEF = {"treble": ("\ue050", 6, 30), "bass": ("\ue062", 2, 18), "alto": ("\ue05c", 4, 24), "tenor": ("\ue05c", 2, 24), "percussion": ("\ue069", 4, 30)}
#        기호, 기호가 앉는 자리(맨 윗줄에서 아래로 세는 반 칸), 맨 윗줄의 음(C0부터 세는 음이름 번호는 아래 _top)
TOP = {"treble": 5 * 7 + 3, "bass": 3 * 7 + 5, "alto": 4 * 7 + 4, "tenor": 4 * 7 + 2, "percussion": 5 * 7 + 3}     # F5, A3, G4, E4
HEAD = {"breve": "\ue0a0", "whole": "\ue0a2", "half": "\ue0a3"}
REST = {"breve": "\ue4e2", "whole": "\ue4e3", "half": "\ue4e4", "quarter": "\ue4e5", "eighth": "\ue4e6", "16th": "\ue4e7", "32nd": "\ue4e8"}
FLAG = {"eighth": ("\ue240", "\ue241"), "16th": ("\ue242", "\ue243"), "32nd": ("\ue244", "\ue245")}
ACC = {-2: "\ue264", -1: "\ue260", 0: "\ue261", 1: "\ue262", 2: "\ue263"}
SHARP_AT = {"treble": (0, 3, -1, 2, 5, 1, 4)}      # 조표의 자리: 높은음자리표 기준, 맨 윗줄에서 아래로 반 칸
FLAT_AT = {"treble": (4, 1, 5, 2, 6, 3, 7)}
KEY_SHIFT = {"treble": 0, "bass": 2, "alto": 1, "tenor": -1, "percussion": 0}


def has_font() -> bool:
    return FONT in QFontDatabase.families()


@dataclass
class _Head:
    note_id: str
    rect: QRectF
    y: float
    alter: int | None       # 적을 변화표. None이면 적지 않는다


@dataclass
class _Item:
    sym: object
    x: float
    staff: int
    voice: int
    heads: list[_Head] = field(default_factory=list)
    up: bool = True


@dataclass
class _Cell:
    bar: object
    x: float
    width: float
    head: float             # 마디 앞의 음자리표·조표·박자표가 차지하는 너비
    show_key: bool
    show_time: bool
    ticks: list[int] = field(default_factory=list)
    raw: list[float] = field(default_factory=list)      # 넓히기 전의 자리
    k: float = 1.0                                      # 줄을 맞추려고 넓힌 비율
    xs: list[float] = field(default_factory=list)
    items: list[_Item] = field(default_factory=list)


@dataclass
class _System:
    y: float
    cells: list[_Cell]
    placed: bool = False    # 음표 자리는 보이거나 누를 때 구한다


class ScoreCanvas(QWidget):
    selection_changed = Signal()
    insert_requested = Signal(int, int)         # tick, 적는 음높이
    key_edit = Signal(str, int)                 # pitch(반음), delete

    def __init__(self, palette, parent=None):
        super().__init__(parent)
        self.pal = palette
        self.score: TrackScore | None = None
        self.selection: set[str] = set()
        self.inserting = False
        self.step = 480                         # 넣을 음의 길이이자 위치 격자
        self.meters: dict[int, tuple[int, int]] = {}
        self.measured: Measured | None = None
        self._systems: list[_System] = []
        self._height = 200.0
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(tr("score.canvas"))

    # ------------------------------------------------------------ 자료
    def set_score(self, score: TrackScore | None, meters=None, measured: Measured | None = None) -> None:
        """meters: 마디 순번 → 적을 박자표(못갖춘마디처럼 실제 길이와 다를 때)."""
        self.score, self.meters = score, meters or {}
        self.measured = measured or (measure(score) if score is not None else None)
        if score is not None:
            self.selection &= self.measured.ids
        self._layout()

    def _meter(self, i: int):
        m = self.score.bars[i].meter
        return self.meters.get(i, (m.numerator, m.denominator))

    @property
    def staff_count(self) -> int:
        return len(self.score.clefs) if self.score else 1

    def _system_height(self) -> float:
        return 4 * SP + (self.staff_count - 1) * (4 * SP + STAFF_GAP) + SYSTEM_GAP

    def _staff_y(self, sy: float, staff: int) -> float:
        return sy + staff * (4 * SP + STAFF_GAP)

    # ------------------------------------------------------------ 배치
    def _layout(self) -> None:
        self._systems = []
        if self.score is not None:
            right = max(320.0, self.width() - MARGIN)
            y, x, cells = MARGIN + 5 * SP, MARGIN, []
            for i, b in enumerate(self.score.bars):
                prev = self.score.bars[i - 1] if i else None
                time = prev is None or self._meter(i) != self._meter(i - 1)
                key = prev is not None and b.fifths != prev.fifths
                c = self._cell(i, x, not cells, key, time)
                if cells and x + c.width > right:
                    self._justify(cells, right)
                    self._systems.append(_System(y, cells))
                    y += self._system_height()
                    x, cells = MARGIN, []
                    c = self._cell(i, x, True, key, time)
                cells.append(c)
                x += c.width
            self._systems.append(_System(y, cells))
            self._height = y + self._system_height()
        self.setFixedHeight(int(max(200, self._height)))
        self.update()

    def _cell(self, i: int, x: float, first: bool, key: bool, time: bool) -> _Cell:
        b, head = self.score.bars[i], 10.0
        if first:
            head += 28
        if first or key:
            head += abs(b.fifths) * 8 + (6 if b.fifths else 0)
        if time:
            head += 24
        ticks, xs, width = self.measured.bars[i]
        c = _Cell(b, x, head + width, head, first or key, time, ticks, xs)
        return c

    @staticmethod
    def _justify(cells, right: float) -> None:
        """줄의 오른쪽 끝을 맞춘다. 음 사이만 넓힌다."""
        body = sum(c.width - c.head for c in cells)
        k = 1 + max(0.0, right - cells[-1].x - cells[-1].width) / max(1.0, body)
        x = cells[0].x
        for c in cells:
            c.x = x
            c.k = k
            c.width = c.head + (c.width - c.head) * k
            x += c.width

    def _line(self, clef: str, step: str, octave: int) -> int:
        """맨 윗줄에서 아래로 센 반 칸."""
        return TOP[clef] - (octave * 7 + STEPS.index(step))

    def _ready(self, s: _System) -> _System:
        if not s.placed:
            s.placed = True
            for c in s.cells:
                c.xs = [c.head + v * c.k for v in c.raw]
                self._place(s, c)
        return s

    def _syms(self, bar, staff: int):
        """(기호, 성부)를 자리 차례로."""
        return sorted(((x, v) for (sf, v), xs in bar.voices.items() if sf == staff for x in xs), key=lambda p: (p[0].tick, p[1]))

    def _place(self, s: _System, c: _Cell) -> None:
        many = {st: sum(k[0] == st for k in c.bar.voices) > 1 for st in range(self.staff_count)}
        for st in range(self.staff_count):
            state = {}              # (음이름, 옥타브) → 이 마디에서 마지막으로 적은 변화표
            clef, top = self.score.clefs[st], self._staff_y(s.y, st)
            signed = {FIFTH_ORDER[i]: 1 for i in range(max(0, c.bar.fifths))} | {FIFTH_ORDER[6 - i]: -1 for i in range(max(0, -c.bar.fifths))}
            for x, v in self._syms(c.bar, st):
                px = c.x + c.xs[bisect.bisect_left(c.ticks, x.tick)]
                it = _Item(x, px, st, v)
                for h in x.heads:
                    step, alter, octave = spell(h.pitch - self.score.transpose, c.bar.fifths if clef != "percussion" else 0, c.bar.mode)
                    octave += clef == "percussion"
                    show = None
                    if clef != "percussion" and not h.tie_from and state.get((step, octave), signed.get(step, 0)) != alter:
                        show = alter
                    if clef != "percussion":
                        state[step, octave] = alter
                    y = top + self._line(clef, step, octave) * SP / 2
                    it.heads.append(_Head(h.note_id, QRectF(px - 2, y - SP / 2, SP * 1.5, SP), y, show))
                if it.heads:
                    mid = sum(h.y for h in it.heads) / len(it.heads)
                    it.up = v % 2 == 0 if many[st] else mid > top + 2 * SP
                c.items.append(it)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            self._layout()

    def sizeHint(self) -> QSize:
        return QSize(800, int(self._height))

    # ------------------------------------------------------------ 그리기
    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(e.rect(), self.pal.background)
        if self.score is None:
            p.setPen(self.pal.interactive_border)
            p.drawText(self.rect(), Qt.AlignCenter, tr("score.empty"))
            return
        f = QFont(FONT)
        f.setPixelSize(int(4 * SP))
        p.setFont(f)
        for s in self._systems:
            if s.y - 6 * SP > e.rect().bottom() or s.y + self._system_height() < e.rect().top():
                continue
            self._paint_system(p, self._ready(s), f)

    def _paint_system(self, p, s: _System, f) -> None:
        ink = self.pal.text
        line = QPen(self.pal.interactive_border, 1)
        x0, x1 = s.cells[0].x, s.cells[-1].x + s.cells[-1].width
        y0, y1 = s.y, self._staff_y(s.y, self.staff_count - 1) + 4 * SP
        for st in range(self.staff_count):
            top = self._staff_y(s.y, st)
            p.setPen(line)
            for k in range(5):
                p.drawLine(QPointF(x0, top + k * SP), QPointF(x1, top + k * SP))
        p.setPen(line)
        p.drawLine(QPointF(x0, y0), QPointF(x0, y1))
        for i, c in enumerate(s.cells):
            p.setPen(line)
            p.drawLine(QPointF(c.x + c.width, y0), QPointF(c.x + c.width, y1))
            small = QFont(self.font())
            small.setPixelSize(10)
            p.setFont(small)
            if i == 0 and c.bar.number:
                p.drawText(QPointF(c.x, s.y - 2.5 * SP), str(c.bar.number))
            p.setFont(f)
            p.setPen(ink)
            for st in range(self.staff_count):
                self._paint_front(p, c, self._staff_y(s.y, st), self.score.clefs[st], i == 0)
            for it in c.items:
                self._paint_item(p, c, it, self._staff_y(s.y, it.staff), small, f)

    def _paint_front(self, p, c: _Cell, top: float, clef: str, first: bool) -> None:
        x = c.x + 6
        if first:
            g, at, _ = CLEF[clef]
            p.drawText(QPointF(x, top + at * SP / 2), g)
            x += 28
        n = c.bar.fifths if clef != "percussion" else 0
        if c.show_key and n:
            for at in (SHARP_AT if n > 0 else FLAT_AT)["treble"][: abs(n)]:
                y = at + KEY_SHIFT[clef]
                p.drawText(QPointF(x, top + y * SP / 2), ACC[1 if n > 0 else -1])
                x += 8
            x += 6
        if c.show_time:
            for k, v in enumerate(self._meter(self.score.bars.index(c.bar))):
                p.drawText(QPointF(x, top + (1 + 2 * k) * SP), "".join(chr(0xE080 + int(d)) for d in str(v)))

    def _paint_item(self, p, c: _Cell, it: _Item, top: float, small, f) -> None:
        s, x = it.sym, it.x
        ink = self.pal.text
        p.setPen(ink)
        if not it.heads:
            y = top + (2 if s.kind not in ("whole",) else 1) * SP + (0 if it.voice == 0 or s.full_bar else (it.voice % 2 * 2 - 1) * 3 * SP)
            if s.full_bar:
                p.drawText(QPointF(c.x + c.head + (c.width - c.head) / 2 - SP, top + SP), REST["whole"])
            else:
                p.drawText(QPointF(x, y), REST[s.kind])
                self._dots(p, s, x + 12, y - SP / 2)
            return
        ys = [h.y for h in it.heads]
        for h in it.heads:
            sel = h.note_id in self.selection
            p.setPen(QPen(self.pal.interactive_border, 1))
            for k in range(1, 12):          # 덧줄
                for ly, need in ((top - k * SP, h.y <= top - k * SP + 0.1), (top + (4 + k) * SP, h.y >= top + (4 + k) * SP - 0.1)):
                    if need:
                        p.drawLine(QPointF(x - 4, ly), QPointF(x + SP * 1.2 + 4, ly))
            p.setPen(self.pal.accent if sel else ink)
            p.drawText(QPointF(x, h.y), HEAD.get(s.kind, "\ue0a4"))
            if sel:
                p.drawRect(h.rect.adjusted(-1, -1, 1, 1))
            if h.alter is not None:
                p.drawText(QPointF(x - 10, h.y), ACC[h.alter])
            self._dots(p, s, x + SP * 1.2 + 4, h.y - (SP / 2 if round((h.y - top) / (SP / 2)) % 2 == 0 else 0))
        p.setPen(QPen(ink, 1.3))
        if s.kind not in ("whole", "breve"):
            sx = x + (SP * 1.18 if it.up else 0.6)
            end = min(ys) - 3.5 * SP if it.up else max(ys) + 3.5 * SP
            p.drawLine(QPointF(sx, max(ys) if it.up else min(ys)), QPointF(sx, end))
            if s.kind in FLAG:
                p.setPen(ink)
                p.drawText(QPointF(sx, end), FLAG[s.kind][0 if it.up else 1])
        for h, src in zip(it.heads, s.heads):
            if src.tie_to:
                self._tie(p, c, x + SP * 1.2, h.y, not it.up)
        if s.tuplet_start:
            p.setFont(small)
            p.setPen(ink)
            p.drawText(QPointF(x, (min(ys) - 4.4 * SP) if it.up else max(ys) + 5.2 * SP), "3")
            p.setFont(f)

    def _dots(self, p, s, x: float, y: float) -> None:
        p.save()
        p.setBrush(p.pen().color())
        for k in range(s.dots):
            p.drawEllipse(QPointF(x + 5 * k, y), 1.6, 1.6)
        p.restore()

    def _tie(self, p, c: _Cell, x: float, y: float, above: bool) -> None:
        i = bisect.bisect_right([c.x + v for v in c.xs], x)
        x2 = c.x + (c.xs[i] if i < len(c.xs) else c.width) - 1
        d = -SP if above else SP
        path = QPainterPath(QPointF(x, y + d * 0.7))
        path.quadTo(QPointF((x + x2) / 2, y + d * 1.6), QPointF(max(x2, x + 8), y + d * 0.7))
        p.drawPath(path)

    # ------------------------------------------------------------ 조작
    def head_at(self, pos: QPointF) -> str | None:
        for s in self._systems:
            if not s.y - 12 * SP <= pos.y() <= s.y + self._system_height() + 12 * SP:      # 덧줄에 있는 음까지
                continue
            for c in self._ready(s).cells:
                if c.x <= pos.x() <= c.x + c.width:
                    for it in c.items:
                        for h in it.heads:
                            if h.rect.adjusted(-2, -1, 2, 1).contains(pos):
                                return h.note_id
        return None

    def center_of(self, note_id: str) -> QPointF | None:
        s = next((s for s in self._systems for c in s.cells for v in c.bar.voices.values() for x in v for h in x.heads if h.note_id == note_id), None)
        return next((h.rect.center() for c in self._ready(s).cells for it in c.items for h in it.heads if h.note_id == note_id), None) if s else None

    def place_at(self, pos: QPointF) -> tuple[int, int] | None:
        """(tick, 적는 음높이). 위치는 넣을 음의 길이를 격자로 삼고, 음높이는 조표를 따른다."""
        if self.score is None:
            return None
        for s in self._systems:
            if not s.y - 4 * SP <= pos.y() <= s.y + self._system_height() - 4 * SP:
                continue
            for c in self._ready(s).cells:
                if not c.x + c.head - 12 <= pos.x() < c.x + c.width:
                    continue
                xs, ts = [*(c.x + v for v in c.xs), c.x + c.width], [*c.ticks, c.bar.end]
                i = max(0, min(len(xs) - 2, bisect.bisect_right(xs, pos.x()) - 1))
                f = max(0.0, min(1.0, (pos.x() - xs[i]) / max(1.0, xs[i + 1] - xs[i])))
                t = c.bar.start + int((ts[i] + f * (ts[i + 1] - ts[i]) - c.bar.start) / self.step + 0.5) * self.step
                t = min(t, c.bar.start + (c.bar.end - c.bar.start - 1) // self.step * self.step)
                st = min(range(self.staff_count), key=lambda k: abs(self._staff_y(s.y, k) + 2 * SP - pos.y()))
                clef = self.score.clefs[st]
                n = TOP[clef] - round((pos.y() - self._staff_y(s.y, st)) / (SP / 2)) - 7 * (clef == "percussion")
                step = STEPS[n % 7]
                k = FIFTH_ORDER.index(step)
                alter = 0 if clef == "percussion" else 1 if k < c.bar.fifths else -1 if 6 - k < -c.bar.fifths else 0
                return t, STEP_PC[n % 7] + alter + 12 * (n // 7 + 1)
        return None

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.LeftButton:
            return
        self.setFocus()
        nid = self.head_at(e.position())
        if nid is None and self.inserting:
            if (at := self.place_at(e.position())) is not None:
                self.insert_requested.emit(*at)
            return
        keep = self.selection if e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier) else set()
        self.selection = keep ^ {nid} if nid else set(keep)
        self.selection_changed.emit()
        self.update()

    def keyPressEvent(self, e) -> None:
        k = e.key()
        if k in (Qt.Key_Up, Qt.Key_Down) and self.selection:
            self.key_edit.emit("pitch", (1 if k == Qt.Key_Up else -1) * (12 if e.modifiers() & Qt.ShiftModifier else 1))
        elif k in (Qt.Key_Delete, Qt.Key_Backspace) and self.selection:
            self.key_edit.emit("delete", 0)
        elif k in (Qt.Key_Left, Qt.Key_Right) and self.score is not None:
            self._walk(1 if k == Qt.Key_Right else -1)
        else:
            super().keyPressEvent(e)

    def _walk(self, d: int) -> None:
        """이웃한 음으로 옮겨 고른다. 붙임줄로 이어진 음은 하나로 센다."""
        ids = list(dict.fromkeys(h.note_id for b in self.score.bars for st in range(self.staff_count) for x, _ in self._syms(b, st) for h in x.heads))
        if not ids:
            return
        at = [i for i, n in enumerate(ids) if n in self.selection]
        i = (max(at) + 1 if d > 0 else min(at) - 1) if at else 0
        self.selection = {ids[max(0, min(len(ids) - 1, i))]}
        self.selection_changed.emit()
        self.update()
