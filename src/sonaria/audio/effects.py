"""오디오 계층에서 쓰는 이펙터 타입 레지스트리. 실제 정의는 model.effects_registry에 있다(모델이 가장
아래 계층이라 model은 audio를 모르지만, model.document의 교차 검증도 같은 레지스트리를 써야 해서 거기
두었다). 이 모듈은 기존 `from ..audio.effects import ...` 호출부가 그대로 동작하도록 다시 내보낸다."""
from __future__ import annotations

from ..model.effects_registry import (EFFECT_REGISTRY, MAX_CHAIN_EFFECTS, EffectParamDecl, EffectTypeInfo,
                                      clamp_range, default_params, param_decl)

__all__ = ["EFFECT_REGISTRY", "MAX_CHAIN_EFFECTS", "EffectParamDecl", "EffectTypeInfo", "clamp_range",
          "default_params", "param_decl"]
