#!/usr/bin/env python3
"""팀파니 작곡 규칙의 계산기와 반례 탐색.

  python docs/ike/tools/ike_timpani_rules.py --out docs/ike/timpani/rule_search.json

규칙 쪽은 음이름(MIDI 번호)과 북의 범위로 계산한다. 정답 모형은 막의 장력(주파수의 제곱에 비례)과 북마다의 시간표로 따로 만든다.
북의 범위는 부르는 쪽이 준다. 승인된 크기별 음역이 없으므로(TMP-I-002 보류) 주지 않으면 답은 None(판단 보류)이다.
"""
import argparse
import itertools
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_rules import search  # noqa: E402


# ---- 규칙이 하는 말
def assign(chord, drums):
    """함께 치는 음을 서로 다른 북에 하나씩. 배정(북 번호 목록), 안 되면 False, 범위를 모르면 None."""
    if not drums or any(d is None for d in drums):
        return None
    owner = {}

    def put(i, seen):
        for d, (lo, hi) in enumerate(drums):
            if lo <= chord[i] <= hi and d not in seen:
                seen.add(d)
                if d not in owner or put(owner[d], seen):
                    owner[d] = i
                    return True
        return False

    if not all(put(i, set()) for i in range(len(chord))):
        return False
    return [next(d for d, i in owner.items() if i == n) for n in range(len(chord))]


def retunes(line, drums):
    """한 음씩 이어지는 선율에서 처음 조율 뒤 페달로 다시 조율해야 하는 가장 적은 횟수. 칠 수 없으면 False, 모르면 None."""
    if not drums or any(d is None for d in drums):
        return None
    state = {(None,) * len(drums): 0}
    for k in line:
        nxt = {}
        for tune, n in state.items():
            for d, (lo, hi) in enumerate(drums):
                if lo <= k <= hi:
                    t = tune[:d] + (k,) + tune[d + 1:]
                    c = n + (tune[d] is not None and tune[d] != k)
                    if c < nxt.get(t, 1 << 30):
                        nxt[t] = c
        if not nxt:
            return False
        state = nxt
    return min(state.values())


def gliss(a, b, drums):
    """시작과 끝 음을 한 북에서 낼 수 있는가."""
    if not drums or any(d is None for d in drums):
        return None
    return any(lo <= min(a, b) and max(a, b) <= hi for lo, hi in drums)


# ---- 정답 모형
def tension(k):
    return (2 ** ((k - 69) / 12) * 440) ** 2


def model_can(chord, drums):
    if not drums or any(d is None for d in drums):
        return None
    return any(all(tension(drums[d][0]) * 0.999 <= tension(k) <= tension(drums[d][1]) * 1.001 for d, k in zip(p, chord)) for p in itertools.permutations(range(len(drums)), len(chord)))


def model_retunes(line, drums):
    if not drums or any(d is None for d in drums):
        return None
    best = None
    for plan in itertools.product(range(len(drums)), repeat=len(line)):
        table = [[tension(k) for d, k in zip(plan, line) if d == i] for i in range(len(drums))]
        if all(tension(drums[i][0]) * 0.999 <= t <= tension(drums[i][1]) * 1.001 for i, row in enumerate(table) for t in row):
            n = sum(abs(a - b) > 1e-6 for row in table for a, b in zip(row, row[1:]))
            best = n if best is None else min(best, n)
    return False if best is None else best


def run():
    rnd = random.Random(20261224)
    sets = [[(38, 45), (41, 48), (46, 53), (50, 57)], [(41, 48), (45, 52), (50, 57)], [(36, 45), (41, 50), (46, 54), (50, 58), (53, 62)], [(41, 48), (45, 52)]]
    chords = [(tuple(sorted(rnd.sample(range(34, 64), rnd.randint(1, 4)))), i) for i in range(len(sets)) for _ in range(1500)]
    can = lambda c: None if (a := assign(c[0], sets[c[1]])) is None else bool(a)  # noqa: E731
    out = {"함께 치는 음(TMP-R-02)": {"question": "북에 나눌 수 있다고 한 음 묶음을 정말 나눌 수 있는가", **search(chords, can, lambda c: len(c[0]) <= len(sets[c[1]]) and model_can(c[0], sets[c[1]]))}}
    lines = [(tuple(rnd.randint(37, 58) for _ in range(rnd.randint(2, 6))), i) for i in range(len(sets)) for _ in range(120)]
    diff = [c for c in lines if retunes(c[0], sets[c[1]]) != model_retunes(c[0], sets[c[1]])]
    out["다시 조율하는 횟수(TMP-R-03)"] = {"question": "가장 적은 횟수가 모든 배정을 하나씩 센 값과 같은가", "cases": len(lines), "different": len(diff), "not_playable": sum(retunes(c[0], sets[c[1]]) is False for c in lines)}
    g = [((a, b), i) for i in range(len(sets)) for a in range(34, 64) for b in range(34, 64)]
    one = lambda c: any(all(tension(lo) * 0.999 <= tension(a + (b - a) * j / 10) <= tension(hi) * 1.001 for j in range(11)) for a, b in [c[0]] for lo, hi in sets[c[1]])  # noqa: E731
    out["글리산도(TMP-R-04)"] = {"question": "한 북에서 이어진다고 한 폭이 지나는 모든 장력에서 범위 안인가", **search(g, lambda c: gliss(*c[0], sets[c[1]]), one)}
    out["범위를 모를 때"] = {"question": "북의 범위를 주지 않으면 세 계산 모두 판단을 미루는가", "answers": [assign((45,), None), retunes((45, 47), [None, (41, 48)]), gliss(41, 45, [])]}
    return {"schema": "ike.rule_search.v2", "instrument": "timpani", "model": {"assumed": {"drum_ranges": sets}, "status": "가정. 북의 범위는 계산을 견주려고 정한 값이고 승인된 음역이 아니다"}, "results": out}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    s = json.dumps(run(), ensure_ascii=False, indent=1)
    if a.out:
        a.out.write_text(s, encoding="utf-8")
    print(s if len(s) < 3000 else s[:3000])
