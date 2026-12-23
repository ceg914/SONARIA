"""악기 지식 하나 ← 여러 패치 ← 여러 프리셋 연결표의 시험.

  python -m pytest -q -p no:cacheprovider docs/ike/tests/test_ike_map.py
"""
import copy
import json
import sys
from pathlib import Path

import pytest

IKE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(IKE / "tools"))
import ike_map as K  # noqa: E402
import ike_templates as T  # noqa: E402

D = json.loads(K.MAP.read_text(encoding="utf-8"))


def patch(d, i):
    return next(p for p in d["patches"] if p["patch_id"] == i)


def test_map_is_consistent():
    assert K.check(D) == []


@pytest.mark.parametrize("change,word", [
    (lambda d: d["knowledge"].append(d["knowledge"][0]), "두 번"),
    (lambda d: patch(d, "vsco2ce.flute_susvib").update(knowledge="profile.none"), "없는 악기 지식"),
    (lambda d: patch(d, "vsco2ce.flute_susvib").update(sha256="0" * 64), "다른 파일"),
    (lambda d: patch(d, "vsco2ce.flute_susvib").update(knowledge="profile.harp.concert_pedal", claims="docs/ike/flute/flute_release.json"), "악기가 다름"),
    (lambda d: patch(d, "gm.fluidr3.clarinet").update(recorded_instrument="클라리넷"), "대체 음색"),
    (lambda d: patch(d, "gm.fluidr3.clarinet").update(kinship="same_instrument"), "무엇을 녹음했는지"),
    (lambda d: patch(d, "gm.fluidr3.clarinet").update(claims="docs/ike/flute/patch_claims_susvib.json"), "재지 않았는데"),
    (lambda d: d["presets"][0].update(range=[60, 96]), "사실을 적음")])
def test_wrong_links_are_caught(change, word):
    d = copy.deepcopy(D)
    change(d)
    assert any(word in b for b in K.check(d)), K.check(d)


def test_two_flute_patches_share_facts_but_not_measurements():
    ks, sv = K.show(D, "vsco2ce.flute_ks"), K.show(D, "vsco2ce.flute_susvib")
    assert ks["instrument_facts_shared"] == sv["instrument_facts_shared"] > 0
    # 같은 악기라도 한 패치의 측정값이 다른 패치로 새지 않는다: 스타카토는 KS 패치에만 있다
    assert "patch.staccato" in ks["measured_on_this_patch"] and "patch.staccato" not in sv["measured_on_this_patch"]


def test_susvib_sentences_come_from_the_file():
    saved = json.loads((IKE / "flute/patch_claims_susvib.json").read_text(encoding="utf-8"))["claims"]
    m = json.loads((IKE / "flute/patch_results_susvib_spec4.json").read_text(encoding="utf-8"))
    assert all(T.one(m, c["profile_field"])[1] == c["statement"] for c in saved)


def test_substitute_has_no_abilities():
    assert K.show(D, "gm.fluidr3.clarinet")["measured_on_this_patch"] == {}
