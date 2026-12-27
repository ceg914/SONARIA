"""목표 악기의 진행 집계(MASTER_SPEC 4.1). 목록에 이름이 있다는 것만으로는 아무 칸도 세지 않는다."""
from __future__ import annotations

import json
from pathlib import Path

STAGES = ("knowledge", "acquired", "redistributable", "mapped", "played", "listened")


def load_targets(resources: Path) -> list[dict]:
    d = json.loads((Path(resources) / "instrument_targets.json").read_text(encoding="utf-8"))
    if d.get("schema") != "sonaria.instrument_targets.v1":
        raise ValueError(d.get("schema"))
    return [{**i, "pack": p["name"]} for p in d["packs"] for i in p["instruments"]]


def progress(targets: list[dict], rows: list[dict], profiles) -> list[dict]:
    """목표마다 단계별 참·거짓과 음원 파일 수. rows는 LibraryIndex.search()의 결과다."""
    out = []
    for t in targets:
        mine = [r for r in rows if r["target"] == t["id"] or r["profile_id"] in t["profiles"] and r["profile_id"]]
        ready = [r for r in mine if r["state"] == "ready"]
        out.append({**t, "files": len({r["file_id"] for r in ready}),
                    "knowledge": any(p in profiles for p in t["profiles"]),
                    "acquired": bool(ready),
                    "redistributable": any(r["redistribution"] == "allowed" for r in ready),
                    "mapped": any(r["caps"].get("key_low") is not None for r in ready),
                    "played": any(r["played"] for r in ready),
                    "listened": any(r["listening"] == "passed" for r in ready)})
    return out


def totals(rows: list[dict]) -> dict:
    return {"targets": len(rows), **{s: sum(r[s] for r in rows) for s in STAGES}}
