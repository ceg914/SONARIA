"""P2-F.1: 음이름(TD-73), SFZ 사본의 루프(TD-72), 규칙 검증기."""
import json
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

IKE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(IKE / "tools"), str(IKE / "tests")]
import ike_flatten_sfz as F  # noqa: E402
import ike_rule_check as K  # noqa: E402
import rule_check_cases as RC  # noqa: E402
from ike_notes import to_midi  # noqa: E402


@pytest.mark.parametrize("s,n", [("c4", 60), ("C4", 60), (" a4 ", 69), ("c#1", 25), ("C♯1", 25), ("db1", 25), ("D♭1", 25), ("b0", 23), ("bb0", 22), ("B♭0", 22), ("c-1", 0), ("g9", 127),
                                 ("0", 0), ("127", 127), (60, 60), ("b#3", 60), ("cb4", 59), ("e#4", 65), ("fb4", 64), ("e1", 28), ("a0", 21), ("G#-1", 8)])
def test_note_names(s, n):
    assert to_midi(s) == n


@pytest.mark.parametrize("s", ["", " ", "c", "h4", "c##4", "cbb4", "c4.5", "60.0", "-1", "128", "999", "cb-1", "g#9", "c10", "c-2", "4c", "c 4", "x", "do4", None, 60.0, True, "٤٠", "c4\nx"])
def test_bad_note_names_are_refused(s):
    with pytest.raises(ValueError):
        to_midi(s)


def test_same_pitch_as_the_patch_probe_where_both_read_it():
    import ike_patch_probe as P
    for o in range(0, 9):
        for x in "cdefgab":
            for a in ("", "#", "b"):
                assert to_midi(f"{x}{a}{o}") == P.note_to_midi(f"{x}{a}{o}")


def _smpl(loops):
    return struct.pack("<9I", 0, 0, 22676, 60, 0, 0, 0, len(loops), 0) + b"".join(struct.pack("<6I", k, 0, a, b, 0, 0) for k, (a, b) in enumerate(loops))


def _patch(tmp, name, body, loops=None):
    (tmp / "S").mkdir(exist_ok=True)
    p = tmp / "S" / name
    x = (np.sin(np.arange(4800) / 7) * 9000).astype("int16")
    sf.write(p, x, 48000, subtype="PCM_16")
    if loops is not None:
        F.add_smpl(p, _smpl(loops))
    (tmp / "p").mkdir(exist_ok=True)
    (tmp / "p" / "t.sfz").write_text(f"<region> key=60 {body}\nsample=../S/{name}\n")
    return p


def run(script, tmp, out):
    return subprocess.run([sys.executable, str(script), str(tmp / "p" / "t.sfz"), "--out", str(tmp / out)], capture_output=True, text=True)


def test_old_tool_loses_the_loop_and_new_one_keeps_it(tmp_path):
    src = _patch(tmp_path, "a#1.wav", "", [(100, 4000)])
    assert run(IKE / "archive/ike_flatten_sfz_v1.py", tmp_path, "old").returncode == 0
    assert run(IKE / "tools/ike_flatten_sfz.py", tmp_path, "new").returncode == 0
    old, new = (next((tmp_path / d / "wav").iterdir()) for d in ("old", "new"))
    assert F.smpl_of(old) is None
    assert F.loops_of(F.smpl_of(new)) == [{"type": 0, "start": 100, "end": 4000}]
    assert new.read_bytes() == src.read_bytes()
    assert json.loads((tmp_path / "new" / "copy_check.json").read_text())["files"][new.name]["loops"]


def test_flac_without_loop_and_sfz_loop_opcodes(tmp_path):
    _patch(tmp_path, "b.flac", "loop_mode=loop_continuous loop_start=10 loop_end=4700")
    assert run(IKE / "tools/ike_flatten_sfz.py", tmp_path, "new").returncode == 0
    t = (tmp_path / "new" / "t.sfz").read_text()
    assert "loop_start=10 loop_end=4700" in t and F.smpl_of(next((tmp_path / "new/wav").iterdir())) is None


def test_flac_riff_block_is_carried(tmp_path):
    p = _patch(tmp_path, "c.flac", "")
    b, s = p.read_bytes(), _smpl([(5, 4000)])
    body = b"riffsmpl" + struct.pack("<I", len(s)) + s
    n = 4 + 4 + int.from_bytes(b[5:8], "big")
    last = b[4] & 128
    p.write_bytes(b[:4] + bytes([b[4] & 127]) + b[5:n] + bytes([2 | last]) + len(body).to_bytes(3, "big") + body + b[n:])
    assert run(IKE / "tools/ike_flatten_sfz.py", tmp_path, "new").returncode == 0
    assert F.loops_of(F.smpl_of(next((tmp_path / "new/wav").iterdir()))) == [{"type": 0, "start": 5, "end": 4000}]


def test_two_sources_with_one_copy_name_are_refused(tmp_path):
    _patch(tmp_path, "d.wav", "", [(1, 9)])
    _patch(tmp_path, "d.flac", "")
    (tmp_path / "p" / "t.sfz").write_text("<region> key=60\nsample=../S/d.wav\n<region> key=61\nsample=../S/d.flac\n")
    r = run(IKE / "tools/ike_flatten_sfz.py", tmp_path, "new")
    assert r.returncode and "사본 이름이 겹침" in r.stderr


def test_rule_checker_on_synthetic_rules():
    s = RC.score()
    assert s["false_alarms"] == [] and s["missed"] == [] and s["damaged"] == 26
    assert s["semantic_limits"]["detected"] == 0  # 뜻이 틀린 것은 잡지 못한다. 잡힌다고 적지 않는다


def test_first_run_is_kept():
    f = json.loads((IKE / "p2f1/rule_check_first_run.json").read_text())
    assert f["detected"] == 25 and f["missed"] == [["미확인을 미지원으로", "N-12"]]


def test_double_bass_rules_pass_and_real_damage_is_caught():
    L = lambda p: json.loads((IKE / p).read_text())  # noqa: E731
    R, D, P = L("double_bass/composition_rules.json"), L("double_bass/research.json"), L("double_bass/patch/patch_claims.json")
    assert K.check_rules(R, D, P)["errors"] == []
    D["claims"] = [c | {"verdict": "held"} if c["id"] == "DBS-I-001" else c for c in D["claims"]]
    codes = {(e["rule"], e["code"]) for e in K.check_rules(R, D, P)["errors"]}
    assert {("DBS-R-01", "K02"), ("DBS-R-01", "K05"), ("DBS-R-01", "K08"), ("DBS-R-16", "K02")} <= codes


def test_base_rule_must_be_overridden_in_a_derived_profile():
    R = RC.rules()
    assert {e["rule"] for e in K.check_links(R, {"rules_overridden": {}})} == {"N-01", "N-10"}
    assert K.check_links(R, {"rules_overridden": {"N-01": "E-01"}, "rules_not_inherited": ["N-10"]}, {"rules": [{"id": "E-01"}]}) == []
    assert K.check_links(R, {"rules_overridden": {"N-01": "E-01", "N-10": "E-09"}}, {"rules": [{"id": "E-01"}]})[0]["rule"] == "N-10"


def test_rule_files_without_check_are_left_alone():
    import ike_validate as V
    L = lambda p: json.loads((IKE / p).read_text())  # noqa: E731
    for i in ("violin", "viola", "cello"):
        f = V.validate(L(f"{i}/research.json"), rules=L(f"{i}/composition_rules.json"), manual=L(f"{i}/manual_checks.json")["checks"])
        assert not [x for x in f if x["code"].startswith("K")]


def test_octave_judge_never_asserts_a_wrong_octave_on_known_tones():
    import ike_octave_judge as J
    t = J.synthetic(seeds=1)
    assert all(v["wrong"] == 0 for v in t.values())
    assert t["기본음이 약함"]["right"] == t["기본음이 약함"]["n"] and t["한 옥타브 높게 매핑됨"]["right"] == 7
    assert t["낮고 짧음"]["right"] == 0  # 짧은 소리는 가르지 않는다
    full = json.loads((IKE / "p2f1/octave_synthetic.json").read_text())["kinds"]
    first = json.loads((IKE / "p2f1/octave_synthetic_first_run.json").read_text())["kinds"]
    assert sum(v["wrong"] for v in full.values()) == 0 and sum(v["wrong"] for v in first.values()) == 2
