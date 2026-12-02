#!/usr/bin/env python3
"""STEP 2 시험 결과를 docs/step2_evidence/로 복사하고 목록을 만든다.

- artifacts/step2/results/*.json      → docs/step2_evidence/results/
- artifacts/step2/first_runs/*.json   → docs/step2_evidence/first_runs/ (첫 실행 FAIL 기록, 지우지 않음)
- artifacts/step2/listening/index.json → docs/step2_evidence/listening_index.json (WAV는 커밋하지 않음)

경로의 저장소 위치와 홈 디렉터리는 <repo>, ~로 바꾼다(개인 경로가 문서에 남지 않게).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts" / "step2"
DST = ROOT / "docs" / "step2_evidence"


def clean(text: str) -> str:
    text = text.replace(str(ROOT), "<repo>").replace(str(Path.home()), "~")
    return re.sub(r"/tmp/[A-Za-z0-9_\-./가-힣 ]*?(?=[\"'\\\\])", "<tmp>", text)


def _time(d: dict) -> str:
    env = d.get("environment") or {}
    return env.get("time") or d.get("date") or d.get("time") or "-"


def copy_dir(src: Path, dst: Path) -> list[tuple[str, str, str, str]]:
    dst.mkdir(parents=True, exist_ok=True)
    rows = []
    for p in sorted(src.glob("*.json")):
        t = clean(p.read_text(encoding="utf-8"))
        (dst / p.name).write_text(t, encoding="utf-8")
        d = json.loads(t)
        rows.append((p.name, str(d.get("id", p.stem)), str(d.get("status", d.get("numeric_status", "-"))), _time(d)))
    return rows


def main() -> int:
    res = copy_dir(ART / "results", DST / "results")
    first = copy_dir(ART / "first_runs", DST / "first_runs") if (ART / "first_runs").is_dir() else []
    li = ART / "listening" / "index.json"
    if li.is_file():
        (DST / "listening_index.json").write_text(clean(li.read_text(encoding="utf-8")), encoding="utf-8")
    lines = ["STEP 2 시험 결과 사본(Linux 컨테이너). 원본은 `artifacts/step2/results/`(Git 제외). "
             "기준은 `docs/STEP_2_TEST_PLAN.md`. Windows CI 결과는 `ci_runs.md`.", "",
             "| 파일 | 시험 | 상태 | 기록 시각 |", "|---|---|---|---|"]
    lines += [f"| {f} | {i} | {s} | {t} |" for f, i, s, t in res]
    if first:
        lines += ["", "## 첫 실행 기록(보존)", "", "고치기 전 첫 실행 결과다. 고친 이유는 `docs/STEP_2_REPORT.md` 5장.", "",
                  "| 파일 | 시험 | 상태 | 기록 시각 |", "|---|---|---|---|"]
        lines += [f"| {f} | {i} | {s} | {t} |" for f, i, s, t in first]
    (DST / "results_index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(len(res), "개 결과,", len(first), "개 첫 실행 기록 복사")
    return 0


if __name__ == "__main__":
    sys.exit(main())
