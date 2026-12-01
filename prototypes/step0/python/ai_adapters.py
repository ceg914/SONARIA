"""STEP 0 AI 공급자 어댑터 PoC(네트워크 호출 없음). 공급자 응답 → 공통 Suggestion 원시 dict.

응답 형식 근거(조사일 2026-11-27, docs/research/DEPENDENCIES.md의 AI 절 참고):
- OpenAI Responses API: output[] 항목 type="function_call"(name, arguments=JSON 문자열, call_id)
  또는 Structured Outputs(text.format json_schema) → output[].content[] type="output_text"의 text
- Anthropic Messages API: content[] type="tool_use"(id, name, input 객체), stop_reason="tool_use"
  또는 structured outputs(output_config.format) → content[] type="text"의 text, 거부 시 stop_reason="refusal"
- Gemini Interactions API(기본, 2026-12 문서): steps[] 중 type="function_call"(id, name, arguments 객체),
  status="requires_action", 텍스트는 type="model_output"의 content[] type="text", 사용량 usage.total_input_tokens 등
- Gemini generateContent(문서상 레거시): candidates[0].content.parts[] functionCall{name,args} 또는 JSON 모드 text
STEP 0.5(2026-12-01)에 세 공급자 공식 문서를 직접 받아 대조했다(docs/STEP_0_5_REPORT.md 참고).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

TOOL_NAME = "submit_suggestion"


class ProviderFormatError(ValueError):
    pass


@dataclass
class Normalized:
    provider: str
    suggestion: dict | None
    text: str = ""
    refusal: str | None = None
    stop_reason: str | None = None
    usage: dict = field(default_factory=dict)


def _loads(s: str) -> dict:
    try:
        v = json.loads(s)
    except json.JSONDecodeError as e:
        raise ProviderFormatError(f"JSON 파싱 실패: {e.msg}") from None
    if not isinstance(v, dict):
        raise ProviderFormatError("JSON 최상위가 객체가 아닙니다")
    return v


def _single(calls: list, provider: str):
    if len(calls) > 1:
        raise ProviderFormatError(f"{provider}: 편집 명령 호출이 {len(calls)}개입니다(1개만 허용)")
    return calls[0] if calls else None


def from_openai(resp: dict) -> Normalized:
    out = resp.get("output")
    if not isinstance(out, list):
        raise ProviderFormatError("openai: output 배열 없음")
    calls, texts, refusal = [], [], None
    for item in out:
        t = item.get("type")
        if t == "function_call":
            if item.get("name") != TOOL_NAME:
                raise ProviderFormatError(f"openai: 허용하지 않은 함수 {item.get('name')!r}")
            calls.append(_loads(item.get("arguments", "")))
        elif t == "message":
            for c in item.get("content", []):
                if c.get("type") == "output_text":
                    texts.append(c.get("text", ""))
                elif c.get("type") == "refusal":
                    refusal = c.get("refusal", "")
    sug = _single(calls, "openai")
    text = "".join(texts)
    if sug is None and text.strip().startswith("{"):
        sug = _loads(text)  # Structured Outputs(json_schema) 경로
        text = ""
    u = resp.get("usage") or {}
    return Normalized("openai", sug, text, refusal, resp.get("status"),
                      {"input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens")})


def from_anthropic(resp: dict) -> Normalized:
    content = resp.get("content")
    if not isinstance(content, list):
        raise ProviderFormatError("anthropic: content 배열 없음")
    calls, texts = [], []
    for b in content:
        if b.get("type") == "tool_use":
            if b.get("name") != TOOL_NAME:
                raise ProviderFormatError(f"anthropic: 허용하지 않은 도구 {b.get('name')!r}")
            if not isinstance(b.get("input"), dict):
                raise ProviderFormatError("anthropic: tool_use.input이 객체가 아닙니다")
            calls.append(b["input"])
        elif b.get("type") == "text":
            texts.append(b.get("text", ""))
    stop = resp.get("stop_reason")
    refusal = "".join(texts) if stop == "refusal" else None
    sug = _single(calls, "anthropic")
    text = "".join(texts)
    if sug is None and refusal is None and text.strip().startswith("{"):
        sug = _loads(text)  # structured outputs(output_config.format) 경로
        text = ""
    if stop == "max_tokens" and sug is not None:
        raise ProviderFormatError("anthropic: max_tokens로 잘린 응답은 적용하지 않습니다")
    u = resp.get("usage") or {}
    return Normalized("anthropic", sug, text, refusal, stop,
                      {"input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens")})


def from_gemini_interactions(resp: dict) -> Normalized:
    """Gemini Interactions API(v1beta/interactions) 응답."""
    steps = resp.get("steps")
    if not isinstance(steps, list):
        raise ProviderFormatError("gemini interactions: steps 배열 없음")
    calls, texts = [], []
    for st in steps:
        t = st.get("type")
        if t == "function_call":
            if st.get("name") != TOOL_NAME:
                raise ProviderFormatError(f"gemini: 허용하지 않은 함수 {st.get('name')!r}")
            args = st.get("arguments")
            if isinstance(args, str):
                args = _loads(args)
            if not isinstance(args, dict):
                raise ProviderFormatError("gemini: function_call.arguments가 객체가 아닙니다")
            calls.append(args)
        elif t == "model_output":
            for c in st.get("content", []):
                if c.get("type") == "text":
                    texts.append(c.get("text", ""))
    status = resp.get("status")
    refusal = "모델이 요청을 완료하지 못함" if status in ("failed", "cancelled", "incomplete") else None
    sug = _single(calls, "gemini")
    text = "".join(texts)
    if sug is None and refusal is None and text.strip().startswith("{"):
        sug = _loads(text)
        text = ""
    u = resp.get("usage") or {}
    return Normalized("gemini", sug, text, refusal, status,
                      {"input_tokens": u.get("total_input_tokens"), "output_tokens": u.get("total_output_tokens")})


def from_gemini(resp: dict) -> Normalized:
    if "steps" in resp or resp.get("object") == "interaction":
        return from_gemini_interactions(resp)
    cands = resp.get("candidates")
    if not isinstance(cands, list) or not cands:
        raise ProviderFormatError("gemini: candidates 없음")
    c0 = cands[0]
    parts = (c0.get("content") or {}).get("parts") or []
    calls, texts = [], []
    for p in parts:
        if "functionCall" in p:
            fc = p["functionCall"]
            if fc.get("name") != TOOL_NAME:
                raise ProviderFormatError(f"gemini: 허용하지 않은 함수 {fc.get('name')!r}")
            if not isinstance(fc.get("args"), dict):
                raise ProviderFormatError("gemini: functionCall.args가 객체가 아닙니다")
            calls.append(fc["args"])
        elif "text" in p:
            texts.append(p["text"])
    finish = c0.get("finishReason")
    refusal = "안전 정책으로 차단" if finish in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST") else None
    sug = _single(calls, "gemini")
    text = "".join(texts)
    if sug is None and refusal is None and text.strip().startswith("{"):
        sug = _loads(text)
        text = ""
    u = resp.get("usageMetadata") or {}
    return Normalized("gemini", sug, text, refusal, finish,
                      {"input_tokens": u.get("promptTokenCount"), "output_tokens": u.get("candidatesTokenCount")})


ADAPTERS = {"openai": from_openai, "anthropic": from_anthropic, "gemini": from_gemini}


def normalize(provider: str, resp: dict) -> Normalized:
    if provider not in ADAPTERS:
        raise ProviderFormatError(f"알 수 없는 공급자: {provider}")
    return ADAPTERS[provider](resp)


class AnthropicStreamAssembler:
    """스트리밍 tool_use 입력을 content_block_stop까지 모은다. 중간 조각으로는 절대 편집하지 않는다."""

    def __init__(self):
        self.blocks: dict[int, dict] = {}
        self.done: list[dict] = []
        self.text = ""

    def feed(self, event: dict) -> None:
        t = event.get("type")
        if t == "content_block_start":
            self.blocks[event["index"]] = {"block": event["content_block"], "json": ""}
        elif t == "content_block_delta":
            d = event["delta"]
            if d.get("type") == "input_json_delta":
                self.blocks[event["index"]]["json"] += d.get("partial_json", "")
            elif d.get("type") == "text_delta":
                self.text += d.get("text", "")  # 설명 표시용 텍스트만
        elif t == "content_block_stop":
            b = self.blocks.pop(event["index"])
            if b["block"].get("type") == "tool_use":
                blk = dict(b["block"])
                blk["input"] = _loads(b["json"]) if b["json"] else {}
                self.done.append(blk)
        elif t == "error":
            raise ProviderFormatError(f"anthropic stream error: {event.get('error', {}).get('type')}")

    def final_message(self, stop_reason: str) -> dict:
        if self.blocks:
            raise ProviderFormatError("끝나지 않은 content block이 남았습니다(스트림 중단)")
        return {"content": ([{"type": "text", "text": self.text}] if self.text else []) + self.done, "stop_reason": stop_reason}


# ---------------------------------------------------------------- 자격 증명과 로그
def get_api_key(provider: str) -> str | None:
    """환경 변수(시험용) → OS 자격 증명 저장소(keyring: Windows는 자격 증명 관리자) 순서. 값은 로그에 쓰지 않는다."""
    env = os.environ.get(f"SONARIA_{provider.upper()}_API_KEY")
    if env:
        return env
    try:
        import keyring

        return keyring.get_password("sonaria", f"{provider}-api-key")
    except Exception:  # 백엔드 없음(헤드리스 Linux 등)
        return None


_SECRET_PATTERNS = [re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
                    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), re.compile(r"(?i)(x-api-key|authorization)\s*[:=]\s*\S+")]


def redact(text: str, extra_secrets: list[str] = ()) -> str:
    """로그에 남기기 전 키·사용자 경로를 가린다."""
    for s in extra_secrets:
        if s:
            text = text.replace(s, "[REDACTED]")
    for p in _SECRET_PATTERNS:
        text = p.sub("[REDACTED]", text)
    home = os.path.expanduser("~")
    if home and home != "/":
        text = text.replace(home, "~")
    text = re.sub(r"[A-Za-z]:\\Users\\[^\\\s]+", r"C:\\Users\\[USER]", text)
    return text
