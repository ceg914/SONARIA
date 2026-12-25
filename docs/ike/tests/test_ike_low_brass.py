"""트롬본·튜바 데이터의 시험(P2-E2)."""
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_low_brass_rules as B  # noqa: E402
import ike_gate  # noqa: E402
import ike_release  # noqa: E402
from ike_rules import check_rules  # noqa: E402

load = lambda p: json.loads((IKE / p).read_text(encoding="utf-8"))  # noqa: E731
BOTH = pytest.mark.parametrize("i", ["trombone", "tuba"])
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
    assert set(v) == out(i) | set(r["after_limit"]["held"]) - {k for k in r["after_limit"]["held"] if k not in v}


@BOTH
def test_everything_changed_was_read_again(i):
    r, c = load(f"{i}/review.json"), by(i)
    read = {}
    for x in r["reread"]:
        read |= {**x["claims"], **x["rules"]}  # 뒤에 읽은 판정이 앞의 것을 덮는다
    k = r["correction"]
    changed = set(k["reworded_after_review"] + k["evidence_or_condition_changed"] + k["patch"]["changed"] + k["rules"]["changed"])
    rules = load(f"{i}/composition_rules.json")
    changed |= {x["id"] for x in rules["rules"] + rules["patch_rules"]["rules"] if "history" in x}
    changed |= {x["id"] for x in load(f"{i}/patch/patch_claims.json")["claims"] if "history" in x}
    left = r["after_limit"]  # 재검토 두 번을 다 쓴 뒤 남은 것. 숨기지 않고 이름을 적어 둔다
    rest = {x for x in changed if read[x]["verdict"] != "agree"}
    assert rest <= set(left["held"] + left["adopted_without_reread"] + left["removed_rules"])
    assert all(c[x]["verdict"] == "held" for x in left["held"])
    assert not {x["id"] for x in rules["rules"]} & set(left["removed_rules"])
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


def test_no_transposition_and_the_ends_of_the_range():
    t, u = by("trombone"), by("tuba")
    assert t["TBN-I-001"]["approved_value"] == u["TUB-I-001"]["approved_value"] == 0
    assert (t["TBN-I-002"]["approved_value"], t["TBN-I-003"]["approved_value"], t["TBN-I-006"]["approved_value"]) == (34, 40, [35, 39])
    assert (u["TUB-I-004"]["approved_value"], u["TUB-I-005"]["approved_value"]) == (26, 65)
    assert t["TBN-I-004"]["verdict"] == "held" and B.zone(75, "trombone").endswith("(위끝 미확인)")
    assert [B.zone(n, "trombone") for n in (34, 35, 39, 40)] == ["페달 톤", "F 밸브 없이는 없는 음", "F 밸브 없이는 없는 음", "음역 안"]


@BOTH
def test_rule_search(i):
    r = load(f"{i}/rule_search.json")
    assert r == json.loads(json.dumps(B.run(i), ensure_ascii=False))
    assert not any(v.get("blocks_possible") or v.get("passes_impossible") for v in r["results"].values())
    assert B.seconds_needed("breath") is None


def test_slide_calculator_on_the_examples_in_the_sources():
    assert not B.slide_gliss(51, 54)  # TOR: D♯3-F♯3은 어느 배음에서도 이을 수 없다
    assert B.slide_gliss(40, 46) and not B.slide_gliss(40, 47)  # 한 배음에서 증4도까지
    assert sorted(p for p, _ in B.positions(58)) == [1, 5] and not B.positions(37)


def test_calculator_catches_a_wrong_slide():
    old = B.POSITIONS
    try:
        B.POSITIONS = 6  # F 밸브를 쓸 때의 자리 수를 잘못 넣으면 정답 모형과 어긋나야 한다
        assert B.run("trombone")["results"]["슬라이드 글리산도"]["blocks_possible"]
    finally:
        B.POSITIONS = old


def test_tuba_key_is_undecided_and_has_no_fingering():
    c = by("tuba")["TUB-I-002"]
    assert c["verdict"] == "held" and c["hold_reason"] == "unresolved_conflict" and c["approved_value"] is None
    assert B.fingering(41) is None and not any("TUB-I-002" in x["claims"] for x in load("tuba/composition_rules.json")["rules"])


def test_common_needs_all_four_instruments():
    p = load("common/brass.json")
    every = {k: c["verdict"] for i in ("trumpet", "horn", "trombone", "tuba") for k, c in by(i).items()}
    assert p["status"] == "common_decided" and len(p["candidates"]) == 10
    for x in p["candidates"]:
        per = [[every[c] for c in x["claims"] if c.startswith(k)] for k in ("TRP", "HRN", "TBN", "TUB")]
        assert x["common"] == all(v and set(v) == {"approved"} for v in per), x["id"]
    assert [x["id"] for x in p["candidates"] if x["common"]] == ["BRS-01", "BRS-05"]


def test_patch_statements_match_the_measurements():
    m = lambda i, n, c, k="None": load(f"{i}/patch/{n}.json")["render_checks"][c]["by_keyswitch"][k]  # noqa: E731
    P = {c["id"]: c["statement"] for i in ("trombone", "tuba") for c in load(f"{i}/patch/patch_claims.json")["claims"]}
    span = lambda i, n, f: [round(g(v[f] for v in m(i, n, "PE-07")["keys"].values()), 1) for g in (min, max)]  # noqa: E731
    num = lambda s, u: [float(x) for x in re.findall(r"([\d.]+)~([\d.]+)" + u, s) for x in x]  # noqa: E731
    assert num(P["TBN-E-002"], "초") == sum((span("trombone", n, f) for f in ("last_sound_s", "max_sustain_s") for n in ("tb_sus", "tb_vib")), [])
    assert num(P["TUB-E-002"], "초") == sum((span("tuba", "tu_sus", f) for f in ("last_sound_s", "max_sustain_s")), [])
    cents = lambda n, c: str(m("tuba", n, "PE-02")["over_20"][c]).lstrip("-")  # noqa: E731
    assert cents("tu_sus", "29") in P["TUB-E-001"] and cents("tu_sus", "31") in P["TUB-E-001"] and cents("tu_stac", "30") in P["TUB-E-001"]
    assert len(m("tuba", "tu_stac", "PE-02")["over_20"]) == 6 and "6건반" in P["TUB-E-001"]
    drop = [-m("trombone", n, "PE-04")["keys"][k]["layer_step_db"]["63"] for n, k in (("tb_sus", "36"), ("tb_stac", "36"), ("tb_stac", "52"), ("tb_stac", "67"))]
    assert "10.1 dB" in P["TBN-E-005"] and round(drop[0], 1) == 10.1 and (round(min(drop[1:]), 1), round(max(drop[1:]), 1)) == (4.8, 5.3)
    for i, n, d in (("trombone", "tb_sus", P["TBN-E-006"]), ("trombone", "tb_vib", P["TBN-E-006"]), ("trombone", "tb_stac", P["TBN-E-006"]), ("tuba", "tu_stac", P["TUB-E-006"])):
        assert f"{round(m(i, n, 'PE-09')['worst_adjacent_db'], 1)} dB" in d or f"{m(i, n, 'PE-09')['worst_adjacent_db'] + 1e-6:.1f} dB" in d
    r6 = next(x["rule"] for x in load("trombone/composition_rules.json")["patch_rules"]["rules"] if x["id"] == "TBP-R-06")
    assert "36번" in r6 and "10.1 dB" in r6
    for f in ("trombone/patch/tb_sus_export.json", "tuba/patch/tu_sus_export.json"):
        c = next(iter(next(iter(load(f)["engines"].values()))["patches"].values()))["cases"].values()
        assert sum(x["exports"] for x in c) == 178 and not any(x["different_from_truth"] or x["reported_done_but_wrong"] for x in c)


def test_nobody_has_listened_yet():
    k = load("trombone/listening_key.json")
    assert k["status"] == "미실시" and k == load("tuba/listening_key.json") and len(k["files"]) == 9
