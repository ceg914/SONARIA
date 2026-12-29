"""자동화 대상의 이름과 값 범위. gain_db, pan, send:<리턴 ID>, fx:<인스턴스 ID>:<파라미터>. 트랙이 None이면 마스터다.

효과는 위치가 아니라 인스턴스 ID로 가리킨다. 순서를 바꿔도 같은 효과에 붙어 있다.
"""
from __future__ import annotations

from .effects_registry import EFFECT_REGISTRY, param_decl

GAIN, PAN = (-96.0, 12.0), (-1.0, 1.0)
UNKNOWN = (-1e9, 1e9)  # 이 버전이 모르는 효과. 값은 지키고 엔진이 건너뛴다


def split_fx(parameter: str) -> tuple[str, str] | None:
    if not parameter.startswith("fx:"):
        return None
    inst, _, name = parameter[3:].rpartition(":")
    return inst, name


def effects_of(doc, track_id: str | None) -> tuple:
    if track_id is None:
        return doc.master.insert_effects
    m = doc.mix.get(track_id)
    return m.insert_effects if m is not None else ()


def value_range(doc, track_id: str | None, parameter: str) -> tuple[float, float] | None:
    """값의 범위. 대상이 문서에 없으면 None."""
    if track_id is not None and track_id not in doc.tracks:
        return None
    if parameter == "gain_db":
        return GAIN if track_id is not None else (-24.0, 12.0)
    if parameter == "pan":
        return PAN if track_id is not None else None
    if parameter.startswith("send:"):
        m = doc.mix.get(track_id) if track_id is not None else None
        return GAIN if m is not None and any(s.target_track_id == parameter[5:] for s in m.sends) else None
    inst, name = split_fx(parameter) or ("", "")
    fx = next((f for f in effects_of(doc, track_id) if f.instance_id == inst), None)
    if fx is None:
        return None
    if fx.type_id not in EFFECT_REGISTRY:
        return UNKNOWN
    d = param_decl(fx.type_id, name)
    return (d.min, d.max) if d is not None else None


def targets(doc, track_id: str | None) -> list[str]:
    """이 채널에서 자동화할 수 있는 대상."""
    out = ["gain_db"] if track_id is None else ["gain_db", "pan"]
    if track_id is not None and track_id in doc.mix:
        out += [f"send:{s.target_track_id}" for s in doc.mix[track_id].sends]
    for fx in effects_of(doc, track_id):
        info = EFFECT_REGISTRY.get(fx.type_id)
        out += [f"fx:{fx.instance_id}:{p.name}" for p in (info.params if info else ())]
    return out
