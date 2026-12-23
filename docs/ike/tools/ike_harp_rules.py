#!/usr/bin/env python3
"""하프 작곡 규칙의 참조 계산기. 제품에 넣지 않는다(docs/ike/harp/composition_rules.json의 검사와 예시 계산용).

  python docs/ike/tools/ike_harp_rules.py                     # 규칙의 강제 수준이 근거 주장의 판정과 맞는지 검사
  python docs/ike/tools/ike_harp_rules.py --notes 48,52,55,60  # 함께 낼 음을 줄과 페달에 배정(안 되면 양 끝 줄의 조율을 바꾼 배정)
  python docs/ike/tools/ike_harp_rules.py --gliss 0,2,4,7,9    # 음 이름(0=도)만 나는 글리산도의 페달 배치
  python docs/ike/tools/ike_harp_rules.py --derive             # 규칙 파일의 derivations를 다시 계산

페달 한 개는 같은 글자의 모든 옥타브를 한꺼번에 올림표·제자리·내림표로 바꾼다는 구조(research.json의 근거 주장)에서 끌어낸 계산이다.
음마다 쓸 수 있는 줄은 하나 또는 둘이다(예: 도# = C# 줄 또는 Db 줄).
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
LETTERS = "CDEFGAB"
NATURAL = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
ACC = {-1: "b", 0: "", 1: "#"}
FOOT = {**dict.fromkeys("DCB", "left"), **dict.fromkeys("EFGA", "right")}
LOWEST, HIGHEST = 0 + 7 * 1, 4 + 7 * 7  # 줄 번호 = 글자 순서 + 7*옥타브. C1과 G7
NO_PEDAL = {LOWEST, LOWEST + 1, HIGHEST}  # 가장 낮은 C·D와 가장 높은 G는 연주 전에 따로 맞춘다
G2_STRING = 4 + 7 * 2  # 오른손이 닿는 가장 낮은 줄. 건반이 아니라 줄로 따진다(G♭2도 이 줄이다)


def strings_for(midi: int) -> list[tuple[int, str, int]]:
    """이 음을 낼 수 있는 (줄 번호, 글자, 페달 위치)."""
    out = []
    for i, letter in enumerate(LETTERS):
        for pos in (-1, 0, 1):
            octave, rest = divmod(midi - NATURAL[letter] - pos, 12)
            if rest == 0 and LOWEST <= i + 7 * (octave - 1) <= HIGHEST:
                out.append((i + 7 * (octave - 1), letter, pos))
    return sorted(out)


def split(strings: list[int], span: int, right_low: int, per_hand: int = 4) -> tuple[list[int], list[int]] | None:
    """낮은 쪽은 왼손, 높은 쪽은 오른손으로 나눈다. span: 한 손의 양 끝 줄 번호 차(10도 = 9). 나눌 수 없으면 None. 손을 엇갈리는 배치는 보지 않는다."""
    s = sorted(strings)
    fits = lambda h: len(h) <= per_hand and (not h or h[-1] - h[0] <= span)  # noqa: E731
    return next(((s[:i], s[i:]) for i in range(len(s) + 1) if fits(s[:i]) and fits(s[i:]) and (i == len(s) or s[i] >= right_low)), None)


GRIPS = (("easy", 9, G2_STRING), ("eleventh", 10, G2_STRING), ("right_hand_low", 10, LOWEST))


def hands(strings: list[int]) -> tuple[str, tuple[list[int], list[int]] | None]:
    """(잡기, 나눔). easy: 양손 10도 안이고 오른손은 G2 줄 이상. eleventh: 11도가 필요함(자료가 갈림).
    right_hand_low: 오른손이 G2 줄 아래로 가야 함. none: 어떻게 나눠도 안 됨."""
    return next(((name, h) for name, span, low in GRIPS if (h := split(strings, span, low))), ("none", None))


def assign(midis, pedals: dict[str, int] | None = None, tuned: dict[int, int] | None = None, retune: bool = False) -> list[dict]:
    """함께 낼 음을 서로 다른 줄에 배정한 모든 방법. 잡기 쉽고 변화표가 적은 것부터.
    pedals: 이미 정해진 페달. tuned: 페달이 없는 세 줄의 조율(기본은 제자리). retune: 그 세 줄을 연주 전에 다르게 맞추는 것까지 허용."""
    tuned = {**dict.fromkeys(NO_PEDAL, 0), **(tuned or {})}
    order = [g[0] for g in GRIPS] + ["none"]
    out = []
    for combo in itertools.product(*(strings_for(m) for m in sorted(set(midis)))):
        need, ok, changed = dict(pedals or {}), len({s for s, _, _ in combo}) == len(combo), {}
        for s, letter, pos in combo:
            if s in NO_PEDAL:
                if tuned[s] != pos:
                    changed[f"{letter}{s // 7}"] = letter + ACC[pos]
                    ok = ok and retune
            elif need.setdefault(letter, pos) != pos:
                ok = False
        if ok:
            grip, h = hands([s for s, _, _ in combo])
            out.append({"strings": [s for s, _, _ in combo], "spelling": [letter + ACC[p] for _, letter, p in combo], "pedals": need, "retune": changed, "grip": grip, "hands": h})
    return sorted(out, key=lambda x: (len(x["retune"]), order.index(x["grip"]), sum(map(len, x["spelling"]))))


def gliss_settings(allowed: set[int], must: set[int] | None = None, letters: str = LETTERS) -> list[dict[str, int]]:
    """줄을 건너뛸 수 없으므로 지나는 글자가 모두 allowed(0=도) 안의 음이어야 한다. must(없으면 allowed 전부)는 빠짐없이 나와야 한다.
    letters: 지나는 줄의 글자. 일곱 줄 이상을 훑으면 일곱 글자 전부다. 페달이 없는 세 줄은 따지지 않는다."""
    opts = [[(x, p) for p in (-1, 0, 1) if (NATURAL[x] + p) % 12 in allowed] for x in letters]
    return [dict(c) for c in itertools.product(*opts) if {(NATURAL[x] + p) % 12 for x, p in c} >= (allowed if must is None else must)]


def pedal_moves(a: dict[str, int], b: dict[str, int]) -> dict:
    """두 배치 사이에 움직일 페달. b에 없는 글자는 그대로 둔다."""
    moved = [x for x in b if a.get(x) != b[x]]
    return {"count": len(moved), "left": [x for x in moved if FOOT[x] == "left"], "right": [x for x in moved if FOOT[x] == "right"]}


CHORDS = {"장3화음": (0, 4, 7), "단3화음": (0, 3, 7), "증3화음": (0, 4, 8), "감3화음": (0, 3, 6), "딸림7화음": (0, 4, 7, 10), "장7화음": (0, 4, 7, 11), "단7화음(=장6화음)": (0, 3, 7, 10),
          "반감7화음(=단6화음)": (0, 3, 6, 10), "감7화음": (0, 3, 6, 9), "딸림9화음": (0, 2, 4, 7, 10), "5음 음계": (0, 2, 4, 7, 9), "온음 음계": (0, 2, 4, 6, 8, 10), "장음계": (0, 2, 4, 5, 7, 9, 11)}


def derive() -> dict:
    """페달 배치 2187가지를 모두 세어 얻는 표. 옥타브를 접은 음 이름으로 세므로 손의 폭과 양 끝 줄은 따지지 않는다."""
    sets = {frozenset((NATURAL[x] + p) % 12 for x, p in zip(LETTERS, c, strict=True)) for c in itertools.product((-1, 0, 1), repeat=7)}
    # 어떤 음 이름 묶음을 한 배치로 낼 수 있는가: 그 묶음을 품는 배치가 하나라도 있으면 된다
    ok = {n: sum(any(set(c) <= s for s in sets) for c in itertools.combinations(range(12), n)) for n in range(1, 9)}
    total = {n: sum(1 for _ in itertools.combinations(range(12), n)) for n in range(1, 9)}
    return {"pedal_settings": 3 ** 7, "distinct_pitch_class_sets": len(sets), "playable_pitch_class_sets": {str(n): [ok[n], total[n]] for n in ok},
            "impossible_three_notes": [list(c) for c in itertools.combinations(range(12), 3) if not any(set(c) <= s for s in sets)],
            "glissando_roots": {k: [r for r in range(12) if gliss_settings({(r + i) % 12 for i in v})] for k, v in CHORDS.items()},
            "longest_run_by_root": {k: [longest_run({(r + i) % 12 for i in v}) for r in range(12)] for k, v in list(CHORDS.items())[:4]}}


def longest_run(allowed: set[int]) -> int:
    """allowed의 음만으로 이어서 훑을 수 있는 줄의 수. 7이면 길이에 제한이 없다."""
    ok = [any((NATURAL[x] + p) % 12 in allowed for p in (-1, 0, 1)) for x in LETTERS]
    return 7 if all(ok) else max(next((n for n in range(7) if not ok[(i + n) % 7]), 7) for i in range(7))


LEVELS = ("hard", "conditional", "advisory", "none")


def level_allowed(rule: dict, claims: dict) -> str:
    """근거 주장으로 허용되는 가장 센 강제 수준(시험 계획 5장)."""
    cs = [claims[i] for i in rule["claims"]]
    lit = [c for c in cs if c["layer"] in ("physical", "performance")]
    if not cs:
        return "none"
    reviewed = all(c["review"]["state"] in ("reviewed", "script_read") and c["review"]["wording_rev"] == c["wording_rev"] for c in cs)
    if not lit or rule.get("musical") or not reviewed or any(c["verdict"] not in ("approved", "conditional") for c in cs):
        return "advisory"
    return "hard" if all(c["verdict"] == "approved" for c in cs) else "conditional"


def check_rules(rules: dict, data: dict) -> list[str]:
    claims, bad, seen = {c["id"]: c for c in data["claims"]}, [], set()
    for r in rules["rules"]:
        if r["id"] in seen:
            bad.append(f"{r['id']}: ID 중복")
        seen.add(r["id"])
        lost = [i for i in r["claims"] if i not in claims]
        if lost:
            bad.append(f"{r['id']}: 없는 주장 {lost}")
            continue
        top = level_allowed(r, claims)
        if LEVELS.index(r["enforcement"]) < LEVELS.index(top):
            bad.append(f"{r['id']}: {r['enforcement']}은 근거보다 세다(허용 {top})")
        layers = sorted({claims[i]["layer"] for i in r["claims"]})
        if sorted(r["layers"]) != layers:
            bad.append(f"{r['id']}: 계층 {r['layers']}가 근거의 계층 {layers}와 다르다")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", type=Path, default=HERE / "harp" / "composition_rules.json")
    ap.add_argument("--claims", type=Path, default=HERE / "harp" / "research.json")
    ap.add_argument("--notes")
    ap.add_argument("--gliss")
    ap.add_argument("--derive", action="store_true")
    a = ap.parse_args()
    if a.notes:
        ns = [int(n) for n in a.notes.split(",")]
        for x in (assign(ns) or assign(ns, retune=True))[:8]:
            print(json.dumps(x, ensure_ascii=False))
        return 0
    if a.derive:
        print(json.dumps(derive(), ensure_ascii=False, indent=1))
        return 0
    if a.gliss:
        for x in gliss_settings({int(n) for n in a.gliss.split(",")}):
            print(" ".join(k + ACC[v] for k, v in x.items()))
        return 0
    bad = check_rules(*(json.loads(p.read_text(encoding="utf-8")) for p in (a.rules, a.claims)))
    print("\n".join(bad) or "규칙의 강제 수준이 근거와 맞는다")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
