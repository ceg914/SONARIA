"""ike_usage.py의 인계 몫: 주면 합계에 더하고, 주지 않으면 결과가 전과 같다."""
import json
import subprocess
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "ike_usage.py"


def run(tmp_path, *args):
    main = tmp_path / "m.jsonl"
    usage = {"input_tokens": 100, "cache_creation_input_tokens": 800, "cache_read_input_tokens": 5000, "output_tokens": 100}
    main.write_text(json.dumps({"type": "assistant", "timestamp": "2026-12-25T01:00", "message": {"id": "a", "usage": usage}}), encoding="utf-8")
    return subprocess.run([sys.executable, str(TOOL), "--main", str(main), *args], capture_output=True, text=True, encoding="utf-8")


def test_without_handover_has_no_budget(tmp_path):
    out = json.loads(run(tmp_path).stdout)
    assert "budget" not in out and out["all_new_tokens"] == 1000


def test_handover_is_added_before_limits(tmp_path):
    out = json.loads(run(tmp_path, "--handover", "2000", "--limit", "stop=5000", "--limit", "cap=9000", "--stop", "stop", "--next", "1500", "--reserve", "500").stdout)
    b = out["budget"]
    assert b["total_with_handover"] == 3000 and b["left"] == {"stop": 2000, "cap": 6000}
    assert b["expected"] == 5000 and b["may_start"] is True
    assert out["all_new_tokens"] == 1000


def test_over_the_stop_line(tmp_path):
    b = json.loads(run(tmp_path, "--handover", "2000", "--limit", "stop=5000", "--stop", "stop", "--next", "1501", "--reserve", "500").stdout)["budget"]
    assert b["may_start"] is False


def test_limits_without_handover_are_refused(tmp_path):
    assert run(tmp_path, "--limit", "stop=5000").returncode != 0
