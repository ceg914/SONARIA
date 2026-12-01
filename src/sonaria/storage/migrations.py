"""스키마 마이그레이션.

- v0: STEP 0 저장 PoC 형식(`project.json` manifest + `revisions/<id>/composition.json, performance.json, mixer.json,
  ai.json, meta.json`). 음표가 트랙에 직접 붙어 있고 클립이 없다.
- v1: STEP 1 형식(이 패키지). 파일 조각 11개.

마이그레이션은 메모리에서만 한다. 원본 파일은 바꾸지 않고, 사용자가 저장하면 v1 세대가 새로 생긴다.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..core.errors import SchemaTooNew, StorageError
from ..model.document import ProjectDocument
from ..model.entities import (SCHEMA_VERSION, ChannelStrip, Clip, Instrument, Note, NoteExpression, ProjectInfo, Timing,
                              Track)
from ..model.timebase import KeyPoint, MeterPoint, TempoPoint

LEGACY_MANIFEST = "project.json"


def is_legacy_v0(project_dir: Path) -> bool:
    p = Path(project_dir) / LEGACY_MANIFEST
    if not p.is_file():
        return False
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(d, dict) and "current_revision" in d and "history" in d


def _load_v0(project_dir: Path) -> tuple[dict, str]:
    man = json.loads((project_dir / LEGACY_MANIFEST).read_text(encoding="utf-8"))
    if man.get("schema_version", 1) > 1:
        raise SchemaTooNew("error.storage.schema_too_new", version=man.get("schema_version"))
    last_err = None
    for rev in reversed(man["history"]):
        d = project_dir / "revisions" / rev
        try:
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            merged: dict = {}
            for name, h in meta["files"].items():
                raw = (d / name).read_bytes()
                if hashlib.sha256(raw).hexdigest() != h:
                    raise ValueError(f"해시 불일치 {name}")
                merged.update(json.loads(raw))
            return merged, rev
        except (OSError, ValueError, KeyError) as e:
            last_err = e
    raise StorageError("error.storage.no_valid_revision", detail=type(last_err).__name__ if last_err else "")


_ENGINE_GUESS = {"vsco2ce": "sfizz", "fluidr3": "fluidsynth", "musescore": "fluidsynth"}


def migrate_v0(project_dir: Path) -> tuple[ProjectDocument, dict]:
    """STEP 0 PoC 프로젝트를 v1 문서로. 보고(dict)에 손실·변환 내역을 적는다."""
    d, rev = _load_v0(Path(project_dir))
    v = d.get("schema_version", 0)
    if v == 0:  # PoC 안의 가상 v0(단일 bpm) → PoC v1
        d.setdefault("tempo_map", [{"tick": 0, "bpm": d.pop("bpm", 120.0)}])
        d.setdefault("meter_map", [{"tick": 0, "numerator": 4, "denominator": 4}])
        d.setdefault("key_map", [{"tick": 0, "tonic": "C", "mode": "major"}])
    tempo = tuple(TempoPoint(tick=t["tick"], bpm=min(max(t["bpm"], 20.0), 400.0)) for t in d["tempo_map"])
    timing = Timing(tempo=tempo, meter=tuple(MeterPoint(**m) for m in d["meter_map"]),
                    key=tuple(KeyPoint(**k) for k in d["key_map"]))
    doc = ProjectDocument(ProjectInfo(id=d["id"], name=d["name"]), timing)
    report = {"from_schema": "v0(STEP 0 PoC)", "to_schema": SCHEMA_VERSION, "source_revision": rev,
              "clips_created": 0, "dropped": []}
    meter = doc.meter_map
    for t in d["tracks"]:
        inst_id = None
        if t.get("instrument"):
            iref = t["instrument"]
            inst_id = f"inst-{iref['id']}"
            engine = _ENGINE_GUESS.get(iref["id"].split(".")[0], "sfizz")
            doc.instruments[inst_id] = Instrument(id=inst_id, name=iref["id"], engine=engine, source_kind="library",
                                                  source=iref["id"], version=iref.get("version", ""))
        doc.insert_track(Track(id=t["id"], name=t["name"], kind=t["kind"], instrument_id=inst_id,
                               protected=t.get("protected", False)), len(doc.track_order))
        doc.mix[t["id"]] = ChannelStrip(track_id=t["id"], gain_db=max(-96.0, min(12.0, t.get("gain_db", 0.0))),
                                        pan=t.get("pan", 0.0), mute=t.get("mute", False), solo=t.get("solo", False))
    by_track: dict[str, list[dict]] = {}
    for n in d["notes"]:
        by_track.setdefault(n["track_id"], []).append(n)
    for tid, notes in by_track.items():
        end = max(n["start_tick"] + n["length_tick"] for n in notes)
        bar = meter.ticks_per_bar(meter.points[0])
        clip = Clip(id=f"clip-{tid}", track_id=tid, name="", start_tick=0, length_tick=max(bar, -(-end // bar) * bar))
        doc.put_clip(clip)
        report["clips_created"] += 1
        for n in notes:
            doc.put_note(Note(id=n["id"], clip_id=clip.id, pitch=n["pitch"], start_tick=n["start_tick"],
                              length_tick=n["length_tick"], velocity=n["velocity"],
                              tuning_cents=n.get("detune_cents", 0.0), protected=n.get("protected", False)))
    for p in d.get("performance", []):
        doc.expressions[p["note_id"]] = NoteExpression(
            note_id=p["note_id"], timing_offset_ms=p.get("timing_offset_ms", 0.0),
            length_scale=p.get("duration_scale", 1.0), velocity=p.get("velocity"), articulation=p.get("articulation"),
            humanize_seed=p.get("humanize_seed"))
    if "master_gain_db" in d:
        doc.master = doc.master.model_copy(update={"gain_db": max(-24.0, min(12.0, d["master_gain_db"]))})
    if d.get("ai_suggestions"):
        report["dropped"].append({"what": "ai_suggestions", "count": len(d["ai_suggestions"]),
                                  "kept_in": f"revisions/{rev}/ai.json(원본 그대로)"})
    from ..model.document import validate_document

    problems = validate_document(doc)
    if problems:
        from ..core.errors import ValidationFailed

        raise ValidationFailed(problems)
    return doc, report


def check_supported(schema_version: int) -> None:
    if schema_version > SCHEMA_VERSION:
        raise SchemaTooNew("error.storage.schema_too_new", version=schema_version)
