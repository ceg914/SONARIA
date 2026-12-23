"""음원 기준 3판(보관본 archive/ike_patch_probe_v3.py)의 시험. 여운이 길고 키스위치가 없는 합성 발현 음원(정답을 아는 소리)만 쓴다.

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_patch_v3.py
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


v2, v3 = archived("ike_patch_probe_v2"), archived("ike_patch_probe_v3")
SR = 48000


def pluck(path, midi=60, seconds=9.0, level=0.12, harm=(1, 0.6, 0.35, 0.2), db_per_s=7.0, inharm=0.0):
    """뜯은 현: 바로 시작해 끝까지 잦아든다. 높은 배음이 먼저 사라진다."""
    t = np.arange(int(seconds * SR)) / SR
    f = 440 * 2 ** ((midi - 69) / 12)
    x = sum(a * np.sin(2 * np.pi * f * (i + 1) * np.sqrt(1 + inharm * (i + 1) ** 2) * t) * 10 ** (-db_per_s * (1 + i) * t / 20) for i, a in enumerate(harm) if f * (i + 1) < 20000)
    x *= level * np.minimum(t / 0.003, 1) * np.minimum((seconds - t) / 0.005, 1)
    sf.write(path, np.stack([x, x], 1).astype(np.float32), SR, subtype="PCM_24")


COMMON = "lokey=50 hikey=69 pitch_keycenter=60"
ONE = f"<group> ampeg_release=5\n<region> sample=a.wav {COMMON}\n"
RR = "<group> ampeg_release=5 seq_length=3\n" + "".join(f"<region> sample={s}.wav seq_position={i + 1} {COMMON}\n" for i, s in enumerate("abc"))


@pytest.fixture
def lab(tmp_path, monkeypatch):
    for s, h in zip("abc", ((1, 0.6, 0.35, 0.2), (0.6, 1, 0.3, 0.1), (0.5, 0.4, 1, 0.3))):
        pluck(tmp_path / f"{s}.wav", harm=h)
    monkeypatch.setattr(drop, "run", lambda *a, **k: {"different_renders": 0, "sample_failures": 0})

    def run(text, tool=v3):
        cause.read_wav.cache_clear()
        (tmp_path / "p.sfz").write_text(text, encoding="utf-8")
        st = tool.static_checks(tmp_path / "p.sfz")
        return st["tests"], tool.render_checks(tmp_path / "p.sfz", st, BUILD)["tests"]
    run.dir = tmp_path
    return run


def test_single_long_sample_is_reported_as_identical(lab):
    """2판의 한계: 샘플이 하나인데 여운이 겹쳐 변주가 있는 것으로 세었다. 3판은 단독 음에서 센다."""
    old = lab(ONE, v2)[1]["PE-08"]
    assert old["result"] == "PASS" and old["by_keyswitch"]["None"]["notes"]["60@500ms"]["distinct_waveforms"] > 1
    files, new = lab(ONE)
    r = new["PE-08"]["by_keyswitch"]["None"]
    assert (r["result"], r["reason"], r["cause"]) == ("WARN", "same_waveform", "patch") and set(r["distinct_waveforms"].values()) == {1}
    # 빼기로 구한 한 음의 몫은 8번 모두 같다(여운이 쌓여도 크기 폭이 0)
    assert all(n["spread_db"] < 0.01 and n["sounded"] == 8 and n["method"] == "own_contribution" for n in r["notes"].values())
    good = ("PE-00", "PE-01", "PE-02", "PE-04", "PE-07", "PE-09", "PE-10", "PE-11", "PE-13")
    assert {k: new[k]["result"] for k in good} == dict.fromkeys(good, "PASS")
    assert new["PE-03"]["result"] == "N/A" and files["PF-11"]["by_keyswitch"]["None"] == {"sample_roots": [60], "max_shift_semitones": 10}
    p = new["PE-13"]["by_keyswitch"]["None"]
    assert p["all_keys_held"]["voices"] == 20 and p["three_passes"]["at_64_voices"]["voices"] <= 64


def test_round_robin_is_counted_and_a_missing_position_fails(lab):
    ok = lab(RR)[1]["PE-08"]["by_keyswitch"]["None"]
    assert ok["reason"] != "same_waveform" and set(ok["distinct_waveforms"].values()) == {3} and all(n["sounded"] == 8 for n in ok["notes"].values())
    hole = "\n".join(x for x in RR.splitlines() if "seq_position=2" not in x) + "\n"  # 세 번에 한 번 소리가 안 난다
    with pytest.raises(TypeError):  # 2판 도구는 소리가 빠진 음을 만나면 판정하지 못하고 멈춘다
        lab(hole, v2)
    bad = lab(hole)[1]["PE-08"]["by_keyswitch"]["None"]
    assert (bad["result"], bad["reason"], bad["cause"]) == ("FAIL", "not_sounding", "unknown") and bad["notes"]["60@500ms"]["sounded"] < 8


def test_uneven_round_robin(lab):
    pluck(lab.dir / "b.wav", level=0.03)
    r = lab(RR)[1]["PE-08"]["by_keyswitch"]["None"]
    assert (r["result"], r["reason"]) == ("WARN", "uneven"), r


def test_note_off_effect_and_long_tail(lab):
    rows = lambda r: r[1]["PE-06"]["by_keyswitch"]["None"]["keys"]["60"]  # noqa: E731
    damped = rows(lab(ONE.replace("ampeg_release=5", "ampeg_release=0.3")))
    assert damped["release_effect_at_1s_db"] is None or damped["release_effect_at_1s_db"] < -40
    assert damped["release_to_-60db_ms"] < 400 < damped["held_to_-60db_ms"]
    files, tests = lab(ONE.replace("ampeg_release=5", "loop_mode=one_shot"))  # 건반을 떼도 끝까지 난다
    ring = rows((files, tests))
    assert abs(ring["release_effect_at_1s_db"]) < 0.1 and ring["release_to_-60db_ms"] > 4000
    assert files["PF-07"]["loop_mode"] == ["one_shot"] and tests["PE-11"]["result"] == "PASS" and tests["PE-11"]["waited_s"] > 9


def test_note_that_never_ends_fails(lab):
    r = lab(ONE.replace("ampeg_release=5", "ampeg_release=99 loop_mode=loop_continuous loop_start=1000 loop_end=40000"))[1]["PE-11"]
    assert r["result"] == "FAIL" and r["wait_capped"], r


@pytest.mark.parametrize("edit,want", [(lambda t: t.replace("<group>", "<group> polyphony=2"), ("FAIL", None)), (lambda t: t.replace("<region>", "<region> volume=24"), ("WARN", "over_0dbfs"))])
def test_polyphony_faults(lab, edit, want):
    files, tests = lab(edit(ONE))
    r = tests["PE-13"]["by_keyswitch"]["None"]
    assert (r["result"], r["reason"] if want[1] else None) == want, r
    assert files["PF-07"]["choke_opcodes"] == (["polyphony"] if want[0] == "FAIL" else [])


def test_dependent_measurements_are_blocked_when_notes_cannot_be_isolated(lab, monkeypatch):
    """소리 끊기가 듣지 않는 엔진을 흉내 낸다: 뒤의 시험을 모두 BLOCKED로 적는다."""
    class Deaf:
        def __init__(self, *a):
            self._e = sn.Engine(*a)

        def panic(self):
            pass

        def __getattr__(self, n):
            return getattr(self._e, n)

    (lab.dir / "p.sfz").write_text(ONE, encoding="utf-8")
    cause.read_wav.cache_clear()
    st = v3.static_checks(lab.dir / "p.sfz")
    why = cause.analyse(lab.dir / "p.sfz", st, sn)
    fake = type(sys)("sonaria_native")
    fake.Engine = Deaf
    monkeypatch.setitem(sys.modules, "sonaria_native", fake)
    monkeypatch.setattr(cause, "analyse", lambda *a, **k: why)
    r = v3.render_checks(lab.dir / "p.sfz", st, BUILD)["tests"]
    assert r["PE-00"]["result"] == "FAIL" and {v["result"] for k, v in r.items() if k != "PE-00"} == {"BLOCKED"} and len(r) == 14


@pytest.mark.parametrize("midi", range(24, 104, 7))
def test_pitch_estimate_on_plucked_tones(tmp_path, midi):
    """낮은 현(C1)부터 높은 현(G7)까지, 배음이 조금 높게 벌어진 뜯은 소리에서도 기본음을 5센트 안으로 찾는다."""
    pluck(tmp_path / "x.wav", midi, 1.2, harm=(0.5, 1, 0.8, 0.5, 0.3), inharm=2e-5)
    x, _ = sf.read(tmp_path / "x.wav", dtype="float32")
    f = v3.estimate_f0(x[int(0.3 * SR): SR])
    assert abs(1200 * np.log2(f / (440 * 2 ** ((midi - 69) / 12)))) < 5


@pytest.mark.parametrize("midi", (33, 35, 38))
def test_known_limit_missing_fundamental(tmp_path, midi):
    """알려진 한계(명세 7장): 기본음이 거의 없는 낮은 음을 렌더 시험은 한 옥타브 높게 읽는다. 원본 점검 도구는 맞게 읽는다."""
    import ike_sample_check as raw
    pluck(tmp_path / "x.wav", midi, 2.4, harm=(0.0007, 0.18, 1, 0.5, 0.14, 0.3, 0.07))
    x, _ = sf.read(tmp_path / "x.wav", dtype="float32", always_2d=True)
    f = v3.estimate_f0(x[int(0.3 * SR): SR])
    assert abs(1200 * np.log2(f / (440 * 2 ** ((midi - 69) / 12))) - 1200) < 5
    assert abs(raw.harmonics(x[4800:].mean(axis=1), SR, midi)[1]) < 2
