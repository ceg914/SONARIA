"""연주법(STEP 5). 음표에 적은 이름을 실제 소리로 바꾸는 규칙을 한곳에 둔다.

세 갈래다.
- 음원에 그 주법의 키스위치가 있으면 음원이 낸다(source).
- 길이·세기·피치 벤드로 만들 수 있는 주법은 SONARIA가 만든다(shape). 음색은 바뀌지 않고 흉내만 내는 것은 approx다.
- 나머지는 음원이 있어야 한다(none). 기본 소리로 재생하고 알린다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Shape:
    length: float = 1.0
    velocity: float = 1.0
    overlap_ms: float = 0.0          # 다음 음과 겹치게 늘리는 시간
    gesture: str | None = None       # 피치 벤드로 만드는 움직임
    approx: bool = False             # 음색 차이는 내지 못한다


# 이름 → 소리 모양. None이면 음원이 있어야 하는 주법이다
ARTICULATIONS: dict[str, Shape | None] = {
    "legato": Shape(overlap_ms=30.0), "staccato": Shape(0.5), "staccatissimo": Shape(0.25), "accent": Shape(velocity=1.25), "marcato": Shape(0.75, 1.3),
    "ghost": Shape(velocity=0.4), "palm_mute": Shape(0.35, 0.85, approx=True), "vibrato": Shape(gesture="vibrato"), "bend": Shape(gesture="bend"),
    "slide": Shape(gesture="slide"), "hammer_on": Shape(velocity=0.7, approx=True), "pull_off": Shape(velocity=0.6, approx=True),
    "harmonic": None, "pizzicato": None, "tremolo": None, "slap": None, "pop": None, "pick": None, "finger": None,
}
# 키스위치 이름에 이 말이 들어 있으면 그 주법으로 본다
WORDS = {"staccato": ("staccato", "stacc", "stac", "spiccato"), "staccatissimo": ("staccatissimo",), "palm_mute": ("palm mute", "muted", "mute"),
         "pizzicato": ("pizzicato", "pizz"), "tremolo": ("tremolo", "trem"), "hammer_on": ("hammer-on", "hammer on", "hammer"),
         "pull_off": ("pull-off", "pull off"), "harmonic": ("harmonics", "harmonic"), "pick": ("picked", "pick"), "finger": ("fingered", "finger")}
_NOT = ("non-", "non ", "no ", "without ")


def find_switch(name: str | None, switches) -> int | None:
    """주법 이름 → 키스위치 건반. switches는 (건반, 이름)의 목록이다. 이름이 그대로 같은 것이 먼저다."""
    if not name:
        return None
    n = name.casefold()
    for k, label in switches:
        if label.casefold() == n:
            return k
    for w in WORDS.get(name, (n.replace("_", " "),) if name in ARTICULATIONS else ()):
        for k, label in switches:
            m = re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", label.casefold())
            if m and not label.casefold()[:m.start()].endswith(_NOT):   # "Non-Vibrato"는 비브라토가 아니다
                return k
    return None


def support(name: str, switches) -> str:
    if find_switch(name, switches) is not None:
        return "source"
    s = ARTICULATIONS.get(name)
    return "none" if s is None else "approx" if s.approx else "shape"


def shape_of(name: str | None, switches) -> Shape | None:
    """SONARIA가 만들어야 하는 소리 모양. 음원이 내는 주법이면 None."""
    s = ARTICULATIONS.get(name) if name else None
    return s if s is not None and find_switch(name, switches) is None else None
