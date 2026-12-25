"""팀파니 데이터의 시험(P2-D)."""
import hashlib
import json
import sys
from pathlib import Path

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_gate  # noqa: E402
import ike_release  # noqa: E402
import ike_timpani_rules as T  # noqa: E402
from ike_rules import check_rules  # noqa: E402

load = lambda p: json.loads((IKE / p).read_text(encoding="utf-8"))  # noqa: E731
D, REL, REV, RULES = (load(f"timpani/{f}.json") for f in ("research", "timpani_approved", "review", "composition_rules"))
BY = {c["id"]: c for c in D["claims"]}
OUT = {i for i, c in BY.items() if c["verdict"] in ("approved", "conditional")}


def test_validation_has_no_errors_and_rules_are_never_hard():
    assert not [f for f in load("timpani/validation_result.json")["findings"] if f.get("level") == "error"]
    assert not check_rules(RULES, D)
    rules = RULES["rules"] + RULES["patch_rules"]["rules"]
    assert {r["enforcement"] for r in rules} == {"advisory"}  # 음역과 조율 시간이 보류라 막는 규칙이 없다
    assert all(r["modes"]["free"] for r in rules)


def test_ratio_is_counted_from_verdicts():
    c, v = REV["correction"], REV["comparison"]["claims"]
    bad = [i for i, x in v.items() if x["verdict"] != "agree"]
    assert set(v) == OUT and bad == c["changed_by_verdict"] == ["TMP-I-013", "TMP-I-014"]
    assert c["ratio"] == round(len(bad) / len(v), 3) <= c["limit"] == 0.3


def test_everything_changed_was_read_again():
    r = REV["reread"]
    read = {**r["claims"], **r["rules"], **r["second"]["claims"], **r["second"]["rules"]}
    c = REV["correction"]
    changed = c["reworded_after_review"] + c["evidence_or_value_changed"] + c["patch"]["changed"] + c["rules"]["changed"]
    assert len(changed) == 16 and all(read[i]["verdict"] == "agree" for i in changed)
    assert all(BY[i]["review"]["verdict"] == "agree" and BY[i]["review"]["wording_rev"] == BY[i]["wording_rev"] for i in OUT)


def test_release_comes_from_the_current_claims():
    assert REL["generated_from"]["sha256"] == hashlib.sha256((IKE / "timpani/research.json").read_bytes()).hexdigest()
    assert ike_release.build(D, REL["generated_from"]) == REL
    assert {x["claim_id"] for v in REL["layers"].values() for x in v} == OUT and not REL["layers"].get("patch") and not REL["layers"].get("engine")


def test_one_drum_and_a_set_are_told_apart():
    assert all(c["scope"].startswith(("[한 대]", "[세트]", "[일반]")) for c in BY.values())
    assert BY["TMP-I-006"]["scope"].startswith("[세트]") and BY["TMP-I-007"]["scope"].startswith("[한 대]") and BY["TMP-I-007"]["verdict"] == "held"


def test_voice_state_and_unknown_range():
    g = ike_gate.read(REL)
    v = g["voices"]
    assert (v["texture"], v["texture_claims"], v["max_voices"].get("value")) == ("polyphonic", ["TMP-I-006"], None)
    assert v["patch_limit"]["status"] == "unconfirmed" and v["engine_limit"]["value"] == 256
    assert "range_general_midi" in g["restrictions"] and "transposition_semitones" in g["restrictions"]


def test_percussion_is_only_a_candidate_list():
    p = load("common/percussion.json")
    assert p["status"] == "candidates_only" and len(p["candidates"]) == 7 and not any(x["common"] for x in p["candidates"])
    assert all(i in BY for x in p["candidates"] for i in x["claims"])


def test_calculator_and_search():
    drums = [(41, 48), (45, 52)]
    assert T.assign((41, 52), drums) and not T.assign((41, 42), drums) and not T.assign((41, 45, 50), drums)
    assert load("timpani/rule_search.json") == json.loads(json.dumps(T.run(), ensure_ascii=False))


def test_patch_statements_match_the_measurements():
    p = {c["id"]: c["statement"] for c in load("timpani/patch/patch_claims.json")["claims"]}
    hit, roll = (load(f"timpani/patch/tp_vsco_{n}.json")["tests"]["TP-03"]["level_loss_db"].values() for n in ("hit", "roll"))
    assert f"{min(hit)}~{max(hit)} dB" in p["TMP-E-004"] and min(roll) >= 48 and max(roll) < 49.5
    cases = load("timpani/patch/vsco_hit_export.json")["engines"]["vsco_timpani"]["patches"]["Timpani.sfz"]["cases"].values()
    assert sum(x["exports"] for x in cases) == 178 and not any(x["different_from_truth"] or x["reported_done_but_wrong"] for x in cases)


def test_listening_scores_are_raw_and_do_not_settle_the_pitch():
    r = load("timpani/listening_results.json")
    assert load("timpani/listening_key.json")["status"] == r["status"] == "실시"
    assert [a["raw"] for a in r["answers"].values()] == ["T1: 4", "T2: 3", "T3: 4", "T4: 2", "T5: 3", "T6: 4", "T7: 4", "T8: 3"]
    assert {k: set(a["by_sound"].values()) for k, a in r["answers"].items() if "by_sound" in a} == {"T1": {4}, "T4": {2}, "T5": {3}}  # 소리마다 같다고 답함
    assert "답 없음" in r["answers"]["T2"]["limits"]
    assert load("timpani/patch/tp_vsco_hit.json")["tests"]["TP-01"]["result"] == "FAIL"  # 청취가 측정을 덮지 않는다
