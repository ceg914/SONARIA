"""S1-07 음표 100,000개 벤치마크. 기준은 docs/STEP_1_TEST_PLAN.md 6장(실행 전 고정)."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest
from .s1util import ROOT, record

LIMITS = {"build": 5.0, "save": 5.0, "open": 5.0, "move_apply": 2.0, "move_undo": 2.0, "move_redo": 2.0,
          "single_1000": 2.0, "undo_1000": 2.0, "snapshot": 0.050}
RSS_LIMIT_MB = 500.0
IDS = {"build": "S1-07a", "save": "S1-07b", "open": "S1-07c", "move_apply": "S1-07d", "move_undo": "S1-07d",
       "move_redo": "S1-07d", "single_1000": "S1-07e", "undo_1000": "S1-07e", "snapshot": "S1-07f"}


@pytest.mark.bench
def test_s1_07_large_project():
    p = subprocess.run([sys.executable, str(ROOT / "tools" / "bench_step1.py")], capture_output=True, text=True, timeout=1200)
    assert p.returncode == 0, p.stderr[-2000:]
    r = json.loads(p.stdout.strip().splitlines()[-1])
    med = r["median_s"]
    per_id: dict[str, dict] = {}
    for k, lim in LIMITS.items():
        per_id.setdefault(IDS[k], {})[k] = {"median_s": med[k], "limit_s": lim, "pass": med[k] <= lim, "all_s": r["all_s"][k]}
    per_id["S1-07e"]["undo_hash_equal"] = {"pass": r["undo_hash_equal"]}
    valid = r["rss_start_mb"] > 0 and r["rss_peak_mb"] > r["rss_start_mb"]  # 측정 실패(0 등)는 통과로 치지 않는다
    per_id["S1-07g"] = {"rss_increase_mb": {"value": r["rss_increase_mb"], "limit_mb": RSS_LIMIT_MB,
                                            "start_mb": r["rss_start_mb"], "peak_mb": r["rss_peak_mb"], "valid_measurement": valid,
                                            "pass": valid and r["rss_increase_mb"] <= RSS_LIMIT_MB}}
    ok_all = True
    for tid, items in per_id.items():
        ok = all(v["pass"] for v in items.values())
        ok_all &= ok
        record(tid, "PASS" if ok else "FAIL", {"items": items, "notes": r["notes"], "repeat": r["repeat"],
                                               "command": "python tools/bench_step1.py"})
    assert ok_all, per_id
