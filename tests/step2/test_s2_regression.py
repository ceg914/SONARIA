"""S2-01 STEP 0·0.5·1 회귀 요약, S2-02 T17-R2. 기준: docs/STEP_2_TEST_PLAN.md 1장.

STEP 0·STEP 1 pytest를 먼저 실행해 결과 파일을 새로 만든 뒤 이 시험을 돌린다(CI 순서도 같다).
비교 기준: STEP 0.5 최종 기록(docs/step0_5_evidence/results), STEP 1 최종 기록(docs/step1_evidence/results).
"새로 생긴 FAIL" = 지금 FAIL인데 기준 기록은 FAIL이 아닌 시험. 환경 때문에 생긴 BLOCKED(음원 없음)는 FAIL로 치지 않는다.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .s2util import ROOT, record

# STEP 1 CI 기록(docs/step1_evidence/ci_runs.md)에서 이미 FAIL이던 것: Linux CI의 T17-R1(TD-19)
KNOWN_CI_FAIL = {"T17_R1": "Linux CI에서 STEP 1부터 FAIL(TD-19). T17-R2로 다시 잼"}


def _ids(folder: Path, pattern: str) -> set[str]:
    out = set()
    for p in folder.glob("*.py"):
        out |= set(re.findall(pattern, p.read_text(encoding="utf-8")))
    return out


def _status(path: Path) -> str | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8")).get("status")


def test_s2_01_regression_summary():
    ci = os.environ.get("GITHUB_ACTIONS") == "true"
    # Windows CI는 STEP 1 때부터 음원이 필요 없는 STEP 0 시험 일부만 돌린다(워크플로 참고). 계획의 S2-01 기준은 로컬과
    # Linux CI만 정하므로, Windows CI에서 돌리지 않은 STEP 0 시험은 "이 환경에서 실행 안 함"으로 따로 적는다.
    win_ci = ci and os.name == "nt"
    rows, new_fail, missing, not_run = [], [], [], []
    fresh_after = time.time() - 6 * 3600  # 이번 실행에서 새로 만든 기록만 본다
    for step, tests, base_dir, cur_dir, pat in (
            ("STEP 0·0.5", ROOT / "tests" / "step0", ROOT / "docs" / "step0_5_evidence" / "results",
             ROOT / "artifacts" / "step0" / "results", r'C\.record\(\s*"([A-Za-z0-9_]+)"'),
            ("STEP 1", ROOT / "tests" / "step1", ROOT / "docs" / "step1_evidence" / "results",
             ROOT / "artifacts" / "step1" / "results", r'record\(\s*"(S1-[0-9a-z]+)"')):
        ids = _ids(tests, pat)
        if step == "STEP 1":
            ids |= {"S1-07a", "S1-07b", "S1-07c", "S1-07d", "S1-07e", "S1-07f", "S1-07g"}  # 벤치마크가 표로 기록
            ids = {i for i in ids if re.fullmatch(r"S1-\d\d[a-z]?", i)}
        for tid in sorted(ids):
            cur_p = cur_dir / f"{tid}.json"
            cur = _status(cur_p)
            base = _status(base_dir / f"{tid}.json")
            fresh = cur_p.is_file() and cur_p.stat().st_mtime >= fresh_after
            if cur is None or not fresh:
                (not_run if (win_ci and step == "STEP 0·0.5") else missing).append(tid)
            known = ci and tid in KNOWN_CI_FAIL
            regress = cur == "FAIL" and base not in ("FAIL", None) and not known
            if regress:
                new_fail.append(tid)
            rows.append({"step": step, "id": tid, "baseline": base, "now": cur, "fresh": fresh, "new_fail": regress,
                         "known_ci_fail": KNOWN_CI_FAIL.get(tid) if known else None})
    ok = not new_fail and not missing
    record("S2-01", "PASS" if ok else "FAIL", {"rows": rows, "new_fail": new_fail, "missing_or_stale": missing, "ci": ci,
                                               "not_run_in_windows_ci": not_run,
                                               "criterion": "결과 판정이 STEP 1 최종 기록과 환경별로 같고 새로 생긴 FAIL 0"})
    assert ok, (new_fail, missing)


def test_s2_02_t17_r2():
    p = ROOT / "artifacts" / "step0" / "results" / "T17_R2.json"
    st = _status(p)
    d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    record("S2-02", st or "BLOCKED", {"T17_R2": {k: d.get(k) for k in ("status", "pixels", "sample_position")},
                                      "T17_R1_kept": (ROOT / "tests" / "step0" / "test_t17_r1_theme_contrast.py").is_file(),
                                      "criterion": "테마 3종 × 4토큰 픽셀 = 토큰 색(완전 일치). 표본 위치만 글자가 없는 곳으로"})
    assert st == "PASS", d.get("pixels")
