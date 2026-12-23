"""프로토콜 4판의 새 기준. v4 데이터에만 걸리고 v3 데이터에는 걸리지 않는지 본다."""
import copy
import hashlib
import json
import sys
from pathlib import Path

import jsonschema
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_ike_tools import SHA, TEXT, C, claim, codes, ev, ike_release, make  # noqa: E402

import ike_validate as V  # noqa: E402

IKE = Path(__file__).resolve().parents[1]
COUNTER = "찾은 말: x / 범위: 본문 3개 / 결과: 반대 없음"
FAMILY = {"family": "활현악기", "includes": "The testhorn range runs", "exceptions": "찾은 말 except, 없음"}


@pytest.fixture
def texts(tmp_path):
    for k, v in TEXT.items():
        (tmp_path / f"{k}.txt").write_text(v, encoding="utf-8")
    return tmp_path


def v4():
    d = copy.deepcopy(make())
    d["criteria_version"] = "v4"
    for c in d["claims"]:
        if c["layer"] in V.LITERATURE:
            c["nature"] = "fact"
            if c["tier"] == "T3":
                c["counter_search"] = COUNTER
                c["evidence"] = [e for e in c["evidence"] if e["source_id"] != "SRC-W"] or c["evidence"]
    return d


def src(d):
    return {s["source_id"]: s for s in d["sources"]}


def test_valid_v4_data_passes(texts):
    d = v4()
    r = ike_release.build(d, {"file": "x", "sha256": SHA, "revision": 1})
    assert [f for f in V.validate(d, text_dir=texts, release=r) if f["severity"] == "error"] == []
    jsonschema.Draft202012Validator(json.loads((IKE / "schema/ike_release_v4.schema.json").read_text(encoding="utf-8"))).validate(r)


def test_tiers_are_gated():
    for f in ("structure", "technique_basics", "open_strings"):
        assert V.tier_for("physical", f) == "T2"
    assert [V.tier_for("physical", f, "v4") for f in ("structure", "technique_basics.pizzicato", "open_strings", "physical_limits.x")] == ["T3", "T3", "T1", "T2"]


def test_basic_knowledge_needs_one_secondary_and_a_search_record():
    d = v4()
    c = claim("TST-I-090", "physical", "structure", "x", [ev("SRC-A", "The testhorn can play")], "x", nature="fact", counter_search=COUNTER)
    c["tier"] = "T3"
    ok = lambda **k: V.meets_tier({**c, **k}, src(d), "v4")[0]  # noqa: E731
    assert ok()
    assert not ok(counter_search="찾아봄")
    assert not ok(evidence=[ev("SRC-W", "x")])
    assert not ok(nature="limit")
    assert ok(nature="limit", evidence=[ev("SRC-A", "x"), ev("SRC-B", "y")])
    assert not ok(evidence=[ev("SRC-A", "x", family_scope=FAMILY)])


def test_family_only_evidence_stops_at_conditional():
    d = v4()
    c = copy.deepcopy(C(d, "TST-I-003"))
    assert V.meets_tier(c, src(d), "v4")[0]
    for e in c["evidence"]:
        e["family_scope"] = FAMILY
    assert V.meets_tier({**c, "verdict": "conditional"}, src(d), "v4")[0]
    assert not V.meets_tier({**c, "verdict": "approved"}, src(d), "v4")[0]
    del c["evidence"][0]["family_scope"]
    assert V.meets_tier({**c, "verdict": "approved"}, src(d), "v4")[0]
    lo = copy.deepcopy(C(d, "TST-I-001"))
    lo["evidence"][0]["family_scope"] = FAMILY
    assert not V.meets_tier(lo, src(d), "v4")[0]


def errors(d, texts, **k):
    return codes(f for f in V.validate(d, text_dir=texts, **k) if f["severity"] == "error")


def test_new_codes_fire_only_on_v4(texts):
    d = v4(); del C(d, "TST-I-003")["nature"]
    assert errors(d, texts) == {"J10"}
    d = v4(); C(d, "TST-I-003")["evidence"][0]["family_scope"] = {**FAMILY, "includes": "본문에 없는 말"}
    assert errors(d, texts) == {"J10"}
    d = v4()
    t3 = claim("TST-I-092", "physical", "structure", "시험 악기는 관이다.", [ev("SRC-A", "The testhorn can play flutter tongue easily")], "x", nature="fact", counter_search=COUNTER)
    t3["tier"] = "T3"
    d["claims"].append(t3)
    assert errors(d, texts) == set()
    t3["counter_search"] = "찾아봄"
    assert errors(d, texts) == {"J01", "J11"}
    hard = lambda i: {"rules": [{"id": "R", "enforcement": "hard", "claims": [i]}]}  # noqa: E731
    assert errors(v4(), texts, rules=hard("TST-I-001")) == set()
    assert errors(v4(), texts, rules=hard("TST-I-003")) == {"J12"}  # 조건부는 강제 규칙의 근거가 아니다
    assert errors(copy.deepcopy(make()), texts, rules=hard("TST-I-003")) == set()


def test_dependence_is_counted_and_checked(texts):
    d = v4()
    r = ike_release.build(d, {})
    g = r["source_dependence"]["groups"]
    assert g["a"]["used_by"] >= g["a"]["fails_without"] >= 3
    r["source_dependence"]["groups"]["a"]["fails_without"] = 0
    assert errors(d, texts, release=r) == {"R05"}
    assert "source_dependence" not in ike_release.build(make(), {})


def test_subfields_reach_application_only_in_v4():
    for cv, want in (("v3", "restricted"), ("v4", "usable")):
        d = v4()
        d["criteria_version"] = cv
        c = copy.deepcopy(C(d, "TST-I-001"))
        c.update(id="TST-I-091", profile_field="physical_limits.span", tier="T2", approved_value=5)
        d["claims"].append(c)
        assert ike_release.build(d, {})["application"]["physical_limits"]["status"] == want


def test_released_data_of_earlier_instruments_is_unchanged():
    for name, claims, release in (("flute", "claims.json", "flute_release.json"), ("harp", "research.json", None), ("clarinet", "research.json", "clarinet_approved.json")):
        d = json.loads((IKE / name / claims).read_text(encoding="utf-8"))
        assert d["criteria_version"] == "v3"
        if release:
            r = json.loads((IKE / name / release).read_text(encoding="utf-8"))
            assert ike_release.build(d, r["generated_from"]) == r
    assert hashlib.sha256((IKE / "archive/IKE_VALIDATION_PROTOCOL_v3.md").read_bytes()).hexdigest()
