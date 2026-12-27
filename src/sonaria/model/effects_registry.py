"""이펙터 타입 레지스트리(STEP 2 ADDENDUM). 네이티브 모듈 없이도 동작한다(UI·명령 검증이 엔진을 띄우지
않고도 범위·기본값을 알아야 해서). native.sonaria_native.effect_capabilities/effect_param_decls가 돌려주는
값과 일치해야 하며, 그 일치는 파리티 시험이 확인한다(엔진이 아는 타입만 known_effect_types에 나온다).

label_key는 UI 문자열 키다(S1-10b: UI 코드에 한국어 문자열을 직접 쓰지 않는다). Soft Clip은 실제 이펙터가
아니라 체인 구조(추가·제거·순서바꿈·바이패스)를 검증하기 위한 모듈이라, 그 라벨도 "구조 검증용"이라고
적는다(ADDENDUM 0장). 레지스트리에 없는(미래) 효과는 목록에 나오지 않는다.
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

# STEP 8 이펙터: 이름 → (파라미터, 기본값, 최소, 최대). 엔진 effects_dsp.cpp와 같다
_MIX_EFFECTS = {
    "eq": (("low_cut_hz", 20.0, 20.0, 1000.0), ("low_db", 0.0, -18.0, 18.0), ("low_hz", 120.0, 30.0, 500.0), ("mid1_db", 0.0, -18.0, 18.0), ("mid1_hz", 500.0, 80.0, 4000.0), ("mid1_q", 1.0, 0.3, 8.0), ("mid2_db", 0.0, -18.0, 18.0), ("mid2_hz", 2500.0, 300.0, 12000.0), ("mid2_q", 1.0, 0.3, 8.0), ("high_db", 0.0, -18.0, 18.0), ("high_hz", 8000.0, 1500.0, 16000.0), ("high_cut_hz", 20000.0, 1000.0, 20000.0)),
    "compressor": (("threshold_db", -18.0, -60.0, 0.0), ("ratio", 3.0, 1.0, 20.0), ("knee_db", 6.0, 0.0, 24.0), ("attack_ms", 10.0, 0.1, 200.0), ("release_ms", 120.0, 10.0, 2000.0), ("makeup_db", 0.0, -12.0, 24.0), ("mix", 1.0, 0.0, 1.0)),
    "gate": (("threshold_db", -50.0, -90.0, 0.0), ("range_db", 60.0, 0.0, 90.0), ("attack_ms", 1.0, 0.1, 50.0), ("hold_ms", 40.0, 0.0, 500.0), ("release_ms", 120.0, 5.0, 2000.0)),
    "limiter": (("drive_db", 0.0, 0.0, 24.0), ("ceiling_db", -1.0, -12.0, 0.0), ("release_ms", 100.0, 10.0, 1000.0)),
    "width": (("width", 1.0, 0.0, 2.0), ("mono_below_hz", 20.0, 20.0, 400.0)),
    "boost": (("gain_db", 6.0, 0.0, 24.0), ("tone_db", 0.0, -12.0, 12.0)),
    "overdrive": (("drive", 0.5, 0.0, 1.0), ("tone", 0.5, 0.0, 1.0), ("level_db", 0.0, -24.0, 12.0), ("mix", 1.0, 0.0, 1.0)),
    "distortion": (("drive", 0.5, 0.0, 1.0), ("tone", 0.5, 0.0, 1.0), ("level_db", 0.0, -24.0, 12.0), ("mix", 1.0, 0.0, 1.0)),
    "fuzz": (("drive", 0.5, 0.0, 1.0), ("tone", 0.5, 0.0, 1.0), ("level_db", 0.0, -24.0, 12.0), ("mix", 1.0, 0.0, 1.0)),
    "amp": (("voice", 1.0, 0.0, 3.0), ("gain", 0.5, 0.0, 1.0), ("bass_db", 0.0, -12.0, 12.0), ("mid_db", 0.0, -12.0, 12.0), ("treble_db", 0.0, -12.0, 12.0), ("presence_db", 0.0, -12.0, 12.0), ("level_db", 0.0, -24.0, 12.0), ("mix", 1.0, 0.0, 1.0)),
    "cabinet": (("model", 0.0, 0.0, 3.0), ("level_db", 0.0, -24.0, 12.0), ("mix", 1.0, 0.0, 1.0)),
    "wah": (("position", 0.5, 0.0, 1.0), ("envelope", 0.0, 0.0, 1.0), ("q", 4.0, 1.0, 12.0), ("mix", 1.0, 0.0, 1.0)),
    "chorus": (("rate_hz", 0.8, 0.05, 8.0), ("depth", 0.5, 0.0, 1.0), ("width", 1.0, 0.0, 1.0), ("mix", 0.5, 0.0, 1.0)),
    "flanger": (("rate_hz", 0.25, 0.02, 5.0), ("depth", 0.7, 0.0, 1.0), ("width", 0.5, 0.0, 1.0), ("feedback", 0.5, 0.0, 0.95), ("mix", 0.5, 0.0, 1.0)),
    "phaser": (("rate_hz", 0.4, 0.02, 8.0), ("depth", 0.8, 0.0, 1.0), ("feedback", 0.4, 0.0, 0.9), ("mix", 0.5, 0.0, 1.0)),
    "tremolo": (("rate_hz", 5.0, 0.1, 20.0), ("depth", 0.6, 0.0, 1.0), ("pan", 0.0, 0.0, 1.0)),
    "pitch": (("semitones", -12.0, -24.0, 24.0), ("cents", 0.0, -100.0, 100.0), ("level_db", 0.0, -24.0, 12.0), ("mix", 0.5, 0.0, 1.0)),
    "delay": (("time_ms", 375.0, 1.0, 2000.0), ("feedback", 0.35, 0.0, 0.95), ("tone_hz", 6000.0, 500.0, 20000.0), ("ping_pong", 0.0, 0.0, 1.0), ("mix", 0.3, 0.0, 1.0)),
    "reverb": (("predelay_ms", 15.0, 0.0, 200.0), ("decay_s", 1.8, 0.1, 12.0), ("size", 0.6, 0.0, 1.0), ("damp_hz", 6000.0, 800.0, 20000.0), ("low_cut_hz", 120.0, 20.0, 800.0), ("width", 1.0, 0.0, 1.0), ("mix", 0.25, 0.0, 1.0)),
}
EFFECT_REGISTRY.update({f"builtin.{k}": EffectTypeInfo(f"builtin.{k}", f"effect.type.{k}", tuple(EffectParamDecl(*p) for p in v))
                        for k, v in _MIX_EFFECTS.items()})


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
