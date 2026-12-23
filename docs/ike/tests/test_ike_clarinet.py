"""클라리넷 데이터와 규칙의 시험.

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_clarinet.py
"""
import copy
import json
import re
import struct
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_clarinet_rules as R  # noqa: E402
import ike_release  # noqa: E402
import ike_sf2_info  # noqa: E402
import ike_validate  # noqa: E402
from ike_rules import check_rules, found  # noqa: E402

load = lambda n: json.loads((IKE / n).read_text(encoding="utf-8"))  # noqa: E731
DATA, RULES, SOUND = load("clarinet/research.json"), load("clarinet/composition_rules.json"), load("clarinet/sound_status.json")
C = {c["id"]: c for c in DATA["claims"]}
TOPICS = {  # 사용자가 적은 14항목 → 그 항목을 다루는 필드 머리말
    "이조·기보 음역": ("transposition_semitones", "notation"), "실제 음역": ("range_general_midi",), "음역별 음색": ("expression.timbre",), "호흡·프레이징": ("breath",),
    "레지스터 전환": ("structure.break", "structure.register", "physical_limits.break"), "운지": ("physical_limits.awkward_fingerings", "structure.register_fingering"),
    "레가토·스타카토": ("legato", "staccato"), "반복음·텅잉": ("single_tongue", "double_tongue", "physical_limits.repetition"), "트릴": ("trill",), "비브라토": ("vibrato",),
    "글리산도": ("glissando",), "다이내믹": ("expression.dynamic", "subtone"), "난이도": ("difficulty",), "관현악·판타지": ("expression.orchestral", "expression.fantasy")}


@pytest.mark.parametrize("topic", TOPICS)
def test_every_requested_topic_has_a_claim_or_a_hold(topic):
    for want in TOPICS[topic]:
        assert any(c["profile_field"].startswith(want) or c.get("technique") == want for c in DATA["claims"]), want


def test_direct_evidence_names_the_clarinet_type():
    """종류를 밝히지 않은 인용문은 직접 진술(yes)이 될 수 없다. 다른 종류의 값은 종류를 나누는 주장에만 쓴다."""
    for c in DATA["claims"]:
        for e in c["evidence"]:
            head = e["note"].split(":")[0]
            assert head.startswith("종류 "), (c["id"], e["note"])
            if e["supports"] == "yes":
                assert not head.startswith(("종류 밝히지 않음", "종류 목관")), c["id"]
                if c["id"] != "CLR-I-007":
                    assert head.startswith(("종류 B♭", "종류 클라리넷 전체")) and "베이스" not in head.split("(")[0], c["id"]


def test_written_and_sounding_pitch_agree_everywhere():
    assert R.to_written(50) == 52 and R.to_sounding(85) == 83
    b, h = C["CLR-I-010"]["approved_value"], C["CLR-I-019"]["approved_value"]
    assert [R.to_sounding(m) for m in b["written_midi"]] == b["sounding_midi"]
    assert R.to_sounding(h["written_from"]) == h["sounding_from"]
    assert all(R.to_sounding(R.to_written(m)) == m for m in range(128))


@pytest.mark.parametrize("cid,wrong", [("CLR-I-004", 52), ("CLR-I-006", 96), ("CLR-I-006", 82)])
def test_validator_catches_written_pitch_stored_as_sounding(cid, wrong):
    """적는 음을 나는 음 칸에 넣은 값과, 옥타브가 틀린 값."""
    codes = lambda d: [x["claim"] for x in ike_validate.manual_items(d) if x["code"] == "V01"]  # noqa: E731
    assert codes(DATA) == []
    d = copy.deepcopy(DATA)
    next(c for c in d["claims"] if c["id"] == cid)["approved_value"] = {"midi": wrong}
    assert codes(d) == [cid]


def test_rules_stay_within_claims_and_modes():
    assert R.check_extra(RULES) == []
    assert check_rules(RULES, DATA) == []


def test_rule_checks_catch_mistakes():
    for change, word in ((lambda r: r["rules"][0]["modes"].update(free="거절한다"), "자유 모드"), (lambda r: r["rules"][6].update(enforcement="conditional"), "musical"),
                         (lambda r: r["rules"][3].update(enforcement="hard"), "hard"), (lambda r: r["unconfirmed"][0].update(why=""), "미확인")):
        r = copy.deepcopy(RULES)
        change(r)
        assert any(word in x for x in R.check_extra(r)), word


def test_no_counterexample_and_search_catches_wrong_numbers(monkeypatch):
    saved = load("clarinet/rule_search.json")
    assert R.checks() == saved["checks"] and not any(found(v) for k, v in saved["checks"].items() if "1판" not in k)
    monkeypatch.setattr(R, "BREAK", 70)  # 적는 음과 나는 음을 섞은 경우
    assert found(R.checks()["CLR-R-09"])
    monkeypatch.setattr(R, "LOWEST", 49)  # A 클라리넷의 최저음을 쓴 경우
    assert found(R.checks()["CLR-R-01"])
    monkeypatch.setattr(R, "HARD_HIGH", 85)
    assert found(R.checks()["CLR-R-04"])
    monkeypatch.setattr(R, "written_key", lambda f: f - 10)  # 처음에 있던 계산 오류
    assert found(R.checks()["CLR-R-02 조표"])


def test_sound_facts_live_with_the_measured_patch_only():
    """실제 녹음은 하나뿐이고 잰 값은 그 패치에만 있다. 악기 지식에는 음원 이야기가 없고 GM 음색은 여전히 대체 음색이다."""
    real, = SOUND["installed_real_recordings"]
    assert SOUND["state"] == "real_recording_measured" and real["listening"] == "미실시" and real["clarinet_type"].startswith("미확인")
    assert all(c["layer"] in ("physical", "performance") for c in DATA["claims"])
    assert all((r["patch"], r["engine"], r["usable"]) == ("unknown", "unknown", "unknown") for r in DATA["capability_matrix"])
    for p in load("common/knowledge_map.json")["patches"]:
        if p["knowledge"] == DATA["profile_id"]:
            if p["patch_id"] == real["patch_id"]:
                assert (p["sha256"], p["measurement"], p["claims"]) == (real["sha256"], real["measured"], real["claims"])
            else:
                assert p["kinship"] == "substitute" and p["measurement"] is None


def test_patch_claims_and_rules_come_from_the_measurement():
    """문장은 틀이 찍은 그대로이고, 사람이 쓴 음원 규칙의 숫자는 그 문장이나 측정 파일에 있다."""
    import ike_templates as T
    m, saved = load("clarinet/patch_results_ks.json"), load("clarinet/patch_claims_ks.json")["claims"]
    made = T.claims(m, prefix="CLK", source="SRC-CLARINET-KS", measured_in="docs/ike/clarinet/patch_results_ks.json", scope="Clarinet-KS.sfz, 오프라인 렌더", date="2026-12-23", by="ike_templates.py")
    assert [(c["id"], c["statement"], c["approved_value"]) for c in made] == [(c["id"], c["statement"], c["approved_value"]) for c in saved]
    by, art = {c["id"]: c["statement"] for c in saved}, m["articulations"][0]
    allowed = " ".join(map(str, art["sample_seconds"]))
    for r in RULES["patch_rules"]["rules"]:
        text = allowed + " " + " ".join(by[i] for i in r["claims"])
        numbers = set(re.findall(r"\d+(?:\.\d+)?", r["rule"].replace("Clarinet-KS.sfz", "")))
        if r["id"] == "CLK-R-04":  # 두 자리까지 적은 경계의 감소
            steps = m["render_checks"]["PE-04"]["by_keyswitch"]["36"]["keys"]
            assert sorted(-v["layer_step_db"]["84"] for v in steps.values())[::2] == [6.68, 7.69]
        assert numbers <= set(re.findall(r"\d+(?:\.\d+)?", text)) | {"83"}, (r["id"], numbers)
        assert (r["about"], r["nature"], r["enforcement"]) == ("patch", "sound", "advisory") and not re.search("고친다|옮긴다|거절", r["modes"]["free"])


def test_new_recordings_check_the_pitch_method():
    p = load("clarinet/pitch_recordings.json")
    assert (p["recordings"], p["right"]) == (97, {"pe02": 95, "loud": 96})


def test_held_core_fields_are_restricted():
    app = ike_release.application(DATA)
    held = {f for f in ("transposition_semitones", "range_general_midi", "polyphony") if not all(
        any(C[i]["verdict"] in ("approved", "conditional") for i in C if C[i]["profile_field"] == f + p) for p in (("[0]", "[1]") if f.startswith("range") else ("",)))}
    assert held and all(app[f]["status"] == "restricted" for f in held)
    # 음역이 제한 상태인 동안 규칙은 스스로 옥타브를 옮기지 않는다
    if app["range_general_midi"]["status"] == "restricted":
        for r in RULES["rules"]:
            assert "옥타브" not in r["ai_action"] or "스스로 옥타브를 옮기지 않는다" in r["ai_action"], r["id"]


def test_first_rule_wording_had_counterexamples():
    """비교 검토가 찾은 반례: 12도 진행은 경계를 걸쳐도 손가락을 여럿 움직이지 않는다."""
    c = R.checks()
    assert found(c["CLR-R-06 (1판 문장)"]) == 14 and not found(c["CLR-R-06"])


def test_release_is_built_from_the_claims():
    out = load("clarinet/clarinet_approved.json")
    assert ike_release.build(DATA, out["generated_from"]) == out


def tiny_sf2(tmp_path, pad: bytes) -> Path:
    """음색 하나, 샘플 하나짜리 SF2. pad: 홀수 길이 덩어리 뒤의 채움."""
    ck = lambda n, b: n + struct.pack("<I", len(b)) + b  # noqa: E731
    name = lambda s: s.encode().ljust(20, b"\0")  # noqa: E731
    pdta = b"".join((ck(b"phdr", name("Clar") + struct.pack("<HHH3I", 71, 0, 0, 0, 0, 0) + name("EOP") + struct.pack("<HHH3I", 0, 0, 1, 0, 0, 0)), ck(b"pbag", struct.pack("<4H", 0, 0, 1, 0)), ck(b"pmod", b""),
                     ck(b"pgen", struct.pack("<HH", 41, 0) + b"\0" * 4), ck(b"inst", name("I") + struct.pack("<H", 0) + name("EOI") + struct.pack("<H", 1)), ck(b"ibag", struct.pack("<4H", 0, 0, 3, 0)), ck(b"imod", b""),
                     ck(b"igen", struct.pack("<HBB", 43, 50, 60) + struct.pack("<HH", 54, 1) + struct.pack("<HH", 53, 0) + b"\0" * 4),
                     ck(b"shdr", name("S") + struct.pack("<5IBbHH", 0, 22050, 0, 0, 44100, 55, 0, 0, 1) + name("EOS") + b"\0" * 26)))
    body = b"sfbk" + ck(b"LIST", b"INFO" + ck(b"INAM", b"t\0")) + ck(b"LIST", b"sdta" + ck(b"smpl", b"x" * 5)) + pad + ck(b"LIST", b"pdta" + pdta)
    p = tmp_path / "t.sf2"
    p.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    return p


@pytest.mark.parametrize("pad", [b"\0", b""])
def test_sf2_reader(tmp_path, pad):
    d = ike_sf2_info.inspect(tiny_sf2(tmp_path, pad), 71)
    assert d["regions"] == [{"instrument": "I", "sample": "S", "keys": [50, 60], "velocities": [0, 127], "root": 55, "rate": 44100, "seconds": 0.5, "looped": True}]
