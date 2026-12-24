#!/usr/bin/env python3
"""비올라와 첼로의 작곡 규칙 계산기와 반례 탐색. 바이올린 계산기(ike_violin_rules.py)의 함수를 그대로 쓰고 악기의 물리 변수만 바꾼다. 제품에 넣지 않는다.

  python docs/ike/tools/ike_bowed_rules.py viola                    # 규칙 검사
  python docs/ike/tools/ike_bowed_rules.py cello --search 결과.json   # 반례 탐색
  python docs/ike/tools/ike_bowed_rules.py --compare 결과.json        # 같은 손 모양을 세 악기의 길이로 견줌
  python docs/ike/tools/ike_bowed_rules.py cello --chord 36,43 / --harmonic 72

개방현과 하모닉스 값은 그 악기의 승인된 주장에서 읽는다. 줄 길이와 손 폭(mm)은 정답 모형의 가정이고 승인된 값이 아니다.
한 줄에서 손이 덮는 반음 수(near)는 두 악기 모두 승인된 값이 없다. 그래서 '닿기 쉽다'고 판정하지 않고 배치만 보인다.
"""
from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ike_clarinet_rules import check_extra  # noqa: E402
from ike_rules import LEVELS, check_rules, found, search  # noqa: E402

DOCS = HERE.parent
load = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
# 모두 가정. plan_near는 줄 배정의 예를 보일 때만 쓴다(첼로의 4는 TOR 한 단체의 '3도')
PHYS = {
    "violin": {"length": (320, 325, 330, 335), "easy": (60, 70, 80), "never": (130, 150, 170), "plan_near": 5, "thumb": False},
    "viola": {"length": (355, 370, 385), "easy": (60, 70, 80), "never": (130, 150, 170), "plan_near": 5, "thumb": False},
    "cello": {"length": (680, 690, 700), "easy": (90, 100, 110), "never": (220, 240, 260), "plan_near": 4, "thumb": True},
}
FIELDS = {"open": "open_strings", "low": "range_general_midi[0]", "high": "range_general_midi[1]"}


def calculator(inst: str):
    """바이올린 계산기를 새로 불러 이 악기의 값으로 바꾼 모듈."""
    spec = importlib.util.spec_from_file_location(f"bowed_{inst}", HERE / "ike_violin_rules.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    ph = PHYS[inst]
    if inst != "violin":
        claims = load(DOCS / inst / "research.json")["claims"]
        by = {c["profile_field"]: c["approved_value"] for c in claims}
        art = next(c for c in claims if c.get("technique") == "artificial_harmonics")["approved_value"]["touch_semitones"]
        m.OPEN = sorted(by[FIELDS["open"]].values())
        m.LOWEST, m.SEEN_TOP = by[FIELDS["low"]]["midi"], by[FIELDS["high"]]["midi"]
        m.TOUCH = {int(k): v for k, v in art.items()}
        m.NATURAL = {2: 12, 3: 19, 4: 24, 5: 28}  # 줄을 n으로 나눈 음. 승인된 주장은 연주법과 '여섯째까지'이고 이 표는 계산값
        top = 440 * 2 ** ((m.OPEN[-1] - 69) / 12)
        m.STRING_HZ = [top * (2 / 3) ** k for k in (3, 2, 1, 0)]
        m.NEAR = ph["plan_near"]
        m.comfortable = lambda notes: None  # 승인된 손 폭이 없다
    m.LENGTHS, m.EASY, m.NEVER = ph["length"], ph["easy"], ph["never"]
    return m


def artificial(m, inst: str, sounding: int) -> list[dict]:
    """인공 하모닉스 후보와 짚는 곳~건드리는 곳의 거리(mm, 가정한 길이의 가운데 값)."""
    mid = PHYS[inst]["length"][len(PHYS[inst]["length"]) // 2]
    out = []
    for h in m.artificial_harmonics(sounding):
        up = h["stopped"] - m.OPEN[h["string"]]
        out.append(h | {"reach_mm": round(mid * (2 ** (-up / 12) - 2 ** (-(up + h["touched"] - h["stopped"]) / 12))), "needs": "엄지 포지션" if PHYS[inst]["thumb"] else None})
    return out


def checks(inst: str) -> dict:
    m, out, pre = calculator(inst), {}, {"viola": "VLA", "cello": "VCL"}[inst]
    lo = m.OPEN[0]

    def add(rule, question, cases, says, truth):
        out[f"{pre}-{rule}"] = {"question": question, **search(cases, says, truth)}
    add("R-01", "가장 낮은 줄보다 낮은 음을 낼 수 없다고 하는가", range(128), lambda n: False if n < m.LOWEST else None, lambda n: m.model_chord((n,)))
    span = range(lo - 5, lo + 46)
    pairs = list(itertools.combinations(span, 2))
    triples = list(itertools.combinations(range(lo - 5, lo + 38), 3))[::3]
    quads = ([c for c in itertools.combinations(range(lo - 5, lo + 38, 2), 4)] + [c for c in itertools.combinations(range(lo - 2, lo + 25, 2), 4)])[::4]
    for name, cases in (("두 음", pairs), ("세 음", triples), ("네 음", quads), ("다섯 음", list(itertools.combinations(range(lo, lo + 35, 5), 5)))):
        add(f"R-02 {name}", "함께 울릴 수 없다고 한 화음이 모형에서도 안 되는가", cases, lambda c: False if not m.chord_fits(c) else None, m.model_chord)
    vn = calculator("violin")
    add("R-04 (버린 문장: 바이올린의 반음 5 폭을 그대로 씀)", "닿기 쉽다고 한 겹음이 이 악기의 길이에서도 닿는가(판단 보류도 어긋남으로 셈)", [p for p in pairs if m.chord_shapes(p) and m.chord_shapes(p)[0]["span"] <= vn.NEAR],
        lambda c: True, lambda c: bool(m.model_chord(c)))
    add("R-08 자연", "표의 값이 줄을 나눈 비율에서 나오는 음과 같은가", list(m.NATURAL.items()), lambda c: True, lambda c: round(12 * __import__("math").log2(c[0])) == c[1])
    add("R-08 인공", "건드린 자리에서 나는 음이 승인 값과 같은가", list(m.TOUCH.items()), lambda c: True, lambda c: round(12 * __import__("math").log2(m.model_partial(c[0]))) == c[1])
    lines = [[b, b + x, b + y] for b in range(lo, lo + 30) for x in (-5, 2, 7, 12) for y in (-3, 4, 9, 16) if min(b, b + x, b + y) >= lo]
    mid = m.LENGTHS[1]

    def ok(line):
        p = m.plan(line)
        return p is not None and all(abs((m.stop_mm(x["note"], x["string"], mid) or 0) - mid * (1 - 2 ** (-x["above_open"] / 12))) < 0.006 * mid for x in p)
    add("R-05", "배정한 줄과 자리에서 그 음이 나는가", lines, lambda c: True, ok)
    return out


def compare() -> dict:
    """세 악기에서 같은 손 모양(개방현에서 같은 반음 수)이 요구하는 길이. 물리 변수를 나눈 까닭."""
    rows = {}
    for inst in PHYS:
        mid = PHYS[inst]["length"][1]
        d = lambda a, b: round(mid * (2 ** (-a / 12) - 2 ** (-b / 12)))  # noqa: E731
        m = calculator(inst)
        shapes = [(a, b) for a in range(1, 13) for b in range(1, 13)]
        ans = [m.model_chord((m.OPEN[0] + a, m.OPEN[1] + b)) for a, b in shapes]
        rows[inst] = {"length_mm_assumed": mid, "first_position_fourth_mm": d(2, 7), "first_position_major_third_mm": d(2, 6), "touch_fourth_from_first_semitone_mm": d(1, 6), "touch_fifth_from_first_semitone_mm": d(1, 8),
                      "double_stops_144_shapes": {"닿음": ans.count(True), "판단 보류": ans.count(None), "안 됨": ans.count(False)}}
    return {"schema": "ike.bowed_compare.v1", "status": "가정한 길이와 손 폭으로 셈한 값. 승인 근거로 쓰지 않는다", "assumptions": {k: {a: v for a, v in p.items()} for k, p in PHYS.items()}, "instruments": rows}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("instrument", nargs="?", choices=("viola", "cello"))
    ap.add_argument("--search", type=Path)
    ap.add_argument("--compare", type=Path)
    ap.add_argument("--chord")
    ap.add_argument("--harmonic", type=int)
    a = ap.parse_args()
    if a.compare:
        c = compare()
        a.compare.write_text(json.dumps(c, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(*c["instruments"].items(), sep="\n")
        return 0
    m = calculator(a.instrument)
    if a.chord:
        c = tuple(map(int, a.chord.split(",")))
        print("다른 줄에 놓을 수 있음" if m.chord_fits(c) else "함께 울릴 수 없음", m.chord_shapes(c)[:2])
        return 0
    if a.harmonic:
        print("자연", m.natural_harmonics(a.harmonic), "인공", artificial(m, a.instrument, a.harmonic))
        return 0
    rules, data = load(DOCS / a.instrument / "composition_rules.json"), load(DOCS / a.instrument / "research.json")
    bad = check_rules(rules, data) + check_extra(rules)
    print("규칙", len(rules["rules"]), {k: sum(r["enforcement"] == k for r in rules["rules"]) for k in LEVELS}, "미확인", len(rules["unconfirmed"]), "문제", len(bad), *bad, sep="\n" if bad else " ")
    if a.search:
        c = checks(a.instrument)
        no = [r["id"] for r in rules["rules"] if not any(k.split()[0] == r["id"] for k in c)]
        a.search.write_text(json.dumps({"schema": "ike.rule_search.v2", "instrument": a.instrument, "rules_rev": rules["rev"], "model": {"assumed": PHYS[a.instrument], "status": "가정. 승인된 값이 아니다"}, "checks": c, "not_searchable": no,
                                        "note": "not_searchable은 셀 수 있는 조건이 없는 규칙이다. 반례가 없다는 뜻이 아니라 찾아보지 못했다는 뜻이다. '버린 문장'은 규칙으로 쓰지 않았고 반례는 버린 까닭이다"}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(*[f"{k}: 경우 {v['cases']}, 판단 {v['judged']}, 반례 {found(v)}" for k, v in c.items()], f"탐색하지 못한 규칙 {no}", sep="\n")
        bad += [k for k, v in c.items() if found(v) and "버린" not in k]
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
