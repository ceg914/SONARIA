"""피아노 공통·그랜드·업라이트 데이터의 시험(P2-C)."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_piano_rules as P  # noqa: E402
from ike_rules import check_rules  # noqa: E402

load = lambda p: json.loads((IKE / p).read_text(encoding="utf-8"))  # noqa: E731
CODE = {"piano": "PNO", "grand_piano": "GPN", "upright_piano": "UPN"}
DATA = {i: load(f"{i}/research.json") for i in CODE}
COMMON = load("common/piano.json")
SUPPORT = {p["id"]: p for p in load("piano/patch_support.json")["patches"]}


@pytest.mark.parametrize("inst", CODE)
def test_ids_validation_and_rules(inst):
    assert all(c["id"].startswith(CODE[inst]) for c in DATA[inst]["claims"])
    assert not [f for f in load(f"{inst}/validation_result.json")["findings"] if f["level"] == "error"]
    r = load(f"{inst}/composition_rules.json")
    assert not check_rules(r, DATA[inst])
    hard = [x["id"] for x in r["rules"] if x["enforcement"] == "hard"]
    assert hard == (["PNO-R-01"] if inst == "piano" else [])  # 손 크기와 숙련도는 막지 않는다
    assert all("그대로 둔다" in x["modes"]["free"] for x in r["rules"])


def rounds(inst):
    """비교 검토 기록을 순서대로. 공통만 세 번 검토했다. 배포는 마지막 검토가 정한다."""
    r = load(f"{inst}/review.json")
    return [r] + [r[k] for k in ("second_review", "third_review") if k in r]


@pytest.mark.parametrize("inst", CODE)
def test_ratio_over_the_limit_is_not_released(inst):
    for r in rounds(inst):  # 비율은 적어 둔 값이 아니라 판정에서 다시 센다
        c, v = r["correction"], r["comparison"]["claims"]
        bad = [i for i, x in v.items() if x["verdict"] != "agree"]
        assert bad == c["changed_by_verdict"] and len(v) == c["claims"] and c["ratio"] == round(len(bad) / len(v), 3)
        assert c["limit"] == 0.3 and c["within_limit"] == (c["ratio"] <= 0.3)
    assert c["within_limit"] == (IKE / f"{inst}/{inst}_approved.json").exists()
    assert c["within_limit"] != (IKE / f"{inst}/{inst}_draft_held.json").exists()


def test_every_common_review_is_kept_and_later_ones_cover_every_released_claim():
    first, second, third = rounds("piano")
    assert (first["correction"]["ratio"], first["correction"]["within_limit"], len(first["correction"]["changed_by_verdict"])) == (0.381, False, 8)
    assert second["correction"]["ratio"] == 0.143 and third["correction"]["ratio"] == 0 and third["correction"]["counting_reread"] == {"claims": ["PNO-I-008"], "ratio": 0.048}
    assert set(third["comparison"]["held"]) == {c["id"] for c in DATA["piano"]["claims"] if c["verdict"] == "held"}
    assert set(second["comparison"]["claims"]) == set(third["comparison"]["claims"]) == {c["id"] for c in DATA["piano"]["claims"] if c["verdict"] in ("approved", "conditional")}
    assert [len(rounds(i)) for i in ("grand_piano", "upright_piano")] == [1, 1]


@pytest.mark.parametrize("inst", CODE)
def test_changed_claims_were_read_again(inst):
    by = {c["id"]: c for c in DATA[inst]["claims"]}
    last = rounds(inst)[-1]
    for r in rounds(inst):
        read = {**r["reread"]["claims"], **r["reread"].get("second", {}).get("claims", {})}  # 한 번 더 고친 것은 둘째 재검토가 마지막이다
        assert all(read[i]["verdict"] == "agree" for i in r["correction"]["reworded_after_review"])
    for i in last["correction"]["reworded_after_review"] + last["correction"].get("evidence_changed", []):
        r = by[i]["review"]
        assert r["verdict"] == "agree" and r["ref"].endswith("reread") and r["wording_rev"] == by[i]["wording_rev"]
    assert all(by[i]["review"]["verdict"] == "agree" for i in last["comparison"]["claims"])


def test_release_is_built_from_the_current_claims():
    raw = (IKE / "piano/research.json").read_bytes()
    r = load("piano/piano_approved.json")
    assert r["generated_from"]["sha256"] == hashlib.sha256(raw).hexdigest() and r["generated_from"]["revision"] == DATA["piano"]["revision"]
    out = [x["claim_id"] for v in r["layers"].values() for x in v]
    assert sorted(out) == sorted(c["id"] for c in DATA["piano"]["claims"] if c["verdict"] in ("approved", "conditional"))


def test_only_candidates_confirmed_on_both_pianos_are_common():
    both = [x["id"] for x in COMMON["candidates"] if set(x["status"].values()) == {"확인"}]
    assert COMMON["confirmed_common"] == both == ["PIA-01", "PIA-04", "PIA-10", "PIA-16"] and COMMON["waiting_for_decision"] == []
    assert all(x["common"] == x["both_confirmed"] == (x["id"] in both) for x in COMMON["candidates"])
    ok = {c["id"]: c for c in DATA["piano"]["claims"]}  # 조건이 붙은 주장은 공통 확정의 근거가 되지 않는다
    assert all(ok[i]["verdict"] == "approved" and not ok[i]["conditions"] for x in COMMON["candidates"] if x["common"] for i in x["claims"])
    assert [x["id"] for x in COMMON["candidates"]] == [f"PIA-{n:02}" for n in range(1, 17)]


def test_pedal_support_comes_from_measurements():
    for i, p in SUPPORT.items():
        if "measured_in" not in p or not isinstance(p["features"], dict):
            assert "미검증" in p["features"]
            continue
        pp = json.loads((IKE.parents[1] / p["measured_in"][-1]).read_text(encoding="utf-8"))["tests"]
        assert p["features"]["서스테인(CC64)"] == pp["PP-01"]["result"] and p["features"]["소스테누토(CC66)"] == pp["PP-04"]["result"]
        assert p["features"]["소프트(CC67)"] == pp["PP-05"]["result"] == "없음"


def test_calculator_checked_by_hand():
    assert [P.in_range(k) for k in (20, 21, 108, 109)] == [False, True, True, False]
    assert P.one_hand((60, 64, 67, 72)) == "ok" and P.one_hand((60, 76)) == "warn" and P.one_hand((60, 61, 62, 63, 64, 65)) == "warn"
    assert P.split((36, 43, 60, 64, 67)) == ([36, 43], [60, 64, 67]) and P.split((36, 60, 84)) is None
    assert P.pedal_clash([(0, "down")], [(0, (60, 64)), (4, (59, 62))]) == [4]
    assert P.fits((60, 72), "small") and not P.fits((60, 79), "large")


def test_search_result_is_current_and_hard_rule_has_no_counterexample():
    s = load("piano/rule_search.json")
    assert s == json.loads(json.dumps(P.run(), ensure_ascii=False))
    r = s["checks"]["PNO-R-01 음역"]
    assert r["blocks_possible"] == r["passes_impossible"] == 0 and r["same_as_88"]


def test_listening_is_partial_and_unclear_answers_are_not_verdicts():
    k = load("piano/listening_key.json")
    assert k["status"] == "부분 실시" and len(k["files"]) == 8 and all(not f["clipped"] for f in k["files"].values())
    a = load("piano/listening_results.json")["answers"]
    assert {p for p, v in a.items() if v["result"] in ("해석 보류", "판정 못 함")} == {"P2", "P3", "P4", "P5", "P7"}
