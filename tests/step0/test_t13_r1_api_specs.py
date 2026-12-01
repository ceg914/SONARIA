"""T13-R1: 2026-12-01 공식 문서 대조 반영 — Gemini Interactions 형식, OpenAI strict(선택 필드 null), 공급자별 strict 스키마 규칙."""
import json
from pathlib import Path

import step0_common as C
from ai_adapters import ProviderFormatError, normalize
from ai_commands import check_strict_rules, parse, strict_schema, validate
from project_store import sample_project

FIX = Path(__file__).parent / "fixtures" / "ai"
load = lambda n: json.loads((FIX / n).read_text(encoding="utf-8"))


def test_t13_r1():
    res, ok = {}, True
    base = parse(load("anthropic_tool_use.json")["content"][1]["input"])
    for prov, f in (("gemini", "gemini_interactions_function_call.json"), ("gemini", "gemini_interactions_json.json"),
                    ("openai", "openai_function_call_strict_nulls.json"), ("gemini", "gemini_function_call.json")):
        n = normalize(prov, load(f))
        s = parse(n.suggestion)
        validate(s, sample_project(), "fixture-r1", {})
        res[f] = {"equal_to_common": s == base, "usage": n.usage, "stop": n.stop_reason}
        ok &= s == base
    n = normalize("gemini", load("gemini_interactions_failed.json"))
    res["gemini_interactions_failed.json"] = {"suggestion": n.suggestion, "refusal": n.refusal}
    ok &= n.suggestion is None and bool(n.refusal)
    bad = load("gemini_interactions_function_call.json")
    bad["steps"][1]["name"] = "run_shell"
    try:
        normalize("gemini", bad)
        res["wrong_function"] = "통과(실패)"
        ok = False
    except ProviderFormatError as e:
        res["wrong_function"] = f"거부: {e}"
    rules = {}
    for p in ("openai", "anthropic", "gemini"):
        sc = strict_schema(p)
        errs = check_strict_rules(sc, p)
        rules[p] = {"violations": errs, "size_bytes": len(json.dumps(sc))}
        ok &= not errs
    (C.ARTIFACTS / "ai_strict_schemas").mkdir(parents=True, exist_ok=True)
    for p in ("openai", "anthropic", "gemini"):
        (C.ARTIFACTS / "ai_strict_schemas" / f"{p}.json").write_text(json.dumps(strict_schema(p), ensure_ascii=False, indent=1), encoding="utf-8")
    C.record("T13_R1", "PASS" if ok else "FAIL", {"fixtures": res, "strict_schema_rules": rules,
                                                  "real_calls": "BLOCKED: API 키 없음, 비용 승인 없음",
                                                  "doc_sources": ["https://developers.openai.com/api/docs/guides/function-calling.md",
                                                                  "https://developers.openai.com/api/docs/guides/structured-outputs.md",
                                                                  "https://aistudio.google.com/docs/function-calling.md",
                                                                  "https://aistudio.google.com/api-reference/interactions-api/create-interaction.md",
                                                                  "https://aistudio.google.com/docs/structured-output.md",
                                                                  "https://platform.claude.com/docs/en/agents-and-tools/tool-use/strict-tool-use"],
                                                  "command": "pytest tests/step0/test_t13_r1_api_specs.py"})
    assert ok, (res, rules)
