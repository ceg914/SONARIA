"""docs/ike의 배포 데이터(승인본)에서 제품이 읽을 resources/instrument_knowledge.json을 만든다.

application의 usable·usable_with_conditions 값만 옮긴다. restricted와 not_released는 값 없이 '미확인'으로 센다.
사용: python tools/build_instrument_knowledge.py [--check]"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "resources" / "instrument_knowledge.json"
NAMES = {"harp": "하프", "violin": "바이올린", "viola": "비올라", "cello": "첼로", "double_bass": "더블베이스", "flute": "플루트",
         "clarinet": "클라리넷", "grand_piano": "그랜드 피아노", "upright_piano": "업라이트 피아노", "timpani": "팀파니",
         "horn": "호른", "trumpet": "트럼펫", "trombone": "트롬본", "trombone_f": "트롬본(F 밸브)", "tuba": "튜바"}


def _midi(v):
    return v.get("midi") if isinstance(v, dict) else v


def build() -> dict:
    out = []
    for d, name in NAMES.items():
        base = ROOT / "docs" / "ike" / d
        src = base / (f"{d}_approved.json" if d != "flute" else "flute_release.json")
        raw = src.read_bytes().replace(b"\r\n", b"\n")  # Windows에서 받은 사본도 같은 해시가 되게 한다
        j = json.loads(raw)
        app = j["application"]

        def values(field):
            a = app.get(field, {})
            return a.get("values", []) if a.get("status") in ("usable", "usable_with_conditions") else []

        ends = {"low": [], "high": []}
        for v in values("range_general_midi"):
            m = _midi(v["value"])
            if isinstance(m, int):
                ends["low" if v["field"].endswith("[0]") else "high"].append(
                    {"midi": m, "claim": v["claim_id"], "conditions": v["conditions"],
                     "is_limit": not (isinstance(v["value"], dict) and "한계가 아님" in v["value"].get("meaning", ""))})
        poly = [{"value": v["value"] if isinstance(v["value"], int) else v["value"].get("total"), "claim": v["claim_id"],
                 "conditions": v["conditions"], "is_limit": not v["conditions"]} for v in values("polyphony") if isinstance(v["value"], (int, dict))]
        out.append({"id": j["profile_id"], "name": name, "schema": j["schema"], "source": str(src.relative_to(ROOT).as_posix()),
                    "source_sha256": hashlib.sha256(raw).hexdigest(), "range_low": ends["low"], "range_high": ends["high"],
                    "polyphony": [p for p in poly if isinstance(p["value"], int)],
                    "unconfirmed_fields": sorted(k for k, a in app.items() if a["status"] == "restricted"),
                    "not_released": len(j.get("not_released", []))})
    return {"schema": "sonaria.instrument_knowledge.v1", "profiles": out}


def main() -> int:
    text = json.dumps(build(), ensure_ascii=False, indent=1) + "\n"
    if "--check" in sys.argv:
        same = OUT.is_file() and OUT.read_text(encoding="utf-8") == text
        print("ok" if same else "stale")
        return 0 if same else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
