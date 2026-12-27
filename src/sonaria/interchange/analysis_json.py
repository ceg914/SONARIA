"""분석 결과의 교환 파일(sonaria.analysis 버전 1). SONARIA가 정한 형식이고 SONATLAS의 형식이 아니다.

SONATLAS의 실제 스키마는 아직 받지 못했다(docs/research/SONATLAS_COMPATIBILITY.md). 모르는 형식은 짐작해서 읽지 않고 거절한다.
"""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from ..analysis.result import FORMAT, FORMAT_VERSION, AnalysisResult
from ..core.errors import SonariaError
from ..core.fsutil import atomic_write_bytes

MAX_BYTES = 64 * 1024 * 1024
Losses = list[tuple[str, dict]]


def write_exchange(path: Path, r: AnalysisResult, edits: dict[str, str]) -> None:
    out = r.model_copy(update={"edits": dict(edits), "source_name": Path(r.source_name).name})   # 폴더 경로는 내보내지 않는다
    atomic_write_bytes(Path(path), json.dumps(out.model_dump(mode="json"), ensure_ascii=False, indent=1).encode())


def read_exchange(path: Path) -> tuple[AnalysisResult, Losses]:
    with open(path, "rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise SonariaError("error.analysis.too_big")
    try:
        d = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as e:
        raise SonariaError("error.analysis.not_json") from e
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise SonariaError("error.analysis.unknown_format")
    if d.get("version") != FORMAT_VERSION:
        raise SonariaError("error.analysis.unknown_version", version=str(d.get("version"))[:20])
    unknown: dict[str, int] = {}
    # 모르는 필드(가사, 발음 등)는 버리되 무엇을 몇 개 버렸는지 알린다
    for _ in range(3):
        try:
            r = AnalysisResult.model_validate_json(json.dumps(d))
            break
        except ValidationError as e:
            errs = e.errors(include_input=False, include_url=False)
            if any(x["type"] != "extra_forbidden" for x in errs):
                bad = next(x for x in errs if x["type"] != "extra_forbidden")
                raise SonariaError("error.analysis.bad_field", field=".".join(map(str, bad["loc"]))[:80]) from e
            for x in errs:
                node = d
                for k in x["loc"][:-1]:
                    node = node[k]
                node.pop(x["loc"][-1], None)
                name = ".".join(str(k) for k in x["loc"] if not isinstance(k, int))[:60]
                unknown[name] = unknown.get(name, 0) + 1
    else:
        raise SonariaError("error.analysis.bad_field", field="?")
    if r.end_s <= r.start_s or any(n.end_s <= n.start_s for n in r.melody.notes) or any(c.end_s <= c.start_s for c in r.chords):
        raise SonariaError("error.analysis.bad_field", field="end_s")
    if list(r.tempo.beats) != sorted(set(r.tempo.beats)):
        raise SonariaError("error.analysis.bad_field", field="tempo.beats")
    return r, [("analysis.loss.unknown_field", {"field": k, "count": n}) for k, n in sorted(unknown.items())]
