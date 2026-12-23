"""규칙 반례 탐색기의 시험(IKE P1.5 관문 G4).

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_rules.py
"""
import json
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_harp_rules as H  # noqa: E402
import ike_harp_search as S  # noqa: E402
from ike_rules import found, search  # noqa: E402


@pytest.fixture(scope="module")
def result():
    return S.run()


def test_search_counts_both_directions():
    r = search(range(6), lambda n: n < 3, lambda n: None if n == 0 else n % 2 == 0)
    assert (r["cases"], r["judged"], r["blocks_possible"], r["passes_impossible"]) == (6, 5, 1, 1)
    assert r["examples"] == {"blocks_possible": [4], "passes_impossible": [1]}


@pytest.mark.parametrize("rule", ("HRP-R-04", "HRP-R-05", "HRP-R-06", "HRP-R-09"))
def test_gate_g4(result, rule):
    assert found(result[rule]["rev1"]) > 0 and found(result[rule]["rev3"]) == 0


def test_other_checks_and_saved_file(result):
    assert all(found(x["rev3"]) == 0 and x["rev3"]["judged"] > 0 for x in result.values())
    assert json.loads((IKE / "harp" / "rule_search.json").read_text(encoding="utf-8"))["checks"] == json.loads(json.dumps(result))


def test_reviewers_counterexamples_are_among_them():
    """P1 비교 검토가 사람처럼 찾은 반례. 탐색기가 같은 것을 센다."""
    said = lambda rule, c: S.CHECKS[rule][2][1](c)  # noqa: E731
    true = lambda rule, c: S.CHECKS[rule][3](c)  # noqa: E731
    for rule, case in (("HRP-R-01", 102), ("HRP-R-04 note", (68, 69, 103)), ("HRP-R-04 note", (23, 24)), ("HRP-R-06", (24, 40, 41)), ("HRP-R-06", (36, 38, 40, 41, 42))):
        assert said(rule, case) != true(rule, case), (rule, case)
    gliss = ((1, 5, 8), 0 + 21, 6)  # C#장3화음 음만으로 C4~A4 여섯 줄
    assert S.STRINGS[21][0] == "C" and S.CHECKS["HRP-R-09"][3](gliss) and not S.CHECKS["HRP-R-09"][2][1](gliss)


def test_model_agrees_with_calculator():
    """악기 모형과 계산기는 따로 만들었다. 두 음 묶음에서 답이 같아야 한다."""
    assert all(S.playable((a, b)) == bool(H.assign([a, b])) for a in range(23, 105) for b in range(a + 1, 105))
