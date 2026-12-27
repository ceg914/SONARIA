"""STEP 7 핵심: 공급자 형식, 전송, 로컬 검증, 기록. 모두 모의 서버와 만든 응답이다. 실제 공급자 호출은 없다(TD-07)."""
from __future__ import annotations

import json
import logging
import threading
import time

import pytest

from sonaria.ai import providers, transport
from sonaria.ai.check import check, closure
from sonaria.ai.context import Target, build_context, system_prompt, user_message
from sonaria.ai.keys import KeyStore
from sonaria.ai.proposals import Proposal, ProposalStore, applied_ids
from sonaria.ai.schema import MODES, PERMISSIONS, parse_suggestion, provider_schema, schema_violations
from sonaria.commands.base import CommandHistory
from sonaria.commands.edits import AddClip, AddNotes, AddTrack, DeleteNotes, MoveNotes, RenameTrack, SetMemory, SetSend, send_cycle
from sonaria.core.errors import SonariaError, ValidationFailed
from sonaria.core.logging_setup import mask, setup_logging
from sonaria.core.tasks import CancelToken, TaskCancelled
from sonaria.model.document import ProjectDocument, new_document
from sonaria.model.entities import Clip, Note, NoteExpression, ProjectMemory, Track
from sonaria.storage.session import ProjectSession
from tests.step7.mock_ai import KEY, PATHS, MockAI, events, expr, payload_of, suggestion

FAST = transport.Limits(connect_s=2, idle_s=5, total_s=10, backoff_s=0.01)
P3 = providers.PROVIDERS


@pytest.fixture()
def server():
    s = MockAI()
    yield s
    s.close()


def song():
    """트랙 둘(둘째는 보호), 2마디, 음표 여덟. 첫 트랙의 둘째 음표는 보호."""
    doc = new_document("모의 곡")
    h = CommandHistory(doc)
    for t in ("a", "b"):
        h.execute(AddTrack(Track(id=t, name=f"트랙 {t}", protected=False)))
        h.execute(AddClip(Clip(id=f"c{t}", track_id=t, name="구절", start_tick=0, length_tick=7680)))
        h.execute(AddNotes([Note(id=f"{t}{i}", clip_id=f"c{t}", pitch=60 + 2 * i, start_tick=960 * i, length_tick=480, velocity=80, protected=(t, i) == ("a", 1)) for i in range(4)]))
    doc.tracks["b"] = doc.tracks["b"].model_copy(update={"protected": True})
    return doc, CommandHistory(doc)


def ctx_of(doc, mode="director", tracks=("a", "b"), a=0, b=7680, support=lambda t: None, **k):
    c = build_context(doc, Target(mode, tracks, a, b, "다듬어 줘", **k), support)
    return c, json.loads(user_message(doc, c))


def refused(doc, ctx, raw, *codes):
    before = doc.state_hash(), doc.version
    with pytest.raises(ValidationFailed) as e:
        check(doc, ctx, parse_suggestion(raw), "p1")
    assert (doc.state_hash(), doc.version) == before
    got = [c for c, _ in e.value.problems]
    assert set(codes) <= set(got), (got, e.value.messages())
    return e.value.messages()


# ------------------------------------------------------------ 공급자 형식
def test_provider_schemas_follow_documented_limits():
    for p in P3:
        for m in MODES:
            if m == "teacher":
                with pytest.raises(ValueError):
                    provider_schema(p, m)
                continue
            s = provider_schema(p, m)
            assert schema_violations(s, p) == []
            ops = {s["$defs"][x["$ref"].split("/")[-1]]["properties"]["op"]["enum"][0] for x in s["properties"]["operations"]["items"]["anyOf"]}
            assert ops == set(PERMISSIONS[m])


@pytest.mark.parametrize("p", P3)
def test_request_and_stream_roundtrip(server, p):
    doc, _ = song()
    ctx, _ = ctx_of(doc)
    server.reply = lambda prov, body: json.dumps(suggestion(payload_of(prov, body), expr("n1", velocity=100)), ensure_ascii=False)
    req = providers.build_request(p, "model-x", KEY, system_prompt("director"), user_message(doc, ctx), "director")
    assert KEY not in repr(req)
    seen = []
    r = transport.stream(server.url, p, req, CancelToken(), seen.append, FAST)
    assert r.complete and r.refusal is None and r.usage == {"input": 120, "output": 45} and "".join(seen) == r.text and len(seen) > 1
    c = check(doc, ctx, parse_suggestion(r.text), "p")
    assert c.changes[0].after[4] == 100
    method, path, head, raw = server.requests[0]
    head = {k.lower(): v for k, v in head.items()}
    body = json.loads(raw)
    assert (method, path, body["model"], body["stream"]) == ("POST", PATHS[p], "model-x", True)
    assert KEY.encode() not in raw and KEY not in path
    if p == "openai":
        assert head["authorization"] == f"Bearer {KEY}" and body["store"] is False and body["text"]["format"]["strict"] is True
    elif p == "anthropic":
        assert head["x-api-key"] == KEY and head["anthropic-version"] == "2026-10-21" and not {"temperature", "top_p", "top_k"} & set(body)
        assert body["output_config"]["format"]["type"] == "json_schema" and body["max_tokens"] > 0
    else:
        assert head["x-goog-api-key"] == KEY and body["store"] is False and body["response_format"]["mime_type"] == "application/json"
    assert not {"schema", "format", "response_format", "output_config", "text"} & set(json.loads(providers.build_request(p, "m", KEY, "s", "u", "teacher").body))


@pytest.mark.parametrize("p", P3)
def test_incomplete_refused_and_error_replies(server, p):
    req = providers.build_request(p, "m", KEY, "s", "u", "teacher")
    call = lambda: transport.stream(server.url, p, req, CancelToken(), limits=FAST)
    server.reply = lambda *_: events(p, "잘림", {"openai": "max_output_tokens", "anthropic": "max_tokens", "gemini": "incomplete"}[p])
    r = call()
    assert not r.complete and r.stop
    err = {"openai": {"type": "error", "code": "server_error", "message": "비밀"}, "anthropic": {"type": "error", "error": {"type": "overloaded_error", "message": "비밀"}},
           "gemini": {"event_type": "error", "error": {"code": "not_found", "message": "비밀"}}}[p]
    server.reply = lambda *_: [events(p, "가")[0], err]
    with pytest.raises(SonariaError) as e:
        call()
    assert e.value.code == "error.ai.server" and "비밀" not in e.value.message
    server.reply = lambda *_: "중간에 끊김"
    server.cut = True
    n = len(server.requests)
    with pytest.raises(SonariaError) as e:
        call()
    assert e.value.code == "error.ai.interrupted" and len(server.requests) == n + 1       # 보낸 뒤 끊기면 다시 보내지 않는다
    server.cut = False
    tool = {"openai": {"type": "response.completed", "response": {"status": "completed", "output": [{"type": "function_call", "name": "run_shell"}]}},
            "anthropic": {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "name": "run_shell"}},
            "gemini": {"event_type": "step.start", "index": 0, "step": {"type": "function_call", "name": "run_shell"}}}[p]
    server.reply = lambda *_: [events(p, "가")[0], tool]
    with pytest.raises(SonariaError) as e:
        call()
    assert e.value.code == "error.ai.format"
    refusal = {"openai": [{"type": "response.refusal.delta", "delta": "안 됩니다"}, {"type": "response.completed", "response": {"status": "completed", "output": []}}],
               "anthropic": events(p, "", "refusal")}.get(p)
    if refusal:
        server.reply = lambda *_: refusal
        assert call().refusal is not None


def test_models(server):
    raw = {"openai": {"data": [{"id": "gpt-b"}, {"id": "gpt-a"}, {"id": "나쁜 이름"}]}, "gemini": {"models": [{"name": "models/gem-a"}]},
           "anthropic": {"data": [{"id": "m1", "capabilities": {"structured_outputs": {"supported": True}}}, {"id": "m2", "capabilities": {"structured_outputs": {"supported": False}}}]}}
    want = {"openai": [("gpt-a", None), ("gpt-b", None)], "gemini": [("gem-a", None)], "anthropic": [("m1", True), ("m2", False)]}
    for p in P3:
        server.reply = lambda *_, p=p: raw[p]
        got = transport.fetch_models(server.url, p, providers.models_request(p, KEY), CancelToken(), FAST)
        assert [(m["id"], m["structured"]) for m in got] == want[p]


# ------------------------------------------------------------ 전송
def test_retry_is_limited_and_only_when_safe(server):
    req = providers.build_request("openai", "m", KEY, "s", "u", "teacher")
    server.reply = lambda *_: "됨"

    def go(*status, **limits):
        server.status, server.requests = list(status), []
        try:
            r = transport.stream(server.url, "openai", req, CancelToken(), limits=transport.Limits(**{**FAST.__dict__, **limits})).text
        except SonariaError as e:
            r = e.code
        return r, len(server.requests)
    assert go((503, {}, {}), (429, {"retry-after": "0"}, {})) == ("됨", 3)
    assert go(*[(500, {}, {})] * 5) == ("error.ai.unavailable", 3)
    assert go((429, {"retry-after": "3600"}, {})) == ("error.ai.busy", 1)
    assert go((429, {}, {"error": {"code": "project_spend_limit_exceeded"}})) == ("error.ai.spend_limit", 1)
    assert go((500, {"x-should-retry": "false"}, {})) == ("error.ai.unavailable", 1)
    for code, want in ((400, "bad_request"), (401, "auth"), (403, "denied"), (404, "not_found"), (302, "redirect")):
        assert go((code, {"location": "http://127.0.0.1:1/"}, {})) == (f"error.ai.{want}", 1)


def test_cancel_timeout_and_offline(server):
    req = providers.build_request("anthropic", "m", KEY, "s", "u", "teacher")
    server.gate.clear()
    tok = CancelToken()
    threading.Timer(0.3, tok.cancel).start()
    t = time.monotonic()
    with pytest.raises(TaskCancelled):
        transport.stream(server.url, "anthropic", req, tok, limits=FAST)
    assert time.monotonic() - t < 1.5
    for lim in ({"total_s": 0.4}, {"idle_s": 0.4}):
        t = time.monotonic()
        with pytest.raises(SonariaError) as e:
            transport.stream(server.url, "anthropic", req, CancelToken(), limits=transport.Limits(**{**FAST.__dict__, **lim}))
        assert e.value.code == "error.ai.timeout" and time.monotonic() - t < 2
    for url, code in (("http://127.0.0.1:1", "offline"), ("http://example.com", "insecure"), ("http://10.0.0.1", "insecure")):
        with pytest.raises(SonariaError) as e:
            transport.stream(url, "openai", req, CancelToken(), limits=FAST)
        assert e.value.code == f"error.ai.{code}"
    assert not [t for t in threading.enumerate() if t.name == "sonaria-ai-guard"]


# ------------------------------------------------------------ 로컬 검증
def test_malformed_replies_never_reach_the_document():
    doc, _ = song()
    ctx, data = ctx_of(doc)
    ok = suggestion(data, expr("n1", velocity=90))
    text = json.dumps(ok)
    h = doc.state_hash()
    bad = ["", "[]", "편집했습니다", text[:-5], text.replace('"mode"', '"mode": "x", "mode"', 1), text.replace('"velocity": 90', '"velocity": NaN'), text.replace('"velocity": 90', '"velocity": 1e999')]
    n = {"op": "add_note", "clip": "c1", "pitch": 60, "start_tick": 0, "length_tick": 480, "velocity": 80}
    raws = [{**ok, "schema_version": v} for v in (2, "1", None, True)] + [{**ok, "extra": 1}, {k: v for k, v in ok.items() if k != "reason"}] + \
        [suggestion(data, {**n, **c}) for c in ({"pitch": 128}, {"pitch": "60"}, {"pitch": 60.5}, {"velocity": 0}, {"velocity": True}, {"length_tick": 0}, {"start_tick": -1},
                                              {"start_tick": 10**12}, {"op": "run_shell"}, {"path": "/etc/passwd"}, {"clip": "../x"})] + \
        [suggestion(data, *[n] * 2001), suggestion(data, expr("n1", length_scale=float("inf"))), suggestion(data, expr("n1", timing_offset_ms=501.0))]
    for b in bad + raws:
        with pytest.raises(ValidationFailed) as e:
            parse_suggestion(b)
        assert e.value.messages()
    assert doc.state_hash() == h


def test_scope_permission_revision_and_protection():
    doc, _ = song()
    ctx, data = ctx_of(doc)
    ok = expr("n1", velocity=90)
    note = lambda **k: {"op": "add_note", "clip": "c1", "pitch": 60, "start_tick": 0, "length_tick": 480, "velocity": 80, **k}
    # n1,n3,..는 시작 위치·클립 순서로 붙은 별칭이다
    al = {oid: a for a, (_, oid) in ctx.aliases.items()}
    refused(doc, ctx, suggestion(data, ok, mode="composer"), "error.ai.mode_mismatch")
    refused(doc, ctx, suggestion(data, ok, base_revision="r0"), "error.ai.revision_mismatch")
    refused(doc, ctx, suggestion(data, ok, scope={**data["scope"], "end_tick": 99999}), "error.ai.scope_mismatch")
    refused(doc, ctx, suggestion(data, ok, scope={**data["scope"], "tracks": ["t1"]}), "error.ai.scope_mismatch")
    refused(doc, ctx, suggestion(data, {"op": "set_send", "track": "t1", "target": "t2", "level_db": -6.0}), "error.ai.op")      # STEP 8부터 음악 감독은 보낼 수 있지만 리턴 트랙으로만
    from sonaria.ai.schema import PERMISSIONS
    assert [m for m, ops in PERMISSIONS.items() if "set_send" in ops] == ["director"]
    for op, word in ((expr(al["a1"], velocity=90), "보호"), (expr(al["b0"], velocity=90), "보호"), ({"op": "delete_note", "note": al["a1"]}, "보호"),
                     (note(clip="c2"), "보호"), ({"op": "move_clip", "clip": "c1", "start_tick": 0}, "보호"), ({"op": "set_mix", "track": "t2", "gain_db": -3.0, "pan": None}, "보호"),
                     ({"op": "set_program", "track": "t2", "program": 3}, "보호"),
                     (note(clip="c9"), "c9"), (note(clip="n1"), "n1"), (expr("t1", velocity=9), "t1"), (note(start_tick=7600), "구간"), (note(start_tick=9000), "구간"),
                     ({"op": "resize_note", "note": al["a3"], "length_tick": 9600}, "구간"), ({"op": "add_clip", "ref": "k1", "track": "t1", "name": "", "start_tick": 7000, "length_tick": 960}, "구간"),
                     ({"op": "add_track", "ref": "t1", "name": "x", "category": "keys"}, "t1"), ({"op": "set_mix", "track": "t1", "gain_db": None, "pan": None}, "값"),
                     (expr(al["a0"], articulation="없는 주법"), "연주법")):
        msgs = refused(doc, ctx, suggestion(data, ok, op), "error.ai.op")
        assert len(msgs) == 1 and msgs[0].startswith("2번") and word in msgs[0], msgs
    # 역할별 권한
    for mode, op in (("performer", note()), ("performer", {"op": "move_note", "note": "n1", "start_tick": None, "pitch": 61}), ("composer", {"op": "set_mix", "track": "t1", "gain_db": 0.0, "pan": None})):
        c, d = ctx_of(doc, mode)
        refused(doc, c, suggestion(d, op), "error.ai.not_allowed")
    # 구간 밖의 음표는 보내지도, 고치지도 못한다
    c, d = ctx_of(doc, tracks=("a",), a=0, b=1920)
    assert [r[2] for r in d["notes"].values()] == [0, 960] and list(d["tracks"]) == ["t1"]
    refused(doc, c, suggestion(d, {"op": "move_clip", "clip": "c1", "start_tick": 0}), "error.ai.op")


def test_unplayable_notes_and_switch_keys():
    doc, _ = song()
    c, d = ctx_of(doc, tracks=("a",), support=lambda t: {"key_low": 48, "key_high": 72, "articulations": ["sus_x"], "switch_keys": [50]})
    n = {"op": "add_note", "clip": "c1", "pitch": 60, "start_tick": 0, "length_tick": 480, "velocity": 80}
    check(doc, c, parse_suggestion(suggestion(d, n, expr("n1", articulation="sus_x"))), "p")
    for p in (47, 73, 50):
        refused(doc, c, suggestion(d, {**n, "pitch": p}), "error.ai.op")
        refused(doc, c, suggestion(d, {"op": "move_note", "note": "n1", "start_tick": None, "pitch": p}), "error.ai.op")
    # 음색을 바꾸면 앞 음원의 음역으로 막지 않는다
    check(doc, c, parse_suggestion(suggestion(d, {"op": "set_program", "track": "t1", "program": 40}, {**n, "pitch": 90})), "p")


def test_preview_leaves_document_alone_and_apply_is_one_undo_step():
    doc, h = song()
    ctx, d = ctx_of(doc)
    before = doc.state_hash()
    order = list(doc.track_order)
    ops = [{"op": "add_note", "clip": "k1", "pitch": 48, "start_tick": 0, "length_tick": 960, "velocity": 70}]
    ops = [{"op": "add_track", "ref": "bass", "name": "베이스", "category": "strings"}, {"op": "set_program", "track": "bass", "program": 32},
           {"op": "add_clip", "ref": "k1", "track": "bass", "name": "반주", "start_tick": 0, "length_tick": 3840}, *ops,
           {"op": "move_note", "note": "n1", "start_tick": 240, "pitch": 65}, {"op": "resize_note", "note": "n1", "length_tick": 720},
           {"op": "set_mix", "track": "t1", "gain_db": -3.0, "pan": 0.25}, {"op": "copy_clip", "clip": "c1", "start_tick": 0}]
    c = check(doc, ctx, parse_suggestion(suggestion(d, *ops)), "p7")
    assert doc.state_hash() == before and list(doc.track_order) == order and not h.can_undo()
    assert len(c.branch.track_order) == 3 and len(c.branch.notes) == len(doc.notes) + 5
    moved = next(x for x in c.changes if x.op == "move_note")
    assert (moved.before[1], moved.before[3], moved.after[1], moved.after[3]) == (0, 60, 240, 65)
    h.execute(c.command)
    after = doc.state_hash()
    assert ProjectDocument.from_parts(doc.to_parts()).state_hash() == after and dict(doc.notes) == c.branch.notes
    assert applied_ids(h.entries, []) == {"p7"}
    h.undo()
    assert doc.state_hash() == before and applied_ids(h.entries, []) == set()
    h.redo()
    assert doc.state_hash() == after


def test_partial_choice_brings_what_it_needs():
    doc, h = song()
    ctx, d = ctx_of(doc)
    s = parse_suggestion(suggestion(d, {"op": "add_track", "ref": "x1", "name": "새", "category": "keys"}, {"op": "add_clip", "ref": "x2", "track": "x1", "name": "", "start_tick": 0, "length_tick": 960},
                                    {"op": "add_note", "clip": "x2", "pitch": 60, "start_tick": 0, "length_tick": 480, "velocity": 80}, expr("n1", velocity=99)))
    c = check(doc, ctx, s, "p", {2})
    assert [x.index for x in c.changes] == [0, 1, 2] and closure([x.depends for x in check(doc, ctx, s, "p").changes], {2}) == {0, 1, 2}
    h.execute(check(doc, ctx, s, "p", {3}).command)
    assert len(doc.tracks) == 2 and len(doc.expressions) == 1
    with pytest.raises(ValidationFailed):
        check(doc, ctx, s, "p", set())


def test_stale_proposal_is_refused_then_rechecked():
    doc, h = song()
    ctx, d = ctx_of(doc)
    al = {oid: a for a, (_, oid) in ctx.aliases.items()}
    s = parse_suggestion(suggestion(d, expr(al["a0"], velocity=99), expr(al["a2"], velocity=98), expr(al["a3"], velocity=97)))
    h.execute(MoveNotes(["a2"], 0, 1))
    h.execute(DeleteNotes(["a3"]))
    before = doc.state_hash()
    with pytest.raises(ValidationFailed) as e:
        check(doc, ctx, s, "p")
    assert e.value.code == "error.ai.stale" and doc.state_hash() == before
    c = check(doc, ctx, s, "p", None, True)
    assert [x.index for x in c.changes] == [0] and c.dropped == [1, 2]
    h.execute(RenameTrack("a", "새 이름"))                     # 트랙이 바뀌면 그 안의 음표 제안은 모두 뺀다
    with pytest.raises(ValidationFailed) as e:
        check(doc, ctx, s, "p", None, True)
    assert e.value.code == "error.ai.nothing_left"
    for _ in range(3):
        h.undo()
    assert len(check(doc, ctx, s, "p").changes) == 3            # 같은 상태로 돌아오면 다시 쓸 수 있다


def test_send_cycle_is_blocked():
    doc = new_document("보내기")
    h = CommandHistory(doc)
    for t, k in (("x", "instrument"), ("r1", "return"), ("r2", "return"), ("r3", "return")):
        h.execute(AddTrack(Track(id=t, name=t, kind=k)))
    for a, b in (("x", "r1"), ("r1", "r2"), ("r2", "r3"), ("x", "r3")):
        h.execute(SetSend(a, b, -6.0))
    v = doc.state_hash()
    for a, b, code in (("r3", "r1", "send_cycle"), ("r1", "r1", "send_cycle"), ("r1", "x", "send_target")):
        with pytest.raises(ValidationFailed) as e:
            h.execute(SetSend(a, b, -6.0))
        assert e.value.code == f"error.cmd.{code}"
    assert doc.state_hash() == v and not send_cycle(doc)
    h.undo()
    assert len(doc.mix["x"].sends) == 1


# ------------------------------------------------------------ 보내는 내용·키·기록
def test_context_has_no_ids_paths_or_audio():
    doc, h = song()
    h.execute(SetMemory(ProjectMemory(summary="밤의 성", constraints=("금관 쓰지 않기",))))
    ctx, d = ctx_of(doc)
    text = user_message(doc, ctx)
    assert "asset" not in text and "sha256" not in text and doc.info.id not in text and '"a0"' not in text
    assert d["project_memory"] == {"summary": "밤의 성", "constraints": ["금관 쓰지 않기"]} and "project_memory" not in ctx_of(doc, use_memory=False)[1]
    with pytest.raises(SonariaError):
        ctx_of(doc, tracks=())


def test_keys_stay_out_of_logs_files_and_settings(tmp_path):
    class Ring:
        d = {}

        def get_password(self, s, u):
            return self.d.get(u)

        def set_password(self, s, u, p):
            self.d[u] = p

        def delete_password(self, s, u):
            del self.d[u]
    k = KeyStore(Ring())
    assert k.get("openai") is None and k.set("openai", KEY, True) and KeyStore(Ring()).get("openai") == KEY
    for bad in ("", "가나다", "a b", "a\nb"):
        with pytest.raises(ValueError):
            k.set("openai", bad, True)
    setup_logging(tmp_path / "logs", False)
    logging.getLogger("sonaria.ai").warning("실패 %s Authorization: Bearer abcdef-other-9999", KEY)
    out = (tmp_path / "logs" / "sonaria.log").read_text(encoding="utf-8")
    assert KEY not in out and "other-9999" not in out and mask(KEY) != KEY
    doc, _ = song()
    p = Proposal("openai", "m", build_context(doc, Target("teacher", ("a",), 0, 960, f"내 키는 {KEY}")), text=f"답 {KEY}")
    ProposalStore(tmp_path).save(p)
    assert KEY.encode() not in b"".join(f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())
    k.clear("openai")
    assert k.get("openai") is None


def test_history_and_proposals_survive_reopen(tmp_path):
    doc, _ = song()
    s = ProjectSession.create(tmp_path, "곡", doc=doc)
    ctx, d = ctx_of(doc)
    p = Proposal("gemini", "m", ctx, parse_suggestion(suggestion(d, expr("n1", velocity=99))), usage={"input": 1})
    ProposalStore(s.root).save(p)
    s.history.execute(check(doc, ctx, p.suggestion, p.id).command)
    s.save()
    s.history.execute(SetMemory(ProjectMemory(summary="요약")))
    s.history.undo()                                             # 저장하지 않은 편집은 적지 않는다
    want = doc.state_hash()
    s.close()
    log = s.root / "ai_history" / "edits.jsonl"
    log.write_bytes(log.read_bytes() + b'{"v":1,"at":')           # 쓰다가 중단한 줄
    (s.root / "ai_history" / "p-bad.json").write_text("{", encoding="utf-8")
    r = ProjectSession.open(s.root).session
    assert r.doc.state_hash() == want and [e["label"] for e in r.edit_log.read()] == ["cmd.ai_apply"]
    [q] = ProposalStore(r.root).load()
    assert q.suggestion == p.suggestion and q.context == ctx and applied_ids(r.history.entries, r.edit_log.read()) == {p.id}
    r.history.execute(SetMemory(ProjectMemory(summary="요약", themes=("탑",))))
    r.save()
    r.save()
    assert [e["label"] for e in r.edit_log.read()] == ["cmd.ai_apply", "cmd.set_memory"]
    c = r.save_as(tmp_path, "사본")
    assert ProposalStore(c.root).load()[0].id == p.id and c.doc.extensions.memory.themes == ("탑",)
    r.history.execute(SetMemory(ProjectMemory()))
    assert b"memory" not in r.doc.to_parts()["extensions"]        # 쓰지 않은 프로젝트의 파일은 전과 같다
    r.close()
    c.close()
