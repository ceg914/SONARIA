#!/usr/bin/env python3
"""artifacts/step0/results/*.json → 상태 요약(Markdown 표). 보고서 숫자를 손으로 옮기지 않기 위한 도구."""
import json
import sys
from pathlib import Path

RES = Path(__file__).resolve().parents[1] / "artifacts" / "step0" / "results"


def main():
    rows = []
    for p in sorted(RES.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        env = d.get("environment", {})
        rows.append((p.stem, d.get("status"), env.get("time", ""), d.get("command", "")))
    print("| 결과 파일 ID | 상태 | 기록 시각 | 명령 |")
    print("|---|---|---|---|")
    for r in rows:
        print(f"| {r[0]} | {r[1]} | {r[2]} | `{r[3]}` |")


if __name__ == "__main__":
    sys.exit(main())
