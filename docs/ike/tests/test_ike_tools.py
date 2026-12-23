"""IKE 검증 도구 시험. 정상 데이터 하나와, 프로토콜 11장의 코드마다 일부러 망가뜨린 데이터.

  python -m pytest -q -p no:cacheprovider docs/ike/tests
음원·원문 캐시·네이티브 엔진이 없어도 돈다(합성 데이터만 쓴다).
"""
import copy
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_fetch  # noqa: E402
import ike_patch_probe as probe  # noqa: E402
import ike_release  # noqa: E402
import ike_validate as V  # noqa: E402

TEXT = {
    "alpha": "Testhorn guide\nThe lowest note of the testhorn is C4, and the highest usual note is C7. The testhorn can\u00a0play flutter tongue easily.",
    "beta": "The testhorn range runs from C4 up to C7 in ordinary parts. Players of the testhorn use flutter tongue in modern works.",
    "wiki": "The testhorn is a horn. It is written in the treble clef by nearly every composer who has used it since 1900.",
}
SHA = "a" * 64
PC = "scientific"


def ev(src, excerpt, supports="yes", **k):
    return {"source_id": src, "locator": "본문", "read": "full", "supports": supports, "excerpt": excerpt, "excerpt_type": "sentence", "pitch_convention": PC, **k}


def meas(**k):
    return {"source_id": "SRC-PATCH", "locator": "파일", "read": "full", "supports": "yes", "method": "검사", "script": "docs/ike/tools/ike_patch_probe.py", **k}


def hist(to):
    return [{"date": "2026-01-01", "type": "created", "from": None, "to": to, "reason": "시험", "by": "t", "criteria_version": "v2", "cause": "none"}]


def claim(cid, layer, field, statement, evidence, value, **k):
    c = {"id": cid, "layer": layer, "profile_field": field, "tier": V.tier_for(layer, field), "claim_type": "fact", "statement": statement, "scope": "시험 악기",
         "basis": "direct", "premises": [], "evidence": evidence, "conflicts": [], "verdict": "approved", "approved_value": value, "conditions": [], "wording_rev": 1,
         "review": {"state": "script" if layer in ("patch", "engine") else "reviewed", "wording_rev": 1}, "history": None}
    if c["tier"] == "T1":
        c["review"]["blind"] = {"question": "Q1", "match": "same", "ref": "blind.json", "independence": "full"}
    c.update(k)
    c["history"] = c["history"] or hist(c["verdict"])
    return c


def make():
    txt = lambda k: hashlib.sha256(V.norm(TEXT[k]).encode()).hexdigest()  # noqa: E731
    src = lambda i, k, kind, g: {"source_id": i, "title": f"문서 {k}", "url": f"https://example.org/{k}", "kind": kind, "origin_group": g, "accessed": "2026-01-01", "cache_stem": k, "text_sha256": txt(k)}  # noqa: E731
    eng = {"name": "sfizz", "version": "1", "conditions": "오프라인"}
    return {
        "schema": "ike.claims.v2", "instrument": "testhorn", "profile_id": "p", "default_subject": "시험 악기", "criteria_version": "v2", "revision": 1,
        "baseline": {"frozen_files": {"docs/ike/tools/ike_fetch.py": hashlib.sha256((IKE / "tools" / "ike_fetch.py").read_bytes()).hexdigest()}},
        "limitations": ["시험용"],
        "sources": [src("SRC-A", "alpha", "secondary", "a"), src("SRC-B", "beta", "primary", "b"), src("SRC-W", "wiki", "tertiary", "wikipedia"),
                    {"source_id": "SRC-PATCH", "title": "patch.sfz", "url": "patch.sfz", "kind": "repo_measurement", "origin_group": "repo", "accessed": "2026-01-01", "file_sha256": SHA}],
        "claims": [
            claim("TST-I-001", "physical", "range_general_midi[0]", "최저음은 C4(MIDI 60)다.", [ev("SRC-A", "The lowest note of the testhorn is C4"), ev("SRC-B", "The testhorn range runs from C4 up to C7")], {"midi": 60, "note": "C4"}),
            claim("TST-I-002", "physical", "range_general_midi[1]", "최고음은 C7(MIDI 96)이다.", [ev("SRC-A", "the highest usual note is C7"), ev("SRC-B", "The testhorn range runs from C4 up to C7")], {"midi": 96, "note": "C7"}),
            claim("TST-I-003", "performance", "techniques", "플러터 텅잉이 가능하다.", [ev("SRC-A", "The testhorn can play flutter tongue easily"), ev("SRC-B", "Players of the testhorn use flutter tongue in modern works.")], "가능",
                  technique="flutter_tongue", verdict="conditional", conditions=["현대 작품"]),
            claim("TST-I-004", "physical", "notation", "높은음자리표로 적는다.", [ev("SRC-W", "It is written in the treble clef by nearly every composer")], None, verdict="held", hold_reason="tertiary_only", needed="비백과 1개"),
            claim("TST-P-001", "patch", "patch.key_range", "패치 음역", [meas()], {"union": [60, 96]}, capability="present"),
            claim("TST-P-002", "patch", "patch.keyswitch", "키스위치 건반", [meas()], {"keyswitch_midi": [36, 39], "playing_midi": [60, 96]}),
            claim("TST-P-003", "patch", "patch.flutter_tongue", "플러터 샘플이 있다.", [meas()], "있음", capability="present"),
            claim("TST-E-001", "engine", "engine.flutter_tongue", "플러터 소리가 난다.", [meas()], "확인", capability="present", engine=eng)],
        "capability_matrix": [{"technique": "flutter_tongue", "label": "플러터 텅잉", "instrument_claim": "TST-I-003", "patch_claim": "TST-P-003", "engine_claim": "TST-E-001",
                               "instrument": "yes", "patch": "present", "engine": "verified", "usable": True}]}


@pytest.fixture
def texts(tmp_path):
    for k, v in TEXT.items():
        (tmp_path / f"{k}.txt").write_text(v, encoding="utf-8")
    return tmp_path


def codes(f):
    return {x["code"] for x in f}


def C(d, cid):
    return next(c for c in d["claims"] if c["id"] == cid)


def flip(c, verdict, **k):
    c["history"].append({**hist(verdict)[0], "type": "status_change", "from": c["verdict"]})
    c.update(verdict=verdict, **k)


def test_valid_data_has_no_findings(texts):
    d = make()
    r = ike_release.build(d, {"file": "x", "sha256": SHA, "revision": 1})
    assert V.validate(d, text_dir=texts, baseline=make(), release=r) == []


# (코드, 망가뜨리는 함수, 함께 나와도 되는 코드)
def _s01(d): d["claims"][0]["verdict"] = "아마도"
def _i01(d): d["claims"].append(copy.deepcopy(d["claims"][4]))
def _i02(d): C(d, "TST-P-001")["id"] = "TST-E-009"
def _i03(d): C(d, "TST-I-002")["premises"] = ["TST-I-999"]
def _i04(d): C(d, "TST-I-001")["evidence"][0]["source_id"] = "SRC-NONE"
def _i05(d): d["sources"].append(copy.deepcopy(d["sources"][0]))
def _q01(d): C(d, "TST-I-001")["evidence"][0]["excerpt"] = "The lowest note of the testhorn is B3"
def _q03(d): d["sources"][0]["text_sha256"] = "b" * 64
def _q04(d): C(d, "TST-I-003")["evidence"][0]["excerpt"] = "flutter tongue"
def _q05(d): d["sources"][1].update(cache_stem="alpha", text_sha256=d["sources"][0]["text_sha256"]); [c["evidence"].__setitem__(1, ev("SRC-B", c["evidence"][0]["excerpt"])) for c in d["claims"][:3]]
def _f01(d): C(d, "TST-I-001")["scope"] = "  "
def _f02(d): C(d, "TST-I-003")["conditions"] = []
def _f03a(d): C(d, "TST-I-004").pop("hold_reason")
def _f03b(d): C(d, "TST-I-004")["approved_value"] = "높은음자리표"
def _f04(d): C(d, "TST-I-001")["evidence"][0].pop("pitch_convention")
def _f05(d): C(d, "TST-P-001")["evidence"][0].pop("method")
def _f05b(d): C(d, "TST-P-001")["evidence"][0]["script"] = "docs/ike/tools/없는파일.py"
def _f05c(d): C(d, "TST-P-002")["basis"] = "derived"
def _f06a(d): C(d, "TST-I-001")["approved_value"] = {"midi": 60, "note": "C3"}
def _f06b(d): C(d, "TST-I-002")["statement"] = "최고음은 C6(MIDI 96)이다."
def _f07(d): C(d, "TST-E-001").pop("engine")
def _f08(d): C(d, "TST-I-001")["approved_value"] = None
def _j01_one(d): C(d, "TST-I-003")["evidence"].pop()
def _j01_t1_wiki(d): d["sources"][1]["kind"] = "tertiary"
def _j01_blind(d): C(d, "TST-I-001")["review"]["blind"]["independence"] = "partial"
def _j01_blind_nf(d): C(d, "TST-I-001")["review"]["blind"]["match"] = "not_found"
def _j01_conflict(d): C(d, "TST-I-001")["conflicts"] = [{"value": "B3", "source": "SRC-B", "reason": "모름", "resolved": False}]
def _j01_snippet(d): C(d, "TST-I-003")["evidence"][1]["read"] = "snippet"
def _j01_copy(d): C(d, "TST-I-003")["evidence"][1]["origin_group"] = "a"
def _j01_vendor(d): d["sources"][1]["kind"] = "vendor_library"
def _j02(d): flip(C(d, "TST-I-003"), "held", hold_reason="insufficient_sources", approved_value=None, conditions=[]); d["capability_matrix"][0].update(instrument="unknown", usable="unknown")
def _j03(d): C(d, "TST-I-001")["history"].append({**hist("approved")[0], "type": "status_change", "from": "held", "to": "approved"})
def _j03b(d): C(d, "TST-I-001")["history"] = hist("held")
def _j06(d): C(d, "TST-I-001")["statement"] = "최저음은 C4(MIDI 60)이며 B3은 없다."
def _j07(d): C(d, "TST-I-001")["review"]["state"] = "unreviewed"
def _j07b(d): C(d, "TST-I-001")["review"]["wording_rev"] = 0
def _j07c(d): C(d, "TST-I-001")["review"]["state"] = "script"
def _j08(d): C(d, "TST-I-001")["basis"] = "inference"
def _j09(d): C(d, "TST-I-001")["tier"] = "T3"; C(d, "TST-I-001")["counter_search"] = "x"
def _x01(d): flip(C(d, "TST-I-003"), "held", hold_reason="unresolved_conflict", approved_value=None, conditions=[])
def _x02(d): C(d, "TST-P-003")["capability"] = "absent"
def _x02b(d): C(d, "TST-P-003")["capability"] = "absent"; d["capability_matrix"][0]["patch"] = "absent"
def _x03(d): d["capability_matrix"][0]["engine_claim"] = None
def _x03b(d): C(d, "TST-E-001")["capability"] = "partial"; d["capability_matrix"][0]["engine"] = "failed"
def _x04(d): C(d, "TST-P-001")["approved_value"]["union"] = [55, 96]
def _x05(d): d["capability_matrix"].clear()
def _x06(d): C(d, "TST-I-001")["approved_value"] = {"midi": 97, "note": "C#7"}; C(d, "TST-I-001")["statement"] = "x"
def _x07(d): C(d, "TST-P-002")["approved_value"]["keyswitch_midi"] = [58, 61]
def _r03(d): d["baseline"]["frozen_files"]["docs/ike/tools/ike_fetch.py"] = "c" * 64


MUT = [("S01", _s01, ""), ("I01", _i01, ""), ("I02", _i02, "F07 X04 J05"), ("I03", _i03, ""), ("I04", _i04, "J01"), ("I05", _i05, ""),
       ("Q01", _q01, ""), ("Q03", _q03, ""), ("Q04", _q04, ""), ("Q05", _q05, ""),
       ("F01", _f01, ""), ("F02", _f02, ""), ("F03", _f03a, ""), ("F03", _f03b, ""), ("F04", _f04, ""), ("F05", _f05, ""), ("F05", _f05b, ""), ("F05", _f05c, ""),
       ("F06", _f06a, ""), ("F06", _f06b, "J06"), ("F07", _f07, ""), ("F08", _f08, "X06"),
       ("J01", _j01_one, ""), ("J01", _j01_t1_wiki, ""), ("J01", _j01_blind, ""), ("J01", _j01_blind_nf, ""), ("J01", _j01_conflict, ""), ("J01", _j01_snippet, ""), ("J01", _j01_copy, ""), ("J01", _j01_vendor, ""),
       ("J02", _j02, ""), ("J03", _j03, ""), ("J03", _j03b, "J04"), ("J06", _j06, ""), ("J07", _j07, ""), ("J07", _j07b, ""), ("J07", _j07c, ""), ("J08", _j08, ""), ("J09", _j09, ""),
       ("X01", _x01, ""), ("X02", _x02, ""), ("X02", _x02b, ""), ("X03", _x03, ""), ("X03", _x03b, ""), ("X04", _x04, ""), ("X05", _x05, ""), ("X06", _x06, "J06 X04"), ("X07", _x07, ""), ("R03", _r03, "")]


@pytest.mark.parametrize("code,fn,also", MUT, ids=[f"{c}-{f.__name__}" for c, f, _ in MUT])
def test_broken_data_is_caught(code, fn, also, texts):
    d = make()
    fn(d)
    got = codes(V.validate(d, text_dir=texts, baseline=make()))
    assert code in got
    assert got <= {code, *also.split()}, f"엉뚱한 코드까지 나옴: {got}"


def test_history_and_claims_cannot_be_removed(texts):
    base = make()
    C(base, "TST-I-001")["history"].append({**hist("approved")[0], "type": "reviewed", "from": "approved"})
    d = copy.deepcopy(base)
    C(d, "TST-I-001")["history"].pop()
    assert codes(V.validate(d, text_dir=texts, baseline=base)) == {"J04"}
    d = copy.deepcopy(base)
    C(d, "TST-I-001")["history"][0]["reason"] = "다듬은 사유"
    assert codes(V.validate(d, text_dir=texts, baseline=base)) == {"J04"}
    d = copy.deepcopy(base)
    d["claims"] = [c for c in d["claims"] if c["id"] != "TST-I-004"]
    assert codes(V.validate(d, text_dir=texts, baseline=base)) == {"J05"}


def test_restated_with_history_is_accepted_only_after_review(texts):
    base, d = make(), make()
    c = C(d, "TST-I-001")
    c["history"].append({**hist("approved")[0], "type": "restated", "from": "approved", "previous_statement": c["statement"]})
    c.update(statement="가장 낮은 음은 C4(MIDI 60)다.", wording_rev=2)
    assert codes(V.validate(d, text_dir=texts, baseline=base)) == {"J07"}
    c["review"]["wording_rev"] = 2
    assert V.validate(d, text_dir=texts, baseline=base) == []


def test_missing_cache_is_unverifiable_not_pass():
    f = V.validate(make(), text_dir=None)
    assert codes(f) == {"Q02"} and all(x["severity"] == "unverifiable" for x in f)


def test_release_tampering(texts):
    d = make()
    r0 = ike_release.build(d, {})
    assert [e["claim_id"] for e in r0["not_released"]] == ["TST-I-004"]
    run = lambda r: codes(V.validate(d, text_dir=texts, release=r))  # noqa: E731
    r = copy.deepcopy(r0); r["layers"]["physical"][0]["value"] = {"midi": 59, "note": "B3"}
    assert run(r) == {"R01"}
    r = copy.deepcopy(r0); r["layers"]["performance"][0]["conditions"] = []
    assert run(r) == {"R01"}
    r = copy.deepcopy(r0); r["layers"]["physical"].append({**r["layers"]["physical"][0], "claim_id": "TST-I-004"})
    assert run(r) == {"R02"}
    r = copy.deepcopy(r0); r["capability_matrix"] = []
    assert run(r) == {"R01"}


def test_every_protocol_code_is_tested():
    table = set(re.findall(r"^\| ([A-Z]\d\d) \|", (IKE / "IKE_VALIDATION_PROTOCOL.md").read_text(encoding="utf-8"), re.M))
    tested = {c for c, *_ in MUT} | {"Q02", "J04", "J05", "R01", "R02"}
    used = set(re.findall(r'"([SIQFJXR]\d\d)"', (IKE / "tools" / "ike_validate.py").read_text(encoding="utf-8")))
    assert table == tested == used


def test_tier_table_matches_protocol():
    rows = re.findall(r"^\| (T[13]) [^|]*\| ([^|]*) \|", (IKE / "IKE_VALIDATION_PROTOCOL.md").read_text(encoding="utf-8"), re.M)
    want = {f: t for t, fs in rows for f in re.findall(r"`([a-z_]+)`", fs)}
    assert want == V.TIERS
    assert V.tier_for("performance", "techniques") == "T2" and V.tier_for("patch", "patch.key_range") == "M"


def test_copied_encyclopedia_sentence_does_not_count_as_secondary(texts):
    """P0에서 강의록이 위키백과 문장을 옮긴 경우: 그룹을 위키백과로 바꾸면 종류도 백과로 세야 한다."""
    d = make()
    c = C(d, "TST-I-004")
    c["evidence"] = [ev("SRC-A", "The testhorn can play flutter tongue easily", origin_group="wikipedia")]
    c["counter_search"] = "찾아봄"
    assert V.meets_tier(c, {s["source_id"]: s for s in d["sources"]})[0] is False


def test_review_targets():
    d = make()
    C(d, "TST-I-001")["wording_rev"] = 2
    C(d, "TST-I-003")["premises"] = ["TST-I-002"]
    assert V.review_targets(d) == {"TST-I-001": ["현재 문장 미검토"], "TST-I-002": ["다른 주장의 전제"], "TST-I-004": ["보류"]}


def test_html_to_text():
    t = ike_fetch.html_to_text("<header>메뉴</header><p>A&nbsp;b <b>c</b></p><script>x</script><p>d</p>")
    assert V.norm(t) == "A b c d"


# ---------------------------------------------------------------- 패치 파일 검사
def wav(path, seconds=1.0, loops=0):
    data = b"\0\0" * int(8000 * seconds)
    fmt = struct.pack("<HHIIHH", 1, 1, 8000, 16000, 2, 16)
    ch = b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(data)) + data
    if loops:
        ch += b"smpl" + struct.pack("<I", 36 + 24 * loops) + struct.pack("<9I", 0, 0, 0, 60, 0, 0, 0, loops, 0) + b"\0" * 24 * loops
    path.write_bytes(b"RIFF" + struct.pack("<I", 4 + len(ch)) + b"WAVE" + ch)


GOOD = """<control> default_path=s\\
<group> sw_lokey=c2 sw_hikey=c#2 sw_last=c2 sw_label=C2 Sustain Vibrato
<region> sample=vib a.wav lokey=60 hikey=66 pitch_keycenter=c4 lovel=0 hivel=62
<region> sample=vib b.wav lokey=60 hikey=66 pitch_keycenter=60 lovel=63 hivel=127
<group> sw_lokey=c2 sw_hikey=c#2 sw_last=c#2 sw_label=C#2 Staccato
<region> sample=stac.wav lokey=62 hikey=66 lorand=0 hirand=0.5 // 주석 loop_mode=x
"""


@pytest.fixture
def sfz(tmp_path):
    (tmp_path / "s").mkdir()
    for n in ("vib a", "vib b", "stac"):
        wav(tmp_path / "s" / f"{n}.wav")

    def run(text):
        (tmp_path / "p.sfz").write_text(text, encoding="utf-8")
        return probe.static_checks(tmp_path / "p.sfz")
    run.dir = tmp_path
    return run


def test_sfz_static_good(sfz):
    r = sfz(GOOD)
    t = r["tests"]
    assert t["PF-01"]["result"] == "PASS" and t["PF-01"]["samples"] == 3
    assert t["PF-02"]["keys_missing_per_keyswitch"] == {"36": [], "37": [[60, 61]]} and t["PF-02"]["result"] == "WARN"
    assert t["PF-03"]["result"] == "PASS" and t["PF-03"]["keyswitch_zone"] == [[36, 37]]
    assert t["PF-04"]["result"] == "PASS" and t["PF-06"]["loop_opcodes"] == []
    assert t["PF-05"]["round_robin"] is False and t["PF-05"]["random"]["37"] == [[0.0, 0.5]]
    assert t["PF-08"]["techniques_named"]["staccato"] and not t["PF-08"]["techniques_named"]["flutter_tongue"]


@pytest.mark.parametrize("test,edit", [
    ("PF-01", lambda t: t.replace("stac.wav", "none.wav")),
    ("PF-03", lambda t: t.replace("sw_lokey=c2 sw_hikey=c#2", "sw_lokey=c4 sw_hikey=c#4")),
    ("PF-04", lambda t: t.replace("lovel=63", "lovel=70"))])
def test_sfz_static_bad(sfz, test, edit):
    assert sfz(edit(GOOD))["tests"][test]["result"] == "FAIL"


def test_loop_in_wav_chunk_is_found(sfz):
    """opcode가 없어도 WAV 안의 루프를 찾아야 한다(P0 검토 지적)."""
    wav(sfz.dir / "s" / "stac.wav", loops=1)
    t = sfz(GOOD)["tests"]["PF-06"]
    assert t["wav_with_smpl_loop"] == 1 and t["loop_opcodes"] == []


def test_note_names():
    assert [probe.note_to_midi(x) for x in ("c4", "C#2", "db4", "60", "b3", "a-1")] == [60, 37, 61, 60, 59, 9]
    with pytest.raises(ValueError):
        probe.note_to_midi("h4")


def test_pitch_estimator_on_known_tones():
    """기음이 약하거나 감쇠하는 소리도 MIDI 24~108에서 5센트 안에 맞혀야 한다. 첫 판은 100 Hz 아래를 전부 틀렸다."""
    np = pytest.importorskip("numpy")
    t, rng = np.arange(int(0.7 * 48000)) / 48000, np.random.default_rng(1)
    bad = []
    for key in range(24, 109, 3):
        f = 440 * 2 ** ((key - 69) / 12)
        for h in ([1], [0.2, 1, 0.6, 0.4], [1, 0.8, 0.7, 0.5, 0.4, 0.3]):
            x = sum(a * np.sin(2 * np.pi * f * (n + 1) * t + n) for n, a in enumerate(h) if f * (n + 1) < 22000) * np.exp(-2 * t) + rng.normal(0, 1e-3, len(t))
            c = 1200 * np.log2(probe.estimate_f0(np.stack([x, x], 1)) / f)
            if abs(c) > 5:
                bad.append((key, len(h), round(float(c))))
    assert bad == []
    assert probe.estimate_f0(np.zeros((1000, 2))) is None


# ---------------------------------------------------------------- 실제 플루트 데이터
REAL = IKE / "flute" / "claims.json"
CACHE = IKE.parents[1] / "build" / "ike_cache" / "txt"


def test_real_data_passes():
    d = json.loads(REAL.read_text(encoding="utf-8"))
    r = json.loads((IKE / "flute" / "flute_release.json").read_text(encoding="utf-8"))
    p0 = json.loads((IKE / "flute" / "research.json").read_text(encoding="utf-8"))
    f = V.validate(d, text_dir=CACHE if CACHE.is_dir() else None, baseline=p0, release=r)
    assert codes(f) <= (set() if CACHE.is_dir() else {"Q02"}), f


def _damage():
    """주장마다 한 군데씩 망가뜨리는 방법. 조건에 맞지 않으면 None."""
    rel = lambda c: c["verdict"] in ("approved", "conditional")  # noqa: E731
    lit = lambda c: c["layer"] in V.LITERATURE  # noqa: E731
    other = lambda s: s[:-1] + ("다" if not s.endswith("다") else "요")  # noqa: E731

    def yes_to(c, v):
        es = [e for e in c["evidence"] if e["supports"] == "yes"]
        if not es or not rel(c):
            return None
        for e in es:
            e["supports"] = v
        return True
    return {
        "근거를 전부 partial로": lambda c, d: yes_to(c, "partial"),
        "보류를 승인으로": lambda c, d: (c.update(verdict="approved", approved_value="x"), True)[1] if c["verdict"] == "held" else None,
        "승인을 보류로(이력 없이)": lambda c, d: (c.update(verdict="held", approved_value=None, hold_reason="needs_render"), True)[1] if rel(c) else None,
        "이력 하나 삭제": lambda c, d: (c["history"].pop(0), True)[1],
        "이력 사유 수정": lambda c, d: (c["history"][0].update(reason="고침"), True)[1],
        "문장 수정": lambda c, d: (c.update(statement=other(c["statement"])), True)[1],
        "범위 비움": lambda c, d: (c.update(scope=""), True)[1],
        "값 삭제": lambda c, d: (c.update(approved_value=None), True)[1] if rel(c) else None,
        "조건 삭제": lambda c, d: (c.update(conditions=[]), True)[1] if c["verdict"] == "conditional" else None,
        "보류 사유 삭제": lambda c, d: (c.pop("hold_reason"), True)[1] if c["verdict"] == "held" else None,
        "등급 낮춤": lambda c, d: (c.update(tier="T3"), True)[1] if c["tier"] in ("T1", "T2") else None,
        "미검토로 되돌림": lambda c, d: (c["review"].update(wording_rev=0), True)[1] if rel(c) else None,
        "없는 출처": lambda c, d: (c["evidence"][0].update(source_id="SRC-X"), True)[1] if c["evidence"] else None,
        "스크립트 경로 삭제": lambda c, d: (c["evidence"][0].pop("script"), True)[1] if not lit(c) else None,
        "주장 삭제": lambda c, d: (d["claims"].remove(c), True)[1],
        "ID 중복": lambda c, d: (d["claims"].append(copy.deepcopy(c)), True)[1],
        "값의 MIDI 번호": lambda c, d: (c["approved_value"].update(midi=c["approved_value"]["midi"] + 1), True)[1] if isinstance(c["approved_value"], dict) and "midi" in c["approved_value"] else None,
        "문헌 추론으로 바꿈": lambda c, d: (c.update(basis="inference"), True)[1] if rel(c) and lit(c) else None,
        "인용문 한 단어 바꿈": lambda c, d: (c["evidence"][0].update(excerpt=c["evidence"][0]["excerpt"].replace(" ", " not ", 1)), True)[1] if CACHE.is_dir() and lit(c) and c["evidence"] else None,
    }


@pytest.mark.parametrize("how", list(_damage()))
def test_damaging_any_real_claim_is_caught(how):
    base = json.loads(REAL.read_text(encoding="utf-8"))
    r = ike_release.build(base, {})
    text = CACHE if CACHE.is_dir() else None
    clean = codes(V.validate(base, text_dir=text, baseline=base, release=r, schema=False))
    fn, tried, missed = _damage()[how], 0, []
    for i, c in enumerate(base["claims"]):
        d = copy.deepcopy(base)
        if fn(d["claims"][i], d) is None:
            continue
        tried += 1
        if codes(V.validate(d, text_dir=text, baseline=base, release=r, schema=False)) <= clean:
            missed.append(c["id"])
    assert missed == []
    assert tried or not CACHE.is_dir()


@pytest.mark.parametrize("field,value,code", [("usable", True, {"X01", "X02", "X03"}), ("patch", "present", {"X02"}), ("instrument", "yes", {"X01"}), ("engine", "verified", {"X03"})])
def test_false_capability_in_real_matrix_is_caught(field, value, code):
    base = json.loads(REAL.read_text(encoding="utf-8"))
    for i, row in enumerate(base["capability_matrix"]):
        if row[field] == value:
            continue
        d = copy.deepcopy(base)
        d["capability_matrix"][i][field] = value
        assert codes(V.validate(d, schema=False)) & code, row["technique"]


def test_frozen_p0_artifacts_unchanged():
    """P0 산출물은 다시 쓰지 않는다."""
    want = {"flute/research.json": "b5e757e4", "flute/review.json": "1105b906", "flute/flute_approved.json": "4880fb97", "IKE_P0_REPORT.md": "31b203dd",
            "archive/IKE_VALIDATION_PROTOCOL_v1.md": "3de7f456", "archive/IKE_SINGLE_MODEL_SPEC_v1.md": "e3ab2dc0"}
    assert {k: hashlib.sha256((IKE / k).read_bytes()).hexdigest()[:8] for k in want} == want
    json.loads((IKE / "flute/research.json").read_text(encoding="utf-8"))
