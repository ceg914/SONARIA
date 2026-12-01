#!/usr/bin/env python3
"""STEP 1 시험 결과(artifacts/step1/results/*.json)를 docs/step1_evidence/results/로 복사하고 목록을 만든다.
경로의 저장소 위치와 홈 디렉터리는 <repo>, ~로 바꾼다(개인 경로가 문서에 남지 않게)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "artifacts" / "step1" / "results"
DST = ROOT / "docs" / "step1_evidence" / "results"


def clean(text: str) -> str:
    text = text.replace(str(ROOT), "<repo>").replace(str(Path.home()), "~")
    return re.sub(r"/tmp/[A-Za-z0-9_\-./가-힣 ]*?(?=[\"'\\\\])", "<tmp>", text)


def main() -> int:
    DST.mkdir(parents=True, exist_ok=True)
    rows = []
    for p in sorted(SRC.glob("*.json")):
        t = clean(p.read_text(encoding="utf-8"))
        (DST / p.name).write_text(t, encoding="utf-8")
        d = json.loads(t)
        rows.append(f"| {d['id']} | {d['status']} | {d['environment']['time']} |")
    head = ("STEP 1 시험 결과 사본(Linux 컨테이너). 원본은 `artifacts/step1/results/`(Git 제외). "
            "기준은 `docs/STEP_1_TEST_PLAN.md`.\n\n| 시험 | 상태 | 기록 시각 |\n|---|---|---|\n")
    (DST.parent / "results_index.md").write_text(head + "\n".join(rows) + "\n", encoding="utf-8")
    print(len(rows), "개 복사")
    return 0


if __name__ == "__main__":
    sys.exit(main())
