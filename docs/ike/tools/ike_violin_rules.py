#!/usr/bin/env python3
"""바이올린 작곡 규칙의 참조 계산기와 반례 탐색. 제품에 넣지 않는다.

  python docs/ike/tools/ike_violin_rules.py                                            # 규칙의 강제 수준, 성격, 모드 검사
  python docs/ike/tools/ike_violin_rules.py --search docs/ike/violin/rule_search.json  # 규칙을 모든 경우에 견줌
  python docs/ike/tools/ike_violin_rules.py --chord 55,60                              # 함께 울릴 수 있는가
  python docs/ike/tools/ike_violin_rules.py --line 67,69,71,72,74                      # 줄·포지션 배정 한 가지

규칙은 반음 수로만 계산하고 숫자는 승인된 주장에서 읽는다. 정답 모형은 줄의 길이(mm), 진동수, 손 폭(mm)으로 따로 계산한다.
손 폭과 줄 길이는 승인된 값이 아니라 가정이다. 여러 값에서 답이 갈리면 정답 모형은 '판단 보류'(None)를 낸다.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_clarinet_rules import check_extra  # noqa: E402
from ike_rules import LEVELS, check_rules, found, search  # noqa: E402

HERE = Path(__file__).resolve().parent.parent
DATA, RULES = HERE / "violin" / "research.json", HERE / "violin" / "composition_rules.json"
load = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
VAL = {c["id"]: c["approved_value"] for c in load(DATA)["claims"]}
OPEN = sorted(VAL["VLN-I-004"].values())  # G, D, A, E
LOWEST, SEEN_TOP = VAL["VLN-I-005"]["midi"], VAL["VLN-I-006"]["midi"]
NATURAL = {int(k): v for k, v in VAL["VLN-I-052"]["partials"].items()}  # 배음 번호 → 개방현 위 반음
TOUCH = {**{int(k): v for k, v in VAL["VLN-I-054"]["touch_semitones"].items()}, VAL["VLN-I-055"]["touch_semitones"]: VAL["VLN-I-055"]["sounds"]}
SIXTH = 31  # 여섯째 배음. UNSW 배음표의 nineteenth. 막지 않고 덜 안전하다고 알린다
NEAR = VAL["VLN-I-014"]["semitones_about"]  # 제1포지션 한 줄의 첫째~넷째 손가락 폭. 겹음에는 제안으로만 쓴다


# ---- 규칙 ----
def chord_fits(notes) -> bool:
    """함께 울릴 음마다 다른 줄을 줄 수 있는가. 낮은 음부터 k번째 음이 k번째 줄의 개방현보다 낮으면 안 된다."""
    return len(set(notes)) == len(notes) <= len(OPEN) and all(n >= o for n, o in zip(sorted(notes), OPEN))


def chord_shapes(notes) -> list[dict]:
    """이웃한 줄에 놓는 방법. span은 짚는 음 사이의 반음 폭이고 개방현은 손을 쓰지 않으므로 뺀다."""
    ns, out = sorted(notes), []
    for first in range(len(OPEN) - len(ns) + 1):
        for order in itertools.permutations(ns):
            up = [n - o for n, o in zip(order, OPEN[first:])]
            if min(up) >= 0:
                stopped = [u for u in up if u]
                out.append({"strings": list(range(first, first + len(ns))), "above_open": up, "span": max(stopped) - min(stopped) if stopped else 0})
    return sorted(out, key=lambda s: (s["span"], max(s["above_open"])))


def comfortable(notes) -> bool | None:
    """제안용. 된다고 볼 배치가 있으면 True, 아니면 말하지 않는다(안 된다고 하지 않음)."""
    return True if chord_shapes(notes) and chord_shapes(notes)[0]["span"] <= NEAR else None


def natural_harmonics(sounding: int) -> list[tuple[int, int]]:
    return [(s, p) for s, o in enumerate(OPEN) for p, up in NATURAL.items() if o + up == sounding]


def artificial_harmonics(sounding: int) -> list[dict]:
    """짚는 음은 개방현보다 높아야 한다. 4도 건드리기를 먼저 낸다."""
    return [{"string": s, "stopped": sounding - up, "touched": sounding - up + t} for t, up in sorted(TOUCH.items(), key=lambda x: (x[0] != 5, x[0] != 7))
            for s, o in enumerate(OPEN) if sounding - up > o]


def plan(notes) -> list[dict] | None:
    """한 음씩 이어지는 선율의 줄·손 자리 배정 하나. 손 이동, 줄 이동, 높은 자리가 적은 쪽을 고른다. 유일한 정답이 아니다.
    hand는 첫째 손가락이 놓인 반음 수다. 개방현(above 0)은 손 자리를 바꾸지 않고 낼 수 있다."""
    best = {None: (0, [])}
    for n in notes:
        new = {}
        for s, o in enumerate(OPEN):
            for hand in range(1, 25):
                if n - o != 0 and not hand <= n - o <= hand + NEAR:
                    continue
                for prev, (cost, path) in best.items():
                    move = 0 if prev is None else 3 * (hand != prev[1]) + abs(hand - prev[1]) + (0, 1, 4, 6)[abs(s - prev[0])]
                    c = cost + move + 0.3 * abs(hand - 2)
                    if (s, hand) not in new or c < new[s, hand][0]:
                        new[s, hand] = (c, path + [{"note": n, "string": s, "hand": hand, "above_open": n - o}])
        if not new:
            return None
        best = new
    return min(best.values(), key=lambda x: x[0])[1]


# ---- 규칙과 따로 만든 악기 모형: 길이와 진동수 ----
hz = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
STRING_HZ = [440 * (2 / 3) ** 2, 440 * 2 / 3, 440.0, 440 * 3 / 2]  # A에서 순정 5도로 맞춘 네 줄
LENGTHS, EASY, NEVER = (320, 325, 330, 335), (60, 70, 80), (130, 150, 170)  # mm, 가정. 이웃 손가락이 닿는 폭 / 결코 닿지 않는 폭


def stop_mm(note: int, string: int, length: float) -> float | None:
    """개방현 쪽 끝에서 손가락까지의 거리. 줄은 짧게만 할 수 있으므로 개방현보다 낮은 음은 없다. 6센트 안은 개방현으로 본다."""
    ratio = STRING_HZ[string] / hz(note)
    return None if ratio > 2 ** (6 / 1200) else 0.0 if ratio > 2 ** (-6 / 1200) else length * (1 - ratio)


def model_chord(notes) -> bool | None:
    """True 한 손으로 닿음 / False 어떤 줄에 놓아도 안 됨 / None 가정에 따라 갈리거나 자료가 모자람."""
    n, answers = len(notes), set()
    for length, easy, never in itertools.product(LENGTHS, EASY, NEVER):
        got = False
        for strings in itertools.permutations(range(4), n) if n <= 4 else ():
            at = [stop_mm(m, s, length) for m, s in zip(notes, strings)]
            if None in at:
                continue
            down = [x for x in at if x]
            width = max(down) - min(down) if down else 0
            adjacent = max(strings) - min(strings) == n - 1
            got = True if adjacent and width <= easy and max(at) < length * 0.75 else got if got is True or width > never else None
        answers.add(got)
    return answers.pop() if len(answers) == 1 else None


def model_partial(touch: int) -> int:
    """짚은 음 위 touch 반음을 건드릴 때 나는 배음. 건드린 자리가 남은 줄의 몇 분의 1에 가까운지로 정한다."""
    at = 1 - 2 ** (-touch / 12)
    return min(range(2, 9), key=lambda p: (round(min(abs(at - k / p) for k in range(1, p)), 2), p))


def checks() -> dict:
    import math
    out, notes = {}, range(50, 101)
    up = lambda p: round(12 * math.log2(p))  # noqa: E731

    def add(rule, question, cases, says, truth):
        out[rule] = {"question": question, **search(cases, says, truth)}
    add("VLN-R-01", "가장 낮은 줄보다 낮은 음을 낼 수 없다고 하는가", range(128), lambda m: False if m < LOWEST else None, lambda m: model_chord((m,)))
    pairs, some = list(itertools.combinations(notes, 2)), range(50, 93, 1)
    triples = list(itertools.combinations(some, 3))
    quads = [c for c in itertools.combinations(range(50, 93, 2), 4)] + [c for c in itertools.combinations(range(53, 80, 2), 4)]
    for name, cases in (("두 음", pairs), ("세 음", triples[::3]), ("네 음", quads[::3]), ("다섯 음", [c for c in itertools.combinations(range(55, 90, 5), 5)])):
        add(f"VLN-R-02 {name}", "함께 울릴 수 없다고 한 화음이 모형에서도 안 되는가", cases, lambda c: False if not chord_fits(c) else None, model_chord)
    add("VLN-R-04", "손 폭이 좁다고 한 겹음이 모형에서도 닿는가", pairs, comfortable, model_chord)
    add("VLN-R-04 (버린 문장: 옥타브 넘으면 불가)", "두 음의 간격만 보면", pairs, lambda c: c[1] - c[0] <= 12, model_chord)
    add("VLN-R-04 (버린 문장: 옥타브 안이면 가능)", "두 음의 간격만 보면", pairs, lambda c: True if c[1] - c[0] <= 12 else None, model_chord)
    add("VLN-R-09 자연", "승인 값이 줄을 나눈 비율에서 나오는 음과 같은가", [*NATURAL.items(), (6, SIXTH)], lambda c: True, lambda c: up(c[0]) == c[1])
    add("VLN-R-09 인공", "건드린 자리에서 나는 음이 승인 값과 같은가", list(TOUCH.items()), lambda c: True, lambda c: up(model_partial(c[0])) == c[1])
    lines = [[60 + i, 60 + i + a, 60 + i + b] for i in range(-5, 30) for a in (-5, 2, 7, 12) for b in (-3, 4, 9, 16) if min(60 + i, 60 + i + a, 60 + i + b) >= 55]

    def plan_ok(line):
        p = plan(line)
        return p is not None and all(abs((stop_mm(x["note"], x["string"], 330) or 0) - (330 * (1 - 2 ** (-x["above_open"] / 12)))) < 1.5 and (x["above_open"] == 0 or stop_mm(x["note"], x["string"], 330) - 330 * (1 - 2 ** (-x["hand"] / 12)) <= 80) for x in p)
    add("VLN-R-05", "배정한 줄과 손 자리에서 그 음이 나고 손이 닿는가", lines, lambda c: True, plan_ok)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--search", type=Path)
    ap.add_argument("--chord")
    ap.add_argument("--line")
    a = ap.parse_args()
    if a.chord:
        c = tuple(map(int, a.chord.split(",")))
        print("함께 울릴 수 없음" if not chord_fits(c) else "다른 줄에 놓을 수 있음", chord_shapes(c)[:2])
        return 0
    if a.line:
        print(json.dumps(plan(list(map(int, a.line.split(",")))), ensure_ascii=False))
        return 0
    rules, data = load(RULES), load(DATA)
    bad = check_rules(rules, data) + check_extra(rules)
    print("규칙", len(rules["rules"]), {k: sum(r["enforcement"] == k for r in rules["rules"]) for k in LEVELS}, "미확인", len(rules["unconfirmed"]), "문제", len(bad), *bad, sep="\n" if bad else " ")
    if a.search:
        c = checks()
        no = [r["id"] for r in rules["rules"] if not any(k.split()[0] == r["id"] for k in c)]
        a.search.write_text(json.dumps({"schema": "ike.rule_search.v2", "instrument": "violin", "rules_rev": rules["rev"], "model": {"length_mm": LENGTHS, "easy_mm": EASY, "never_mm": NEVER, "status": "가정. 승인된 값이 아님"}, "checks": c, "not_searchable": no,
                                        "note": "not_searchable은 셀 수 있는 조건이 없는 규칙이다. 반례가 없다는 뜻이 아니라 찾아보지 못했다는 뜻이다. '버린 문장'의 반례는 그 문장을 규칙으로 쓰지 않은 까닭이다"}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(*[f"{k}: 경우 {v['cases']}, 판단 {v['judged']}, 반례 {found(v)}" for k, v in c.items()], f"탐색하지 못한 규칙 {no}", sep="\n")
        bad += [k for k, v in c.items() if found(v) and "버린" not in k]
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
