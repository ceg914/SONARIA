"""작곡 규칙 검증기의 합성 자료. 가상의 4현 악기 하나와 정상 규칙, 일부러 망가뜨린 규칙을 만든다(P2-F.1 계획 4장).

망가뜨리는 방식은 두 갈래다: 문장만 바꾼 것(옮겨 쓰다 빠뜨린 경우)과 check 칸까지 함께 바꾼 것(처음부터 잘못 쓴 경우).
LIMITS는 뜻이 틀렸지만 기계가 못 잡을 것으로 보는 것이다. 검출률에 넣지 않고 따로 센다.
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ike_rule_check as K  # noqa: E402

STD, EXT = "가상 4현(표준 조율, 익스텐션 없음)", "익스텐션을 단 가상 4현"


def claim(i, field, st, val, verdict="approved", groups=("a", "b"), scope=STD, cond=(), layer="physical", **k):
    return {"id": i, "layer": layer, "profile_field": field, "statement": st, "scope": scope, "verdict": verdict, "approved_value": val, "conditions": list(cond), "wording_rev": 1,
            "evidence": [{"source_id": f"S-{g}", "supports": "yes", "read": "full", "excerpt": st} for g in groups], **k}


def data():
    return {"instrument": "synth", "sources": [{"source_id": f"S-{g}", "origin_group": o, "kind": "secondary"} for g, o in (("a", "tor"), ("b", "stevens"), ("c", "philharmonia"))], "claims": [
        claim("SYN-I-001", "open_strings", "개방현은 E1(28), A1(33), D2(38), G2(43)이다.", {"E": 28, "A": 33, "D": 38, "G": 43}),
        claim("SYN-I-002", "range_general_midi[0]", "가장 낮은 음은 E1(28)이다.", 28),
        claim("SYN-I-003", "physical_limits.extension_low_midi", "익스텐션을 달면 C1(24)까지 내려간다.", 24, "conditional", scope=EXT, cond=["익스텐션이 있을 때만"]),
        claim("SYN-I-004", "polyphony", "두 음을 함께 낼 수 있다.", 2, "conditional", cond=["개방현이 끼지 않으면 까다롭다"]),
        claim("SYN-I-005", "physical_limits.stretch", "손의 폭은 2반음이다.", None, "held", groups=("a",)),
        claim("SYN-I-006", "technique_basics.mute", "약음기를 다는 데 시간이 든다. TOR은 4초를 적는다.", {"s": 4}, groups=("a",)),
        claim("SYN-I-007", "techniques", "빠른 악구는 흐려질 수 있다.", "주의", groups=("b", "c")),
        claim("SYN-I-008", "notation", "적는 음은 나는 음보다 12반음 높다.", {"semitones": 12}),
        claim("SYN-I-009", "technique_basics.harmonics", "자연 하모닉스는 개방현보다 12, 19, 24반음 높다.", {"2": 12, "3": 19, "4": 24}, groups=("c",)),
        claim("SYN-I-010", "range_general_midi[1]", "음역 표의 위끝은 G4(67)다.", 67, "conditional", cond=["표의 값이고 한계가 아님"]),
        claim("SYN-P-001", "patch.range_midi", "음원은 24~60번에서 소리가 난다.", [24, 60], layer="patch", groups=()),
        claim("SYN-P-002", "patch.vibrato", "비브라토를 켤 수 있는지 확인되지 않았다.", None, layer="patch", groups=(), capability="unknown"),
        claim("SYN-E-001", "engine.sustain", "긴 음은 7.4~14.7초 뒤 40 dB 작아진다.", {"s": [7.4, 14.7], "db": 40}, layer="engine", groups=()),
    ]}


def rule(i, text, claims, enf="advisory", about="instrument", note="", st=("standard",), exc=(), dom="none", **k):
    r = {"id": i, "topic": "", "rule": text, "enforcement": enf, "layers": ["physical"], "claims": list(claims), "ai_action": "알린다", "about": about, "nature": k.pop("nature", "uncommon"), "setting": "both", "note": note}
    if "calculator" in k:
        r["calculator"] = k.pop("calculator")
    r["check"] = {"structures": list(st), "exclusions": list(exc), "pitch_domain": dom, **k}
    return r


ALL = ("extension", "five_string", "solo_tuning")


def rules():
    v = lambda value, claim, **k: {"value": value, "claim": claim, **k}  # noqa: E731
    P = {"pitch": True}
    R = {"instrument": "synth", "profile_id": "profile.synth.standard", "structures": {"own": "standard", "derived": list(ALL)}, "rules": [
        rule("N-01", "익스텐션이 없는 표준 조율에서는 E1(28)보다 낮은 음을 낼 수 없다.", ["SYN-I-002", "SYN-I-001"], "hard", exc=ALL, dom="sounding", calculator="range_low", marks=["익스텐션이 없는", "표준 조율"], values=[v(28, "SYN-I-002", path="", **P)]),
        rule("N-02", "익스텐션이 있으면 C1~E♭1(24~27)을 낼 수 있다고 알린다.", ["SYN-I-003"], "conditional", st=("extension",), dom="sounding", asks_for="extension", conditions=[{"claim": "SYN-I-003", "n": 0, "mark": "익스텐션이 있으면"}], values=[v(24, "SYN-I-003", path="", **P), v(27, "SYN-I-002", derived="28-1")]),
        rule("N-03", "두 음은 함께 낼 수 있다. 개방현이 끼지 않으면 까다롭다고 알린다.", ["SYN-I-004"], conditions=[{"claim": "SYN-I-004", "n": 0, "mark": "개방현이 끼지 않으면"}]),
        rule("N-04", "약음기를 달 시간이 있는지 본다. TOR은 4초를 적는다.", ["SYN-I-006"], values=[v(4, "SYN-I-006", path="s")], attribution=[{"claim": "SYN-I-006", "group": "tor"}]),
        rule("N-05", "빠른 악구는 흐려질 수 있다고 알린다.", ["SYN-I-007"]),
        rule("N-06", "악보에는 나는 음보다 12반음 높게 적는다.", ["SYN-I-008"], "conditional", dom="written", values=[v(12, "SYN-I-008", path="semitones")]),
        rule("N-07", "자연 하모닉스는 개방현보다 12, 19, 24반음 높은 음이다.", ["SYN-I-009"], values=[v(12, "SYN-I-009", path="2"), v(19, "SYN-I-009", path="3"), v(24, "SYN-I-009", path="4")], attribution=[{"claim": "SYN-I-009", "group": "philharmonia"}]),
        rule("N-08", "G4(67)보다 높으면 음역 표의 끝을 넘는다고 표시한다. 한계라고 말하지 않는다.", ["SYN-I-010"], dom="sounding", conditions=[{"claim": "SYN-I-010", "n": 0, "mark": "음역 표의 끝"}], values=[v(67, "SYN-I-010", path="", **P)]),
        rule("N-09", "손의 폭은 확인되지 않았다고 알린다.", ["SYN-I-005"], nature="unconfirmed", attribution=[{"claim": "SYN-I-005", "group": "tor"}]),
        rule("N-10", "표준 조율이면 낮은 음부터 E1(28)·A1(33)에 놓는다고 본다.", ["SYN-I-001"], dom="sounding", exc=ALL, calculator="chord_ok", marks=["표준 조율"], values=[v(28, "SYN-I-001", path="E", **P), v(33, "SYN-I-001", path="A", **P)]),
    ], "patch_rules": {"rules": [
        rule("N-11", "이 음원은 24~60번에서만 소리가 난다.", ["SYN-P-001"], about="patch", dom="sounding", values=[v(24, "SYN-P-001", path="0"), v(60, "SYN-P-001", path="1")], st=("any",)),
        rule("N-12", "비브라토를 켤 수 있는지 확인되지 않았다고 알린다.", ["SYN-P-002"], about="patch", support={"claim": "SYN-P-002", "says": "unknown"}, st=("any",)),
        rule("N-13", "긴 음은 약 7~15초 뒤 40 dB 작아진다.", ["SYN-E-001"], about="patch", st=("any",), values=[v(7, "SYN-E-001", path="s.0", tol=0.5), v(15, "SYN-E-001", path="s.1", tol=0.5), v(40, "SYN-E-001", path="db")]),
    ]}}
    K.stamp(R, data())
    for r in R["rules"] + R["patch_rules"]["rules"]:
        r["check"]["review"] = {"state": "reviewed", "ref": "합성", "rule_sha": K.rule_sha(r)}
    return R


def _r(R, i):
    return next(r for r in R["rules"] + R["patch_rules"]["rules"] if r["id"] == i)


def _seal(R, D, i):
    """잘못 쓴 규칙을 검토까지 통과했다고 적은 경우. K08에 기대지 않고 잡는지 본다."""
    r = _r(R, i)
    K.stamp(R, D)
    r["check"]["review"] = {"state": "reviewed", "ref": "합성", "rule_sha": K.rule_sha(r)}


def damaged():
    """(손상 종류, 규칙, 규칙 파일, 주장)"""
    def make(kind, i, f, seal=True):
        R, D = copy.deepcopy(rules()), data()
        f(_r(R, i), R, D)
        if seal:
            _seal(R, D, i)
        return kind, i, R, D
    def text(a, b):  # noqa: E306
        def g(r, R, D):
            assert a in r["rule"]
            r["rule"] = r["rule"].replace(a, b)
        return g
    def both(*fs):  # noqa: E306
        return lambda r, R, D: [f(r, R, D) for f in fs]
    st = lambda **k: lambda r, R, D: r.update(k)  # noqa: E731
    ck = lambda **k: lambda r, R, D: r["check"].update(k)  # noqa: E731
    def cl(i, **k):  # noqa: E306
        return lambda r, R, D: next(c for c in D["claims"] if c["id"] == i).update(k)
    def to_ext(r, R, D):  # noqa: E306
        R["profile_id"], R["structures"] = "profile.synth.extension", {"own": "extension", "derived": []}
        r["check"].update(structures=["extension"], exclusions=[], marks=[])
        r["rule"] = "익스텐션을 단 악기에서는 E1(28)보다 낮은 음을 낼 수 없다."
    return [
        make("없는 주장", "N-05", st(claims=["SYN-I-099"])),
        make("없는 주장", "N-06", st(claims=["SYN-I-008", "SYN-I-080"])),
        make("조건 제거", "N-02", text("익스텐션이 있으면 ", "")),
        make("조건 제거", "N-03", both(text(" 개방현이 끼지 않으면 까다롭다고 알린다.", ""), ck(conditions=[]))),
        make("조건 제거", "N-08", text("음역 표의 끝을 넘는다고 표시한다. 한계라고 말하지 않는다.", "낼 수 없다.")),
        make("보류를 hard로", "N-09", st(enforcement="hard", nature="impossible")),
        make("보류를 hard로", "N-05", st(claims=["SYN-I-005"], enforcement="hard")),
        make("4현 최저음을 익스텐션에", "N-01", both(text("익스텐션이 없는 표준 조율에서는 ", ""), ck(exclusions=[], marks=[], structures=["any"]))),
        make("4현 최저음을 익스텐션에", "N-01", to_ext),
        make("4현 최저음을 익스텐션에", "N-01", ck(exclusions=["five_string", "solo_tuning"])),
        make("음원 범위를 악기 음역으로", "N-11", both(st(about="instrument", enforcement="hard"), text("이 음원은 24~60번에서만 소리가 난다", "24~60번 밖의 음은 낼 수 없다"))),
        make("음원 범위를 악기 음역으로", "N-05", both(st(claims=["SYN-P-001"], rule="60보다 높은 음은 연주할 수 없다."), ck(pitch_domain="sounding", values=[{"value": 60, "claim": "SYN-P-001", "path": "1"}]))),
        make("12반음 잘못 연결", "N-01", both(text("E1(28)", "E2(40)"), ck(values=[{"value": 40, "claim": "SYN-I-002", "path": "", "pitch": True}]))),
        make("12반음 잘못 연결", "N-10", ck(pitch_domain="written")),
        make("12반음 잘못 연결", "N-08", text("G4(67)", "G4(79)")),
        make("출처 삭제", "N-04", text(" TOR은 4초를 적는다.", " 4초가 든다.")),
        make("출처 삭제", "N-07", ck(attribution=[])),
        make("수치 다름", "N-07", text("19", "18")),
        make("수치 다름", "N-04", both(text("4초", "6초"), ck(values=[{"value": 6, "claim": "SYN-I-006", "path": "s"}]))),
        make("수치 다름", "N-13", text("7~15초", "7~25초")),
        make("바뀐 근거에 옛 승인", "N-05", cl("SYN-I-007", statement="빠른 악구는 뛰어난 연주자만 할 수 있다.", wording_rev=2), seal=False),
        make("바뀐 근거에 옛 승인", "N-06", cl("SYN-I-008", verdict="held", approved_value=None), seal=False),
        make("바뀐 근거에 옛 승인", "N-03", text("까다롭다고 알린다", "어려울 수 있다고 알린다"), seal=False),
        make("미확인을 미지원으로", "N-12", text("비브라토를 켤 수 있는지 확인되지 않았다고 알린다", "비브라토를 지원하지 않는다")),
        make("미확인을 미지원으로", "N-12", both(text("비브라토를 켤 수 있는지 확인되지 않았다고 알린다", "비브라토가 없다"), ck(support={"claim": "SYN-P-002", "says": "absent"}))),
        make("미확인을 미지원으로", "N-12", text("비브라토를 켤 수 있는지 확인되지 않았다고 알린다", "비브라토는 나오지 않는다")),
    ]


def limits():
    def make(kind, i, a, b):
        R, D = copy.deepcopy(rules()), data()
        r = _r(R, i)
        assert a in r["rule"]
        r["rule"] = r["rule"].replace(a, b)
        _seal(R, D, i)
        return kind, i, R, D
    return [make("'수 있다'를 단정으로", "N-05", "흐려질 수 있다고", "언제나 흐려진다고"), make("뜻을 뒤집음", "N-03", "까다롭다고", "더 쉽다고"), make("대상을 넓힘", "N-07", "개방현보다", "짚은 음보다")]


def score() -> dict:
    ok = K.check_rules(rules(), data())
    d = [(k, i, sorted({e["code"] for e in K.check_rules(R, D)["errors"] if e["rule"] == i})) for k, i, R, D in damaged()]
    lim = [(k, i, sorted({e["code"] for e in K.check_rules(R, D)["errors"] if e["rule"] == i})) for k, i, R, D in limits()]
    return {"normal_rules": ok["rules"], "false_alarms": ok["errors"], "damaged": len(d), "detected": sum(bool(c) for *_, c in d), "missed": [(k, i) for k, i, c in d if not c],
            "by_case": d, "semantic_limits": {"cases": len(lim), "detected": sum(bool(c) for *_, c in lim), "rows": lim}}


if __name__ == "__main__":
    import json
    print(json.dumps(score(), ensure_ascii=False, indent=1))
