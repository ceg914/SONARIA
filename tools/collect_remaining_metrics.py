"""docs/remaining_evidence의 원본 측정에서 docs/SONARIA_REMAINING_METRICS.json을 만든다. 손으로 옮겨 적지 않는다."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "docs" / "remaining_evidence" / "engine"
rel = lambda p: p.relative_to(ROOT).as_posix()
out = []


def add(mid, unit, value, base, verdict, src, n=None, note=""):
    out.append({"id": mid, "unit": unit, "samples": n, "baseline": base, "value": value, "verdict": verdict, "evidence": src, "note": note})


runs = {k: json.loads((E / f"calls_{k}.json").read_text()) for k in ("b298069", "3d8eb7e", "HEAD")}
for case in runs["HEAD"]:
    if case.startswith("calls"):
        for f in runs["HEAD"][case]:
            pick = lambda r: {k: v for k, v in r[case][f].items() if k != "n"}
            add(f"{case}.{f}", "ns", pick(runs["HEAD"]), {k: pick(runs[k]) for k in ("b298069", "3d8eb7e")}, "측정", rel(E / "calls_HEAD.json"),
                runs["HEAD"][case][f]["n"], "표본 하나는 100번 호출의 평균")
    else:
        pick = lambda r: {**{k: v for k, v in r[case]["us"].items() if k != "n"}, "over_budget": r[case]["over_budget"],
                          "underrun": r[case]["underrun_flags_incl_warmup"], "deadline_miss": r[case]["deadline_misses_incl_warmup"]}
        ok = pick(runs["HEAD"])["over_budget"] == 0
        add(case, "us", pick(runs["HEAD"]), {k: pick(runs[k]) for k in ("b298069", "3d8eb7e")}, "PASS" if ok else "FAIL",
            rel(E / "calls_HEAD.json"), runs["HEAD"][case]["us"]["n"], "블록 마감 5333.3 us, null 장치 10초")
for ln in (E / "handle_lock.jsonl").read_text().splitlines():
    d = json.loads(ln)
    add(f"handle_lock.{d['case']}", "ns", {k[:-3]: d[k] for k in ("p50_ns", "p95_ns", "p99_ns", "max_ns")}, None, "측정",
        rel(E / "handle_lock.jsonl"), d["n"], "시계 읽기 포함(clock_only가 그 값). b298069에는 이 잠금이 없다")
for k, d in json.loads((E / "lifecycle_head.json").read_text()).items():
    add(f"lifecycle.{k}", "MB, ms", {x: d[x] for x in ("rss_delta_mb", "threads_start", "threads_end", "shutdown_ms")}, None, "측정",
        rel(E / "lifecycle_head.json"), d["n"], "slow_load의 증가는 할당자 아레나로 본다(notes.txt)" if k == "slow_load" else "")
for ln in (E / "heap_in_use.jsonl").read_text().splitlines():
    d = json.loads(ln)
    add(f"heap_per_iteration.{d['case']}", "bytes", d["bytes_per_iter"], 2701.3 if d["case"] in ("fs", "slow") else None, "측정",
        rel(E / "heap_in_use.jsonl"), d["n"], "기준값은 FluidSynth만 쓴 프로그램(fluid_leak.c)")
h = json.loads((E / "render_hash_head.json").read_text())
b = json.loads((ROOT / "docs" / "engine_s1_evidence" / "render_hash.json").read_text())
add("render_hash", "개", sum(h[k] == b[k] for k in h), len(b), "PASS" if h == b else "FAIL", rel(E / "render_hash_head.json"), len(h))
t = E / "test_runs.json"
if t.is_file():
    for r in json.loads(t.read_text(encoding="utf-8")):
        add(**r)
add("physical_device", "", None, None, "BLOCKED", "docs/TECHNICAL_DEBT.md", None, "TD-01. 사용자 PC에 연결하지 못했다")
add("listening", "", None, None, "BLOCKED", "docs/ike", None, "사용자 청취가 없다")
(ROOT / "docs" / "SONARIA_REMAINING_METRICS.json").write_text(json.dumps({"schema": 1, "metrics": out}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print(len(out), {m["verdict"] for m in out})
