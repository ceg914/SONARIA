"""기본 믹서: 트랙별 볼륨·팬·뮤트·솔로와 레벨 미터, 마스터 미터. 고급 믹싱(이펙트·버스·자동화)은 STEP 8.

값을 끄는 동안(슬라이더 드래그)은 엔진에만 바로 반영하고, 놓을 때 편집 명령(실행 취소 가능)으로 문서에 기록한다.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QSlider, QVBoxLayout,
                               QWidget)

from ...core.strings import tr
from ..theme_apply import Palette
from .side import planned_label

FLOOR_DB = -60.0


def lin_to_db(x: float) -> float:
    return 20.0 * math.log10(x) if x > 1e-9 else -144.0


class LevelMeter(QWidget):
    """좌우 피크 미터(dBFS, -60 ~ 0). 피크 유지 표시는 1초 동안."""

    def __init__(self, palette: Palette, parent=None):
        super().__init__(parent)
        self.palette_ = palette
        self.db = [-144.0, -144.0]
        self.hold = [-144.0, -144.0]
        self.hold_age = [0, 0]
        self.setMinimumSize(14, 90)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.setAccessibleName(tr("mixer.meter"))

    def sizeHint(self) -> QSize:
        return QSize(16, 120)

    def set_palette(self, p: Palette) -> None:
        self.palette_ = p
        self.update()

    def set_levels(self, left: float, right: float) -> None:
        before = (self._shown(self.db[0]), self._shown(self.db[1]), self._shown(self.hold[0]), self._shown(self.hold[1]))
        for i, v in enumerate((left, right)):
            d = lin_to_db(v)
            # 떨어질 때는 갱신마다 1.5 dB씩 내려간다(33 ms 주기면 초당 약 45 dB)
            self.db[i] = d if d > self.db[i] else max(d, self.db[i] - 1.5)
            if d >= self.hold[i]:
                self.hold[i], self.hold_age[i] = d, 0
            else:
                self.hold_age[i] += 1
                if self.hold_age[i] > 30:
                    self.hold[i] = self.db[i]
        after = (self._shown(self.db[0]), self._shown(self.db[1]), self._shown(self.hold[0]), self._shown(self.hold[1]))
        if after != before:  # 화면에 보이는 값이 바뀔 때만 다시 그린다(조용할 때 Qt 호출을 줄임)
            self.update()

    @staticmethod
    def _shown(db: float) -> int:
        return int(max(FLOOR_DB - 1.0, db) * 4)  # 0.25 dB 단위

    def paintEvent(self, _ev):
        p = QPainter(self)
        pal = self.palette_
        p.fillRect(self.rect(), pal.background)
        w = (self.width() - 3) // 2
        h = self.height() - 2
        for i in range(2):
            x = 1 + i * (w + 1)
            frac = max(0.0, min(1.0, (self.db[i] - FLOOR_DB) / -FLOOR_DB))
            bh = int(h * frac)
            color = pal.error if self.db[i] > -0.1 else (pal.warning if self.db[i] > -6.0 else pal.accent)
            p.fillRect(QRect(x, 1 + h - bh, w, bh), color)
            hf = max(0.0, min(1.0, (self.hold[i] - FLOOR_DB) / -FLOOR_DB))
            if hf > 0:
                p.fillRect(QRect(x, 1 + h - int(h * hf), w, 1), pal.text)
        p.setPen(pal.border)
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))


class ChannelStripWidget(QFrame):
    # (트랙 ID, 필드, 값, 확정 여부). 확정 = 슬라이더를 놓음/버튼 누름 → 편집 명령
    changed = Signal(str, str, object, bool)

    def __init__(self, track_id: str, name: str, palette: Palette, master: bool = False, parent=None):
        super().__init__(parent)
        self.track_id = track_id
        self.setObjectName("panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.name = QLabel(name)
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setMaximumWidth(84)
        self.name.setToolTip(name)
        lay.addWidget(self.name)
        row = QHBoxLayout()
        self.meter = LevelMeter(palette)
        self.gain = QSlider(Qt.Vertical)
        self.gain.setRange(-600 if not master else -240, 120)  # 0.1 dB 단위
        self.gain.setAccessibleName(tr("mixer.gain"))
        self.gain.setToolTip(tr("mixer.gain"))
        row.addWidget(self.meter)
        row.addWidget(self.gain)
        lay.addLayout(row, 1)
        self.gain_label = QLabel("0.0 dB")
        self.gain_label.setObjectName("mono")
        self.gain_label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.gain_label)
        self.pan = None
        self.mute = self.solo = None
        if not master:
            self.pan = QSlider(Qt.Horizontal)
            self.pan.setRange(-100, 100)
            self.pan.setAccessibleName(tr("mixer.pan"))
            self.pan.setToolTip(tr("mixer.pan"))
            lay.addWidget(self.pan)
            br = QHBoxLayout()
            self.mute = QPushButton(tr("mixer.mute_short"))
            self.mute.setCheckable(True)
            self.mute.setToolTip(tr("mixer.mute"))
            self.mute.setAccessibleName(tr("mixer.mute"))
            self.solo = QPushButton(tr("mixer.solo_short"))
            self.solo.setCheckable(True)
            self.solo.setToolTip(tr("mixer.solo"))
            self.solo.setAccessibleName(tr("mixer.solo"))
            br.addWidget(self.mute)
            br.addWidget(self.solo)
            lay.addLayout(br)
            self.pan.valueChanged.connect(lambda v: self.changed.emit(self.track_id, "pan", v / 100.0, False))
            self.pan.sliderReleased.connect(lambda: self.changed.emit(self.track_id, "pan", self.pan.value() / 100.0, True))
            self.mute.clicked.connect(lambda on: self.changed.emit(self.track_id, "mute", bool(on), True))
            self.solo.clicked.connect(lambda on: self.changed.emit(self.track_id, "solo", bool(on), True))
        self.gain.valueChanged.connect(self._gain_moved)
        self.gain.sliderReleased.connect(lambda: self.changed.emit(self.track_id, "gain_db", self.gain.value() / 10.0, True))

    def _gain_moved(self, v: int) -> None:
        self.gain_label.setText(f"{v / 10.0:+.1f} dB")
        # 키보드·휠로 바꾸면 드래그가 아니므로 바로 확정
        self.changed.emit(self.track_id, "gain_db", v / 10.0, not self.gain.isSliderDown())

    def set_values(self, gain_db: float, pan: float = 0.0, mute: bool = False, solo: bool = False) -> None:
        vals = (gain_db, pan, mute, solo)
        if vals == getattr(self, "_vals", None):
            return  # 바뀐 값이 없으면 Qt 호출을 하지 않는다(편집마다 모든 채널을 다시 쓰지 않게)
        self._vals = vals
        for w in (self.gain, self.pan, self.mute, self.solo):
            if w is not None:
                w.blockSignals(True)
        self.gain.setValue(int(round(gain_db * 10)))
        self.gain_label.setText(f"{gain_db:+.1f} dB")
        if self.pan is not None:
            self.pan.setValue(int(round(pan * 100)))
            self.mute.setChecked(mute)
            self.solo.setChecked(solo)
        for w in (self.gain, self.pan, self.mute, self.solo):
            if w is not None:
                w.blockSignals(False)


class MixerPanel(QWidget):
    changed = Signal(str, str, object, bool)   # 트랙 ID("" = 마스터), 필드, 값, 확정
    MASTER = ""

    def __init__(self, palette: Palette, parent=None):
        super().__init__(parent)
        self.palette_ = palette
        self.strips: dict[str, ChannelStripWidget] = {}
        self._pool: list[ChannelStripWidget] = []
        self._doc = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFocusPolicy(Qt.NoFocus)  # 안쪽 컨트롤이 초점을 받는다
        self.inner = QWidget()
        self.row = QHBoxLayout(self.inner)
        self.row.setContentsMargins(2, 2, 2, 2)
        self.scroll.setWidget(self.inner)
        outer.addWidget(self.scroll, 1)
        outer.addWidget(planned_label(8, "mixer.advanced"))
        self.empty = QLabel(tr("mixer.empty"))
        self.row.addWidget(self.empty)
        self.row.addStretch(1)
        self.master = ChannelStripWidget(self.MASTER, tr("mixer.master"), palette, master=True)
        self.master.changed.connect(self.changed)
        self.row.addWidget(self.master)
        self.setAccessibleName(tr("panel.mixer"))

    def set_palette(self, p: Palette) -> None:
        self.palette_ = p
        for s in self._pool + [self.master]:
            s.meter.set_palette(p)

    def set_document(self, doc) -> None:
        """채널 줄은 만들어 둔 것을 다시 쓴다(프로젝트를 다시 열 때 위젯을 새로 만들지 않음).
        트랙이 많은 프로젝트에서 위젯 생성·스타일 적용·배치가 GUI를 수십 ms 멈추게 했다(STEP 2 S1-08 재측정)."""
        self._doc = doc
        self.strips = {}
        self.empty.setVisible(doc is None or not doc.track_order)
        if doc is None:
            for s in self._pool:
                s.hide()
            self.master.setEnabled(False)
            return
        self.master.setEnabled(True)
        self.master.set_values(doc.master.gain_db)
        order = [t for t in doc.track_order if t in doc.tracks]
        while len(self._pool) < len(order):
            s = ChannelStripWidget("", "", self.palette_)
            s.changed.connect(self.changed)
            self.row.insertWidget(1 + len(self._pool), s)
            self._pool.append(s)
        for i, s in enumerate(self._pool):
            if i < len(order):
                tid = order[i]
                s.track_id = tid
                name = doc.tracks[tid].name
                if s.name.text() != name:
                    s.name.setText(name)
                    s.name.setToolTip(name)
                m = doc.mix.get(tid)
                s.set_values(m.gain_db, m.pan, m.mute, m.solo) if m else s.set_values(0.0)
                s.meter.set_levels(0.0, 0.0)
                s.show()
                self.strips[tid] = s
            else:
                s.hide()

    def complete(self) -> bool:
        return True

    def refresh_values(self, doc) -> None:
        if doc is None:
            return
        if not self.complete():
            return  # 아직 만드는 중(만들 때 값을 넣는다)
        if list(self.strips) != list(doc.track_order) or any(
                self.strips[t].name.text() != doc.tracks[t].name for t in doc.track_order):
            self.set_document(doc)
            return
        for tid, s in self.strips.items():
            m = doc.mix.get(tid)
            s.set_values(m.gain_db, m.pan, m.mute, m.solo) if m else s.set_values(0.0)
        self.master.set_values(doc.master.gain_db)

    def set_levels(self, levels: dict) -> None:
        tracks = levels.get("tracks", {})
        for tid, s in self.strips.items():
            l, r = tracks.get(tid, (0.0, 0.0))
            s.meter.set_levels(l, r)
        ml, mr = levels.get("master", (0.0, 0.0))
        self.master.meter.set_levels(ml, mr)

    def master_db(self) -> tuple[float, float]:
        return tuple(self.master.meter.db)  # type: ignore[return-value]
