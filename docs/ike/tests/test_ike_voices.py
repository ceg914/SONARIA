"""TD-56과 피아노 공통 데이터 연결의 회귀 시험. 모르는 것을 숫자나 단선율로 바꾸지 않는가, 공통이 악기의 말을 덮지 않는가."""
from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import jsonschema
import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_gate  # noqa: E402
import ike_profile  # noqa: E402
import ike_release  # noqa: E402

load = lambda p: json.loads((IKE / p).read_text(encoding="utf-8"))  # noqa: E731
FILES = {"flute": ("claims", "flute_release"), "clarinet": ("research", "clarinet_approved"), "harp": ("research", "harp_approved"),
         **{i: ("research", f"{i}_approved") for i in ("violin", "viola", "cello", "piano", "grand_piano", "upright_piano")}}
WANT = {"flute": ("unconfirmed", None), "clarinet": ("unconfirmed", None), "harp": ("polyphonic", 8), "violin": ("polyphonic", None), "viola": ("polyphonic", None),
        "cello": ("unconfirmed", None), "piano": ("polyphonic", None), "grand_piano": ("unconfirmed", None), "upright_piano": ("unconfirmed", None)}
data = lambda i: load(f"{i}/{FILES[i][0]}.json")  # noqa: E731
rel = lambda i: load(f"{i}/{FILES[i][1]}.json")  # noqa: E731


@pytest.mark.parametrize("inst", FILES)
def test_voice_state_of_each_instrument(inst):
    r = rel(inst)
    assert ike_release.build(data(inst), r["generated_from"]) == r
    v = r["application"]["polyphony"]["voices"]
    assert (v["texture"], v["max_voices"].get("value")) == WANT[inst]
    assert v["patch_limit"]["status"] == "unconfirmed" and v["engine_limit"] == {**v["engine_limit"], "status": "configured", "value": 256}
    released = {x["claim_id"] for k in ("physical", "performance") for x in r["layers"].get(k, [])}
    assert set(v["texture_claims"]) <= released
    assert ike_gate.read(r)["voices"] == v


@pytest.mark.parametrize("inst", FILES)
def test_only_the_polyphony_field_changed(inst):
    old, new = load(f"archive/td56_before/{FILES[inst][1]}.json"), rel(inst)
    if inst in ("violin", "viola", "cello"):  # P2-F.1이 내린 주장은 아래 시험이 본다
        new = load(f"archive/p2f1_before/{inst}_approved.json")
    if inst in ("piano", "grand_piano", "upright_piano"):
        old.pop("generated_from"), new.pop("generated_from")
    if inst == "piano":  # 3차 검토는 보류 하나(PNO-I-029)의 needed만 바꿨다
        n = [x["claim_id"] for x, y in zip(old["not_released"], new["not_released"]) if x != y]
        assert n == ["PNO-I-029"] and len(old.pop("not_released")) == len(new.pop("not_released"))
    a, b = old["application"].pop("polyphony"), new["application"].pop("polyphony")
    assert old == new and all(a[k] == b[k] for k in ("status", "values", "unconfirmed"))


@pytest.mark.parametrize("inst,gone", [("violin", "VLN-I-051"), ("viola", "VLA-I-033"), ("cello", "VCL-I-039")])
def test_p2f1_took_out_only_the_claim_it_held(inst, gone):
    old, new = load(f"archive/p2f1_before/{inst}_approved.json"), load(f"archive/p2f2_before/{inst}_approved.json")
    ids = lambda r: {x["claim_id"] for v in r["layers"].values() for x in v}  # noqa: E731
    assert ids(old) - ids(new) == {gone} and not ids(new) - ids(old)
    texts = lambda r: {x["claim_id"]: x for v in r["layers"].values() for x in v if x["claim_id"] != gone}  # noqa: E731
    assert texts(old) == texts(new)
    out = lambda r: {x["claim_id"] for x in r["not_released"]}  # noqa: E731
    assert out(new) - out(old) == {gone}
    assert old["application"]["polyphony"] == new["application"]["polyphony"]


@pytest.mark.parametrize("inst,back", [("violin", "VLN-I-051"), ("viola", "VLA-I-033"), ("cello", "VCL-I-039")])
def test_p2f2_put_back_only_the_narrowed_claim(inst, back):
    old, new = load(f"archive/p2f2_before/{inst}_approved.json"), rel(inst)
    rows = lambda r: {x["claim_id"]: x for v in r["layers"].values() for x in v}  # noqa: E731
    a, b = rows(old), rows(new)
    want = {c["id"]: c["suggested"] for c in load("p2f1/rules_answer.json")["claims"]}[back]
    assert want in json.dumps(b.pop(back), ensure_ascii=False) and a == b
    assert old["application"]["polyphony"] == new["application"]["polyphony"]


def test_unknown_never_becomes_one_note_or_a_number():
    t = json.dumps(ike_release.RULES["polyphony"], ensure_ascii=False)
    assert "한 번에 한 음만" not in t and "화음이나 겹음 만들기" not in t
    v = ike_release.voices({"instrument": "처음 보는 악기", "claims": []})
    assert v["texture"] == "unconfirmed" and v["max_voices"]["status"] == "unconfirmed" and "value" not in v["max_voices"]


@pytest.mark.parametrize("inst,claim", [("harp", "HRP-I-007"), ("violin", "VLN-I-011"), ("piano", ike_release.VOICES["instruments"]["piano"]["texture_claims"][0])])
def test_state_falls_when_its_claim_is_held(inst, claim):
    d = data(inst)
    c = next(x for x in d["claims"] if x["id"] == claim)
    c.update(verdict="held", approved_value=None, hold_reason="insufficient_sources")
    v = ike_release.voices(d)
    assert v["texture"] == "unconfirmed" and "value" not in v["max_voices"]


def test_monophonic_needs_a_released_claim(monkeypatch):
    s = {"instruments": {"clarinet": {"texture": "monophonic_confirmed", "texture_claims": ["CLR-I-008"]}}}
    monkeypatch.setattr(ike_release, "VOICES", {**ike_release.VOICES, **s})
    d = data("clarinet")
    assert ike_release.voices(d)["texture"] == "unconfirmed"  # 보류라서 단선율로 확인되지 않는다
    c = next(x for x in d["claims"] if x["id"] == "CLR-I-008")
    c.update(verdict="approved", approved_value=1)
    c["review"].update(state="reviewed", wording_rev=c["wording_rev"], verdict="agree")
    assert ike_release.voices(d)["texture"] == "monophonic_confirmed"


def test_schema_refuses_a_number_without_a_claim():
    r, s = rel("piano"), load("schema/ike_release_v4.schema.json")
    jsonschema.Draft202012Validator(s).validate(r) if r["schema"] == "ike.release.v4" else jsonschema.Draft202012Validator(load("schema/ike_release_v3.schema.json")).validate(r)
    s = s if r["schema"] == "ike.release.v4" else load("schema/ike_release_v3.schema.json")
    for bad in ({"status": "unconfirmed", "value": 10}, {"status": "confirmed", "value": 10}):
        x = copy.deepcopy(r)
        x["application"]["polyphony"]["voices"]["max_voices"] = bad
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.Draft202012Validator(s).validate(x)


def test_engine_number_is_the_products_default():
    src = (IKE.parents[1] / "src/sonaria/audio/compile.py").read_text(encoding="utf-8")
    assert int(re.search(r"polyphony: int = (\d+)", src)[1]) == ike_release.VOICES["engine_limit"]["value"]


# ---------------------------------------------------------------- 공통 데이터 연결
PIANOS = ("grand_piano", "upright_piano")


@pytest.mark.parametrize("inst", PIANOS)
def test_linked_profile_is_current_and_complete(inst):
    p, k = load(f"{inst}/profile_linked.json"), load("schema/ike_profile_links.json")["instruments"][inst]
    assert ike_profile.build(inst) == p and p["not_linked"] == []
    seen = {e["claim_id"] for f in p["instrument_facts"].values() for e in f["entries"]}
    released = {x["claim_id"] for n in ("common", "own") for x in (y for v in load(k[n])["layers"].values() for y in v)}
    assert released == seen, released ^ seen
    f = p["instrument_facts"]
    assert {e["value"]["note"] for e in f["range"]["entries"] if isinstance(e["value"], dict) and "note" in e["value"]} == {"A0", "C8"}
    assert f["tuning"]["status"] == "linked" and f["transposition"]["status"] == "unconfirmed"
    assert p["voices"]["texture"] == "polyphonic" and p["voices"]["origin"] == "common" and "value" not in p["voices"]["max_voices"]


@pytest.mark.parametrize("inst", PIANOS)
def test_own_claims_come_before_common_ones(inst):
    p = load(f"{inst}/profile_linked.json")
    for f in p["instrument_facts"].values():
        o = [e["origin"] for e in f["entries"]]
        assert o == sorted(o, reverse=True)  # own이 먼저
        own = {e["claim_id"] for e in f["entries"] if e["origin"] == "own"}
        assert all(e["overridden_by"] in own for e in f["entries"] if "overridden_by" in e)
    soft = next(e for e in p["instrument_facts"]["soft_pedal"]["entries"] if e["claim_id"] == "PNO-I-021")
    assert soft["overridden_by"] == {"grand_piano": "GPN-I-007", "upright_piano": "UPN-I-007"}[inst]


def test_one_pianos_facts_do_not_leak_into_the_other():
    g, u = (json.dumps(load(f"{i}/profile_linked.json"), ensure_ascii=False) for i in PIANOS)
    assert "UPN-" not in g and "GPN-" not in u


@pytest.mark.parametrize("inst", PIANOS)
def test_patch_features_stay_apart_from_instrument_facts(inst):
    p = load(f"{inst}/profile_linked.json")
    t = json.dumps(p["instrument_facts"], ensure_ascii=False)
    assert not re.search(r"PNO-P-|SF2|SF3|SFZ|CC6[4-7]|sfizz|fluidsynth", t)
    assert p["sound_side"]["patches"] and all(x["features"] for x in p["sound_side"]["patches"])
    assert not any("maxim" in str(k) for k in p["voices"]) and "patch_limit" not in p["voices"] and "engine_limit" not in p["voices"]


def test_a_held_common_claim_is_not_linked():
    c = load("piano/piano_approved.json")
    c["layers"] = {k: [x for x in v if x["claim_id"] != "PNO-I-009"] for k, v in c["layers"].items()}
    p = ike_profile.build("grand_piano", common=c)
    assert [x["claim_id"] for x in p["not_linked"]] == ["PNO-I-009"]

