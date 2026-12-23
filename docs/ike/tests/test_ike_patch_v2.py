"""음원 기준 2판(보관본 archive/ike_patch_probe_v2.py)과 원인 구분의 시험. 정답을 아는 합성 음원만 쓴다. 3판은 test_ike_patch_v3.py, 4판은 test_ike_patch_v4.py.

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_patch_v2.py
빌드된 sonaria_native가 없으면 건너뛴다. 음원 라이브러리는 필요 없다.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sf = pytest.importorskip("soundfile")
IKE = Path(__file__).resolve().parents[1]
BUILD = IKE.parents[1] / "build" / "native"
sys.path[:0] = [str(IKE / "tools"), str(BUILD)]
sn = pytest.importorskip("sonaria_native")
if "sfizz" not in sn.available_backends():
    pytest.skip("sfizz가 없는 빌드", allow_module_level=True)
import ike_cause as cause  # noqa: E402
import ike_render_dropout as drop  # noqa: E402



def archived(name):
    spec = importlib.util.spec_from_file_location(name, IKE / "archive" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


v1, v2 = archived("ike_patch_probe_v1"), archived("ike_patch_probe_v2")
SR = 48000


def tone(path, seconds, *, attack=0.005, db_per_s=0.0, level=0.3, harm=(1, 0.5, 0.25), lead=0.0, vibrato=0.0):
    t = np.arange(int(seconds * SR)) / SR
    phase = 2 * np.pi * 261.6256 * t + vibrato * np.sin(2 * np.pi * 5 * t)
    x = sum(a * np.sin((i + 1) * phase) for i, a in enumerate(harm))
    x *= level * np.clip((t - lead) / attack, 0, 1) * 10 ** (-db_per_s * t / 20) * np.minimum((seconds - t) / 0.005, 1)
    sf.write(path, np.stack([x, x], 1).astype(np.float32), SR, subtype="PCM_24")


# 정상인 두 연주법. 지속음은 실제 플루트처럼 0.1초쯤 뒤에 서서히 시작해 자연히 잦아들고 여운이 6초, 짧은 음은 변주가 두 개다
SUS = "sw_lokey=24 sw_hikey=25 sw_default=24 sw_last=24 sw_label=C1 Sustain ampeg_release=6"
STA = "sw_lokey=24 sw_hikey=25 sw_last=25 sw_label=C#1 Staccato ampeg_release=0.05"
GOOD = f"""<group> {SUS}
<region> sample=sus.wav lokey=54 hikey=66 pitch_keycenter=60
<group> {STA} lorand=0 hirand=0.5
<region> sample=sta1.wav lokey=54 hikey=66 pitch_keycenter=60
<group> {STA} lorand=0.5 hirand=1
<region> sample=sta2.wav lokey=54 hikey=66 pitch_keycenter=60
"""


@pytest.fixture
def lab(tmp_path, monkeypatch):
    tone(tmp_path / "sus.wav", 5.0, attack=0.25, db_per_s=16, lead=0.1)
    tone(tmp_path / "sta1.wav", 0.6, db_per_s=50)
    tone(tmp_path / "sta2.wav", 0.6, db_per_s=50, harm=(0.5, 1, 0.8))
    # 부하 시험은 S2-10l과 내보내기 행렬이 한다
    monkeypatch.setattr(drop, "run", lambda *a, **k: {"different_renders": 0, "sample_failures": 0})

    def run(text, tool=v2):
        cause.read_wav.cache_clear()
        (tmp_path / "p.sfz").write_text(text, encoding="utf-8")
        st = tool.static_checks(tmp_path / "p.sfz")
        return st["tests"], tool.render_checks(tmp_path / "p.sfz", st, BUILD)["tests"]
    run.dir = tmp_path
    return run


def test_v1_rejects_a_correct_sound_and_v2_does_not(lab):
    """1판의 결함 증명: 엔진이 규정대로 냈고 음원도 정상인데 1판은 세 시험에서 불합격시킨다."""
    _, old = lab(GOOD, v1)
    assert {k: old[k]["result"] for k in ("PE-07", "PE-08", "PE-11")} == dict.fromkeys(("PE-07", "PE-08", "PE-11"), "FAIL")
    files, new = lab(GOOD)
    assert {k: new[k]["result"] for k in ("PE-01", "PE-02", "PE-03", "PE-04", "PE-07", "PE-10", "PE-11")} == dict.fromkeys(("PE-01", "PE-02", "PE-03", "PE-04", "PE-07", "PE-10", "PE-11"), "PASS")
    assert files["PF-10"]["result"] == "PASS"
    sus, sta = new["PE-08"]["by_keyswitch"]["24"], new["PE-08"]["by_keyswitch"]["25"]
    assert (sus["class"], sta["class"]) == ("sustain", "short") and sta["result"] == "PASS"
    # 알려진 한계(명세 7장): 변주가 하나뿐인데 앞 음의 긴 여운이 겹쳐 파형이 둘로 세어지고 "전부 같음" 경고가 안 나온다. PF-05를 함께 본다
    assert sus["result"] == "PASS" and sus["notes"]["60@500ms"]["distinct_waveforms"] == 2
    assert new["PE-11"]["waited_s"] == 7.0


def test_v1_confuses_similar_articulations(lab):
    """같은 악기의 비브라토 없는 지속음과 얕은 비브라토: 샘플이 다른데도 파형 상관이 높아 1판은 같은 소리로 본다."""
    tone(lab.dir / "sta1.wav", 5.0, attack=0.25, db_per_s=16, lead=0.1, vibrato=0.3)
    tone(lab.dir / "sta2.wav", 5.0, attack=0.25, db_per_s=16, lead=0.1, vibrato=0.3)
    assert lab(GOOD, v1)[1]["PE-03"]["result"] == "FAIL"
    assert lab(GOOD)[1]["PE-03"]["result"] == "PASS"


BAD = {
    "PE-03": (lambda t: t.replace("sta1.wav", "sus.wav").replace("sta2.wav", "sus.wav"), None, None),
    "PE-04": (lambda t: t.replace("<region> sample=sus.wav lokey", "<region> sample=sus.wav lovel=64 volume=-9 lokey") + f"<group> {SUS}\n<region> sample=sus.wav lokey=54 hikey=66 pitch_keycenter=60 hivel=63\n", None, "patch"),
    "PE-04-녹음": (lambda t: t.replace("<region> sample=sus.wav lokey", "<region> sample=quiet.wav lovel=64 lokey") + f"<group> {SUS}\n<region> sample=sus.wav lokey=54 hikey=66 pitch_keycenter=60 hivel=63\n",
                 lambda d: tone(d / "quiet.wav", 5.0, attack=0.25, db_per_s=16, level=0.1), "recording"),
    "PE-08": (lambda t: t, lambda d: [tone(d / f"sta{i}.wav", 1.2, attack=0.9, level=0.02) for i in (1, 2)], "recording"),
    "PE-09": (lambda t: t.replace("hikey=66 pitch_keycenter=60\n<group> sw_lokey=24 sw_hikey=25 sw_last=25", "hikey=59 pitch_keycenter=60\n<region> sample=sus.wav lokey=60 hikey=66 pitch_keycenter=60 volume=10\n<group> sw_lokey=24 sw_hikey=25 sw_last=25", 1), None, "patch"),
    "PE-07": (lambda t: t.replace("ampeg_release=6", "ampeg_release=6 end=96000"), None, "unknown"),
}


@pytest.mark.parametrize("case", list(BAD))
def test_v2_still_catches_real_defects(lab, case):
    edit, prepare, want = BAD[case]
    if prepare:
        prepare(lab.dir)
    text = edit(GOOD)
    assert text != GOOD or prepare
    r = lab(text)[1][case[:5]]
    assert r["result"] == "FAIL", r
    if want:
        assert {x["cause"] for x in r["by_keyswitch"].values() if x["result"] == "FAIL"} == {want}


def test_silent_keyswitch_is_a_failure_not_a_crash(lab):
    """한 연주법의 녹음이 통째로 안 들리는 음원: 도구가 멈추지 않고 PE-01 불합격으로 적는다."""
    for i in (1, 2):
        tone(lab.dir / f"sta{i}.wav", 0.6, level=0.0005)
    r = lab(GOOD)[1]
    assert r["PE-01"]["result"] == "FAIL" and r["PE-01"]["by_keyswitch"]["25"]["should_sound_but_silent"] == list(range(54, 67))
    assert r["PE-05"]["result"] == r["PE-09"]["result"] == "BLOCKED" and r["PE-05"]["by_keyswitch"]["24"]["result"] != "BLOCKED"


def test_truncated_sample_file(lab):
    p = lab.dir / "sus.wav"
    p.write_bytes(p.read_bytes()[:-5000])
    (lab.dir / "p.sfz").write_text(GOOD, encoding="utf-8")
    t = v2.static_checks(lab.dir / "p.sfz")["tests"]["PF-10"]
    assert t == {"result": "FAIL", "truncated": {"sus.wav": 5000}}


def test_engine_fault_is_not_blamed_on_the_recording(lab, tmp_path_factory):
    """엔진이 규정과 다르게 내는 상황: 기대값은 원본으로 계산하고, 엔진에는 반 토막에 3 dB 작은 샘플을 준다."""
    other = tmp_path_factory.mktemp("fault")
    for f in lab.dir.glob("*.wav"):
        x, _ = sf.read(f)
        sf.write(other / f.name, x[: len(x) // 2] * 0.7, SR, subtype="PCM_24")
    for d in (lab.dir, other):
        (d / "p.sfz").write_text(GOOD, encoding="utf-8")
    cause.read_wav.cache_clear()
    r = cause.analyse(other / "p.sfz", v2.static_checks(lab.dir / "p.sfz"), sn)["by_keyswitch"]
    assert all(v["cause"][t] == "engine" for v in r.values() for t in ("PE-07", "PE-09")), r
    ok = cause.analyse(lab.dir / "p.sfz", v2.static_checks(lab.dir / "p.sfz"), sn)["by_keyswitch"]
    assert all(all(v["matches"].values()) for v in ok.values()), ok


def test_fixed_gain_does_not_depend_on_velocity_or_channels():
    g = cause.fixed_gain(sn)
    assert all(max(v.values()) - min(v.values()) < 0.1 for v in g.values()), g


# ---------------------------------------------------------------- 실제 음원으로 만든 결과 파일
def test_flute_v1_verdict_is_kept():
    """기준이 바뀌었다고 플루트의 1판 불합격을 지우거나 고치지 않는다."""
    import json
    a, b = (json.loads((IKE / p).read_text(encoding="utf-8")) for p in ("flute/patch_results.json", "archive/flute_patch_results_spec1.json"))
    assert a["patch_spec_version"] == b["patch_spec_version"] == "1"
    assert {k: v["result"] for k, v in a["render_checks"].items() if v["result"] == "FAIL"} == dict.fromkeys(("PE-04", "PE-07", "PE-08", "PE-09", "PE-10"), "FAIL")
    trial = json.loads((IKE / "flute" / "patch_results_spec2_trial.json").read_text(encoding="utf-8"))
    assert trial["patch_spec_version"] == "2" and "정식 판정이 아니다" in trial["note"]
