"""음원 기준 4판의 시험. 정답을 아는 합성 음원을 3판과 4판 도구에 똑같이 넣는다. 경우와 정답은 tools/ike_spec4_compare.py에 있다.

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_patch_v4.py
"""
import concurrent.futures as cf
import json
import os
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("soundfile")
IKE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(IKE / "tools"), str(IKE.parents[1] / "build" / "native")]
sn = pytest.importorskip("sonaria_native")
if "sfizz" not in sn.available_backends():
    pytest.skip("sfizz가 없는 빌드", allow_module_level=True)
import ike_pitch  # noqa: E402
import ike_spec4_compare as cmp  # noqa: E402


@pytest.fixture(scope="module")
def rows():
    with cf.ProcessPoolExecutor(4) as ex:
        return [r for rs in ex.map(cmp.job, cmp.JOBS) for r in rs]


def test_every_known_answer_is_found(rows):
    assert len(rows) == 53 and [r for r in rows if not r["spec4_ok"]] == []


def test_nothing_that_was_right_became_wrong(rows):
    assert [r["case"] for r in rows if r["spec3_ok"] and not r["spec4_ok"]] == []


def test_recorded_table_matches_this_run(rows):
    saved = json.loads((IKE / "p15_spec4_synthetic.json").read_text(encoding="utf-8"))
    assert saved["rows"] == json.loads(json.dumps(rows, default=lambda o: o.item()))


@pytest.mark.parametrize("harm", (cmp.NORMAL, cmp.ODD, cmp.ODD_WEAK, cmp.NO_FUND, cmp.SINE))
@pytest.mark.parametrize("seconds", (0.25, 0.7))
@pytest.mark.parametrize("dirt", (0.001, 0.006, 0.02, "rumble", "sympathetic"))
def test_pitch_over_the_range(harm, seconds, dirt):
    for midi in range(50 if seconds < 0.5 else 28, 92, 3):
        r = ike_pitch.estimate(cmp.dirty(cmp.tone(midi, harm, seconds, decay=5), midi, dirt), cmp.SR)
        assert abs(ike_pitch.cents(r["hz"], midi)) < 10, (midi, r)


@pytest.mark.parametrize("patch", ("Harp.sfz", "Flute-KS.sfz"))
def test_real_recordings_land_on_their_own_note(patch):
    """합성음만으로는 부족하다: 첫 판의 계산은 합성 44개를 다 맞히고도 하프 녹음 여럿을 두 옥타브 넘게 틀렸다."""
    import soundfile as sf
    import ike_patch_probe as probe
    root = Path(os.environ.get("SONARIA_SAMPLES", Path.home() / "step0-samples")) / "vsco2ce"
    if not (root / patch).is_file():
        pytest.skip("음원이 없음")
    for r in {r["_wav"]: r for r in probe.static_checks(root / patch)["_regions"]}.values():
        x, sr = sf.read(r["_wav"], always_2d=True)
        a = np.abs(x).max(axis=1)
        i = int(np.argmax(a > 0.1 * a.max()))
        seg = x[i + int(0.05 * sr): i + int(0.35 * sr)] if len(x) < 1.5 * sr else x[i + int(0.3 * sr): i + sr]
        assert abs(ike_pitch.cents(ike_pitch.estimate(seg, sr)["hz"], r["_center"])) < 60, r["_wav"].name
