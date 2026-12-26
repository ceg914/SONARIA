"""바이올린 데이터와 규칙의 시험.

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_violin.py
"""
import copy
import json
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_validate  # noqa: E402
import ike_violin_rules as R  # noqa: E402
from ike_rules import check_rules, found  # noqa: E402

load = lambda n: json.loads((IKE / n).read_text(encoding="utf-8"))  # noqa: E731
DATA, RULES, COMMON = load("violin/research.json"), load("violin/composition_rules.json"), load("common/bowed_strings.json")
C = {c["id"]: c for c in DATA["claims"]}
TOPICS = {  # 사용자가 적은 22항목 → 다루는 필드 머리말이나 연주법 이름
    "악기 구조": "structure", "개방현과 조율": "open_strings", "음역": "range_general_midi", "권장 음역": "range_recommended_midi", "현별 음색": "timbre.g_string", "운지": "physical_limits.hand_span",
    "포지션": "physical_limits.shift", "현 이동": "physical_limits.slur_across", "다이내믹": "dynamics", "비브라토": "vibrato", "레가토": "legato", "데타셰": "detache", "마르텔레": "martele",
    "스타카토": "staccato", "스피카토": "spiccato", "피치카토": "pizzicato", "트레몰로": "bowed_tremolo", "하모닉스": "natural_harmonic", "글리산도": "glissando", "포르타멘토": "portamento",
    "더블 스톱": "polyphony", "트리플 스톱": "triple_stop", "쿼드러플 스톱": "quadruple_stop", "활 방향": "techniques.bow_direction", "활 길이": "physical_limits.bow_seconds", "난이도": "physical_limits.high_position",
    "표현": "expression", "독주·합주": "section_use"}


@pytest.mark.parametrize("topic", TOPICS)
def test_every_requested_topic_has_a_claim_or_a_hold(topic):
    assert any(c["profile_field"].startswith(TOPICS[topic]) or c.get("technique") == TOPICS[topic] for c in DATA["claims"])


def test_limits_never_rest_on_family_material():
    for c in DATA["claims"]:
        if c["nature"] == "limit" and c["verdict"] == "approved":
            assert not any("family_scope" in e for e in c["evidence"] if e["supports"] == "yes"), c["id"]


def test_family_evidence_matches_the_search_log():
    """악기군 자료를 쓴 근거마다 예외를 찾은 검색 기록이 있고, 적은 문장 수가 기록과 같다."""
    log = load("violin/counter_search_log.json")["exceptions"]
    stem = {s["source_id"]: s["cache_stem"] for s in DATA["sources"]}
    seen = 0
    for c in DATA["claims"]:
        for e in c["evidence"]:
            if "family_scope" in e:
                x = log[stem[e["source_id"]]]
                assert f"결과: {len(x['hits'])}문장" in e["family_scope"]["exceptions"] and x["conclusion"] in e["family_scope"]["exceptions"], c["id"]
                seen += 1
    assert seen


def test_rules_stay_within_claims_and_modes():
    assert R.check_extra(RULES) == []
    assert check_rules(RULES, DATA) == []


@pytest.mark.parametrize("notes,fits", [((55, 60), False), ((55, 62), True), ((61, 62), True), ((55, 57, 76), False), ((55, 62, 69, 76), True), ((55, 64, 72, 79), True), ((60, 64, 67), False), ((62, 62), False),
                                        ((55, 62, 69, 76, 83), False), ((54, 62), False)])
def test_chords_checked_by_hand(notes, fits):
    assert R.chord_fits(notes) is fits
    if not fits and len(set(notes)) == len(notes):
        assert R.model_chord(notes) is False


def test_model_can_say_it_does_not_know():
    """손 폭 가정에 따라 갈리는 겹음은 보류한다. 넓은 겹음을 불가능하다고 하지 않는다."""
    assert R.model_chord((57, 73)) is None and R.comfortable((57, 73)) is None
    assert any(R.model_chord(p) is None for p in ((56, 73), (56, 75), (57, 76)))


def test_a_wrong_rule_is_caught():
    pairs = [(a, b) for a in range(55, 90) for b in range(a + 1, 95)]
    assert found(R.search(pairs, lambda c: c[1] - c[0] <= 12, R.model_chord)) > 0
    assert found(R.search(pairs, lambda c: False if not R.chord_fits(c) else None, R.model_chord)) == 0


def test_harmonics():
    assert R.natural_harmonics(74) == [(1, 2), (0, 3)][::-1] or set(R.natural_harmonics(74)) == {(0, 3), (1, 2)}
    assert {"string": 0, "stopped": 57, "touched": 62} in R.artificial_harmonics(81)
    assert all(h["stopped"] > R.OPEN[h["string"]] for m in range(60, 110) for h in R.artificial_harmonics(m))
    assert [R.model_partial(t) for t in (12, 7, 5, 4)] == [2, 3, 4, 5]


def test_plan_plays_every_note_and_uses_g_string_below_d4():
    line = [55, 57, 59, 60, 62, 64, 76, 88]
    p = R.plan(line)
    assert [R.OPEN[x["string"]] + x["above_open"] for x in p] == line and all(x["string"] == 0 for x in p[:4])
    assert R.plan([54]) is None


def test_stored_search_has_no_counterexample():
    s = load("violin/rule_search.json")
    assert s["rules_rev"] == RULES["rev"]
    for k, v in s["checks"].items():
        assert v["judged"] and (found(v) > 0) == ("버린" in k), k


def test_bowed_candidates_never_cover_the_double_bass():
    """더블베이스를 조사하기 전(P2-F 전)의 보관본으로 본다. 지금 파일의 판정은 test_ike_double_bass.py가 본다."""
    COMMON = json.loads((IKE / "archive/bowed_strings_before_p2f.json").read_text(encoding="utf-8"))
    for x in COMMON["candidates"]:
        ids = x["confirmed_on"]["violin"].split(", ")
        assert "double_bass" not in x["confirmed_on"] and x["status"]["double_bass"] == "unverified", x["id"]
        fell = [i for i in ids if C[i]["verdict"] == "held"]  # P2-F.1에서 보류로 내린 주장 하나
        assert fell == (["VLN-I-051"] if x["id"] == "BOW-09" else []), x["id"]
        assert all(C[i]["verdict"] in ("approved", "conditional") for i in ids if i not in fell), x["id"]
    assert all(C[i]["verdict"] == "held" for i in COMMON["held_on_violin"])
    assert COMMON["status"] == "partially_confirmed"  # P2-B에서 비올라·첼로의 판정이 더해짐(test_ike_bowed.py)


def test_low_octave_reading_is_caught():
    """Stevens의 G2(가운데 도 = C3)를 그대로 읽어 한 옥타브 낮게 넣으면 잡힌다."""
    d = copy.deepcopy(DATA)
    next(c for c in d["claims"] if c["id"] == "VLN-I-005")["approved_value"] = {"midi": 43, "note": "G2"}
    assert any(x["code"] == "V01" and x["claim"] == "VLN-I-005" for x in ike_validate.manual_items(d))


def test_listening_is_not_recorded_as_done():
    assert load("violin/listening_key.json")
    assert not any(c["profile_field"].startswith("listening") for c in DATA["claims"])
