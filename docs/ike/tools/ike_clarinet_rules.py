#!/usr/bin/env python3
"""클라리넷 작곡 규칙의 참조 계산기와 반례 탐색. 제품에 넣지 않는다.

  python docs/ike/tools/ike_clarinet_rules.py                                              # 규칙의 강제 수준, 성격, 모드 검사
  python docs/ike/tools/ike_clarinet_rules.py --search docs/ike/clarinet/rule_search.json  # 규칙 문장을 모든 경우에 견줌
  python docs/ike/tools/ike_clarinet_rules.py --notes 49,50,68,69,83                       # 음마다 적는 음과 표시

숫자(이조, 최저음, 브레이크, 어려운 음역)는 규칙 파일에 다시 적지 않고 주장 데이터의 승인 값을 읽는다. 음은 모두 나는 음(MIDI 번호)이다.
탐색의 악기 모형은 규칙이 쓰는 값과 다른 데서 만든다: UNSW가 적은 진동수와 재어 놓은 음의 목록, 레지스터 키가 열리는 운지, 음계의 글자.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ike_rules import LEVELS, check_rules, found, search  # noqa: E402

HERE = Path(__file__).resolve().parent.parent
DATA, RULES = HERE / "clarinet" / "research.json", HERE / "clarinet" / "composition_rules.json"
load = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
VAL = {c["id"]: c["approved_value"] for c in load(DATA)["claims"]}
SHIFT, LOWEST = VAL["CLR-I-002"], VAL["CLR-I-004"]["midi"]
BREAK, HARD_HIGH, TWELFTH = VAL["CLR-I-010"]["sounding_midi"][0], VAL["CLR-I-019"]["sounding_from"], VAL["CLR-I-011"]

to_written = lambda sounding: sounding - SHIFT  # noqa: E731
to_sounding = lambda written: written + SHIFT  # noqa: E731
below_lowest = lambda m: m < LOWEST  # noqa: E731
is_hard_high = lambda m: m >= HARD_HIGH  # noqa: E731
crosses_break = lambda a, b: (a <= BREAK) != (b <= BREAK)  # noqa: E731


def break_fingers(a: int, b: int) -> bool | None:
    """여러 손가락을 한꺼번에 움직이는가. 자료가 말하는 것은 경계 바로 양쪽의 두 음과, 레지스터 키만 더하는 12도뿐이다."""
    if {a, b} == {BREAK, BREAK + 1}:
        return True
    return False if abs(a - b) == TWELFTH and crosses_break(a, b) and not is_hard_high(max(a, b)) else None  # 12도 운지는 적는 음 C6까지다(CLR-I-012)


def written_key(fifths: int) -> int:
    """나는 조의 조표(올림표 +, 내림표 −) → 적는 조의 조표. 장2도 위는 5도 두 번 위다. 7개를 넘으면 이명동음 조."""
    k = fifths + 7 * -SHIFT % 12
    return k - 12 if k > 7 else k


def trill_flags(a: int, b: int) -> list[str]:
    return [w for w, on in (("브레이크를 걸침", crosses_break(a, b)), ("완전4도보다 넓음", abs(a - b) > 5)) if on]


def check_extra(rules: dict) -> list[str]:
    """성격·대상·모드 칸이 강제 수준과 맞는가(계획 5장)."""
    bad = []
    for r in rules["rules"]:
        if r["nature"] not in rules["nature"] or r["about"] not in rules["about"] or set(r["modes"]) != set(rules["modes"]):
            bad.append(f"{r['id']}: 성격·대상·모드 칸이 비었거나 모르는 값")
        if r["nature"] in ("musical", "unconfirmed") and r["enforcement"] != "advisory":
            bad.append(f"{r['id']}: {r['nature']}인데 {r['enforcement']}")
        if r["enforcement"] == "hard" and r["nature"] not in ("impossible", "notation"):
            bad.append(f"{r['id']}: 불가능하거나 표기 약속이 아닌데 hard")
        if r["nature"] != "notation" and any(w in r["modes"]["free"] for w in ("거절", "막는다", "고친다")):
            bad.append(f"{r['id']}: 자유 모드에서 막는다")
    for x in rules["unconfirmed"]:
        if x["enforcement"] != "none" or not x["why"] or not x["if_user_asks"]:
            bad.append(f"미확인 '{x['topic']}': 이유나 대신 할 일이 없음")
    return bad


# ---- 규칙이 쓰는 값과 다른 데서 만든 악기 모형 ----
hz = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731
MEASURED = [m - 2 for m in range(52, 98)]  # UNSW가 B♭ 클라리넷으로 재고 녹음한 적는 음 E3~C♯7을 이조표(장2도)로 옮긴 것
STEPS = (0, 2, 4, 5, 7, 9, 11)


def register_key_open(m: int) -> bool | None:
    """레지스터 키가 열리는 음인가. 구멍을 하나씩 열어 적는 음 E3에서 반음 18개를 올라간 뒤(19개 음) 12도 위 운지로 넘어간다."""
    first = round(69 + 12 * math.log2(147 / 440))  # UNSW: B♭ 클라리넷의 적는 E3은 약 147 Hz
    return None if m < first else m >= first + 19


def fingers(a: int, b: int) -> bool | None:
    """운지표로 본 경우. 경계 아래 음은 구멍을 다 연 자리, 위 음은 다 막은 자리다(UNSW B4 쪽: 손가락 여덟과 엄지). 12도는 같은 운지에 키 하나만 더한다."""
    low, high = sorted((a, b))
    if register_key_open(low) is False and register_key_open(high):
        same_holes, all_open, all_closed = high - low == 19 and high <= 84 - 2, bool(register_key_open(low + 1)), not register_key_open(high - 1)
        return False if same_holes else True if all_open and all_closed else None
    return None


def scale(fifths: int) -> list[tuple[int, int]]:
    """조표의 장음계를 (글자 번호, 음 이름)으로."""
    tonic, letter = fifths * 7 % 12, fifths * 4 % 7
    return [((letter + i) % 7, (tonic + s) % 12) for i, s in enumerate(STEPS)]


def checks() -> dict:
    out = {}

    def add(rule, question, cases, says, truth):
        out[rule] = {"question": question, **search(cases, says, truth)}
    add("CLR-R-01", "표준 B♭ 클라리넷으로 나는 음인가", range(128), lambda m: False if below_lowest(m) else None if m > max(MEASURED) else True,
        lambda m: True if m in MEASURED else False if m < min(MEASURED) else None)
    add("CLR-R-02 음", "적는 음을 옮기면 자료가 적은 진동수가 되는가(적는 E3은 약 147 Hz, B4는 약 440 Hz)", [(52, 147), (71, 440)],
        lambda c: abs(hz(to_sounding(c[0])) / c[1] - 1) < 0.01, lambda c: True)
    add("CLR-R-02 왕복", "나는 음 → 적는 음 → 나는 음이 제자리인가", range(128), lambda m: to_sounding(to_written(m)) == m and to_written(m) - m == 2, lambda m: True)
    add("CLR-R-02 조표", "적는 조의 음계를 장2도 내리면 나는 조의 음계인가, 조표가 7개 이내인가", range(-7, 8),
        lambda f: abs(written_key(f)) <= 7 and [(p - 2) % 12 for _, p in scale(written_key(f))] == [p for _, p in scale(f)], lambda f: True)
    pairs = list(itertools.combinations(MEASURED, 2))
    add("CLR-R-06", "여러 손가락을 한꺼번에 움직이는가", pairs, lambda c: break_fingers(*c), lambda c: fingers(*c))
    add("CLR-R-06 (1판 문장)", "68 이하와 69 이상을 오가면 여러 손가락을 한꺼번에 움직이는가", pairs, lambda c: crosses_break(*c) or None, lambda c: fingers(*c))
    add("CLR-R-09", "브레이크 표시가 레지스터 키가 바뀌는 음정에만 붙는가", pairs, lambda c: "브레이크를 걸침" in trill_flags(*c), lambda c: register_key_open(c[0]) != register_key_open(c[1]))
    add("CLR-R-04", "알티시모(12도 운지가 끝난 다음 음부터)인가", MEASURED, is_hard_high, lambda m: m >= round(69 + 12 * math.log2(147 / 440)) + 19 + 14)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--search", type=Path)
    ap.add_argument("--notes")
    a = ap.parse_args()
    if a.notes:
        for m in map(int, a.notes.split(",")):
            print(m, "적는 음", to_written(m), "최저음 아래" if below_lowest(m) else "", "어려운 음역" if is_hard_high(m) else "", "브레이크 위" if m > BREAK else "브레이크 아래")
        return 0
    rules, data = load(RULES), load(DATA)
    bad = check_rules(rules, data) + check_extra(rules)
    print("규칙", len(rules["rules"]), {k: sum(r["enforcement"] == k for r in rules["rules"]) for k in LEVELS}, "미확인", len(rules["unconfirmed"]), "문제", len(bad), *bad, sep="\n" if bad else " ")
    if a.search:
        c = checks()
        no = [r["id"] for r in rules["rules"] if not any(k.split()[0] == r["id"] for k in c)]
        a.search.write_text(json.dumps({"schema": "ike.rule_search.v2", "instrument": "clarinet", "rules_rev": rules["rev"], "checks": c, "not_searchable": no,
                                        "note": "not_searchable은 셀 수 있는 조건이 없는 규칙이다. 반례가 없다는 뜻이 아니라 찾아보지 못했다는 뜻이다"}, ensure_ascii=False, indent=1), encoding="utf-8")
        print({k: (v["judged"], found(v)) for k, v in c.items()}, "탐색하지 못한 규칙", no)
        bad += [k for k, v in c.items() if found(v) and "1판" not in k]
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
