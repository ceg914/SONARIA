#!/usr/bin/env python3
"""하프 규칙의 반례 탐색(IKE P1.5 관문 G4). 규칙 1판(비교 검토 전)과 3판의 문장을 그대로 판단 함수로 옮기고, 악기 모형과 모든 경우에 견준다.

  python docs/ike/tools/ike_harp_search.py --out docs/ike/harp/rule_search.json

악기 모형은 계산기(ike_harp_rules.assign)를 쓰지 않고 따로 만든다: 페달 배치 2187가지마다 47줄이 내는 음을 적어 놓고, 어느 배치에서 그 음들이 모두 나는지 본다.
한계: 1판의 문장을 함수로 옮긴 것은 어떤 반례가 있었는지 알고 난 뒤다. 탐색기는 경우를 빠짐없이 셀 뿐, 문장을 잘못 옮기면 못 잡는다. 문장에 없는 조건을 떠올리는 일은 여전히 검토가 한다.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ike_harp_rules as H  # noqa: E402
from ike_rules import found, search  # noqa: E402

STRINGS = [(H.LETTERS[s % 7], 12 * (s // 7 + 1) + H.NATURAL[H.LETTERS[s % 7]]) for s in range(H.LOWEST, H.HIGHEST + 1)]  # (글자, 제자리 음)
SETTINGS = np.array(list(itertools.product((-1, 0, 1), repeat=7)))  # 도레미파솔라시 페달
END = [i for i in range(47) if i + H.LOWEST in H.NO_PEDAL]


def pitches(ends_follow_pedal: bool) -> np.ndarray:
    """[배치, 줄] → 음. 실제로는 양 끝 세 줄이 페달과 이어져 있지 않다."""
    p = np.array([n for _, n in STRINGS]) + SETTINGS[:, [H.LETTERS.index(x) for x, _ in STRINGS]]
    if not ends_follow_pedal:
        p[:, END] = [STRINGS[i][1] for i in END]
    return p


REAL, LITERAL = pitches(False), pitches(True)


def has(table: np.ndarray) -> np.ndarray:
    """[음, 배치] → 그 음을 내는 줄이 있는가."""
    return np.stack([(table == m).any(axis=1) for m in range(128)])


HAS, HAS_LITERAL = has(REAL), has(LITERAL)
playable = lambda ns: bool(HAS[list(ns)].all(axis=0).any())  # noqa: E731


@lru_cache(None)
def layouts(ns: tuple) -> set:
    """그 음들이 모두 나는 배치마다, 음을 내는 줄 번호의 묶음."""
    return {tuple(int(np.nonzero(REAL[i] == n)[0][0]) for n in ns) if all((REAL[i] == n).sum() == 1 for n in ns) else t
            for i in np.nonzero(HAS[list(ns)].all(axis=0))[0] for t in itertools.product(*(map(int, np.nonzero(REAL[i] == n)[0]) for n in ns))}


def splits(strings):
    s = sorted(strings)
    return ((s[:i], s[i:]) for i in range(len(s) + 1))


G2 = H.G2_STRING - H.LOWEST
fits = lambda h, span: len(h) <= 4 and (not h or h[-1] - h[0] <= span)  # noqa: E731


def reach(ns, span: int, right_low: int) -> bool:
    return any(fits(a, span) and fits(b, span) and (not b or b[0] >= right_low) for t in layouts(tuple(ns)) for a, b in splits(t))


def small_sets():
    """두 음 전부, 폭 14반음 안의 세 음 전부, 맨 위·맨 아래 줄의 음이 든 세 음."""
    yield from itertools.combinations(range(23, 105), 2)
    for a in range(23, 105):
        yield from ((a, b, c) for b, c in itertools.combinations(range(a + 1, min(a + 15, 105)), 2))
    yield from ((a, b, 103) for a, b in itertools.combinations(range(60, 88), 2))


def chords(seed=5, n=4000):
    """낮은 네 옥타브에 자주 걸리는 2~8음 묶음(고정된 난수)과, 24~48번의 세 음 전부."""
    yield from (c for c in itertools.combinations(range(24, 49), 3) if playable(c))
    rng = np.random.default_rng(seed)
    for _ in range(n):
        lo = int(rng.integers(24, 60))
        c = tuple(sorted({int(x) for x in rng.integers(lo, min(lo + int(rng.integers(12, 44)), 103), int(rng.integers(2, 9)))}))
        if playable(c):
            yield c


def low_sets():
    for k in (2, 3, 4, 5):
        yield from (c for c in itertools.combinations(range(24, 44), k) if playable(c))


def runs():
    """(음 이름 묶음, 첫 줄, 줄 수). 화음·음계 13가지 × 12조, 모든 시작 줄, 2~9줄."""
    sets = sorted({tuple(sorted({(r + i) % 12 for i in v})) for v in H.CHORDS.values() for r in range(12)})
    yield from ((s, a, n) for s in sets for a in range(0, 47, 1) for n in (2, 3, 5, 6, 7, 9) if a + n <= 47)


@lru_cache(None)
def inside(s: tuple) -> np.ndarray:
    """[배치, 줄] → 그 줄의 음이 묶음 안인가. 앞에서부터 이어진 줄을 빨리 보려고 누적한다."""
    return np.concatenate([np.zeros((len(SETTINGS), 1), int), np.cumsum(np.isin(REAL % 12, s), axis=1)], axis=1)


gliss_truth = lambda c: bool((inside(c[0])[:, c[1] + c[2]] - inside(c[0])[:, c[1]] == c[2]).any())  # noqa: E731
only = lru_cache(None)(lambda s, letters: bool(H.gliss_settings(set(s), must=set(), letters=letters)))
free = lambda c: "".join(sorted({STRINGS[i][0] for i in range(c[1], c[1] + c[2]) if i not in END}))  # noqa: E731
ends_ok = lambda c: all(STRINGS[i][1] % 12 in c[0] for i in range(c[1], c[1] + c[2]) if i in END)  # noqa: E731
grip = lru_cache(None)(lambda c: (H.assign(c) or [{"grip": "impossible"}])[0]["grip"])

NOTES = "음 묶음(MIDI)"
CHECKS = {
    # 규칙: (무엇을 견주나, 경우, {판: 문장을 옮긴 판단}, 근거에서 만든 판단)
    "HRP-R-01": ("조율을 바꾸지 않고 나는 음인가", lambda: range(23, 105), {1: lambda m: 24 <= m <= 103 and m not in (23, 25, 102, 104), 3: lambda m: 24 <= m <= 103 and m not in (23, 25, 104)}, lambda m: playable([m])),
    "HRP-R-04": ("한 순간에 함께 뜯을 수 있는가", small_sets, {1: lambda c: bool(HAS_LITERAL[list(c)].all(axis=0).any()), 3: lambda c: bool(H.assign(c))}, playable),
    "HRP-R-04 note": ("안 되는 세 음은 솔·솔♯·라뿐인가", small_sets, {1: lambda c: not {7, 8, 9} <= {x % 12 for x in c}, 3: lambda c: not {7, 8, 9} <= {x % 12 for x in c} if c[0] >= 28 and c[-1] <= 101 else None}, playable),
    # 자료 하나라도 된다고 하면(11도) 막지 않는다. 10도 안이라도 오른손이 G2 줄 아래면 쉽다고 하지 않는다
    "HRP-R-05": ("막거나 줄이라고 권해야 하는가(True = 그대로 둬도 된다)", chords, {1: lambda c: any(fits(a, 9) and fits(b, 9) for t in layouts(c) for a, b in splits(t)), 3: lambda c: grip(c) in ("easy", "eleventh")}, lambda c: reach(c, 10, G2)),
    "HRP-R-06": ("낮은 음 묶음을 왼손이 10도 안에서 맡을 수 있는가(True = 알리지 않는다)", low_sets, {1: lambda c: sum(x < 43 for x in c) < 5, 3: lambda c: grip(c) == "easy"}, lambda c: reach(c, 9, G2)),
    "HRP-R-09": ("요청한 음 이름만으로 그 줄들을 훑을 수 있는가", runs, {1: lambda c: only(c[0], H.LETTERS), 3: lambda c: ends_ok(c) and only(c[0], free(c))}, gliss_truth)}


def one(rid: str, part: int = 0, parts: int = 1) -> dict:
    what, cases, says, truth = CHECKS[rid]
    cs = list(cases())[part::parts]
    t = {c: truth(c) for c in cs}
    return {"question": what} | {f"rev{v}": search(cs, f, t.__getitem__) for v, f in says.items()}


def merge(xs: list[dict]) -> dict:
    out = xs[0]
    for x in xs[1:]:
        for v in ("rev1", "rev3"):
            for k in ("cases", "judged", "blocks_possible", "passes_impossible"):
                out[v][k] += x[v][k]
            for k, e in x[v]["examples"].items():
                out[v]["examples"][k] = sorted(out[v]["examples"][k] + e, key=str)[:5]
    return out


def run() -> dict:
    parts = {k: 4 if k in ("HRP-R-05", "HRP-R-06") else 1 for k in CHECKS}
    with ProcessPoolExecutor(4) as ex:
        jobs = {k: [ex.submit(one, k, i, n) for i in range(n)] for k, n in sorted(parts.items(), key=lambda x: -x[1])}
        return {k: merge([j.result() for j in jobs[k]]) for k in CHECKS}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    r = run()
    if a.out:
        a.out.write_text(json.dumps({"schema": "ike.rule_search.v1", "instrument": "harp", "rules_rev1": "6732404", "rules_rev3": "docs/ike/harp/composition_rules.json", "checks": r}, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, x in r.items():
        print(k, x["rev1"]["cases"], "1판 반례", found(x["rev1"]), x["rev1"]["examples"], "3판 반례", found(x["rev3"]), x["rev3"]["examples"])


if __name__ == "__main__":
    sys.exit(main())
