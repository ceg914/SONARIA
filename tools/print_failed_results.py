#!/usr/bin/env python3
"""CI 로그용: artifacts/step0·step1·step2/results에서 FAIL인 결과 파일 내용을 출력한다(앞부분 4,000자)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
n = 0
for d in ("step0", "step1", "step2"):
    for p in sorted((ROOT / "artifacts" / d / "results").glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("status") == "FAIL":
            n += 1
            data.pop("environment", None)
            print(f"===== {d}/{p.name}")
            print(json.dumps(data, ensure_ascii=False, indent=1)[:4000])
print(f"FAIL 결과 {n}개")

# STEP 1 상태 표와 주요 수치(CI 산출물을 받을 수 없는 환경에서도 로그로 확인)
print("===== STEP 1 상태")
for p in sorted((ROOT / "artifacts" / "step1" / "results").glob("*.json")):
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    line = f"{data.get('id')} {data.get('status')}"
    if data.get("id", "").startswith("S1-07") and "items" in data:
        line += " " + json.dumps({k: v.get("median_s", v.get("value")) for k, v in data["items"].items()})
    if data.get("id") == "S1-08" and "measurements" in data:
        line += " " + json.dumps({k: (v.get("p95_ms"), v.get("max_ms"), v.get("samples")) if isinstance(v, dict) else v
                                  for k, v in data["measurements"].items()}, ensure_ascii=False)
    print(line)

print("===== STEP 2 상태")
for p in sorted((ROOT / "artifacts" / "step2" / "results").glob("*.json")):
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    print(f"{data.get('id')} {data.get('status')}")
