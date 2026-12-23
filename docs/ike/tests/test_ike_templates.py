"""측정 문장 틀의 시험(IKE P1.5 관문 G3).

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_templates.py
"""
import copy
import json
import re
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_templates as T  # noqa: E402
import ike_validate as V  # noqa: E402

FILES = {"harp4": "harp/patch_results_spec4_trial.json", "flute4": "flute/patch_results_spec4_trial.json", "harp3": "harp/patch_results.json"}
M = {k: json.loads((IKE / p).read_text(encoding="utf-8")) for k, p in FILES.items() if k != "harp3"}
KW = {"prefix": "TST", "source": "SRC-X", "measured_in": "x.json", "scope": "시험", "date": "2026-12-23", "by": "test"}
NUM = re.compile(r"(?<![\w.#])-?\d+(?:\.\d+)?")


def numbers(o) -> set[float]:
    """측정 파일 한 부분에 있는 모든 숫자. 건반은 글자열 키로도 들어 있다("62", "62@125ms", "61-62")."""
    if isinstance(o, dict):
        return set().union(*(numbers(k) | numbers(v) for k, v in o.items()))
    if isinstance(o, (list, tuple)):
        return set().union(set(), *map(numbers, o)) | ({len(o)} if o else set())
    if isinstance(o, bool) or o is None:
        return set()
    if isinstance(o, str):
        return {abs(float(x)) for x in re.findall(r"\d+(?:\.\d+)?", o)}
    return {abs(float(o)), abs(round(float(o) / 1000, 1))}


def counts(o) -> set[float]:
    """목록과 표의 길이(몇 개, 몇 곳)."""
    if isinstance(o, dict):
        return {len(o)}.union(*map(counts, o.values()))
    return {len(o)}.union(*map(counts, o)) if isinstance(o, list) else set()


def allowed(m, test, ks=None) -> set[float]:
    f = m["file_checks"] if test.startswith("PF") else m["render_checks"]
    part = f[test]
    if ks is not None:
        part = {**{k: v for k, v in part.items() if k != "by_keyswitch"}, "one": part["by_keyswitch"][ks]}
    extra = [m["articulations"]] if test.startswith("PF") else [m["render_checks"][t]["by_keyswitch"].get(ks) if ks is not None else m["render_checks"][t]["by_keyswitch"] for t in ("PE-01", "PE-04")]
    if test.startswith("PF"):
        extra += [m["file_checks"]["PF-02"], m["file_checks"]["PF-03"]]
    ok = numbers([part, extra]) | counts(part) | counts(extra) | T.CONSTANTS
    if test == "PE-07" and ks is not None:  # 표에서 센 것: 녹음이 먼저 끝난 건반을 뺀 나머지
        d = part["one"]["decay_ms_by_key"]
        ok |= {sum("-40" not in x["recording_end"] for x in d.values())}
    return ok


def segments(m, statement):
    """키스위치 이름으로 나눈 (키스위치 또는 None, 글). 다른 키스위치의 숫자가 섞이면 잡힌다."""
    labels = {a["label"]: str(a["keyswitch"]) for a in m["articulations"] if a["label"]}
    if not labels:
        return [("None", statement)]
    cut = sorted((statement.find(f"{lab}: "), lab) for lab in labels if f"{lab}: " in statement)
    if not cut:
        return [(None, statement)]
    out = [(None, statement[:cut[0][0]])]
    for (a, lab), (b, _) in zip(cut, [*cut[1:], (len(statement), "")], strict=True):
        out.append((labels[lab], statement[a + len(lab) + 1:b]))
    return out


@pytest.mark.parametrize("name", M)
def test_every_number_is_in_that_test(name):
    m, bad = M[name], []
    for c in T.claims(m, **KW):
        test = c["evidence"][0]["locator"]
        for ks, text in segments(m, c["statement"]):
            for lab in (a["label"] for a in m["articulations"] if a["label"]):
                text = text.replace(lab, "")
            text = re.sub(r"\S+\.wav|A4=440|WAV|SFZ", "", text)
            ok = allowed(m, test, ks if ks is not None and test in m["render_checks"] and ks in m["render_checks"][test].get("by_keyswitch", {}) else None)
            bad += [(c["id"], c["profile_field"], n, text[:80]) for n in NUM.findall(text) if not any(abs(abs(float(n)) - x) < 1e-9 for x in ok)]
    assert bad == []


@pytest.mark.parametrize("name", M)
def test_numbers_follow_the_file(name):
    """측정값(소수)을 모두 바꾸면 문장 속의 소수도 모두 바뀐다. 틀에 박힌 숫자가 없다는 뜻이다."""
    m = M[name]

    def shift(o):
        return {k: shift(v) for k, v in o.items()} if isinstance(o, dict) else [shift(v) for v in o] if isinstance(o, list) else round(o * 1.37 + (0.011 if o >= 0 else -0.011), 3) if isinstance(o, float) else o
    old, new = T.claims(m, **KW), T.claims(shift(copy.deepcopy(m)), **KW)
    fixed = {f"{x:g}" for x in T.CONSTANTS}
    assert len(old) == len(new)
    for a, b in zip(old, new, strict=True):
        dec = lambda s: [x for x in re.findall(r"\d+\.\d+", re.sub(r"\S+\.wav", "", s)) if x not in fixed]  # noqa: E731
        assert not set(dec(a["statement"])) & set(dec(b["statement"])) or a["statement"] == b["statement"] == "", (a["id"], a["statement"][:200], b["statement"][:200])


@pytest.mark.parametrize("name", M)
def test_render_sentences_name_the_keys(name):
    for c in T.claims(M[name], **KW):
        if c["layer"] == "engine":
            for ks, text in segments(M[name], c["statement"]):
                if ks is not None and "판정하지 못했다" not in text:
                    assert re.search(r"\d+(~\d+|(·\d+)*)번", text), (c["id"], text)


def test_same_values_as_the_reviewed_harp_sentences():
    """P1에서 사람 손으로 쓰고 두 번 검토한 문장의 핵심 값을, 같은 측정 파일(3판)에서 틀도 그대로 낸다."""
    m = json.loads((IKE / FILES["harp3"]).read_text(encoding="utf-8"))
    # 3판 파일에는 녹음 끝 자료와 짧은 건반 목록이 없다. 이 시험에서만 목록을 채운다
    m["render_checks"]["PE-02"]["by_keyswitch"]["None"]["short_keys"] = [[90, 101]]
    got = {f: T.one(m, f)[1] for f in ("sounding_keys", "pitch", "onset_latency", "envelope", "repetition", "level_uniformity", "polyphony", "sample_map")}
    for f, words in {"sounding_keys": ["28~101번"], "pitch": ["62개", "-9센트", "12개"], "onset_latency": ["27.3 ms", "3.6~72.2 ms"], "envelope": ["-6.4 dB", "-6.3 dB"], "repetition": ["30번 500 ms", "125 ms 간격에서는 30번", "1개"],
                     "level_uniformity": ["20.67 dB", "13.77 dB", "12.77 dB", "12곳"], "polyphony": ["빠진 음이 없다", "222음", "156개"], "sample_map": ["23개", "2반음"]}.items():
        assert all(w in got[f] for w in words), (f, got[f])


def test_validator_rejects_edited_template_sentence():
    m = M["harp4"]
    c = next(c for c in T.claims(m, **KW) if c["profile_field"] == "engine.pitch")
    assert V.template_mismatch(json.loads(json.dumps(c)), m) == []
    for change in ({"statement": c["statement"].replace("52.1", "25.1")}, {"approved_value": {**c["approved_value"], "result": "PASS"}}, {"capability": "present"}):
        assert V.template_mismatch({**json.loads(json.dumps(c)), **change}, m)
    assert V.template_mismatch({**c, "profile_field": "engine.unknown"}, m)


def test_old_measurements_stay_valid_after_the_tool_changes():
    """도구를 고쳐도 이전 판이 archive/에 있으면 옛 측정의 근거가 살아 있다. 아무 데도 없는 해시는 여전히 오류다."""
    made = json.loads((IKE / FILES["harp3"]).read_text(encoding="utf-8"))["script_sha256"]
    hashes = V.script_hashes(IKE / "tools" / "ike_patch_probe.py", IKE.parents[1])
    assert made in hashes and "0" * 64 not in hashes


def test_mistakes_found_by_the_template_review_stay_fixed():
    """틀 검토(P1.5)가 찾은 것들: 키스위치마다 다른 것을 합치기, 없는 키스위치 말하기, 떼기 전에 끝난 소리, 비교하지 않은 키스위치 끼워 넣기."""
    f, h = ({c["profile_field"]: c["statement"] for c in T.claims(M[k], **KW)} for k in ("flute4", "harp4"))
    assert "D#2 Staccato: 녹음한 음은 8개" in f["patch.sample_map"] and "가장 많게는 4반음" in f["patch.sample_map"]
    assert "키스위치" not in " ".join(h.values()) and "떼기 전에 이미" in f["engine.envelope"]
    assert "67·81" not in f["engine.engine_difference"] and "D#2 Staccato은 크기를 비교하지 않았다" in f["engine.engine_difference"]
    m = copy.deepcopy(M["harp4"])
    m["file_checks"]["PF-06"].update(loop_opcodes=["loop_mode"], loops=False, looping_regions=0)  # one_shot은 루프가 아니다
    assert T.one(m, "sustain_loop")[3] == "absent"
