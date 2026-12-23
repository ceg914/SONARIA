"""하프 데이터와 재사용 자료의 시험.

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_harp_data.py
"""
import json
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
REPO = IKE.parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_packet  # noqa: E402
import ike_validate  # noqa: E402

load = lambda n: json.loads((IKE / n).read_text(encoding="utf-8"))  # noqa: E731
DATA = load("harp/research.json")


def test_packet_shows_context_around_excerpt():
    t = "가 나 다 The harp is a plucked instrument. 라 마 바"
    assert ike_packet.context(t, "The harp is a\n plucked instrument.", 4) == "…나 다 ⟦The harp is a plucked instrument.⟧ 라 마…"
    assert "찾지 못함" in ike_packet.context(t, "없는 문장", 4)


@pytest.mark.parametrize("cid", [c["id"] for c in DATA["claims"] if c["tier"] == "M"])
def test_packet_attaches_measurement(cid):
    c = next(c for c in DATA["claims"] if c["id"] == cid)
    assert ike_packet.measured(c) not in ("null", "")


def test_claim_budget_and_rules_of_the_plan():
    lit = [c for c in DATA["claims"] if c["layer"] in ("physical", "performance")]
    assert len(lit) <= 30 and len(DATA["claims"]) - len(lit) <= 15
    # 난이도와 표현은 규칙에서 advisory를 넘지 못한다
    soft = {c["id"] for c in lit if c["profile_field"].split(".")[0] in ("difficulty", "expression")}
    assert all(r["enforcement"] == "advisory" for r in load("harp/composition_rules.json")["rules"] if soft & set(r["claims"]))


def test_common_files_point_to_real_things():
    reg = load("common/sources.json")
    ids = {(s["url"], u["source_id"]) for s in reg["sources"] for u in s["used_by"].values()}
    for f in reg["generated_from"]:
        for s in json.loads((REPO / f).read_text(encoding="utf-8"))["sources"]:
            assert s["kind"] == "repo_measurement" or (s["url"], s["source_id"]) in ids
    for x in load("common/engine_facts.json")["facts"]:
        for e in x["evidence"]:
            path, _, keys = e.partition("#")
            d = json.loads((REPO / path).read_text(encoding="utf-8"))
            for k in filter(None, keys.split(".")):
                d = d[k]
    have = {c["id"] for c in DATA["claims"]}
    assert all(c["confirmed_on"]["harp"].split("(")[0] in have for c in load("common/plucked_strings.json")["candidates"])


def mismatch(cid, **change):
    c = {**next(c for c in DATA["claims"] if c["id"] == cid), **change}
    return ike_validate.measured_mismatch(c, load("harp/patch_results.json"))


def test_validator_reads_seconds_and_technique_names():
    assert mismatch("HRP-E-005") == [] and mismatch("HRP-P-006") == []
    say = next(c for c in DATA["claims"] if c["id"] == "HRP-E-005")["statement"]
    assert mismatch("HRP-E-005", statement=say.replace("9.1초", "9.3초"))
    assert mismatch("HRP-P-006", approved_value={"techniques_named": ["harmonics"]})
    assert mismatch("HRP-P-006", capability="present")


def test_numbers_in_scope_and_notes_are_measured():
    """검증 도구는 문장과 값만 본다. 범위와 메모의 소수도 측정 파일 어딘가에 있어야 한다."""
    files = [load(f"harp/{n}.json") for n in ("patch_results", "sample_check", "export_matrix", "regliss_check")]
    known = [abs(x) for f in files for x in (*ike_validate.leaf_floats(f), *ike_validate.ms_as_seconds(f))]
    for c in DATA["claims"]:
        if c["tier"] == "M":
            for t in ike_validate.text_decimals([c["scope"], c.get("notes", "")]):
                assert t == "0.5" or any(abs(x - float(t)) <= 0.5 * 10 ** -len(t.split(".")[1]) + 1e-9 for x in known), (c["id"], t)


def test_sample_shift_and_recording_ends():
    """HRP-P-004의 이동 폭과 HRP-E-005의 '녹음 길이' 구간을 원본 표에서 다시 계산한다."""
    s = load("harp/sample_check.json")["samples"]
    assert (max(x["root"] - x["keys"][0] for x in s), max(x["keys"][1] - x["root"] for x in s)) == (2, 1)
    decay = load("harp/patch_results.json")["render_checks"]["PE-07"]["by_keyswitch"]["None"]["decay_ms_by_key"]
    v = next(c for c in DATA["claims"] if c["id"] == "HRP-E-005")["approved_value"]
    for k, d in decay.items():
        x = next(x for x in s if x["keys"][0] <= int(k) <= x["keys"][1])
        left = x["seconds"] * 2 ** ((x["root"] - int(k)) / 12) - d["-40"] / 1000
        assert (left < 0.5) == (int(k) <= 46) == (k in v["recording_end_ms"])
