"""공유 자료와 프로젝트 안 사본 사이의 변환과 지문. 지문에는 이름과 ID를 넣지 않는다. 소리를 정하는 내용만 본다."""
from __future__ import annotations

import hashlib

from ..core.fsutil import dump_json
from .entities import ChainEffect, EffectInstance, Pattern, SharedItem, new_id

MASTER = "master"


def digest(item: SharedItem) -> str:
    body = [item.length_tick, [n.model_dump() for n in item.notes]] if item.kind == "motif" else [e.model_dump() for e in item.effects]
    return hashlib.sha256(dump_json([item.kind, body])).hexdigest()


def motif_of(p: Pattern, name: str | None = None, **kw) -> SharedItem:
    return SharedItem(id=kw.pop("id", None) or new_id(), kind="motif", name=name or p.name, length_tick=p.length_tick, notes=p.notes, **kw)


def chain_of(effects, name: str, **kw) -> SharedItem:
    """응답 파일이 든 체인은 부르는 쪽에서 거른다(has_files)."""
    return SharedItem(id=kw.pop("id", None) or new_id(), kind="chain", name=name,
                      effects=tuple(ChainEffect(type_id=f.type_id, enabled=f.enabled, params=dict(f.params)) for f in effects), **kw)


def has_files(effects) -> bool:
    return any(f.asset_id for f in effects)


def pattern_from(item: SharedItem, pattern_id: str | None = None) -> Pattern:
    return Pattern(id=pattern_id or new_id(), name=item.name, length_tick=item.length_tick, notes=item.notes)


def effects_from(item: SharedItem, old=()) -> tuple[EffectInstance, ...]:
    """같은 자리의 같은 이펙터는 인스턴스 ID를 이어 쓴다. 그래야 그 이펙터의 자동화가 남는다."""
    out = []
    for i, e in enumerate(item.effects):
        same = i < len(old) and old[i].type_id == e.type_id
        out.append(EffectInstance(instance_id=old[i].instance_id if same else new_id(), type_id=e.type_id, enabled=e.enabled, params=dict(e.params)))
    return tuple(out)


def _effects(doc, local_id: str):
    if local_id == MASTER:
        return doc.master.insert_effects
    if local_id not in doc.tracks:
        return None
    m = doc.mix.get(local_id)
    return m.insert_effects if m else ()


def local_item(doc, link) -> SharedItem | None:
    """참조하는 자리의 지금 내용. 음형이나 트랙이 지워졌으면 None."""
    if link.kind == "motif":
        p = next((p for p in doc.extensions.composition.patterns if p.id == link.local_id), None)
        return motif_of(p) if p else None
    fx = _effects(doc, link.local_id)
    return None if fx is None else chain_of(fx, "x")


def live_links(doc) -> list:
    return [k for k in doc.extensions.links if local_item(doc, k) is not None]


def link_state(doc, link, shared: SharedItem | None) -> str:
    """latest, edited(이 곡에서 고침), outdated(공유본이 바뀜), both, missing(공유본이 없음)."""
    if shared is None:
        return "missing"
    cur = local_item(doc, link)
    here = cur is None or digest(cur) != link.digest
    there = digest(shared) != link.digest
    return "both" if here and there else "edited" if here else "outdated" if there else "latest"
