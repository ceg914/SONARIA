"""믹서: 채널마다 볼륨·팬·뮤트·솔로와 미터, 마스터의 LUFS·트루 피크. 왼쪽에서 고른 채널의 출력·센드·이펙터를 고친다.

값을 끄는 동안(슬라이더 드래그)은 엔진에만 바로 반영하고, 놓을 때 편집 명령(실행 취소 가능)으로 문서에 기록한다.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QSlider, QSplitter, QVBoxLayout,
                               QWidget)

from ...core.strings import tr
from ..theme_apply import Palette
from .channel import ChannelPanel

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
    picked = Signal(str)

    def __init__(self, track_id: str, name: str, palette: Palette, master: bool = False, parent=None):
        super().__init__(parent)
        self.track_id = track_id
        self.setObjectName("panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.name = QPushButton(name)
        self.name.setCheckable(True)
        self.name.setMaximumWidth(92)
        self.name.setToolTip(name)
        self.name.setAccessibleDescription(tr("mixer.select_tip"))
        self.name.clicked.connect(lambda _=False: self.picked.emit(self.track_id))
        lay.addWidget(self.name)
        self.kind = QLabel(tr("mixer.kind.master") if master else "")
        self.kind.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.kind)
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
        self.rms = QLabel(tr("mixer.rms", db="-"))
        self.rms.setObjectName("mono")
        self.rms.setToolTip(tr("mixer.rms_tip"))
        self.rms.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.rms)
        self.gr = QLabel("")
        self.gr.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.gr)
        self._gr = 0.0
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
            self.pan.valueChanged.connect(lambda v: self.changed.emit(self.track_id, "pan", v / 100.0, not self.pan.isSliderDown()))
            self.pan.sliderReleased.connect(lambda: self.changed.emit(self.track_id, "pan", self.pan.value() / 100.0, True))
            self.mute.clicked.connect(lambda on: self.changed.emit(self.track_id, "mute", bool(on), True))
            self.solo.clicked.connect(lambda on: self.changed.emit(self.track_id, "solo", bool(on), True))
        self.gain.valueChanged.connect(self._gain_moved)
        self.gain.sliderReleased.connect(lambda: self.changed.emit(self.track_id, "gain_db", self.gain.value() / 10.0, True))

    def set_readout(self, rms: float, gr: float | None) -> None:
        r = lin_to_db(rms)
        text = tr("mixer.rms", db=f"{r:.0f}" if r > FLOOR_DB else "-")
        if self.rms.text() != text:
            self.rms.setText(text)
        self._gr = max(gr or 0.0, self._gr - 1.0)     # 순간값이라 천천히 내려가게 한다
        text = "" if gr is None else tr("mixer.gr", db=f"{self._gr:.1f}")
        if self.gr.text() != text:
            self.gr.setText(text)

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
    picked = Signal(str)
    add_bus = Signal(str)          # "group" 또는 "return"
    mastering_requested = Signal()
    reset_requested = Signal()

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
        bar = QHBoxLayout()
        self.add_group, self.add_return, self.mastering = (QPushButton(tr(k)) for k in ("mixer.add_group", "mixer.add_return", "mixer.mastering"))
        self.add_group.clicked.connect(lambda _=False: self.add_bus.emit("group"))
        self.add_return.clicked.connect(lambda _=False: self.add_bus.emit("return"))
        self.mastering.clicked.connect(lambda _=False: self.mastering_requested.emit())
        for b in (self.add_group, self.add_return, self.mastering):
            bar.addWidget(b)
        bar.addStretch(1)
        outer.addLayout(bar)
        self.channel = ChannelPanel()
        self.split = QSplitter(Qt.Horizontal)
        self.split.addWidget(self.channel)
        self.split.addWidget(self.scroll)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([350, 700])
        outer.addWidget(self.split, 1)
        self.selected: str | None = None
        self.empty = QLabel(tr("mixer.empty"))
        self.row.addWidget(self.empty)
        self.row.addStretch(1)
        self.master = ChannelStripWidget(self.MASTER, tr("mixer.master"), palette, master=True)
        self.master.changed.connect(self.changed)
        self.master.picked.connect(self.pick)
        self.loud = QLabel()
        self.loud.setObjectName("mono")
        self.loud.setToolTip(tr("mixer.loudness_tip"))
        self.reset = QPushButton(tr("mixer.reset"))
        self.reset.clicked.connect(lambda _=False: self.reset_requested.emit())
        self.master.layout().addWidget(self.loud)
        self.master.layout().addWidget(self.reset)
        self.set_loudness(None, None, None, None)
        self.row.addWidget(self.master)
        self.setAccessibleName(tr("panel.mixer"))

    def set_palette(self, p: Palette) -> None:
        self.palette_ = p
        for s in self._pool + [self.master]:
            s.meter.set_palette(p)

    def set_loudness(self, m, s, i, tp) -> None:
        f = lambda v: tr("mixer.none_db") if v is None or v < -99 else f"{v:.1f}"  # noqa: E731
        text = tr("mixer.loudness", m=f(m), s=f(s), i=f(i), tp=f(tp))
        if self.loud.text() != text:
            self.loud.setText(text)

    def keyPressEvent(self, ev):
        # 스페이스는 재생 단축키라 단추까지 오지 않는다. 엔터로 누를 수 있게 한다
        w = self.focusWidget()
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and isinstance(w, QAbstractButton) and w.isEnabled():
            w.click()
            return
        super().keyPressEvent(ev)

    def pick(self, tid: str | None) -> None:
        self.selected = tid
        self.refresh_channel()
        if tid is not None:
            self.picked.emit(tid)

    def refresh_channel(self) -> None:
        d = self._doc
        if d is None or (self.selected and self.selected not in d.tracks):
            self.selected = None
        for t, s in ((self.MASTER, self.master), *self.strips.items()):
            s.name.setChecked(self.selected == t)
        self.channel.show_channel(d, self.selected)

    def _kind(self, s, t) -> None:
        text = tr("mixer.frozen") if t.freeze is not None else tr(f"mixer.kind.{t.kind}")
        if s.kind.text() != text:
            s.kind.setText(text)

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
            for b in (self.add_group, self.add_return, self.mastering):
                b.setEnabled(False)
            self.refresh_channel()
            return
        for b in (self.add_group, self.add_return, self.mastering):
            b.setEnabled(True)
        self.master.setEnabled(True)
        self.master.set_values(doc.master.gain_db)
        order = [t for t in doc.track_order if t in doc.tracks]
        while len(self._pool) < len(order):
            s = ChannelStripWidget("", "", self.palette_)
            s.changed.connect(self.changed)
            s.picked.connect(self.pick)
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
                self._kind(s, doc.tracks[tid])
            else:
                s.hide()
        self.refresh_channel()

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
            self._kind(s, doc.tracks[tid])
        self.master.set_values(doc.master.gain_db)
        self.refresh_channel()

    def set_levels(self, levels: dict, gr: dict | None = None) -> None:
        tracks, rms = levels.get("tracks", {}), levels.get("rms", {})
        for tid, s in self.strips.items():
            l, r = tracks.get(tid, (0.0, 0.0))
            s.meter.set_levels(l, r)
            if gr is not None:
                s.set_readout(rms.get(tid, 0.0), gr.get(tid))
        if gr is not None:
            self.master.set_readout(levels.get("master_rms", 0.0), gr.get(""))
        ml, mr = levels.get("master", (0.0, 0.0))
        self.master.meter.set_levels(ml, mr)

    def master_db(self) -> tuple[float, float]:
        return tuple(self.master.meter.db)  # type: ignore[return-value]
