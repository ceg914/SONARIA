"""하프 작곡 규칙 계산기의 시험. 답은 문헌이 말하는 사례와 손으로 센 값이다.

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_harp_rules.py
"""
import json
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_harp_rules as H  # noqa: E402


def test_enharmonic_strings():
    """레·솔·라만 한 가지로 적을 수 있고 나머지는 두 줄에서 난다(TOR, Prout가 같은 말을 한다)."""
    assert [len(H.strings_for(60 + i)) for i in range(12)] == [2, 2, 1, 2, 2, 2, 2, 1, 2, 1, 2, 2]
    assert [(x, p) for _, x, p in H.strings_for(60)] == [("B", 1), ("C", 0)]  # B#3은 C4보다 낮은 줄
    assert H.strings_for(23)[0][1:] == ("C", -1) and H.strings_for(22) == [] and H.strings_for(104) == [(H.HIGHEST, "G", 1)] and H.strings_for(105) == []


def test_impossible_simultaneous_notes():
    assert H.assign([60, 64, 67])  # 도미솔
    assert [x["spelling"] for x in H.assign([61, 62])] == [["C#", "D"]]  # Db와 D는 같은 줄이라 함께 낼 수 없다
    # 반음 셋이 이어지면(도#·레·레#) C#, D, Eb로 된다. 솔#·라·라#도 G#, A, Bb
    assert H.assign([61, 62, 63]) and H.assign([68, 69, 70])
    # 네 음이 이어진 반음(솔·솔#·라·라#): G는 솔, A는 라에 묶여 솔#을 낼 줄이 없다
    assert not H.assign([67, 68, 69, 70])
    # 한 페달은 모든 옥타브를 함께 바꾼다: 아래 레와 위 레#(=미b)은 되고, 솔·라·솔#은 옥타브가 달라도 안 된다
    assert H.assign([50, 75]) and not H.assign([43, 57, 80])
    assert not H.assign(range(60, 72))


def test_strings_without_pedals():
    assert H.assign([24]) and H.assign([25]) == []  # C1·D1 줄을 제자리로 맞췄으면 C#1은 안 난다
    assert H.assign([25], fixed={H.LOWEST: 1}) and H.assign([24], fixed={H.LOWEST: 1}) == []
    assert H.assign([24, 61])[0]["pedals"]["C"] == 1  # C 페달을 올려도 C1은 그대로다


def test_glissando_sets():
    assert {"C": 0, "D": 0, "E": 0, "F": 0, "G": 0, "A": 0, "B": 0} in H.gliss_settings({0, 2, 4, 5, 7, 9, 11})
    dim7 = H.gliss_settings({0, 3, 6, 9})  # 감7화음: C D# Eb F# Gb A B#
    assert {"C": 0, "D": 1, "E": -1, "F": 1, "G": -1, "A": 0, "B": 1} in dim7
    assert not H.gliss_settings({0, 4, 7})  # 장3화음만 나는 글리산도는 없다: D 줄이 낼 음이 없다
    assert H.gliss_settings({0, 2, 4, 7, 9})  # 5음 음계: E# 대신 Fb=미, B#=도
    assert len(H.gliss_settings(set(range(12)), must=set())) == 3 ** 7


def test_derived_tables_match_literature():
    """Hugill(harp_glissandos)이 적은 '글리산도로 되는 딸림7화음'은 Gb7 Ab7 B7 Db7 E7 다섯 개뿐이다. 계산이 같은 답을 내야 한다."""
    d = H.derive()
    assert d["glissando_roots"]["딸림7화음"] == [1, 4, 6, 8, 11]
    # 같은 쪽의 예: Db7 = Db Cb B E# F G# Ab
    ex = {"D": -1, "C": -1, "B": 0, "E": 1, "F": 0, "G": 1, "A": -1}
    assert ex in H.gliss_settings({1, 5, 8, 11})
    assert d["impossible_three_notes"] == [[7, 8, 9]] and d["playable_pitch_class_sets"]["8"][0] == 0


def test_hands_and_pedal_moves():
    s = lambda ms: H.assign(ms)[0]["hands"]  # noqa: E731
    assert [len(h) for h in s([36, 43, 48, 52, 60, 64, 67, 72])] == [4, 4]
    assert s([36, 43, 48, 52, 55, 60, 64, 67, 72]) is None  # 아홉 음
    assert s([36, 60, 84]) is None  # 세 옥타브씩 떨어진 세 음은 두 손으로 못 잡는다
    m = H.pedal_moves(dict.fromkeys("CDEFGAB", 0), {"F": 1, "C": 1, "B": 0})
    assert m == {"count": 2, "left": ["C"], "right": ["F"]}


def claim(i, layer, verdict, state="reviewed", rev=1):
    return {"id": i, "layer": layer, "verdict": verdict, "wording_rev": 1, "review": {"state": state, "wording_rev": rev}}


@pytest.mark.parametrize("claims,level,musical,ok", [
    ([claim("A", "physical", "approved")], "hard", False, True),
    ([claim("A", "physical", "approved"), claim("B", "physical", "conditional")], "hard", False, False),
    ([claim("A", "physical", "approved"), claim("B", "physical", "conditional")], "conditional", False, True),
    ([claim("A", "physical", "held", "reviewed")], "conditional", False, False),
    ([claim("A", "patch", "approved", "script_read")], "conditional", False, False),
    ([claim("A", "physical", "approved", rev=0)], "hard", False, False),
    ([claim("A", "performance", "approved")], "conditional", True, False),
    ([], "advisory", False, False)])
def test_enforcement_never_exceeds_evidence(claims, level, musical, ok):
    r = {"id": "R", "claims": [c["id"] for c in claims], "enforcement": level, "layers": sorted({c["layer"] for c in claims}), "musical": musical}
    assert (H.check_rules({"rules": [r]}, {"claims": claims}) == []) is ok


@pytest.mark.skipif(not (IKE / "harp" / "composition_rules.json").is_file(), reason="규칙 파일이 아직 없음")
def test_real_rules():
    load = lambda n: json.loads((IKE / "harp" / n).read_text(encoding="utf-8"))  # noqa: E731
    rules = load("composition_rules.json")
    assert H.check_rules(rules, load("research.json")) == []
    assert {k: rules["derivations"][k] for k in H.derive()} == H.derive()
    assert all(callable(getattr(H, r["calculator"])) for r in rules["rules"] if "calculator" in r)
