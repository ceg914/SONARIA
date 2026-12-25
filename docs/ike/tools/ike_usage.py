#!/usr/bin/env python3
"""Claude Code 대화 기록에서 토큰 사용량만 읽어 세션별로 나눠 적는다. 대화 내용은 출력하지 않는다.

  python docs/ike/tools/ike_usage.py --main 기록.jsonl --since 2026-12-23T11:30 [--sessions build/ike_sessions] [--out usage.json]

독립 세션은 두 종류다. 본 세션이 부른 에이전트(기록 옆 subagents 폴더)와 ike_session.py가 돌린 단독 세션(--sessions 폴더의 session.json).

숫자의 뜻(서로 더하면 안 되는 것이 있다)
  start_context 첫 응답의 문맥 크기. 도구 설명과 지시문이라 일과 관계없이 든다
  last_context  마지막 응답의 문맥 크기. 화면에 나오는 subagent_tokens와 같은 값이고 상한 61만은 이 값의 합이다
  new_tokens    새로 읽고 쓴 토큰의 합 = 입력 + 캐시 쓰기 + 출력
  cache_read    캐시에서 다시 읽은 토큰의 합. 응답마다 앞의 문맥 전체가 다시 잡히므로 크다

--handover N을 주면 앞 세션이 쓴 인계 몫을 더한 전체 합계와 한도까지 남은 값을 budget에 적는다. 주지 않으면 결과가 전과 같다.
  --handover 210000 [--limit 이름=값 ...] [--next 다음 일의 어림] [--reserve 떼어 둘 몫] [--stop 견줄 한도 이름]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")


def summarize(usages: list[dict]) -> dict:
    """usages: 응답 순서대로의 usage. 한 기록에 호출이 여러 번 합쳐졌으면(iterations) 마지막 호출의 문맥을 쓴다."""
    n = {k: sum(u.get(k) or 0 for u in usages) for k in KEYS}

    def context(u, i):
        it = [x for x in u.get("iterations") or [] if x.get("type", "message") == "message"]
        return sum((it[i] if it else u).get(k) or 0 for k in KEYS)

    return {"responses": len(usages), "start_context": context(usages[0], 0) if usages else 0, "last_context": context(usages[-1], -1) if usages else 0,
            "new_tokens": n["input_tokens"] + n["cache_creation_input_tokens"] + n["output_tokens"], "output_tokens": n["output_tokens"], "cache_read": n["cache_read_input_tokens"]}


def read(path: Path, since: str = "", until: str = "9") -> tuple[list[dict], str, int]:
    """(응답별 usage, 첫 시각, 도구 호출 수). 같은 응답이 여러 줄로 나뉘어 있으면 마지막 것만 쓴다."""
    by_id, first, tools = {}, "", set()
    for line in path.open(encoding="utf-8", errors="replace"):
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        t, m = d.get("timestamp") or "", d.get("message") or {}
        if not since <= t < until:
            continue
        first = first or t
        if d.get("type") == "assistant" and m.get("usage") and m.get("id"):
            by_id[m["id"]] = m["usage"]
            tools |= {b["id"] for b in m.get("content") or [] if isinstance(b, dict) and b.get("type") == "tool_use"}
    return list(by_id.values()), first, len(tools)


def budget(new_tokens: int, handover: int, limits: dict[str, int], nxt: int = 0, reserve: int = 0, stop: str = "") -> dict:
    """인계 몫을 더한 합계와 한도마다 남은 값. stop을 주면 다음 일과 떼어 둘 몫까지 더해도 그 한도 안인지 may_start에 적는다."""
    total = new_tokens + handover
    out = {"handover": handover, "measured": new_tokens, "total_with_handover": total, "left": {k: v - total for k, v in limits.items()}}
    if stop:
        out |= {"next": nxt, "reserve": reserve, "stop": stop, "expected": total + nxt + reserve, "may_start": total + nxt + reserve <= limits[stop]}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--main", type=Path)
    ap.add_argument("--agents", type=Path, help="독립 세션 기록이 있는 폴더(agent-*.jsonl). 없으면 --main 옆의 subagents")
    ap.add_argument("--sessions", type=Path, help="ike_session.py의 작업 폴더들이 있는 곳")
    ap.add_argument("--since", default="")
    ap.add_argument("--until", default="9")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--handover", type=int, help="앞 세션이 쓴 인계 몫(새 토큰)")
    ap.add_argument("--limit", action="append", default=[], help="이름=값")
    ap.add_argument("--next", type=int, default=0)
    ap.add_argument("--reserve", type=int, default=0)
    ap.add_argument("--stop", default="")
    a = ap.parse_args()
    limits = {k: int(v) for k, v in (x.split("=", 1) for x in a.limit)}
    if a.handover is None and (limits or a.next or a.reserve or a.stop):
        ap.error("--limit, --next, --reserve, --stop은 --handover와 함께 쓴다")
    if a.stop and a.stop not in limits:
        ap.error("--stop의 이름이 --limit에 없다")
    folder = a.agents or a.main.with_suffix("") / "subagents"
    agents = {}
    for p in sorted(folder.glob("agent-*.jsonl")):
        u, first, tools = read(p, a.since, a.until)
        if u:
            meta = p.with_suffix(".meta.json")
            m = json.loads(meta.read_text(encoding="utf-8")) if meta.is_file() else {}
            agents[p.stem] = {"started": first, "type": m.get("agentType"), "description": m.get("description"), "tool_uses": tools, **summarize(u)}
    for f in sorted(a.sessions.glob("**/session.json")) if a.sessions else []:
        d = json.loads(f.read_text(encoding="utf-8"))
        p = next(iter((Path.home() / ".claude" / "projects").glob(f"*/{d['session_id']}.jsonl")), None)
        u, first, tools = read(p, a.since, a.until) if p else ([], "", 0)
        if u:
            agents[f"session:{f.parent.name}"] = {"started": first, "type": "ike_session", "description": d.get("label") or f.parent.name, "tool_uses": tools, **summarize(u)}
    u, _, _ = read(a.main, a.since, a.until)
    tot = lambda k: sum(x[k] for x in agents.values())  # noqa: E731
    ms = summarize(u)
    out = {"schema": "ike.usage.v2", "since": a.since, "agents": dict(sorted(agents.items(), key=lambda x: x[1]["started"])),
           "agents_total": {k: tot(k) for k in ("start_context", "last_context", "new_tokens", "output_tokens", "cache_read")}, "main": ms,
           "all_new_tokens": tot("new_tokens") + ms["new_tokens"], "all_output_tokens": tot("output_tokens") + ms["output_tokens"], "all_cache_read": tot("cache_read") + ms["cache_read"]}
    if a.handover is not None:
        out["budget"] = budget(out["all_new_tokens"], a.handover, limits, a.next, a.reserve, a.stop)
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
