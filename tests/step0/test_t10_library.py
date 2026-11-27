"""T10: 라이브러리 인덱스 — 등록·해시·중복·누락·경로 이동 후 재연결, 원본 무변경.
추가: InstrumentProfile(악기 지식)과 PatchCapabilities(실제 음원 지원 범위) 분리, AI 컨텍스트에 미지원 표현을 넘기지 않음.
"""
import json
import shutil
from pathlib import Path

import pytest

import step0_common as C
from library_index import LibraryIndex, sf2_capabilities, sfz_capabilities, snapshot

PROFILES = Path(__file__).resolve().parents[2] / "resources" / "instrument_profiles"

# 프로필의 연주법 이름 → 음원 키스위치 라벨 대응(STEP 3에서 정식 매핑 표로 확정)
ARTICULATION_MAP = {"staccato": "D#2 Staccato", "vibrato": "C#2 Sustain Vibrato"}


def ai_instrument_context(profile: dict, caps: dict) -> dict:
    supported = [t for t in profile["techniques"] if ARTICULATION_MAP.get(t) in caps.get("articulations", [])]
    unknown = [k for k, v in caps.items() if v == "unknown"]
    return {"instrument": profile["name"], "patch_key_range": caps.get("key_range"),
            "supported_articulations": supported,
            "profile_only_needs_approximation": [t for t in profile["techniques"] if t not in supported],
            "unknown_capabilities": unknown}


def test_t10_library(tmp_path):
    vsco = C.SFZ_HARP.parent
    if not C.SFZ_HARP.is_file():
        C.record("T10", "BLOCKED", {"reason": "VSCO 2 CE 음원 없음"})
        pytest.skip("음원 없음")
    harp_wavs = sorted((vsco / "Strings" / "Harp").glob("*.wav"))
    originals = [C.SF2_FLUIDR3, C.SF3_MUSESCORE, C.SFZ_HARP, C.SFZ_FLUTE_KS] + harp_wavs
    originals = [p for p in originals if p.is_file()]
    before = snapshot(originals)

    idx = LibraryIndex(tmp_path / "library.sqlite")
    reg = []
    reg.append(idx.register("fluidr3.gm", C.SF2_FLUIDR3, "patch", pack="범용 GM", fmt="sf2", engine="fluidsynth",
                            source_url="Ubuntu fluid-soundfont-gm 3.1-5.3", license="MIT"))
    if C.SF3_MUSESCORE.is_file():
        reg.append(idx.register("musescore.general.lite", C.SF3_MUSESCORE, "patch", pack="범용 GM", fmt="sf3",
                                engine="fluidsynth", source_url="Ubuntu musescore-general-soundfont-small 0.2.1-1",
                                license="MIT(일부 PD/CC0)"))
    reg.append(idx.register("vsco2ce.harp", C.SFZ_HARP, "patch", pack="Silken Strings", root=vsco, fmt="sfz",
                            engine="sfizz|liquidsfz", source_url="https://github.com/sgossner/VSCO-2-CE (SFZ 6dd651d)", license="CC0-1.0"))
    for w in harp_wavs:
        idx.register("vsco2ce.harp", w, "sample", pack="Silken Strings", root=vsco, fmt="wav", license="CC0-1.0")

    # 중복: 같은 파일을 다른 위치에 복사해 등록
    lib = tmp_path / "라이브러리_A"
    shutil.copytree(vsco / "Strings" / "Harp", lib / "Harp")
    shutil.copy2(C.SFZ_HARP, lib / "Harp.sfz")
    for w in sorted((lib / "Harp").glob("*.wav"))[:5]:
        idx.register("copy.harp", w, "sample", root=lib)
    dups = idx.duplicates()

    # 누락 → 이동 → 재연결
    moved = tmp_path / "옮긴_위치" / "nested"
    moved.parent.mkdir()
    shutil.move(str(lib), str(moved))
    missing = idx.scan_missing()
    relink = idx.relink(tmp_path / "옮긴_위치")
    missing_after = idx.scan_missing()
    bad_hash = idx.verify_hashes()

    # 손상 감지: 사본 하나를 바꾸면 해시 검사에서 잡힌다
    victim = Path(relink["relinked"][0][1])
    victim.write_bytes(victim.read_bytes()[:-100] + b"\0" * 100)
    corrupted = idx.verify_hashes()

    # 기능 분석과 프로필 분리
    caps = {"vsco2ce.harp": sfz_capabilities(C.SFZ_HARP), "vsco2ce.flute_ks": sfz_capabilities(C.SFZ_FLUTE_KS),
            "fluidr3.piano": sf2_capabilities(C.SF2_FLUIDR3, 0, 0), "fluidr3.musicbox": sf2_capabilities(C.SF2_FLUIDR3, 0, 10),
            "fluidr3.organ": sf2_capabilities(C.SF2_FLUIDR3, 0, 19)}
    if C.SF3_MUSESCORE.is_file():
        caps["musescore.piano_sf3"] = sf2_capabilities(C.SF3_MUSESCORE, 0, 0)
    for k, v in caps.items():
        idx.set_capabilities(k, v)
    flute_profile = json.loads((PROFILES / "flute.json").read_text(encoding="utf-8"))
    harp_profile = json.loads((PROFILES / "harp.json").read_text(encoding="utf-8"))
    ctx_flute = ai_instrument_context(flute_profile, idx.capabilities("vsco2ce.flute_ks"))
    ctx_harp = ai_instrument_context(harp_profile, idx.capabilities("vsco2ce.harp"))
    profile_has_no_patch_fields = not any(k in flute_profile for k in ("key_range", "velocity_layers", "keyswitches"))
    legato_not_claimed = "legato" not in ctx_flute["supported_articulations"]

    after = snapshot(originals)
    unchanged = before == after
    ok = (len(dups) >= 5 and len(missing) == 5 and not relink["unresolved"] and not missing_after and not bad_hash
          and corrupted == [str(victim)] and unchanged and profile_has_no_patch_fields and legato_not_claimed
          and set(ctx_flute["supported_articulations"]) == {"staccato", "vibrato"})
    C.record("T10", "PASS" if ok else "FAIL", {
        "registered": reg, "duplicate_groups": len(dups), "missing_detected": len(missing),
        "relinked": len(relink["relinked"]), "unresolved": relink["unresolved"], "missing_after_relink": missing_after,
        "hash_mismatch_after_relink": bad_hash, "corruption_detected": corrupted == [str(victim)],
        "originals_checked": len(originals), "originals_unchanged": unchanged,
        "capabilities": caps, "ai_context_flute": ctx_flute, "ai_context_harp": ctx_harp,
        "profile_patch_separation": profile_has_no_patch_fields,
        "command": "pytest tests/step0/test_t10_library.py"})
    assert ok
