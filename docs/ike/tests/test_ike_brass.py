"""트럼펫·호른 데이터의 시험(P2-E1)."""
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_brass_rules as B  # noqa: E402
import ike_gate  # noqa: E402
import ike_release  # noqa: E402
from ike_rules import check_rules  # noqa: E402

load = lambda p: json.loads((IKE / p).read_text(encoding="utf-8"))  # noqa: E731
BOTH = pytest.mark.parametrize("i", ["trumpet", "horn"])
by = lambda i: {c["id"]: c for c in load(f"{i}/research.json")["claims"]}  # noqa: E731
out = lambda i: {k for k, c in by(i).items() if c["verdict"] in ("approved", "conditional")}  # noqa: E731


@BOTH
def test_no_errors_and_no_hard_rules(i):
    assert not [f for f in load(f"{i}/validation_result.json")["findings"] if f.get("level") == "error"]
    r = load(f"{i}/composition_rules.json")
    assert not check_rules(r, load(f"{i}/research.json"))
    rules = r["rules"] + r["patch_rules"]["rules"]
    assert {x["enforcement"] for x in rules} == {"advisory"} and all(x["modes"]["free"] and x["modes"]["realistic"] for x in rules)


@BOTH
def test_ratio_is_counted_from_verdicts(i):
    r = load(f"{i}/review.json")
    c, v = r["correction"], r["comparison"]["claims"]
    bad = [k for k, x in v.items() if x["verdict"] != "agree"]
    assert bad == c["changed_by_verdict"] and c["ratio"] == round(len(bad) / len(v), 3) <= c["limit"] == 0.3
    assert set(v) == out(i)


@BOTH
def test_everything_changed_was_read_again(i):
    r, c = load(f"{i}/review.json"), by(i)
    read = {}
    for x in r["reread"]:
        read |= {**x["claims"], **x["rules"]}
    k = r["correction"]
    changed = set(k["reworded_after_review"] + k["evidence_or_condition_changed"] + k["patch"]["changed"] + k["rules"]["changed"])
    changed |= {x["id"] for x in load(f"{i}/composition_rules.json")["rules"] if "history" in x}
    assert changed and all(read[x]["verdict"] == "agree" for x in changed)
    assert all(c[x]["review"]["verdict"] == "agree" and c[x]["review"]["wording_rev"] == c[x]["wording_rev"] for x in out(i))


@BOTH
def test_release_comes_from_the_current_claims(i):
    d, rel = load(f"{i}/research.json"), load(f"{i}/{i}_approved.json")
    assert rel["generated_from"]["sha256"] == hashlib.sha256((IKE / f"{i}/research.json").read_bytes()).hexdigest()
    assert ike_release.build(d, rel["generated_from"]) == rel
    assert {x["claim_id"] for v in rel["layers"].values() for x in v} == out(i) and not rel["layers"].get("patch") and not rel["layers"].get("engine")


@BOTH
def test_monophony_is_not_claimed(i):
    v = ike_gate.read(load(f"{i}/{i}_approved.json"))["voices"]
    assert v["texture"] == "unconfirmed" and v["max_voices"].get("value") is None and v["patch_limit"]["status"] == "unconfirmed"


def test_written_and_sounding_pitch():
    assert B.written(58, "trumpet") == 60 and B.written(53, "horn") == 60
    assert B.written(53, "horn", old_bass_clef=True) == 48  # 옛 낮은음자리표: 적는 음보다 완전4도 높게 난다
    t, h = by("trumpet"), by("horn")
    assert (t["TRP-I-001"]["approved_value"], t["TRP-I-002"]["approved_value"], h["HRN-I-003"]["approved_value"], h["HRN-I-004"]["approved_value"]) == (-2, 52, 35, 77)
    assert t["TRP-I-001"]["conditions"] and "옛 악보" in h["HRN-I-002"]["conditions"][0]


@BOTH
def test_rule_search(i):
    r = load(f"{i}/rule_search.json")
    assert r == json.loads(json.dumps(B.run(i), ensure_ascii=False))
    assert B.seconds_needed("breath") is None


def test_stopping_is_tied_to_the_f_side():
    c = by("horn")["HRN-I-028"]
    assert "F관에서는 반음" in c["statement"] and "값 1은 F관" in c["scope"] and c["verdict"] == "conditional"


def test_brass_is_only_a_candidate_list():
    p = load("common/brass.json")
    ids = set(by("trumpet")) | set(by("horn"))
    assert p["status"] == "candidates_only" and len(p["candidates"]) == 10 and not any(x["common"] for x in p["candidates"])
    assert all(x["status"]["trombone"] == x["status"]["tuba"] == "미검증" and set(x["claims"]) <= ids for x in p["candidates"])


def test_patch_statements_match_the_measurements():
    pitch = lambda f: load(f)["render_checks"]["PE-02"]["by_keyswitch"]["None"]  # noqa: E731
    t = {c["id"]: c["statement"] for c in load("trumpet/patch/patch_claims.json")["claims"]}
    long = max(pitch(f"trumpet/patch/tr_{n}.json")["worst_abs_cents"] for n in ("sus", "vib", "straight", "harmon"))
    s = pitch("trumpet/patch/tr_stac.json")
    assert re.findall(r"[\d.]+센트", t["TRP-E-001"]) == [f"{x}센트" for x in (long, s["worst_abs_cents"], s["short_worst_abs_cents"])]
    rows = load("horn/patch/hn_octave.json")["rows"]
    assert len(rows) == 46 and min(r["odd_vs_even_db"] for r in rows) > -30 and max(r["half_vs_whole_db"] for r in rows) < -30
    for f in ("trumpet/patch/tr_sus_export.json", "horn/patch/hn_sus_export.json"):
        c = next(iter(next(iter(load(f)["engines"].values()))["patches"].values()))["cases"].values()
        assert sum(x["exports"] for x in c) == 178 and not any(x["different_from_truth"] or x["reported_done_but_wrong"] for x in c)


def test_nobody_has_listened_yet():
    k = load("trumpet/listening_key.json")
    assert k["status"] == "미실시" and k == load("horn/listening_key.json") and len(k["files"]) == 10
