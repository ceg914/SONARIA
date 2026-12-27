"""피아노 롤 영역: 고른 클립의 음표를 그리고 기본 편집을 명령으로 보낸다.

STEP 1 범위: 선택(클릭, Shift+클릭), 이동(끌기, 화살표), 길이 변경(오른쪽 끝 끌기), 추가(빈 곳 두 번 클릭),
삭제(Delete). 모든 변경은 편집 명령을 거치므로 실행 취소가 된다.
STEP 4: 빈 곳을 끌어 범위 선택, Ctrl+위/아래로 세기, 가로 확대(Ctrl+휠), 스냅 고르기, 다른 클립의 음(고스트 노트), 조성 음 표시.
벨로시티 레인은 velocity_lane.py다.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QScrollArea, QStackedWidget, QToolButton, QVBoxLayout, QWidget

from ...commands.harmony import key_at, scale_pcs
from ...core.strings import tr
from ...model.document import ProjectDocument
from ..theme_apply import Palette
from .pattern_views import DrumView, FretView
from .velocity_lane import VelocityLane

KEY_W = 52
KEY_H = 12
PX_PER_TICK = 0.06
SNAP = 240  # 16분음표
PX_MIN, PX_MAX = 0.0075, 0.48
EDGE = 6
SNAPS = (("1/1", 3840), ("1/2", 1920), ("1/4", 960), ("1/8", 480), ("1/8T", 320), ("1/16", 240), ("1/16T", 160), ("1/32", 120), ("1/64", 60))
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
BLACK = {1, 3, 6, 8, 10}
PARTIAL_MAX = 200   # 이보다 많은 음이 바뀌면 전체를 다시 그린다


def pitch_name(p: int) -> str:
    return f"{NAMES[p % 12]}{p // 12 - 1}"


def _order_key(n):
    return n.start_tick, n.pitch, n.id


class PianoRollCanvas(QWidget):
    zoom_requested = Signal(float, int)   # (배율, 고정할 화면 x)
    view_changed = Signal()   # 보이는 내용이나 배율이 바뀜(벨로시티 레인이 따라 그린다)
    selection_changed = Signal(list)
    # (종류, 값): ("move", (ids, dt, dp)), ("resize", (ids, dl)), ("add", (pitch, start, length)), ("delete", ids)
    edit_requested = Signal(str, object)
    preview_requested = Signal(int, int)  # (음높이, velocity): 음을 누르거나 추가할 때 미리 듣기

    def __init__(self, palette: Palette, parent=None):
        super().__init__(parent)
        self.palette_ = palette
        self.doc: ProjectDocument | None = None
        self.clip_id: str | None = None
        self.selected: set[str] = set()
        self._drag: dict | None = None
        self._band: tuple[QPoint, QPoint] | None = None   # 범위 선택 사각형
        self.snap = SNAP
        self.px = PX_PER_TICK                 # 가로 배율(tick당 픽셀)
        self.show_ghost = self.show_scale = False
        self._ghosts: tuple | None = None     # (키, 시작 목록, (시작, 끝, 음높이) 목록, 최대 길이)
        self.playhead: int | None = None  # 절대 tick
        self.issues: dict[str, tuple[str, str]] = {}  # 음표 ID → (warning/info, 설명). 라이브러리 검사가 넣는다
        self._order: tuple | None = None  # (키, 시작 tick 목록, 음표 목록, 최대 길이): 그리기 범위 찾기용
        self._clip_drawn = None   # _order를 만들 때의 클립 객체. 바뀌면 전체를 다시 그린다
        self._rev = 0  # 보이는 클립에 영향이 있는 변경마다 늘린다(_order 무효화)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setAccessibleName(tr("panel.piano_roll"))

    # ---- 상태
    def set_document(self, doc: ProjectDocument | None) -> None:
        self.doc = doc
        self.issues = {}
        self._order = None
        self._rev += 1
        self.clip_id = None
        self.selected.clear()
        self.updateGeometry()
        self.update()
        self.view_changed.emit()

    def set_clip(self, clip_id: str | None) -> None:
        self.clip_id = clip_id if (self.doc and clip_id in self.doc.clips) else None
        self.selected.clear()
        self.selection_changed.emit([])
        self.updateGeometry()
        self.update()
        self.view_changed.emit()

    def set_palette(self, p: Palette) -> None:
        self.palette_ = p
        self.update()

    def set_issues(self, issues: dict[str, tuple[str, str]]) -> None:
        if issues != self.issues:
            self.issues = issues
            self.update()

    def refresh(self, cs=None) -> None:
        """문서가 바뀐 뒤. cs(ChangeSet)를 주면 보이는 클립과 관계없는 변경일 때 다시 그리지 않는다
        (10만 음표 프로젝트 재생 중 다른 클립 편집마다 전체를 다시 그리던 비용, STEP 2 S2-11h)."""
        if self.doc is None or self.clip_id not in self.doc.clips:
            self.clip_id = None
        if self.doc is not None:
            gone = {i for i in self.selected if i not in self.doc.notes}
            if gone:
                self.selected -= gone
                self.selection_changed.emit(sorted(self.selected))
        if cs is not None and self.clip_id is not None and not self.show_ghost and not self._touches(cs):
            return
        if cs is not None and self._refresh_notes(cs):
            self.view_changed.emit()
            return
        self._rev += 1
        self.updateGeometry()
        self.update()
        self.view_changed.emit()

    def _refresh_notes(self, cs) -> bool:
        """보이는 클립의 음표 몇 개만 바뀌었으면 정렬 목록을 고치고 그 자리만 다시 그린다(TD-30)."""
        o = self._order
        if (o is None or self.clip_id is None or self.show_ghost or len(cs.notes) > PARTIAL_MAX or cs.timing or cs.tracks or cs.other
                or o[0] != (id(self.doc), self._rev, self.clip_id) or self._clip_drawn is not self.doc.clips[self.clip_id]):
            return False
        _k, starts, ordered, longest = o
        for i in [i for i, n in enumerate(ordered) if n.id in cs.notes][::-1]:
            self.update(self._note_rect(ordered[i]).adjusted(-2, -2, 2, 2))
            del starts[i], ordered[i]
        for i in cs.notes:
            n = self.doc.notes.get(i)
            if n is not None and n.clip_id == self.clip_id:
                at = bisect_left(ordered, _order_key(n), key=_order_key)
                ordered.insert(at, n)
                starts.insert(at, n.start_tick)
                longest = max(longest, n.length_tick)
                self.update(self._note_rect(n).adjusted(-2, -2, 2, 2))
        self._order = (o[0], starts, ordered, longest)
        return True

    def _touches(self, cs) -> bool:
        if cs.timing or cs.tracks or cs.other or self.clip_id in cs.clips:
            return True
        notes = self.doc.notes
        return any((n := notes.get(i)) is None or n.clip_id == self.clip_id for i in cs.notes)

    def clip(self):
        return self.doc.clips.get(self.clip_id) if (self.doc and self.clip_id) else None

    def sizeHint(self) -> QSize:
        c = self.clip()
        w = KEY_W + int((c.length_tick if c else 960 * 16) * self.px) + 40
        return QSize(w, 128 * KEY_H)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    # ---- 좌표
    def _y(self, pitch: int) -> int:
        return (127 - pitch) * KEY_H

    def _x(self, tick: int) -> int:
        return KEY_W + int(tick * self.px)

    def _note_rect(self, n) -> QRect:
        return QRect(self._x(n.start_tick), self._y(n.pitch), max(3, int(n.length_tick * self.px)), KEY_H - 1)

    def _hit(self, pos: QPoint):
        c = self.clip()
        if c is None:
            return None, None
        for n in self.doc.notes_in_clip(c.id):
            r = self._note_rect(n)
            if r.adjusted(0, 0, 1, 0).contains(pos):
                return n, ("edge" if pos.x() >= r.right() - EDGE else "body")
        return None, None

    def _tick_at(self, x: int) -> int:
        return max(0, int((x - KEY_W) / self.px))

    # ---- 그리기
    def _notes_by_start(self, c):
        """클립 음표를 시작 tick 순으로(문서가 바뀔 때만 다시 만든다). 그리기 영역에 걸리는 음표만 이진 탐색으로 고른다."""
        key = (id(self.doc), self._rev, c.id)
        if self._order is None or self._order[0] != key:
            notes = sorted(self.doc.notes_in_clip(c.id), key=_order_key)
            self._clip_drawn = c
            self._order = (key, [n.start_tick for n in notes], notes, max((n.length_tick for n in notes), default=0))
        return self._order[1], self._order[2], self._order[3]

    def set_view(self, *, px: float | None = None, ghost: bool | None = None, scale: bool | None = None) -> None:
        if px is not None:
            self.px = max(PX_MIN, min(PX_MAX, px))
        if ghost is not None:
            self.show_ghost = ghost
            self._ghosts = None
        if scale is not None:
            self.show_scale = scale
        self.updateGeometry()
        self.update()
        self.view_changed.emit()

    def _ghost_notes(self, c):
        """이 클립과 시간이 겹치는 다른 클립의 음(이 클립 기준 tick). 문서가 바뀔 때만 다시 만든다."""
        key = (id(self.doc), self._rev, c.id)
        if self._ghosts is None or self._ghosts[0] != key:
            out, end = [], c.start_tick + c.length_tick
            for o in self.doc.clips.values():
                oe = o.start_tick + o.length_tick
                if o.id == c.id or o.asset_id is not None or o.start_tick >= end or oe <= c.start_tick:
                    continue
                d = o.start_tick - c.start_tick
                out += [(n.start_tick + d, min(n.start_tick + n.length_tick + d, oe - c.start_tick), n.pitch) for n in self.doc.notes_in_clip(o.id)]
            out.sort()
            self._ghosts = (key, [g[0] for g in out], out, max((g[1] - g[0] for g in out), default=0))
        return self._ghosts[1:]

    def wheelEvent(self, ev):
        if ev.modifiers() & Qt.ControlModifier and ev.angleDelta().y():
            self.zoom_requested.emit(1.25 if ev.angleDelta().y() > 0 else 0.8, int(ev.position().x()))
            ev.accept()
        else:
            super().wheelEvent(ev)

    def set_playhead(self, tick: int | None) -> None:
        if tick == self.playhead:
            return
        c = self.clip()
        old, self.playhead = self.playhead, tick
        if c is None:
            return
        for t in (old, tick):
            if t is not None:
                self.update(QRect(self._x(t - c.start_tick) - 2, 0, 5, self.height()))

    def paintEvent(self, ev):
        p = QPainter(self)
        pal = self.palette_
        p.fillRect(self.rect(), pal.panel)
        c = self.clip()
        vis = ev.rect()
        small = QFont(self.font())
        small.setPixelSize(10)
        p.setFont(small)
        keys = vis.left() < KEY_W  # 건반 열이 그리기 영역에 들 때만(재생 헤드 띠만 다시 그릴 때는 건너뜀, S2-11h)
        white_key = pal.text.darker(160)
        row_x = max(KEY_W, vis.left())
        row_w = vis.right() + 1 - row_x
        for pitch in range(128):
            y = self._y(pitch)
            if y > vis.bottom() or y + KEY_H < vis.top():
                continue
            black = pitch % 12 in BLACK
            if black and row_w > 0:  # 흰 건반 행은 위에서 panel 색으로 이미 채웠다
                p.fillRect(QRect(row_x, y, row_w, KEY_H), pal.background)
            if keys:
                p.fillRect(QRect(0, y, KEY_W - 2, KEY_H - 1), pal.border if black else white_key)
                if pitch % 12 == 0:
                    p.setPen(pal.text)
                    p.drawText(QRect(2, y, KEY_W - 6, KEY_H), Qt.AlignVCenter | Qt.AlignRight, pitch_name(pitch))
        if self.show_scale and c is not None and row_w > 0:   # 조성의 음이 아닌 줄에 빗금을 넣는다(색만으로 구별하지 않음)
            k = key_at(self.doc, c.start_tick)
            pcs = scale_pcs(k.tonic, k.mode)
            br = QBrush(pal.border, Qt.BDiagPattern)
            for pitch in range(127 - min(127, vis.bottom() // KEY_H), 128 - max(0, vis.top() // KEY_H)):
                if pitch % 12 not in pcs:
                    p.fillRect(QRect(row_x, self._y(pitch), row_w, KEY_H), br)
        if c is None or self.doc is None:
            p.setPen(pal.text)
            p.drawText(self.rect().adjusted(KEY_W + 12, 0, 0, 0).intersected(QRect(KEY_W, 40, 600, 40)),
                       Qt.AlignLeft | Qt.AlignVCenter, tr("pianoroll.no_clip"))
            self._paint_focus(p)
            return
        meter = self.doc.meter_map
        bar = 1
        t = 0
        grid = QPen(pal.border, 1)
        while t <= c.length_tick:
            # 박 선(절대 tick 기준 박자표). 그리기 영역 밖은 Qt 호출 없이 넘긴다
            abs_start = c.start_tick + t
            mp = meter.at(abs_start)
            tpb = meter.ticks_per_beat(mp)
            x = self._x(t)
            if x > vis.right():
                break
            if x >= vis.left() and tpb * self.px >= 4:   # 너무 촘촘하면 박 선을 긋지 않는다
                p.setPen(grid)
                p.drawLine(x, vis.top(), x, vis.bottom())
            t += tpb
            bar += 1
        track = self.doc.tracks[c.track_id]
        base = QColor(track.color) if track.color else pal.track.get(track.category, pal.accent)
        # 보이는 영역 밖 음표는 Qt 객체를 만들지 않고 정수 계산으로 먼저 거른다(Qt 호출마다 GIL을 다시 얻어야 해서,
        # 백그라운드 스레드가 바쁠 때 수천 개 음표의 QRect 생성만으로 수십 ms가 걸렸다: STEP 2 S1-08 재측정)
        vx0, vx1, vy0, vy1 = vis.left(), vis.right(), vis.top(), vis.bottom()
        if self.show_ghost:
            p.setPen(QPen(pal.text, 1, Qt.DotLine))
            gs, ghosts, glen = self._ghost_notes(c)
            for s, e, pitch in ghosts[bisect_left(gs, int((vx0 - KEY_W) / self.px) - glen - 1):bisect_right(gs, int((vx1 + 1 - KEY_W) / self.px) + 1)]:
                y0, x0 = (127 - pitch) * KEY_H, max(KEY_W, self._x(s))
                x1 = self._x(e)
                if y0 <= vy1 and y0 + KEY_H >= vy0 and x1 > x0:
                    p.drawRect(x0, y0 + 2, x1 - x0, KEY_H - 5)
        starts, ordered, max_len = self._notes_by_start(c)
        # 오른쪽 끝 픽셀에서 시작하는 음과, 최소 너비(3픽셀) 때문에 실제 길이보다 넓게 그린 음까지 넣는다
        t_lo = int((vx0 - KEY_W) / self.px) - max(max_len, int(4 / self.px)) - 1
        t_hi = int((vx1 + 1 - KEY_W) / self.px) + 1
        for n in ordered[bisect_left(starts, t_lo):bisect_right(starts, t_hi)]:
            x0 = KEY_W + int(n.start_tick * self.px)
            y0 = (127 - n.pitch) * KEY_H
            if x0 > vx1 or y0 > vy1 or y0 + KEY_H < vy0 or x0 + max(3, int(n.length_tick * self.px)) < vx0:
                continue
            r = self._note_rect(n)
            sel = n.id in self.selected
            fill = QColor(pal.selection_bg if sel else base)
            if not sel:
                fill.setAlpha(200)
            p.fillRect(r, fill)
            pen = QPen(pal.selection_border if sel else base.darker(140), 2 if sel else 1)
            if n.protected:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawRect(r.adjusted(0, 0, -1, -1))
            mark = self.issues.get(n.id) if self.issues else None
            if mark is not None:   # 색만으로 구별하지 않게 모양을 더한다: 경고는 채운 삼각형, 안내는 테두리만
                p.setPen(QPen(pal.warning, 1))
                p.setBrush(pal.warning if mark[0] == "warning" else Qt.NoBrush)
                p.drawPolygon([QPoint(r.left() + 2, r.bottom() - 2), QPoint(r.left() + 10, r.bottom() - 2), QPoint(r.left() + 6, r.top() + 1)])
                p.setBrush(Qt.NoBrush)
        if self.playhead is not None and c.start_tick <= self.playhead <= c.start_tick + c.length_tick:
            p.setPen(QPen(pal.accent, 2))
            x = self._x(self.playhead - c.start_tick)
            p.drawLine(x, vis.top(), x, vis.bottom())
        if self._band is not None:
            p.setPen(QPen(pal.selection_border, 1, Qt.DashLine))
            p.drawRect(QRect(*self._band).normalized())
        self._paint_focus(p)

    def _paint_focus(self, p: QPainter) -> None:
        if self.hasFocus():
            p.setPen(QPen(self.palette_.focus_ring, 2))
            vr = self.visibleRegion().boundingRect()
            p.drawRect(vr.adjusted(1, 1, -2, -2))

    # ---- 입력
    def mousePressEvent(self, ev):
        self.setFocus()
        pos = ev.position().toPoint()
        n, part = self._hit(pos)
        if n is None:
            if not (ev.modifiers() & Qt.ShiftModifier):
                self.selected.clear()
                self.selection_changed.emit([])
            self._band = (pos, pos) if self.clip() is not None and pos.x() >= KEY_W else None
            self.update()
            return
        if part != "edge":
            self.preview_requested.emit(n.pitch, n.velocity)
        if ev.modifiers() & Qt.ShiftModifier:
            self.selected ^= {n.id}
        elif n.id not in self.selected:
            self.selected = {n.id}
        self.selection_changed.emit(sorted(self.selected))
        self._drag = {"mode": "resize" if part == "edge" else "move", "origin": pos, "dt": 0, "dp": 0, "dl": 0}
        self.update()

    def mouseMoveEvent(self, ev):
        pos = ev.position().toPoint()
        if self._band is not None:
            self._band = (self._band[0], pos)
            self.update()
            return
        if self._drag is None:
            n, part = self._hit(pos)
            self.setCursor(Qt.SizeHorCursor if part == "edge" else (Qt.OpenHandCursor if n else Qt.ArrowCursor))
            self.setToolTip(self.issues[n.id][1] if n is not None and n.id in self.issues else "")
            return
        dx = pos.x() - self._drag["origin"].x()
        dy = pos.y() - self._drag["origin"].y()
        dtick = int(round(dx / self.px / self.snap)) * self.snap
        if self._drag["mode"] == "move":
            self._drag["dt"] = dtick
            self._drag["dp"] = -int(round(dy / KEY_H))
        else:
            self._drag["dl"] = dtick

    def mouseReleaseEvent(self, ev):
        band, self._band = self._band, None
        if band is not None:
            r = QRect(*band).normalized()
            if r.width() > 3 or r.height() > 3:
                self.selected |= {n.id for n in self.doc.notes_in_clip(self.clip_id) if self._note_rect(n).intersects(r)}
                self.selection_changed.emit(sorted(self.selected))
            self.update()
            return
        d, self._drag = self._drag, None
        if not d or not self.selected:
            return
        ids = sorted(self.selected)
        if d["mode"] == "move" and (d["dt"] or d["dp"]):
            self.edit_requested.emit("move", (ids, d["dt"], d["dp"]))
        elif d["mode"] == "resize" and d["dl"]:
            self.edit_requested.emit("resize", (ids, d["dl"]))

    def mouseDoubleClickEvent(self, ev):
        c = self.clip()
        if c is None:
            return
        pos = ev.position().toPoint()
        n, _ = self._hit(pos)
        if n is not None or pos.x() < KEY_W:
            return
        pitch = 127 - pos.y() // KEY_H
        start = self._tick_at(pos.x()) // self.snap * self.snap
        if 0 <= pitch <= 127 and start < c.length_tick:
            self.edit_requested.emit("add", (int(pitch), int(start), 960))
            self.preview_requested.emit(int(pitch), 100)

    def keyPressEvent(self, ev):
        k = ev.key()
        ids = sorted(self.selected)
        if k in (Qt.Key_Delete, Qt.Key_Backspace) and ids:
            self.edit_requested.emit("delete", ids)
        elif k in (Qt.Key_Left, Qt.Key_Right) and ids:
            self.edit_requested.emit("move", (ids, self.snap * (1 if k == Qt.Key_Right else -1), 0))
        elif k in (Qt.Key_Up, Qt.Key_Down) and ids and ev.modifiers() & Qt.ControlModifier:
            self.edit_requested.emit("velocity", (ids, 5 if k == Qt.Key_Up else -5))
        elif k in (Qt.Key_Up, Qt.Key_Down) and ids:
            step = 12 if ev.modifiers() & Qt.ShiftModifier else 1
            self.edit_requested.emit("move", (ids, 0, step if k == Qt.Key_Up else -step))
        else:
            super().keyPressEvent(ev)

    def select_all(self) -> None:
        c = self.clip()
        if c is not None:
            self.selected = set(self.doc.notes_by_clip.get(c.id, ()))
            self.selection_changed.emit(sorted(self.selected))
            self.update()

    def focusInEvent(self, ev):
        self.update()
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):
        self.update()
        super().focusOutEvent(ev)


class PianoRollPanel(QScrollArea):
    def __init__(self, palette: Palette, parent=None):
        super().__init__(parent)
        self.setObjectName("piano_roll")
        self.canvas = PianoRollCanvas(palette)
        self.setWidget(self.canvas)
        self.setWidgetResizable(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.canvas.zoom_requested.connect(self.zoom)
        self.lane = VelocityLane(self)
        self.box = QWidget()                      # 도구 줄 + 피아노 롤 + 벨로시티 레인
        self.box.setMinimumSize(120, 90)          # 안쪽 부품의 최소 크기가 창의 최소 크기를 키우지 않게 한다(S1-13)
        v = QVBoxLayout(self.box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.bar = QHBoxLayout()
        self.bar.setContentsMargins(6, 2, 6, 2)
        self.bar.setSpacing(10)
        self.view = QComboBox()                   # 같은 클립을 보는 세 가지 화면
        for key in ("piano", "drums", "frets"):
            self.view.addItem(tr(f"editor.view.{key}"), key)
        self.view.setAccessibleName(tr("editor.view"))
        self.drums, self.frets, self.pages = DrumView(self), FretView(self), QStackedWidget()
        self.view.currentIndexChanged.connect(self._show_view)
        self.bar.addWidget(self.view)
        self.snap = QComboBox()
        for name, t in SNAPS:
            self.snap.addItem(tr("quantize.triplet", name=name[:-1]) if name.endswith("T") else name, t)
        self.snap.setCurrentIndex(self.snap.findData(SNAP))
        self.snap.setAccessibleName(tr("editor.snap"))
        self.snap.currentIndexChanged.connect(lambda _i: self._set_snap(self.snap.currentData()))
        self.bar.addWidget(QLabel(tr("editor.snap")))
        self.bar.addWidget(self.snap)
        self.toggles = {}
        for key, on, slot in (("ghost", False, lambda b: self.canvas.set_view(ghost=b)), ("scale", False, lambda b: self.canvas.set_view(scale=b)),
                              ("lock", False, None), ("velocity", True, lambda b: self.lane.setVisible(b and self.view.currentIndex() == 0))):
            t = self.toggles[key] = QCheckBox(tr(f"editor.{key}"))
            t.setChecked(on)
            if slot is not None:
                t.toggled.connect(slot)
            self.bar.addWidget(t)
        self.zoom_buttons = []
        for key, f in (("zoom_out", 0.8), ("zoom_in", 1.25)):
            b = QToolButton()
            b.setText("−" if f < 1 else "+")
            b.setToolTip(tr(f"editor.{key}"))
            b.setAccessibleName(tr(f"editor.{key}"))
            b.clicked.connect(lambda _=False, f=f: self.zoom(f))
            self.zoom_buttons.append(b)
            self.bar.addWidget(b)
        self.bar.addStretch(1)
        v.addLayout(self.bar)
        for w in (self, self.drums, self.frets):
            self.pages.addWidget(w)
        v.addWidget(self.pages, 1)
        v.addWidget(self.lane)

    def _set_snap(self, ticks: int) -> None:
        self.canvas.snap = ticks
        self.drums.grid.invalidate()
        self.frets.tab.viewport().update()

    def _show_view(self, i: int) -> None:
        self.pages.setCurrentIndex(i)
        self.lane.setVisible(i == 0 and self.toggles["velocity"].isChecked())
        for t in self.toggles.values():
            t.setEnabled(i == 0)

    def focus_editor(self) -> None:
        (self.canvas, self.drums.grid, self.frets.tab)[self.view.currentIndex()].setFocus()

    def zoom(self, factor: float, x: int | None = None) -> None:
        """x(캔버스 좌표. 없으면 화면 가운데)의 시각이 제자리에 있게 가로 배율을 바꾼다."""
        if self.view.currentIndex():
            return self.pages.currentWidget().zoom(factor)
        sb = self.horizontalScrollBar()
        x = sb.value() + self.viewport().width() // 2 if x is None else x
        tick, at = self.canvas._tick_at(x), x - sb.value()
        self.canvas.set_view(px=self.canvas.px * factor)
        self.canvas.resize(self.canvas.sizeHint().expandedTo(self.viewport().size()))
        sb.setMaximum(max(0, self.canvas.width() - self.viewport().width()))
        sb.setValue(self.canvas._x(tick) - at)

    def center_on_notes(self) -> None:
        c = self.canvas
        if c.doc is None or c.clip() is None:
            self.verticalScrollBar().setValue((127 - 72) * KEY_H)
            return
        notes = c.doc.notes_in_clip(c.clip_id)
        mid = sorted(n.pitch for n in notes)[len(notes) // 2] if notes else 66
        self.verticalScrollBar().setValue(max(0, (127 - mid) * KEY_H - self.viewport().height() // 2))
