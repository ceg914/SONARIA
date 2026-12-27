"""자체 감산 신시사이저의 음색 값(STEP 5 5-08). 범위는 엔진(native/engine/synth.cpp)과 같다."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


def _f(default: float, lo: float, hi: float):
    return Field(default=default, ge=lo, le=hi)


class SynthPatch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    osc1: int = Field(default=2, ge=0, le=3)          # 0 사인, 1 삼각, 2 톱니, 3 사각
    osc2: int = Field(default=2, ge=0, le=3)
    osc2_semi: float = _f(0, -36, 36)
    osc2_cents: float = _f(7, -100, 100)
    mix: float = _f(0.5, 0, 1)
    noise: float = _f(0, 0, 1)
    width: float = _f(0.5, 0.05, 0.95)
    attack: float = _f(5, 0.5, 10000)                 # 시간은 모두 ms
    decay: float = _f(200, 1, 20000)
    sustain: float = _f(0.7, 0, 1)
    release: float = _f(200, 2, 20000)
    filter: int = Field(default=0, ge=0, le=2)        # 0 저역, 1 대역, 2 고역 통과
    cutoff: float = _f(4000, 20, 20000)
    resonance: float = _f(0.1, 0, 1)
    key_track: float = _f(0.5, 0, 1)
    env_amount: float = _f(1, -6, 6)                  # 필터 포락선이 여는 폭(옥타브)
    env_attack: float = _f(5, 0.5, 10000)
    env_decay: float = _f(300, 1, 20000)
    env_sustain: float = _f(0.3, 0, 1)
    env_release: float = _f(200, 2, 20000)
    lfo_rate: float = _f(5, 0.01, 40)
    lfo_pitch: float = _f(0, 0, 1200)                 # 센트
    lfo_filter: float = _f(0, 0, 6)                   # 옥타브
    lfo_amp: float = _f(0, 0, 1)
    level: float = _f(-9, -60, 12)                    # dB

    def spec(self) -> str:
        return ";".join(f"{k}={float(v):.9g}" for k, v in self.model_dump().items())


def bounds(name: str) -> tuple[float, float]:
    m = SynthPatch.model_fields[name].metadata
    return next(x.ge for x in m if hasattr(x, "ge")), next(x.le for x in m if hasattr(x, "le"))


PRESETS: dict[str, SynthPatch] = {
    "init": SynthPatch(),
    "lead": SynthPatch(osc1=2, osc2=3, osc2_cents=9, cutoff=2500, resonance=0.35, env_amount=1.5, env_decay=400, lfo_pitch=8, release=150),
    "pad": SynthPatch(osc2_cents=12, attack=600, decay=2000, sustain=0.8, release=1500, cutoff=1200, env_amount=0.8, env_attack=900, env_decay=2500,
                      env_sustain=0.6, env_release=1500, lfo_rate=0.4, lfo_filter=0.4, level=-13),
    "bass": SynthPatch(osc1=2, osc2=3, osc2_semi=-12, osc2_cents=0, mix=0.55, cutoff=350, resonance=0.3, key_track=0.3, env_amount=2.5, env_decay=220,
                       env_sustain=0.1, decay=500, sustain=0.6, release=90, level=-6),
    "pluck": SynthPatch(osc1=2, osc2=1, osc2_semi=12, osc2_cents=0, mix=0.35, decay=450, sustain=0, release=250, cutoff=900, resonance=0.25, env_amount=3,
                        env_decay=180, env_sustain=0),
    "bell": SynthPatch(osc1=0, osc2=0, osc2_semi=31, osc2_cents=2, mix=0.25, attack=1, decay=2500, sustain=0, release=1800, cutoff=12000, env_amount=0),
    "organ": SynthPatch(osc1=0, osc2=0, osc2_semi=12, osc2_cents=0, mix=0.4, attack=3, sustain=1, release=40, cutoff=9000, env_amount=0, lfo_rate=6, lfo_amp=0.15),
    "strings": SynthPatch(osc2_cents=-14, attack=180, decay=1500, sustain=0.85, release=450, cutoff=2200, env_amount=0.6, env_attack=250, env_sustain=0.7,
                          lfo_rate=5.2, lfo_pitch=6, level=-12),
    "wind": SynthPatch(osc1=0, osc2=0, mix=0, noise=0.8, filter=1, cutoff=700, resonance=0.7, key_track=1, attack=400, release=800, env_amount=0, lfo_rate=0.3, lfo_filter=0.8),
}
