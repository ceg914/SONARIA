#!/usr/bin/env python3
"""38종 목표 악기 → 실제 후보 대응표 생성. 손으로 적지 않고 실제 파일 목록에서 확인한다.

입력:
  - FluidR3 GM / MuseScore General Lite 프리셋 이름(sonaria_poc 엔진으로 로드해 조회)
  - VSCO 2 CE SFZ 브랜치 파일 목록, VCSL 파일 목록(git ls-tree 결과 텍스트, 경로는 인자)
출력: artifacts/step0/instrument_table.json (문서 작성용)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "prototypes" / "step0" / "python"))
import step0_common as C  # noqa: E402

fc = C.load_engine_module()

# (팩, 목표 악기, GM 프로그램(0-기준) 또는 None, VSCO 2 CE 패턴, VCSL 패턴, 비고)
TARGETS = [
    ("Cathedral Keys", "그랜드 피아노", 0, None, "Grand Piano", ""),
    ("Cathedral Keys", "업라이트 피아노", None, "UprightPiano.sfz", "Upright Piano", "GM에 업라이트 없음"),
    ("Cathedral Keys", "파이프 오르간", 19, "OrganLoud.sfz", "Pipe Organ", ""),
    ("Cathedral Keys", "하프시코드", 6, None, "Harpsichord", ""),
    ("Celestial Chimes", "오르골", 10, None, None, ""),
    ("Celestial Chimes", "칼림바", 108, None, "Kalimba", ""),
    ("Celestial Chimes", "첼레스타", 8, None, None, ""),
    ("Celestial Chimes", "글로켄슈필", 9, "Glockenspiel.sfz", "Glockenspiel", ""),
    ("Celestial Chimes", "비브라폰", 11, None, "Vibraphone", ""),
    ("Silken Strings", "콘서트 하프", 46, "Harp.sfz", "Concert Harp", ""),
    ("Silken Strings", "포크 하프", None, None, "Folk Harp", "GM은 하프 1종(46)뿐"),
    ("Silken Strings", "어쿠스틱 기타", 25, None, None, ""),
    ("Silken Strings", "클래식 기타", 24, None, None, ""),
    ("Silken Strings", "바이올린", 40, "SViolin-KS.sfz", None, "VSCO는 독주 바이올린"),
    ("Silken Strings", "비올라", 41, "ViolaEns-KS.sfz", None, "VSCO는 앙상블(독주 아님)"),
    ("Silken Strings", "첼로", 42, "CelloEns-KS.sfz", None, "VSCO는 앙상블(독주 아님)"),
    ("Sylvan Winds", "플루트", 73, "Flute-KS.sfz", None, ""),
    ("Sylvan Winds", "오카리나", 79, None, "Ocarina", ""),
    ("Sylvan Winds", "리코더", 74, None, "Recorder", ""),
    ("Sylvan Winds", "팬플루트", 75, None, None, ""),
    ("Sylvan Winds", "클라리넷", 71, "Clarinet-KS.sfz", None, ""),
    ("Sylvan Winds", "오보에", 68, "OboeSusVib.sfz", None, ""),
    ("Ancient Kingdom", "류트", None, None, None, "GM에 없음. 나일론 기타(24) 등으로 대체 필요"),
    ("Ancient Kingdom", "리라", None, None, None, "GM에 없음. 하프(46)·고토(107) 등으로 대체 필요"),
    ("Ancient Kingdom", "만돌린", None, None, None, "GM에 없음"),
    ("Ancient Kingdom", "덜시머", 15, None, "Psaltery", "GM 15는 해머드 덜시머. VCSL Psaltery는 같은 악기가 아님(대체 후보)"),
    ("Ancient Kingdom", "백파이프", 109, None, None, ""),
    ("Royal Orchestra", "호른", 60, "FHornSus.sfz", None, ""),
    ("Royal Orchestra", "트럼펫", 56, "TrumpetSus.sfz", None, ""),
    ("Royal Orchestra", "트롬본", 57, "TromboneSus.sfz", None, ""),
    ("Royal Orchestra", "튜바", 58, "TubaSus.sfz", None, ""),
    ("Royal Orchestra", "팀파니", 47, "Timpani.sfz", "Timpani", ""),
    ("Royal Orchestra", "튜블러 벨", 14, "TubularBells.sfz", "Tubular Bells", ""),
    ("Ethereal Voices", "혼성 합창", 52, None, None, "GM 52 Choir Aahs(합창 '아' 모음 대체)"),
    ("Ethereal Voices", "여성 합창", 52, None, None, "성부 구분 없는 GM 대체"),
    ("Ethereal Voices", "남성 합창", 52, None, None, "성부 구분 없는 GM 대체"),
    ("Ethereal Voices", "앰비언트 패드", 89, None, None, "GM 88~95 신스 패드(합성음)"),
    ("Ethereal Voices", "드론", None, None, None, "전용 패치 없음. 패드 지속음 또는 합성 생성 필요"),
]


def presets(path: Path) -> dict[int, str]:
    if not path.is_file():
        return {}
    e = fc.Engine()
    e.add_track("p", "fluidsynth", str(path), 0, 0, 16, True)
    out = {num: name for num, name in e.tracks()[0]["info"]["presets"] if num < 128}  # bank 0
    e.shutdown()
    return out


def main(vsco_names: Path, vcsl_names: Path):
    fl = presets(C.SF2_FLUIDR3)
    ms = presets(C.SF3_MUSESCORE)
    vsco = set(vsco_names.read_text().splitlines()) if vsco_names.is_file() else set()
    vcsl = vcsl_names.read_text().splitlines() if vcsl_names.is_file() else []
    rows = []
    for pack, name, gm, vpat, cpat, note in TARGETS:
        vcsl_hits = sorted({"/".join(p.split("/")[:3]) for p in vcsl if cpat and cpat.lower() in p.lower() and p.count("/") >= 2})
        rows.append({
            "pack": pack, "instrument": name, "gm_program": gm,
            "fluidr3_preset": fl.get(gm) if gm is not None else None,
            "musescore_preset": ms.get(gm) if gm is not None else None,
            "vsco2ce_sfz": vpat if (vpat and vpat in vsco) else None,
            "vcsl_dirs": vcsl_hits[:4], "note": note})
    out = C.ARTIFACTS / "instrument_table.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in rows:
        print(r["instrument"], r["gm_program"], r["fluidr3_preset"], r["musescore_preset"], r["vsco2ce_sfz"], r["vcsl_dirs"][:2])


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
