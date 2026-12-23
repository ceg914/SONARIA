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
