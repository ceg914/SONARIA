"""제안과 그 기록. ai_history/p-<ID>.json 하나에 보낸 범위·내용과 받은 제안을 둔다. 키와 요청 머리글은 넣지 않는다.

적용했는지는 여기 적지 않고 변경 내역(edits.jsonl과 실행 중 내역)에서 읽는다. 그래야 저장하지 않고 닫았을 때 어긋나지 않는다.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..core.fsutil import atomic_write_json
from ..core.logging_setup import mask
from ..model.entities import new_id
from .context import Context, Target
from .schema import MODES, Suggestion, parse_suggestion

log = logging.getLogger("sonaria.ai")
_FILE = re.compile(r"^p-([A-Za-z0-9_\-]{1,64})\.json$")
MAX_FILE = 16_000_000


@dataclass
class Proposal:
    provider: str
    model: str
    context: Context
    suggestion: Suggestion | None = None      # 교사는 없다
    text: str = ""                            # 교사의 설명
    usage: dict = field(default_factory=dict)
    state: str = "open"                       # open / rejected(사용자가 버림)
    id: str = field(default_factory=new_id)
    created_at: float = field(default_factory=time.time)

    @property
    def mode(self) -> str:
        return self.context.target.mode

    def to_json(self) -> dict:
        c = self.context
        return {"schema_version": 1, "id": self.id, "created_at": self.created_at, "provider": self.provider, "model": self.model, "state": self.state,
                "usage": self.usage, "text": mask(self.text), "target": {**asdict(c.target), "instruction": mask(c.target.instruction)}, "aliases": c.aliases, "rows": c.rows,
                "header": c.header, "revision": c.revision, "support": c.support, "suggestion": self.suggestion.model_dump(mode="json") if self.suggestion else None}

    @staticmethod
    def from_json(d: dict) -> "Proposal":
        if d["schema_version"] != 1 or d["target"]["mode"] not in MODES:
            raise ValueError("버전")
        t = d["target"]
        target = Target(t["mode"], tuple(map(str, t["track_ids"])), int(t["start_tick"]), int(t["end_tick"]), str(t["instruction"]), bool(t["use_memory"]))
        ctx = Context(target, {str(k): (str(a), str(b)) for k, (a, b) in d["aliases"].items()}, dict(d["rows"]), dict(d["header"]), str(d["revision"]), dict(d["support"]))
        if set(ctx.aliases) != set(ctx.rows):
            raise ValueError("별칭")
        return Proposal(str(d["provider"]), str(d["model"]), ctx, parse_suggestion(d["suggestion"]) if d["suggestion"] is not None else None, str(d["text"]),
                        {k: int(v) for k, v in d["usage"].items()}, str(d["state"]), str(d["id"]), float(d["created_at"]))


class ProposalStore:
    def __init__(self, root: Path):
        self.dir = Path(root) / "ai_history"

    def save(self, p: Proposal) -> None:
        self.dir.mkdir(exist_ok=True)
        atomic_write_json(self.dir / f"p-{p.id}.json", p.to_json())

    def load(self, limit: int = 50) -> list[Proposal]:
        """새것부터. 깨졌거나 형식이 다른 파일은 건드리지 않고 건너뛴다."""
        try:
            files = [f for f in self.dir.iterdir() if _FILE.match(f.name) and f.stat().st_size <= MAX_FILE]
            files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        except OSError:
            return []
        out = []
        for f in files[:limit]:
            try:
                p = Proposal.from_json(json.loads(f.read_text(encoding="utf-8")))
                if f.name == f"p-{p.id}.json":
                    out.append(p)
            except Exception as e:  # noqa: BLE001 - 사람이 고친 파일일 수 있다
                log.warning("제안 기록을 읽지 못함 %s(%s)", f.name, type(e).__name__)
        return sorted(out, key=lambda p: p.created_at, reverse=True)

    def delete(self, p: Proposal) -> None:
        (self.dir / f"p-{p.id}.json").unlink(missing_ok=True)


def applied_ids(entries, logged: list[dict]) -> set[str]:
    """지금 적용돼 있는 제안. 되돌린 것은 빠진다."""
    on: dict[str, bool] = {}
    for summary, action in [(d["summary"], d["action"]) for d in logged] + [(e.summary, e.action) for e in entries]:
        if (i := summary.get("proposal")):
            on[str(i)] = action != "undo"
    return {i for i, v in on.items() if v}
