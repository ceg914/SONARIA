"""STEP 1 시험 공용 도구. 기준은 docs/STEP_1_TEST_PLAN.md(실행 전에 커밋)에 있다.

결과 기록: artifacts/step1/results/<ID>.json (상태 PASS/FAIL/BLOCKED/SKIPPED, 환경, 세부)
"""
from __future__ import annotations

import json
import os
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RESULTS = Path(os.environ.get("SONARIA_STEP1_RESULTS", ROOT / "artifacts" / "step1" / "results"))


def environment() -> dict:
    return {"platform": platform.platform(), "python": sys.version.split()[0], "machine": platform.machine(),
            "ci": os.environ.get("GITHUB_ACTIONS") == "true", "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def record(test_id: str, status: str, details: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    data = {"id": test_id, "status": status, "environment": environment(), **details}
    (RESULTS / f"{test_id}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def wait_until(app, cond, timeout: float = 20.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return False
