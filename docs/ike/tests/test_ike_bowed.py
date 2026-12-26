"""비올라·첼로 데이터와 악기군 묶음의 시험(P2-B)."""
import json
import re
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_bowed_rules as B  # noqa: E402

load = lambda p: json.loads((IKE / p).read_text(encoding="utf-8"))  # noqa: E731
INST = {"viola": ("VLA", "va_", (48, 55, 62, 69)), "cello": ("VCL", "vc_", (36, 43, 50, 57))}
DATA = {i: load(f"{i}/research.json") for i in INST}
COMMON = load("common/bowed_strings.json")


@pytest.mark.parametrize("inst", INST)
def test_open_strings_and_rules_use_the_instruments_own_values(inst):
    assert tuple(B.calculator(inst).OPEN) == INST[inst][2]
    assert B.calculator("violin").OPEN == [55, 62, 69, 76]  # 다른 악기를 불러도 바이올린 값은 그대로


@pytest.mark.parametrize("inst,other", [("viola", "vc_"), ("cello", "va_")])
def test_no_evidence_page_of_the_other_instrument(inst, other):
    stems = [s.get("cache_stem", "") for s in DATA[inst]["sources"]]
    assert stems and not [s for s in stems if s.startswith(other)]
    assert all(c["id"].startswith(INST[inst][0]) for c in DATA[inst]["claims"])


@pytest.mark.parametrize("inst", INST)
def test_validation_and_correction_ratio(inst):
    v = load(f"{inst}/validation_result.json")
    assert not [f for f in v["findings"] if f["level"] == "error"]
    assert load(f"{inst}/review.json")["correction"]["ratio"] <= 0.3


@pytest.mark.parametrize("inst", INST)
def test_changed_claims_were_read_again(inst):
    by = {c["id"]: c for c in DATA[inst]["claims"]}
    for i in load(f"{inst}/review.json")["correction"]["reworded_after_review"]:
        assert by[i]["review"]["verdict"] == "agree" and by[i]["review"]["ref"].endswith("#reread") and by[i]["review"]["wording_rev"] == by[i]["wording_rev"]


@pytest.mark.parametrize("inst,chord,fits", [("viola", (48, 50), False), ("viola", (48, 55, 62, 69), True), ("viola", (60, 61), True), ("cello", (36, 42), False), ("cello", (36, 43, 50, 57), True), ("cello", (43, 44, 45), False)])
def test_chords_checked_by_hand(inst, chord, fits):
    assert B.calculator(inst).chord_fits(chord) is fits


def test_violin_hand_width_is_not_reused():
    for inst in INST:
        assert B.calculator(inst).comfortable((60, 64)) is None
        assert all(v["blocks_possible"] + v["passes_impossible"] > 0 for k, v in load(f"{inst}/rule_search.json")["checks"].items() if "버린" in k)
    assert all(h["needs"] == "엄지 포지션" for h in B.artificial(B.calculator("cello"), "cello", 72))


@pytest.mark.parametrize("inst", INST)
def test_rules_do_not_force_free_mode_and_hard_is_only_impossible(inst):
    r = load(f"{inst}/composition_rules.json")
    assert not B.check_rules(r, DATA[inst]) and not B.check_extra(r)
    hard = [x for x in r["rules"] if x["enforcement"] == "hard"]
    assert all(x["nature"] == "impossible" and "그대로 둔다" in x["modes"]["free"] for x in hard)
    assert {"solo", "section"} <= {x["setting"] for x in r["rules"]}
    assert len(hard) == {"viola": 2, "cello": 1}[inst]


@pytest.mark.parametrize("inst", INST)
def test_stored_search_has_no_counterexample(inst):
    c = load(f"{inst}/rule_search.json")["checks"]
    assert all(v["blocks_possible"] + v["passes_impossible"] == 0 for k, v in c.items() if "버린" not in k)


def test_common_means_confirmed_on_all_three():
    """P2-B 때의 파일(보관본)로 본다. P2-F가 더블베이스의 상태를 정했고 그 판정은 test_ike_double_bass.py가 본다."""
    before = load("archive/bowed_strings_before_p2f.json")
    for x, now in zip(before["candidates"], COMMON["candidates"], strict=True):
        three = [x["status"][i] for i in ("violin", "viola", "cello")]
        assert x["common"] == (three == ["확인"] * 3) == (x["id"] in before["confirmed_common"]) and x["status"]["double_bass"] == "unverified"
        assert x["id"] == now["id"] and x["statement"] == now["statement"]
        # P2-F.1에서 BOW-07의 비올라·첼로가 보류로, BOW-09의 바이올린은 남은 주장으로만 확인된다(IKE_BOWED_SOURCE_AUDIT.md)
        want = ["확인", "보류", "보류"] if x["id"] == "BOW-07" else three
        got = [now["status"][i] for i in ("violin", "viola", "cello")]
        assert got == want or x["id"] == "BOW-09" and got[1:] == three[1:] and got[0].startswith("조건부")
        assert now["status"]["double_bass"] != "unverified" and ("history_p2f1" in now) == (x["id"] in ("BOW-07", "BOW-09"))
        for i in INST:
            by = {c["id"]: c for c in DATA[i]["claims"]}
            ids = [k for k in x["confirmed_on"][i].split(", ") if k]
            fell = [k for k in ids if k in ("VLA-I-033", "VCL-I-039")]
            assert bool(fell) == (x["id"] == "BOW-07") and all(by[k]["verdict"] == "held" for k in fell)
            ids = [k for k in ids if k not in fell]
            assert all(by[k]["verdict"] in ("approved", "conditional") for k in ids)
            assert x["status"][i] != "확인" or ids and all(by[k]["verdict"] == "approved" for k in ids)


def test_section_recordings_are_not_called_solo_and_listening_is_open():
    m = {p["patch_id"]: p for p in load("common/knowledge_map.json")["patches"]}
    for i in INST:
        assert "합주" in m[f"vsco2ce.{i}_ens_ks"]["recorded_instrument"]
        assert load(f"{i}/listening_key.json")["status"] == "not_done"


def test_restricted_harp_quotes_are_not_reused():
    r = load("common/evidence_restrictions.json")["restricted"]
    assert {x["claim"] for x in r} == {f"HRP-I-{n}" for n in ("004", "005", "014", "016")}
    for f in ("violin/research.json", "viola/research.json", "cello/research.json", "common/bowed_strings.json"):
        assert not re.search(r"HRP-I-0(04|05|14|16)", (IKE / f).read_text(encoding="utf-8"))
