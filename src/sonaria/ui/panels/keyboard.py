"""가상 건반: 마우스와 컴퓨터 키보드로 선택한 트랙의 악기를 연주한다.

컴퓨터 키보드(패널에 초점이 있을 때): A W S E D F T G Y H U J K O L P ; → C부터 반음씩(17개),
Z / X = 옥타브 내리기/올리기. 같은 키 자동 반복은 무시한다. 초점을 잃거나 숨기면 누른 음을 모두 뗀다(S2-06i).
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QSpinBox, QVBoxLayout, QWidget

from ...core.strings import tr
from ..theme_apply import Palette
from .piano_roll import pitch_name

QWERTY = {Qt.Key_A: 0, Qt.Key_W: 1, Qt.Key_S: 2, Qt.Key_E: 3, Qt.Key_D: 4, Qt.Key_F: 5, Qt.Key_T: 6, Qt.Key_G: 7,
          Qt.Key_Y: 8, Qt.Key_H: 9, Qt.Key_U: 10, Qt.Key_J: 11, Qt.Key_K: 12, Qt.Key_O: 13, Qt.Key_L: 14, Qt.Key_P: 15,
          Qt.Key_Semicolon: 16}
BLACK = {1, 3, 6, 8, 10}


class KeyboardWidget(QWidget):
    note = Signal(int, int, bool)  # (음높이, velocity, 누름)

    def __init__(self, palette: Palette, parent=None):
        super().__init__(parent)
        self.palette_ = palette
        self.base = 48        # 그리는 첫 음(C3)
        self.octaves = 3
        self.octave = 4       # 컴퓨터 키보드 C 음의 옥타브(C4 = 60)
        self.velocity = 100
        self.held_mouse: int | None = None
        self.held_keys: dict[int, int] = {}   # Qt 키 → 음높이
        self.down: set[int] = set()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(70)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(tr("keyboard.title"))

    def sizeHint(self) -> QSize:
        return QSize(560, 80)

    def set_palette(self, p: Palette) -> None:
        self.palette_ = p
        self.update()

    # ---- 배치
    def _white_keys(self) -> list[int]:
        return [p for p in range(self.base, self.base + 12 * self.octaves + 1) if p % 12 not in BLACK]

    def _key_rects(self) -> list[tuple[int, QRect, bool]]:
        whites = self._white_keys()
        ww = max(8, self.width() // len(whites))
        h = self.height() - 1
        out = []
        x_of = {}
        for i, p in enumerate(whites):
            r = QRect(i * ww, 0, ww - 1, h)
            out.append((p, r, False))
            x_of[p] = i * ww
        for p in range(self.base, self.base + 12 * self.octaves):
            if p % 12 in BLACK and p - 1 in x_of:
                bw = int(ww * 0.6)
                out.append((p, QRect(x_of[p - 1] + ww - bw // 2, 0, bw, int(h * 0.6)), True))
        return out

    def pitch_at(self, x: int, y: int) -> int | None:
        rects = self._key_rects()
        for p, r, black in reversed(rects):  # 검은 건반 먼저
            if black and r.contains(x, y):
                return p
        for p, r, black in rects:
            if not black and r.contains(x, y):
                return p
        return None

    def paintEvent(self, _ev):
        p = QPainter(self)
        pal = self.palette_
        for pitch, r, black in self._key_rects():
            if black:
                continue
            p.fillRect(r, pal.accent if pitch in self.down else pal.text.darker(115))
            p.setPen(pal.border)
            p.drawRect(r)
            if pitch % 12 == 0:
                p.setPen(pal.background)
                p.drawText(r.adjusted(0, 0, 0, -4), Qt.AlignBottom | Qt.AlignHCenter, pitch_name(pitch))
        for pitch, r, black in self._key_rects():
            if black:
                p.fillRect(r, pal.accent2 if pitch in self.down else pal.background)
        if self.hasFocus():
            p.setPen(pal.focus_ring)
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))

    # ---- 연주
    def _press(self, pitch: int) -> None:
        if 0 <= pitch <= 127 and pitch not in self.down:
            self.down.add(pitch)
            self.note.emit(pitch, self.velocity, True)
            self.update()

    def _release(self, pitch: int) -> None:
        if pitch in self.down:
            self.down.discard(pitch)
            self.note.emit(pitch, 0, False)
            self.update()

    def release_all(self) -> None:
        for pitch in sorted(self.down):
            self.note.emit(pitch, 0, False)
        self.down.clear()
        self.held_keys.clear()
        self.held_mouse = None
        self.update()

    def mousePressEvent(self, ev):
        self.setFocus()
        pos = ev.position().toPoint()
        pitch = self.pitch_at(pos.x(), pos.y())
        if pitch is not None:
            self.held_mouse = pitch
            self._press(pitch)

    def mouseMoveEvent(self, ev):
        if self.held_mouse is None:
            return
        pos = ev.position().toPoint()
        pitch = self.pitch_at(pos.x(), pos.y())
        if pitch is not None and pitch != self.held_mouse:
            self._release(self.held_mouse)
            self.held_mouse = pitch
            self._press(pitch)

    def mouseReleaseEvent(self, _ev):
        if self.held_mouse is not None:
            self._release(self.held_mouse)
            self.held_mouse = None

    def event(self, ev):
        # 패널에 초점이 있으면 연주용 글자 키를 창 단축키보다 먼저 받는다
        if ev.type() == QEvent.ShortcutOverride and (ev.key() in QWERTY or ev.key() in (Qt.Key_Z, Qt.Key_X)) \
                and not ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            ev.accept()
            return True
        return super().event(ev)

    def keyPressEvent(self, ev):
        k = ev.key()
        if ev.isAutoRepeat():
            return
        if k == Qt.Key_Z:
            self.release_all()
            self.octave = max(0, self.octave - 1)
            return
        if k == Qt.Key_X:
            self.release_all()
            self.octave = min(9, self.octave + 1)
            return
        if k in QWERTY and k not in self.held_keys:
            pitch = 12 * (self.octave + 1) + QWERTY[k]
            if pitch <= 127:
                self.held_keys[k] = pitch
                self._press(pitch)
            return
        super().keyPressEvent(ev)

    def keyReleaseEvent(self, ev):
        if ev.isAutoRepeat():
            return
        pitch = self.held_keys.pop(ev.key(), None)
        if pitch is not None:
            self._release(pitch)
            return
        super().keyReleaseEvent(ev)

    def focusOutEvent(self, ev):
        self.release_all()
        super().focusOutEvent(ev)

    def hideEvent(self, ev):
        self.release_all()
        super().hideEvent(ev)


class KeyboardPanel(QWidget):
    def __init__(self, palette: Palette, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        top = QHBoxLayout()
        self.target = QLabel(tr("keyboard.no_track"))
        top.addWidget(self.target, 1)
        top.addWidget(QLabel(tr("keyboard.velocity")))
        self.vel = QSpinBox()
        self.vel.setRange(1, 127)
        self.vel.setValue(100)
        self.vel.setAccessibleName(tr("keyboard.velocity"))
        top.addWidget(self.vel)
        lay.addLayout(top)
        self.keys = KeyboardWidget(palette)
        self.vel.valueChanged.connect(lambda v: setattr(self.keys, "velocity", int(v)))
        lay.addWidget(self.keys)
        hint = QLabel(tr("keyboard.hint"))
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)

    def set_target(self, name: str | None) -> None:
        self.target.setText(tr("keyboard.target", name=name) if name else tr("keyboard.no_track"))
