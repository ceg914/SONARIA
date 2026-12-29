"""이펙터 체인 프리셋(기타·베이스)과 마스터 프리셋 5종. 값은 시작점이고 청취로 고른 것이 아니다.

앰프 뒤에는 캐비닛을 하나만 둔다. 앰프 자체는 캐비닛 소리를 담지 않으므로 이중으로 걸리지 않는다.
"""
from __future__ import annotations

from .effects_registry import default_params
from .entities import EffectInstance, new_id

CHAINS: dict[str, tuple[tuple[str, dict], ...]] = {
    "guitar_clean": (("gate", {"threshold_db": -60.0}), ("compressor", {"ratio": 2.5}), ("amp", {"voice": 0.0, "gain": 0.3}), ("cabinet", {"model": 0.0}),
                     ("eq", {"low_cut_hz": 80.0}), ("chorus", {"mix": 0.25}), ("reverb", {"mix": 0.2})),
    "guitar_crunch": (("gate", {}), ("overdrive", {"drive": 0.3}), ("amp", {"voice": 1.0}), ("cabinet", {"model": 1.0}), ("eq", {"low_cut_hz": 80.0}),
                      ("reverb", {"mix": 0.15})),
    "guitar_lead": (("gate", {"threshold_db": -45.0}), ("overdrive", {"drive": 0.4}), ("amp", {"voice": 2.0, "gain": 0.7}), ("cabinet", {"model": 1.0}),
                    ("eq", {"low_cut_hz": 90.0, "mid2_db": 2.0}), ("delay", {"mix": 0.25}), ("reverb", {"mix": 0.2})),
    "bass_clean": (("compressor", {"ratio": 4.0, "threshold_db": -20.0}), ("amp", {"voice": 3.0, "gain": 0.25, "mix": 0.6}), ("cabinet", {"model": 2.0, "mix": 0.6}),
                   ("eq", {"low_cut_hz": 35.0})),
    "bass_drive": (("compressor", {"ratio": 4.0}), ("overdrive", {"drive": 0.5, "mix": 0.6}), ("amp", {"voice": 3.0, "gain": 0.5}),
                   ("cabinet", {"model": 3.0, "mix": 0.8}), ("eq", {"low_cut_hz": 35.0})),
}

# MASTER_SPEC 8장의 표: 이름 → (목표 LUFS-I, 최대 dBTP, 컴프레서)
MASTERS: dict[str, tuple[float, float, dict]] = {
    "explore": (-20.0, -1.0, {"threshold_db": -18.0, "ratio": 1.5}),
    "epic": (-18.0, -1.0, {"threshold_db": -18.0, "ratio": 1.8}),
    "cinematic": (-16.0, -1.0, {"threshold_db": -18.0, "ratio": 2.0}),
    "battle": (-14.0, -1.0, {"threshold_db": -20.0, "ratio": 2.5, "attack_ms": 20.0}),
    "dynamic": (-23.0, -2.0, {"ratio": 1.0}),
}


def _make(items) -> tuple[EffectInstance, ...]:
    return tuple(EffectInstance(instance_id=new_id(), type_id=f"builtin.{t}", params={**default_params(f"builtin.{t}"), **p}) for t, p in items)


def chain(name: str) -> tuple[EffectInstance, ...]:
    return _make(CHAINS[name])


def master_chain(name: str) -> tuple[EffectInstance, ...]:
    """이득 → EQ → 컴프레서 → 리미터. 자동 게인은 맨 앞의 이득만 바꾼다. 그래야 리미터가 천장을 지킨다."""
    _, tp, comp = MASTERS[name]
    return _make((("gain", {}), ("eq", {"low_cut_hz": 25.0}), ("compressor", {"attack_ms": 30.0, "release_ms": 200.0, **comp}), ("limiter", {"ceiling_db": tp})))
