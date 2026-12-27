"""이 컴퓨터에서만 도는 모의 공급자 서버. 이벤트 모양은 공식 문서의 예(docs/step7_evidence)를 따른다. 실제 공급자의 동작을 대신 증명하지 않는다."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "test-secret-0123456789-abcdef"      # 알려진 키 모양이 아니다. 형태를 모르는 키도 가려지는지 본다
PATHS = {"openai": "/v1/responses", "anthropic": "/v1/messages", "gemini": "/v1beta/interactions"}


def events(provider: str, text: str, stop: str | None = None, usage=(120, 45)) -> list[dict]:
    parts = [text[i:i + 40] for i in range(0, len(text), 40)] or [""]
    i, o = usage
    if provider == "openai":
        ok = stop is None
        return [{"type": "response.created", "response": {"status": "in_progress"}}, *({"type": "response.output_text.delta", "output_index": 0, "delta": p} for p in parts),
                {"type": "response.completed" if ok else "response.incomplete",
                 "response": {"status": "completed" if ok else "incomplete", "incomplete_details": None if ok else {"reason": stop},
                              "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}], "usage": {"input_tokens": i, "output_tokens": o}}}]
    if provider == "anthropic":
        return [{"type": "message_start", "message": {"content": [], "stop_reason": None, "usage": {"input_tokens": i, "output_tokens": 1}}},
                {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}, {"type": "ping"},
                *({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": p}} for p in parts), {"type": "content_block_stop", "index": 0},
                {"type": "message_delta", "delta": {"stop_reason": stop or "end_turn", "stop_sequence": None}, "usage": {"output_tokens": o}}, {"type": "message_stop"}]
    return [{"event_type": "interaction.created", "interaction": {"status": "in_progress"}}, {"event_type": "step.start", "index": 0, "step": {"type": "thought"}},
            {"event_type": "step.stop", "index": 0}, {"event_type": "step.start", "index": 1, "step": {"type": "model_output"}},
            *({"event_type": "step.delta", "index": 1, "delta": {"type": "text", "text": p}} for p in parts), {"event_type": "step.stop", "index": 1},
            {"event_type": "interaction.completed", "interaction": {"status": stop or "completed", "usage": {"total_input_tokens": i, "total_output_tokens": o}}}]


def payload_of(provider: str, body: dict) -> dict:
    """요청 본문에서 프로젝트 자료를 꺼낸다."""
    return json.loads(body["messages"][0]["content"] if provider == "anthropic" else body["input"])


class MockAI:
    """reply(provider, 본문) → 글 또는 이벤트 목록. status에 넣은 상태 코드를 앞에서부터 먼저 돌려준다."""

    def __init__(self):
        self.reply = lambda provider, body: ""
        self.status: list[tuple[int, dict, dict]] = []
        self.requests: list[tuple[str, str, dict, bytes]] = []
        self.cut = False                    # 마지막 이벤트를 보내지 않고 끊는다
        self.gate = threading.Event()       # 첫 이벤트 뒤에 기다리는 곳
        self.gate.set()
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _go(self):
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                me.requests.append((self.command, self.path, dict(self.headers), raw))
                if me.status:
                    code, head, body = me.status.pop(0)
                    self.send_response(code)
                    for k, v in head.items():
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(json.dumps(body).encode())
                    return
                self.send_response(200)
                self.end_headers()
                if self.command == "GET":
                    self.wfile.write(json.dumps(me.reply("models", {})).encode())
                    return
                p = next(k for k, v in PATHS.items() if v == self.path)
                r = me.reply(p, json.loads(raw))
                evs = r if isinstance(r, list) else events(p, r)
                try:
                    for n, e in enumerate(evs[:-1] if me.cut else evs):
                        self.wfile.write(f"event: {e.get('type') or e.get('event_type')}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n".encode())
                        self.wfile.flush()
                        if n == 0:
                            me.gate.wait(20)
                except OSError:
                    pass
            do_GET = do_POST = _go
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.gate.set()
        self.server.shutdown()
        self.server.server_close()


def suggestion(data: dict, *ops, **change) -> dict:
    return {**{k: data[k] for k in ("schema_version", "base_revision", "mode", "scope")}, "operations": list(ops), "reason": "이유", "warnings": [], **change}


def expr(note, **v):
    return {"op": "update_expression", "note": note, "timing_offset_ms": None, "length_scale": None, "velocity": None, "articulation": None, **v}
