"""이펙터 타입 레지스트리(STEP 2 ADDENDUM). 네이티브 모듈 없이도 동작한다(UI·명령 검증이 엔진을 띄우지
않고도 범위·기본값을 알아야 해서). native.sonaria_native.effect_capabilities/effect_param_decls가 돌려주는
값과 일치해야 하며, 그 일치는 파리티 시험이 확인한다(엔진이 아는 타입만 known_effect_types에 나온다).

label_key는 UI 문자열 키다(S1-10b: UI 코드에 한국어 문자열을 직접 쓰지 않는다). Soft Clip은 실제 이펙터가
아니라 체인 구조(추가·제거·순서바꿈·바이패스)를 검증하기 위한 모듈이라, 그 라벨도 "구조 검증용"이라고
적는다(ADDENDUM 0장). 레지스트리에 없는(미래) 효과는 UI에 "개발 예정(STEP 8)"으로만 보인다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

MAX_CHAIN_EFFECTS = 8  # 엔진의 kMaxChainEffects와 같음(effects.hpp)


@dataclass(frozen=True)
class EffectParamDecl:
    name: str
    default: float
    min: float
    max: float


@dataclass(frozen=True)
class EffectTypeInfo:
    type_id: str
    label_key: str
    params: tuple[EffectParamDecl, ...] = field(default_factory=tuple)


# 엔진 effects.cpp의 GainEffect/SoftClipEffect와 값까지 정확히 같아야 한다(STEP_2_TEST_PLAN 12.1).
EFFECT_REGISTRY: dict[str, EffectTypeInfo] = {
    "builtin.gain": EffectTypeInfo(
        type_id="builtin.gain", label_key="effect.type.gain",
        params=(EffectParamDecl("gain_db", default=0.0, min=-24.0, max=24.0),)),
    "builtin.soft_clip": EffectTypeInfo(
        type_id="builtin.soft_clip", label_key="effect.type.soft_clip_verify",
        params=(EffectParamDecl("drive_db", default=0.0, min=0.0, max=24.0),)),
}


def default_params(type_id: str) -> dict[str, float]:
    """알려진 타입의 기본 파라미터 값. 모르는 타입이면 빈 dict(값 없이 추가, 엔진이 바이패스)."""
    info = EFFECT_REGISTRY.get(type_id)
    return {p.name: p.default for p in info.params} if info else {}


def param_decl(type_id: str, name: str) -> EffectParamDecl | None:
    info = EFFECT_REGISTRY.get(type_id)
    if info is None:
        return None
    return next((p for p in info.params if p.name == name), None)


def clamp_range(type_id: str, name: str, value: float) -> tuple[bool, float]:
    """(범위 안인가, 값). 모르는 타입·파라미터면 범위를 모르므로 그대로 통과(True, value)."""
    decl = param_decl(type_id, name)
    if decl is None:
        return True, value
    return decl.min <= value <= decl.max, value
