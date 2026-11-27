"""T13: 공급자 3종 fixture 응답 → 공통 명령. T14: 로컬 검증, 원본 보존, 임시 적용 후 승인 커밋."""
import copy
import json
import os
from pathlib import Path

import pytest

import step0_common as C
from ai_adapters import AnthropicStreamAssembler, ProviderFormatError, get_api_key, normalize, redact
from ai_commands import (MAX_OPERATIONS, Rejected, SuggestionSession, diff, parse, project_digest,
                         suggestion_json_schema, validate)
from project_store import sample_project

FIX = Path(__file__).parent / "fixtures" / "ai"


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


CAPS = {"harp-01": {"articulations": [], "key_range": [28, 101]},
        "flute-01": {"articulations": ["C2 Sustain Non-Vibrato", "C#2 Sustain Vibrato", "D2 Expression Vibrato", "D#2 Staccato"],
                     "key_range": [59, 98]}}


def test_t13_provider_fixtures():
    res, ok = {}, True
    base = None
    for prov, files in {"openai": ["openai_function_call.json", "openai_structured_output.json"],
                        "anthropic": ["anthropic_tool_use.json", "anthropic_structured_output.json"],
                        "gemini": ["gemini_function_call.json", "gemini_json_mode.json"]}.items():
        for f in files:
            n = normalize(prov, load(f))
            s = parse(n.suggestion)
            base = base or s
            same = s == base
            ok &= same
            res[f] = {"parsed": True, "equal_to_common": same, "usage": n.usage, "stop": n.stop_reason}
    for prov, f in (("openai", "openai_refusal.json"), ("anthropic", "anthropic_refusal.json"), ("gemini", "gemini_safety_block.json")):
        n = normalize(prov, load(f))
        res[f] = {"suggestion": n.suggestion, "refusal": n.refusal}
        ok &= n.suggestion is None and bool(n.refusal)
    # 형식 오류
    bad = {}
    o = load("openai_function_call.json")
    o["output"][1]["arguments"] = o["output"][1]["arguments"][:-20]
    bad["openai_truncated_arguments"] = o
    a = load("anthropic_tool_use.json")
    a["content"][1]["name"] = "run_shell"
    bad["anthropic_wrong_tool"] = a
    g = load("gemini_function_call.json")
    g["candidates"][0]["content"]["parts"] *= 2
    bad["gemini_two_calls"] = g
    a2 = load("anthropic_tool_use.json")
    a2["stop_reason"] = "max_tokens"
    bad["anthropic_max_tokens"] = a2
    fmt = {}
    for k, v in bad.items():
        prov = k.split("_")[0]
        try:
            normalize(prov, v)
            fmt[k] = "통과(실패)"
            ok = False
        except ProviderFormatError as e:
            fmt[k] = f"거부: {e}"
    res["format_errors"] = fmt
    # 스트리밍: 중간 조각으로는 명령이 없고, 끝난 뒤에만 조립된다
    ev = load("anthropic_stream_events.json")["events"]
    asm = AnthropicStreamAssembler()
    mid_has_command = False
    for i, e in enumerate(ev):
        asm.feed(e)
        if i == len(ev) // 2:
            mid_has_command = bool(asm.done)
    msg = asm.final_message("tool_use")
    s = parse(normalize("anthropic", msg).suggestion)
    asm2 = AnthropicStreamAssembler()
    for e in ev[: len(ev) // 2]:
        asm2.feed(e)
    try:
        asm2.final_message("tool_use")
        truncated = "통과(실패)"
    except ProviderFormatError as e:
        truncated = f"거부: {e}"
    res["stream"] = {"command_before_block_stop": mid_has_command, "assembled_equal": s == base, "truncated_stream": truncated}
    ok &= (not mid_has_command) and s == base and truncated.startswith("거부")
    # 실호출: 키가 있어도 사용자 승인 없이 호출하지 않는다
    real = {}
    for prov in ("openai", "anthropic", "gemini"):
        real[prov] = "BLOCKED: API 키 없음" if get_api_key(prov) is None else "SKIPPED: 키는 있으나 비용 발생 호출은 사용자 승인 필요"
    # 로그 가림
    fake = "sk-ant-" + "x" * 30
    line = redact(f"요청 실패 x-api-key: {fake} 경로 {os.path.expanduser('~')}/projects/a.json", [fake])
    res["redaction"] = {"line": line, "key_removed": fake not in line}
    ok &= fake not in line
    res["schema_keys"] = sorted(suggestion_json_schema()["properties"])
    C.record("T13", "PASS" if ok else "FAIL", {"fixture_results": res, "real_calls": real,
                                               "scope": "fixture 형식 시험만. 실제 공급자 응답·스키마 강제 동작은 미검증",
                                               "command": "pytest tests/step0/test_t13_t14_ai.py -k t13"})
    assert ok, res


def test_t14_local_validation():
    proj = sample_project()
    rev = "fixture-r1"
    good = load("anthropic_tool_use.json")["content"][1]["input"]
    cases = {}

    def mk(**changes):
        d = copy.deepcopy(good)
        for k, v in changes.items():
            d[k] = v
        return d

    op = lambda **kw: [{"type": "update_performance", "note_id": "n-01", **kw}]
    bad_inputs = {
        "unknown_type": mk(operations=[{"type": "run_shell", "cmd": "rm -rf /"}]),
        "missing_id": mk(operations=[{"type": "update_performance", "note_id": "없는-음표", "velocity": 60}]),
        "out_of_scope": mk(scope={"track_ids": ["harp-01"], "start_tick": 0, "end_tick": 400}),
        "protected_note": mk(mode="arranger", scope={"track_ids": ["flute-01"], "start_tick": 0, "end_tick": 3840},
                             operations=[{"type": "delete_note", "note_id": "f-01"}]),
        "bad_midi_velocity": mk(operations=op(velocity=128)),
        "bad_midi_pitch": mk(mode="composer", operations=[{"type": "add_note", "track_id": "harp-01", "pitch": 130,
                                                         "start_tick": 0, "length_tick": 480, "velocity": 80}]),
        "negative_length": mk(mode="composer", operations=[{"type": "add_note", "track_id": "harp-01", "pitch": 60,
                                                          "start_tick": 0, "length_tick": -10, "velocity": 80}]),
        "zero_duration_scale": mk(operations=op(duration_scale=0)),
        "negative_position_after_offset": mk(operations=op(timing_offset_ms=-200)),
        "nan_value": mk(operations=op(timing_offset_ms=float("nan"))),
        "inf_value": mk(operations=op(duration_scale=float("inf"))),
        "nan_in_json_text": json.dumps(mk(operations=op(timing_offset_ms=float("nan")))),
        "stale_revision": mk(base_revision="fixture-r0"),
        "unsupported_expression": mk(scope={"track_ids": ["harp-01"], "start_tick": 0, "end_tick": 3840},
                                     operations=op(articulation="legato")),
        "too_many_operations": mk(operations=op(velocity=70) * (MAX_OPERATIONS + 1)),
        "mode_not_allowed_teacher": mk(mode="teacher"),
        "mode_not_allowed_gain": mk(operations=[{"type": "set_track_gain", "track_id": "harp-01", "gain_db": 6}]),
        "extra_field": mk(operations=[{"type": "update_performance", "note_id": "n-01", "velocity": 70, "exec": "x"}]),
        "pitch_outside_patch": mk(mode="composer", operations=[{"type": "add_note", "track_id": "harp-01", "pitch": 110,
                                                              "start_tick": 0, "length_tick": 480, "velocity": 80}]),
    }
    before = project_digest(proj)
    all_rejected = True
    for name, raw in bad_inputs.items():
        sess = SuggestionSession(proj, rev, CAPS)
        try:
            sess.propose(name, raw)
            cases[name] = {"result": "적용 가능(실패)"}
            all_rejected = False
        except Rejected as e:
            cases[name] = {"result": "거부", "codes": sorted({x["code"] for x in e.errors})}
        cases[name]["original_unchanged"] = project_digest(proj) == before
    unchanged = all(c["original_unchanged"] for c in cases.values())

    # 정상: 임시 사본에만 반영 → 승인 후 커밋 → 남은 제안 폐기
    sess = SuggestionSession(proj, rev, CAPS)
    cand = sess.propose("s1", good)
    other = copy.deepcopy(good)
    other["operations"] = [{"type": "update_performance", "note_id": "n-02", "velocity": 60}]
    sess.propose("s2", other)
    original_after_propose = project_digest(proj) == before and project_digest(sess.project) == before
    d = diff(proj, cand)
    committed = sess.approve("s1", "fixture-r2")
    stale_dropped = "s2" not in sess.pending
    # 커밋 후 옛 base_revision으로 온 제안은 오래된 리비전으로 거부
    try:
        SuggestionSession(committed, "fixture-r2", CAPS).propose("s3", other)
        stale_after_commit = "적용 가능(실패)"
    except Rejected as e:
        stale_after_commit = sorted({x["code"] for x in e.errors})
    perf = {p.note_id: p for p in committed.performance}
    normal = {"diff": d, "original_after_propose_unchanged": original_after_propose,
              "committed_n01": perf["n-01"].model_dump(), "pending_dropped_after_commit": stale_dropped,
              "stale_after_commit": stale_after_commit, "original_object_unchanged": project_digest(proj) == before}
    ok = (all_rejected and unchanged and original_after_propose and stale_dropped and stale_after_commit == ["stale_revision"]
          and perf["n-01"].velocity == 72 and perf["n-03"].velocity == 88
          # fixture 프로젝트의 n-01은 이미 같은 표현값을 갖고 있어 실제 변경은 n-03 하나
          and d["changed_performance"] == ["n-03"] and normal["original_object_unchanged"])
    C.record("T14", "PASS" if ok else "FAIL", {"rejection_cases": cases, "normal_flow": normal,
                                               "command": "pytest tests/step0/test_t13_t14_ai.py -k t14"})
    assert ok, (cases, normal)
