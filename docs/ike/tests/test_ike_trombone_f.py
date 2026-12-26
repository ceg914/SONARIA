"""F 밸브 테너 트롬본의 시험. 기본 테너와 다른 점만 담고, 나머지는 기본 테너에서 물려받는다."""
import json
import sys
from pathlib import Path

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_low_brass_rules as B  # noqa: E402
import ike_profile  # noqa: E402
import ike_release  # noqa: E402
from ike_rules import check_rules  # noqa: E402

load = lambda p: json.loads((IKE / p).read_text(encoding="utf-8"))  # noqa: E731
D, R, REV, P = (load(f"trombone_f/{f}.json") for f in ("research", "composition_rules", "review", "profile_linked"))
BY = {c["id"]: c for c in D["claims"]}
OUT = {k for k, c in BY.items() if c["verdict"] != "held"}


def test_name_follows_the_last_full_review():
    first, last = REV["correction"], REV["correction2"]
    for c, m in ((first, "comparison"), (last, "comparison2")):
        assert c["ratio"] == round(len(c["changed_by_verdict"]) / c["claims"], 3) and c["limit"] == 0.3 and c["within_limit"] == (c["ratio"] <= 0.3)
        assert all(REV[m]["claims"][k]["verdict"] != "agree" for k in c["changed_by_verdict"])
    assert not first["within_limit"] and last["claims"] == len(OUT)  # 1차의 초과 기록을 지우지 않는다
    assert last["within_limit"] == (IKE / "trombone_f/trombone_f_approved.json").exists() != (IKE / "trombone_f/trombone_f_draft_held.json").exists()


def test_release_is_current_and_valid():
    rel = load("trombone_f/trombone_f_approved.json")
    assert ike_release.build(D, rel["generated_from"]) == rel and {x["claim_id"] for v in rel["layers"].values() for x in v} == OUT
    assert not [f for f in load("trombone_f/validation_result.json")["findings"] if f.get("level") == "error"]
    assert not check_rules(R, D) and {x["enforcement"] for x in R["rules"]} == {"advisory"}


def test_every_released_wording_was_agreed():
    assert all(BY[k]["review"]["verdict"] == "agree" and BY[k]["review"]["wording_rev"] == BY[k]["wording_rev"] for k in OUT)
    assert BY["TBF-I-006"]["verdict"] == "held" and not any("TBF-I-006" in r["claims"] for r in R["rules"])


def test_linked_profile_is_current_and_complete():
    links = load("trombone_f/profile_links.json")
    assert ike_profile.build("trombone_f", links=links) == P and P["not_linked"] == []
    seen = {e["claim_id"] for f in P["instrument_facts"].values() for e in f["entries"]}
    base = {x["claim_id"] for v in load("trombone/trombone_approved.json")["layers"].values() for x in v}
    assert seen == OUT | base
    over = {e["claim_id"]: e["overridden_by"] for f in P["instrument_facts"].values() for e in f["entries"] if "overridden_by" in e}
    assert over == {"TBN-I-003": "TBF-I-004", "TBN-I-006": "TBF-I-004"}
    assert {r["id"]: r["overridden_by"] for r in P["rules"] if "overridden_by" in r} == {"TBN-R-02": "TBF-R-01", "TBN-R-05": "TBF-R-03"}
    assert not P["sound_side"]["patches"] and P["voices"]["texture"] == "unconfirmed"


def test_orchestra_alone_defaults_to_the_valve():
    d = load("common/trombone_default.json")
    assert [(x["when"], x["use"]) for x in d["order"][1:]] == [("orchestra", "trombone_f"), ("otherwise", "trombone")] and d["order"][0]["when"] == "user_named_variant"
    assert load(d["order"][1]["profile"])["instrument"] == "trombone_f" and load(d["order"][2]["profile"])["instrument"] == "trombone"
    text = {k: " ".join(e["excerpt"] for e in c["evidence"]) for k, c in ((c["id"], c) for c in load("trombone/research.json")["claims"])}
    assert d["reasons"][0].split('"')[1] in text["TBN-I-036"]


def test_base_data_stays_without_the_valve():
    assert load("trombone/research.json")["profile_id"] == "profile.trombone.tenor_no_f_attachment"
    assert B.zone(36, "trombone") == "F 밸브 없이는 없는 음" and B.zone(36, "trombone_f") == "F 밸브로 내는 음"
    assert "TBF-" not in (IKE / "trombone/trombone_approved.json").read_text(encoding="utf-8")


def test_calculator():
    r = load("trombone_f/rule_search.json")
    assert r == json.loads(json.dumps(B.run("trombone_f"), ensure_ascii=False))
    assert not any(v.get("blocks_possible") or v.get("passes_impossible") for v in r["results"].values())
    assert r["results"]["F 밸브가 있어야 나는 음"]["notes"] == [36, 37, 38, 39] and r["results"]["밸브를 쓴 글리산도의 가장 넓은 폭"]["semitones"] == 5
    assert B.slide_gliss_f(36, 41) and not B.slide_gliss_f(36, 42) and not B.slide_gliss_f(51, 54) and not B.valve_positions(35)


def test_calculator_catches_a_wrong_valve():
    old = B.VALVE_POSITIONS
    try:
        B.VALVE_POSITIONS = 7
        assert B.run("trombone_f")["results"]["슬라이드 글리산도"]["passes_impossible"]
    finally:
        B.VALVE_POSITIONS = old
