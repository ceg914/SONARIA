#!/usr/bin/env python3
"""피아노 작곡 규칙의 계산기와 반례 탐색. 규칙은 반음 수로 말하고, 정답 모형은 건반의 mm 위치와 손가락 배정으로 따로 만든다.

  python docs/ike/tools/ike_piano_rules.py --out docs/ike/piano/rule_search.json

모형의 숫자(흰 건반 너비, 손 크기마다의 폭)는 가정이다. 승인된 값이 아니다.
"""
import argparse
import itertools
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_rules import search  # noqa: E402

LOW, HIGH = 21, 108  # PNO-I-001, PNO-I-002
OCT = 12  # 규칙이 경고를 시작하는 폭(PNO-I-022)
WHITE = 23.5  # 가정: 흰 건반 하나의 너비(mm)
STEP = {0: 0, 1: 0.65, 2: 1, 3: 1.75, 4: 2, 5: 3, 6: 3.6, 7: 4, 8: 4.7, 9: 5, 10: 5.8, 11: 6}  # C에서 건반 가운데까지(흰 건반 단위)
# 가정: (엄지-새끼, 엄지-검지, 엄지를 뺀 이웃 손가락, 검지-새끼) 폭 mm
HANDS = {"small": (170, 120, 45, 105), "medium": (195, 140, 55, 125), "large": (225, 165, 65, 145)}


def x(key: int) -> float:
    return (key // 12 * 7 + STEP[key % 12]) * WHITE


def hand_fits(chord, size: str) -> bool:
    """손가락 하나가 건반 하나를 맡는 배정이 있는가. 왼손은 거울이라 한쪽 방향씩 부른다."""
    chord = sorted(chord)
    if not chord:
        return True
    if len(chord) > 5:
        return False
    whole, thumb, near, rest = HANDS[size]
    p = [x(k) for k in chord]
    for f in itertools.combinations(range(1, 6), len(chord)):
        ok = True
        for (a, u), (b, v) in itertools.combinations(zip(f, p), 2):
            lim = (thumb + (whole - thumb) * (b - 2) / 3) if a == 1 else min(near * (b - a), rest)
            if v - u > lim:
                ok = False
                break
        if ok:
            return True
    return False


def fits(chord, size: str) -> bool:
    c = sorted(chord)
    m = sorted(-k for k in c)
    # 왼손: 건반을 좌우로 뒤집는다. mm 위치를 그대로 쓰려고 거울 위치를 만든다
    if hand_fits(c, size):
        return True
    return _mirror(m, size)


def _mirror(m, size):
    whole, thumb, near, rest = HANDS[size]
    p = [-x(-k) for k in m]
    if len(p) > 5:
        return False
    for f in itertools.combinations(range(1, 6), len(p)):
        if all(v - u <= ((thumb + (whole - thumb) * (b - 2) / 3) if a == 1 else min(near * (b - a), rest)) for (a, u), (b, v) in itertools.combinations(zip(f, p), 2)):
            return True
    return False


# ---- 규칙이 하는 말
def in_range(k: int) -> bool:
    return LOW <= k <= HIGH


def one_hand(chord) -> str:
    """ok: 경고하지 않음. warn: 손 크기에 따라 닿지 않을 수 있음."""
    c = sorted(chord)
    return "warn" if len(c) > 5 or c[-1] - c[0] > OCT else "ok"


def split(chord):
    """두 손에 나누는 자리. (왼손, 오른손)이거나 None."""
    c = sorted(chord)
    good = [(c[:i], c[i:]) for i in range(len(c) + 1) if all(not h or one_hand(h) == "ok" for h in (c[:i], c[i:]))]
    return min(good, key=lambda s: abs(len(s[0]) - len(s[1]))) if good else None


def pedal_clash(events, chords):
    """페달을 밟은 채 화음이 바뀌는 자리. events: (박, 'down'|'up'), chords: (박, 음 묶음)."""
    out, down = [], None
    ev = sorted([(b, 0 if k == "up" else 2, k, None) for b, k in events] + [(b, 1, "chord", c) for b, c in chords])
    ring = set()
    for b, _, k, c in ev:
        if k == "down":
            down = b
        elif k == "up":
            down, ring = None, set()
        else:
            pc = {n % 12 for n in c}
            if down is not None and ring and pc - ring and ring - pc:
                out.append(b)
            ring = (ring | pc) if down is not None else pc
    return out


def run() -> dict:
    keys88 = {21 + i for i in range(200) if i < 88}
    whites = [k for k in range(0, 128) if k % 12 in (0, 2, 4, 5, 7, 9, 11)]
    a0 = whites.index(21)
    board = {k for k in range(128) if whites[a0] <= k <= whites[a0 + 51]}  # 흰 건반 52개를 A부터 세어 만든 건반
    out = {"PNO-R-01 음역": {"question": "88건 밖의 음만 낼 수 없다고 하는가(모형: A부터 흰 건반 52개와 그 사이의 검은 건반)", **search(range(128), in_range, lambda k: k in board), "model_keys": len(board), "same_as_88": board == keys88}}
    chords = [(r,) + tuple(r + i for i in c) for r in range(48, 60) for n in range(1, 5) for c in itertools.combinations(range(1, 18), n)]
    # 경고가 지나친가: 경고했는데 작은 손도 닿는 화음
    out["PNO-R-03 경고"] = {"question": "닿지 않을 수 있다고 한 화음이 작은 손에도 닿는가", **search(chords, lambda c: False if one_hand(c) == "warn" else None, lambda c: True if fits(c, "small") else False if not fits(c, "large") else None)}
    quiet = [c for c in chords if one_hand(c) == "ok"]
    silent = [c for c in quiet if not fits(c, "small")]
    out["PNO-R-03 침묵"] = {"question": "경고하지 않은 화음 가운데 모형의 작은 손과 큰 손이 닿지 않는 것", "cases": len(quiet), "small_hand_misses": len(silent), "large_hand_misses": sum(not fits(c, "large") for c in silent), "examples": [list(c) for c in silent[:5]]}
    outer = [c for c in quiet if len(c) == 2]
    out["PNO-R-03 두 음"] = {"question": "옥타브 안의 두 음은 작은 손도 닿는가", "cases": len(outer), "small_hand_misses": sum(not fits(c, "small") for c in outer)}
    rnd = random.Random(20261224)
    many = [tuple(sorted(rnd.sample(range(36, 85), rnd.randint(4, 10)))) for _ in range(20000)]
    got = [(c, split(c)) for c in many]
    ok = [(c, s) for c, s in got if s]
    out["PNO-R-04 두 손"] = {"question": "두 손에 나눌 수 있다고 한 배치에서 모형의 중간 손이 닿지 않는 것", "cases": len(many), "split_found": len(ok), "medium_hand_misses": sum(not (fits(a, "medium") and fits(b, "medium")) for _, (a, b) in ok),
                               "no_split_but_medium_fits": sum(any(fits(c[:i], "medium") and fits(c[i:], "medium") for i in range(len(c) + 1)) for c, s in got if not s)}
    a, b = (48, 52, 55), (43, 47, 50, 53)
    out["PNO-R-06 페달"] = {"question": "정한 예에서 겹치는 자리를 맞게 찾는가", "examples": {"갈아 밟음": pedal_clash([(0, "down"), (4, "up"), (4, "down")], [(0, a), (4, b)]), "밟은 채 바꿈": pedal_clash([(0, "down")], [(0, a), (4, b)]), "같은 화음": pedal_clash([(0, "down")], [(0, a), (2, a)]), "페달 없음": pedal_clash([], [(0, a), (4, b)])}}
    return {"schema": "ike.rule_search.v2", "instrument": "piano", "model": {"assumed": {"white_key_mm": WHITE, "hands_mm(엄지-새끼, 엄지-검지, 이웃 손가락, 검지-새끼)": HANDS}, "status": "가정. 승인된 값이 아니다. 한 손가락이 한 건반만 누른다고 본다"}, "checks": out}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    s = json.dumps(run(), ensure_ascii=False, indent=1)
    if a.out:
        a.out.write_text(s, encoding="utf-8")
    print(s)
