#!/usr/bin/env python3
"""더블베이스 작곡 규칙의 참조 계산기와 반례 탐색. 바이올린 계산기의 함수를 불러 쓰고 고치지 않는다. 제품에 넣지 않는다.

  python docs/ike/tools/ike_double_bass_rules.py                      # 규칙의 강제 수준 검사
  python docs/ike/tools/ike_double_bass_rules.py --search 결과.json     # 정답 모형과 견줌
  python docs/ike/tools/ike_double_bass_rules.py --chord 33,45 [--variant c_ext]
  python docs/ike/tools/ike_double_bass_rules.py --note 26

음은 모두 나는 음(MIDI)이다. 개방현은 승인된 주장에서 읽는다. 5현의 다섯째 줄은 보류(DBS-I-019)라 고른 값을 사용자가 정한 것으로 본다.
답은 줄을 배정할 수 있는지다. 손이 닿는지, 연주할 수 있는지는 말하지 않는다.
정답 모형은 줄 길이(mm)와 진동수로 손가락 자리를 1 mm씩 옮겨 가며 나는 음을 모은다. 줄 길이와 짚을 수 있는 끝은 가정이고 승인된 값이 아니다.
"""
from __future__ import annotations

import argparse
import functools
import importlib.util
import itertools
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ike_clarinet_rules import check_extra  # noqa: E402
from ike_rules import LEVELS, check_rules, found, search  # noqa: E402

DOCS = HERE.parent / "double_bass"
load = lambda p: json.loads(p.read_text(encoding="utf-8"))  # noqa: E731
VAL = {c["profile_field"]: c["approved_value"] for c in load(DOCS / "research.json")["claims"]}
OPEN = sorted(VAL["open_strings"].values())
SHIFT = VAL["transposition_semitones"]  # 적은 음 → 나는 음
EXT_LOW, SOLO = VAL["physical_limits.extension_low_midi"], VAL["physical_limits.solo_tuning_semitones"]
VARIANTS = {"standard": OPEN, "c_ext": [EXT_LOW] + OPEN[1:], "solo": [o + SOLO for o in OPEN],
            "five_b": [23] + OPEN, "five_c": [24] + OPEN}  # five_*는 사용자가 고른 값. 승인된 값이 아니다


@functools.lru_cache(None)
def calculator(variant: str = "standard"):
    spec = importlib.util.spec_from_file_location(f"bass_{variant}", HERE / "ike_violin_rules.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.OPEN = VARIANTS[variant]
    m.LOWEST = m.OPEN[0]
    m.NATURAL = {int(k): v for k, v in VAL["technique_basics.natural_harmonics"]["partials"].items()}
    m.TOUCH = {int(k): v for k, v in VAL["technique_basics.artificial_harmonics"]["touch_semitones"].items()}
    m.comfortable = lambda notes: None  # 승인된 손 폭은 낮은 포지션의 장2도뿐이라 닿는지 말하지 않는다
    return m


# ---- 규칙 ----
sounding = lambda written: written + SHIFT  # noqa: E731
written = lambda sound: sound - SHIFT  # noqa: E731


def one_string(notes, variant="standard") -> list[int]:
    """이 음들을 모두 낼 수 있는 줄(0이 가장 낮은 줄). 개방현보다 낮은 음은 그 줄에서 나지 않는다."""
    return [s for s, o in enumerate(VARIANTS[variant]) if min(notes) >= o]


def gliss_strings(a, b, variant="standard") -> list[int]:
    """두 음을 손가락으로 짚은 채 한 줄에서 잇는 후보. 개방현은 손가락이 미끄러질 자리가 없으므로 뺀다."""
    return [s for s, o in enumerate(VARIANTS[variant]) if min(a, b) > o]


def gliss_impossible(a, b, variant="standard") -> bool:
    """규칙 DBS-R-16의 표시. 가장 낮은 개방현보다 낮은 음이 있을 때만 참이다. 개방현의 음 자체는 표시하지 않는다."""
    return min(a, b) < min(VARIANTS[variant])


def chord_ok(notes, variant="standard") -> bool:
    return calculator(variant).chord_fits(notes)


def same_string(notes, variant="standard") -> bool:
    """두 음 모두 가장 낮은 줄에서만 나서 함께 낼 수 없는가."""
    return len(notes) == 2 and all(one_string((n,), variant) == [0] for n in notes)


def note_needs(n) -> dict:
    return {v: bool(one_string((n,), v)) for v in VARIANTS}


# ---- 정답 모형: 길이와 진동수. 반음 덧셈을 쓰지 않는다 ----
LENGTHS, STOP_END = (1000, 1050, 1100), (0.70, 0.85)  # mm, 줄 길이에서 짚을 수 있는 끝. 모두 가정
A = 55.0  # A현. 나머지는 순정 4도(4:3)
HZ = {"standard": (A * 3 / 4, A, A * 4 / 3, A * 16 / 9)}
HZ["c_ext"] = (HZ["standard"][0] * 4 / 5,) + HZ["standard"][1:]  # 줄을 5/4배로 늘림
HZ["solo"] = tuple(f * 9 / 8 for f in HZ["standard"])
HZ["five_b"], HZ["five_c"] = (HZ["standard"][0] * 3 / 4,) + HZ["standard"], (HZ["standard"][0] * 4 / 5,) + HZ["standard"]
name = lambda f: round(69 + 12 * math.log2(f / 440))  # noqa: E731


@functools.lru_cache(None)
def reach(variant, length, end) -> tuple[frozenset, ...]:
    """줄마다 손가락을 1 mm씩 옮겨 나는 음의 모음."""
    return tuple(frozenset(name(f * length / (length - x)) for x in range(int(length * end) + 1)) for f in HZ[variant])


def agree(fn) -> bool | None:
    got = {fn(length, end) for length, end in itertools.product(LENGTHS, STOP_END)}
    return got.pop() if len(got) == 1 else None


def model_line(notes, variant="standard"):
    return agree(lambda L, e: any(all(n in r for n in notes) for r in reach(variant, L, e)))


def model_chord(notes, variant="standard"):
    def one(L, e):
        r = reach(variant, L, e)
        return len(notes) <= len(r) and any(all(n in r[s] for n, s in zip(notes, p)) for p in itertools.permutations(range(len(r)), len(notes)))
    return agree(one)


def model_slide(a, b, variant="standard"):
    """한 줄에서 손가락이 0보다 큰 두 자리 사이를 옮기며 사이의 음을 모두 지나는가."""
    def one(L, e):
        for f in HZ[variant]:
            xs = [x for x in range(8, int(L * e) + 1)]
            seen = {name(f * L / (L - x)) for x in xs if name(f * L / (L - x)) > name(f)}
            if set(range(min(a, b), max(a, b) + 1)) <= seen:
                return True
        return False
    return agree(one)


def checks() -> dict:
    out = {}

    def add(rule, question, cases, says, truth):
        cases = list(cases)
        out[rule] = {"question": question, **search(cases, says, truth), "undecided_by_model": sum(truth(c) is None for c in cases)}
    lo, notes = OPEN[0], range(OPEN[0] - 6, OPEN[0] + 45)
    pairs = [(a, b) for a in notes for b in notes if a < b]
    trips, quads = list(itertools.combinations(range(lo - 4, lo + 34), 3))[::2], list(itertools.combinations(range(lo - 4, lo + 34, 2), 4))[::2]
    false = lambda x: False if not x else None  # noqa: E731  줄이 없다고 할 때만 말한다
    add("DBS-R-01", "표준 조율에서 나지 않는다고 한 음이 모형에서도 안 나는가", range(128), lambda n: false(one_string((n,))), lambda n: model_line((n,)))
    add("DBS-R-02 익스텐션", "익스텐션이 있어야 한다고 한 음은 표준에서 안 나고 익스텐션에서 나는가", range(128), lambda n: note_needs(n)["c_ext"] and not note_needs(n)["standard"],
        lambda n: None if None in (x := (model_line((n,), "c_ext"), model_line((n,)))) else x[0] and not x[1])
    add("DBS-R-03", "적은 음을 옮긴 값의 진동수가 적은 음의 절반인가", range(30, 90), lambda w: True, lambda w: name(440 * 2 ** ((w - 69) / 12) / 2) == sounding(w) and written(sounding(w)) == w)
    for v in VARIANTS:
        for n, cs in (("두 음", pairs), ("세 음", trips), ("네 음", quads)) if v == "standard" else (("두 음", pairs),):
            add(f"DBS-R-04 {v} {n}", "줄을 나누어 놓을 수 없다고 한 화음이 모형에서도 안 되는가", cs, lambda c: false(chord_ok(c, v)), lambda c: model_chord(c, v))
    add("DBS-R-04 다섯 음", "네 줄에 다섯 음", itertools.combinations(range(28, 68, 4), 5), lambda c: false(chord_ok(c)), model_chord)
    add("DBS-R-04 배정됨", "줄에 놓을 수 있다고 한 두 음이 모형에서도 놓이는가", pairs, lambda c: True if chord_ok(c) else None, model_chord)
    add("DBS-R-04 같은 줄", "같은 줄만 요구한다고 한 두 음이 모형에서도 함께 안 되는가", pairs, lambda c: False if same_string(c) else None, model_chord)
    add("DBS-R-16", "한 줄에서 미끄러질 수 없다고 한 두 음이 모형에서도 안 되는가", pairs, lambda c: false(not gliss_impossible(*c)), lambda c: model_slide(*c))
    m = calculator()
    add("DBS-R-13 자연", "승인 값이 줄을 나눈 비율의 음과 같은가", m.NATURAL.items(), lambda c: True, lambda c: name(A * c[0]) - name(A) == c[1])
    add("DBS-R-13 인공", "건드린 자리에서 나는 음이 승인 값과 같은가", m.TOUCH.items(), lambda c: True, lambda c: name(A * m.model_partial(c[0])) - name(A) == c[1])
    for v, d in (("solo", SOLO),):
        add("DBS-R-18 독주 조율", "온음 높인 줄에서 안 나는 음이 모형에서도 안 나는가", range(128), lambda n: false(one_string((n,), v)), lambda n: model_line((n,), v))
    # 일부러 틀린 규칙: 모형이 잡아내는지 본다
    fifth = [28, 35, 42, 49]
    add("(틀린 규칙) 바이올린처럼 5도 조율", "잡혀야 한다", pairs, lambda c: false(all(n >= o for n, o in zip(c, fifth))), model_chord)
    add("(틀린 규칙) 익스텐션 음을 표준에서도 난다고 함", "잡혀야 한다", range(128), lambda n: True if n in range(24, 60) else None, lambda n: model_line((n,)))
    add("(틀린 규칙) 가장 낮은 음만 확인", "잡혀야 한다", pairs, lambda c: c[0] >= lo, model_chord)
    add("(틀린 규칙) 적은 음을 그대로 나는 음으로 봄", "잡혀야 한다", range(30, 90), lambda w: True, lambda w: name(440 * 2 ** ((w - 69) / 12) / 2) == w)
    add("(틀린 규칙) 글리산도에 개방현도 됨", "잡혀야 한다", pairs, lambda c: True if one_string(c) else None, lambda c: model_slide(*c))
    return out


def compare() -> dict:
    """파생 구조를 고르면 답이 달라지는 곳."""
    pairs = list(itertools.combinations(range(23, 68), 2))
    base = {c for c in pairs if chord_ok(c)}
    return {v: {"open": o, "lowest": o[0], "notes_added": [n for n in range(20, 68) if one_string((n,), v) and not one_string((n,))], "notes_lost": [n for n in range(20, 68) if one_string((n,)) and not one_string((n,), v)],
                "pairs": len(pairs), "pairs_that_change": len(base ^ {c for c in pairs if chord_ok(c, v)})} for v, o in VARIANTS.items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--search", type=Path)
    ap.add_argument("--chord")
    ap.add_argument("--note", type=int)
    ap.add_argument("--variant", choices=VARIANTS, default="standard")
    a = ap.parse_args()
    if a.chord:
        c = tuple(map(int, a.chord.split(",")))
        print("줄을 나누어 놓을 수 있음(손이 닿는지는 모름)" if chord_ok(c, a.variant) else "줄이 모자라 함께 놓을 수 없음", calculator(a.variant).chord_shapes(c)[:2])
        return 0
    if a.note is not None:
        print({"나는 음": a.note, "적는 음": written(a.note), "나는 구조": [k for k, v in note_needs(a.note).items() if v]})
        return 0
    rules, data = load(DOCS / "composition_rules.json"), load(DOCS / "research.json")
    bad = check_rules(rules, data) + check_extra(rules)
    print("규칙", len(rules["rules"]), {k: sum(r["enforcement"] == k for r in rules["rules"]) for k in LEVELS}, "미확인", len(rules["unconfirmed"]), "문제", len(bad), *bad, sep="\n" if bad else " ")
    if a.search:
        c = checks()
        no = [r["id"] for r in rules["rules"] if not any(k.split()[0] == r["id"] for k in c)]
        a.search.write_text(json.dumps({"schema": "ike.rule_search.v2", "instrument": "double_bass", "rules_rev": rules["rev"], "model": {"length_mm": LENGTHS, "stop_end": STOP_END, "tuning": "A1=55 Hz에서 순정 4도", "status": "가정. 승인된 값이 아니다"},
                                        "checks": c, "variants": compare(), "not_searchable": no, "note": "not_searchable은 셀 수 있는 조건이 없는 규칙이다. 반례가 없다는 뜻이 아니다. '틀린 규칙'은 모형이 잘못을 잡는지 보려고 일부러 넣었다"}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(*[f"{k}: 경우 {v['cases']}, 판단 {v['judged']}, 반례 {found(v)}, 모형 보류 {v['undecided_by_model']}" for k, v in c.items()], *compare().items(), sep="\n")
        bad += [k for k, v in c.items() if bool(found(v)) != k.startswith("(틀린")]
        print("어긋난 검사", [b for b in bad])
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
