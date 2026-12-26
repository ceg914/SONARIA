"""P2-F 더블베이스: 주장·규칙·계산기·음원 측정·공통 후보·청취 상태가 서로 맞는지 본다."""
import json
import sys
from pathlib import Path

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_double_bass_rules as B  # noqa: E402


def load(p):
    return json.loads((IKE / p).read_text(encoding="utf-8"))


D, R = load("double_bass/research.json"), load("double_bass/composition_rules.json")
BY = {c["id"]: c for c in D["claims"]}
PATCH = {c["id"]: c["statement"] for c in load("double_bass/patch/patch_claims.json")["claims"]}


def test_calculator_basics_and_variants():
    assert B.note_needs(28) and B.chord_ok([28, 33, 38, 43]) and not B.chord_ok([29, 31])
    assert not B.chord_ok([26]) and B.chord_ok([26], "c_ext") and B.chord_ok([26], "five_b")
    assert not B.chord_ok([29], "solo") and B.chord_ok([30], "solo")
    assert not B.chord_ok([28, 33, 38, 43, 48])


def test_calculator_has_no_counterexample_and_wrong_rules_are_caught():
    s = load("double_bass/rule_search.json")
    assert s["rules_rev"] == R["rev"]
    wrong = {k: v for k, v in s["checks"].items() if "틀린 규칙" in k}
    n = lambda v: v["blocks_possible"] + v["passes_impossible"]  # noqa: E731
    assert len(wrong) == 5 and all(n(v) for v in wrong.values())
    assert not any(n(v) for k, v in s["checks"].items() if k not in wrong)


def test_only_the_lowest_note_is_hard():
    hard = [r for r in R["rules"] if r["enforcement"] == "hard"]
    assert [r["topic"] for r in hard] == ["최저음"]
    assert all(BY[c]["verdict"] == "approved" for r in hard for c in r["claims"])
    for r in R["rules"]:
        assert r["claims"] and all(c in BY for c in r["claims"])
        if r["nature"] in ("musical", "unconfirmed"):
            assert r["enforcement"] == "advisory", r["id"]
        if any(BY[c]["verdict"] == "held" for c in r["claims"]):
            assert r["nature"] == "unconfirmed", r["id"]
    assert all(r["enforcement"] == "advisory" and set(r["claims"]) <= set(PATCH) for r in R["patch_rules"]["rules"])


def test_standard_profile_is_not_mixed_with_other_forms():
    assert BY["DBS-I-001"]["approved_value"] and BY["DBS-I-004"]["verdict"] == "approved"
    for i in ("DBS-I-015", "DBS-I-020"):
        assert BY[i]["verdict"] == "conditional" and BY[i]["scope"] != BY["DBS-I-001"]["scope"]
    assert BY["DBS-I-018"]["verdict"] == BY["DBS-I-019"]["verdict"] == "held"


def test_common_candidates():
    p = load("common/bowed_strings.json")
    assert len(p["candidates"]) == 14
    for c in p["candidates"]:
        s = c["status"]["double_bass"]
        ids = [x for x in c["confirmed_on"]["double_bass"].split(", ") if x] or c["held_on"]["double_bass"]
        v = {BY[x]["verdict"] for x in ids}
        assert ids and v <= {"확인": {"approved"}, "조건부 적용": {"approved", "conditional"}, "근거 부족": {"held"}}[s], c["id"]
        assert c["common"] == all(x == "확인" for x in c["status"].values()), c["id"]
    assert p["confirmed_common"] == [c["id"] for c in p["candidates"] if c["common"]]
    v = load("schema/ike_voice_states.json")["instruments"]["double_bass"]
    assert v["texture"] == "polyphonic" and all(BY[c]["verdict"] != "held" for c in v["texture_claims"])


def test_patch_statements_match_the_measurements():
    m = lambda n, c, k="None": load(f"double_bass/patch/{n}.json")["render_checks"][c]["by_keyswitch"][k]  # noqa: E731
    for k, name in (("84", "지속음"), ("85", "비브라토 지속음"), ("86", "트레몰로"), ("87", "스피카토"), ("88", "피치카토")):
        x = m("vsco_ks", "PE-09", k)["worst_adjacent_db"]
        x = x[0] if isinstance(x, list) else x
        assert any(f"{name} {q}" in PATCH["DBS-E-005"] for q in (f"{x:.1f}", f"{x + 1e-6:.1f}")), (k, x)
    assert all(abs(m("vsco_ks", "PE-02", k)["worst_abs_cents"]) <= 6.05 for k in ("84", "85"))
    rows = load("double_bass/patch/pitch_judge.json")["patches"]["BassesPizzicato"]["rows"]
    rr2 = [r["pe02_cents"] for r in rows if "rr2" in r["sample"]]
    assert len(rr2) == 13 and (round(min(rr2)), round(max(rr2))) == (52, 147) and "52~147센트" in PATCH["DBS-P-006"] and "93센트" in PATCH["DBS-P-006"]
    assert sum(x > 93 for x in rr2) == 10 and sum(r["verdict"] == "FAIL" for r in rows if "rr1" in r["sample"]) == 1
    s = load("double_bass/patch/vib_SusVB.json")["summary"]
    assert "26개" in PATCH["DBS-P-004"] and s


def test_first_run_with_lost_loops_is_kept():
    f = lambda n: load(f"double_bass/patch/{n}.json")["tests"]["BP-03"]["result"]  # noqa: E731
    assert f("bp_BassesSustain_first_run") == "끝까지 이어지지 않음" and f("bp_BassesSustain") == "이어짐"


def test_review_state_and_release():
    r = load("double_bass/review.json")
    x = r["correction"]
    assert x["ratio"] == round(len(x["changed_by_verdict"]) / x["claims"], 3) and x["within_limit"] == (x["ratio"] <= 0.3)
    assert (IKE / "double_bass/double_bass_approved.json").exists() == x["within_limit"]
    for c in BY.values():
        if c["verdict"] != "held":
            assert c["review"]["state"] == "reviewed" and c["review"]["wording_rev"] == c["wording_rev"] and c["review"]["verdict"] == "agree", c["id"]


def test_split_after_two_reviews_is_held():
    r = load("double_bass/review.json")
    split = [i for i, v in r["reread"][0]["claims"].items() if v["verdict"] != "agree"]
    assert split == r["after_limit"]["held"] and all(BY[i]["verdict"] == "held" and BY[i]["approved_value"] is None for i in split)
    assert set(r["after_limit"]["adopted_without_reread"]) >= {i for i, v in r["reread"][0]["rules"].items() if v["verdict"] != "agree"}
    assert r["correction"]["rules"]["ratio"] > 0.3 and r["rule_analysis"]["causes"]


def test_nobody_has_listened_yet():
    k = load("double_bass/listening_key.json")
    assert k["status"] == "not_done" and len(k["files"]) == 8 and "미실시" in (IKE / "DOUBLE_BASS_LISTENING_GUIDE.md").read_text(encoding="utf-8")
