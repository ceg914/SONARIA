// 엔진과 이펙터가 같이 쓰는 아주 작은 DSP 수치 유틸리티. 상태 없는 inline 함수만 둔다(링크 대상 없음).
// dbToLin은 트랙·마스터 게인과 이펙터(Gain/Trim, Soft Clip)가 전부 이 하나의 정의를 쓴다
// (STEP_2_TEST_PLAN 12.1: "같은 함수"). -144 dB 이하는 0으로 바닥을 둔다.
#pragma once

#include <cmath>

namespace sonaria {

inline float dbToLin(float db) noexcept { return db <= -144.0f ? 0.0f : std::pow(10.0f, db / 20.0f); }
inline float linToDb(float lin) noexcept { return lin <= 0.0f ? -144.0f : 20.0f * std::log10(lin); }

} // namespace sonaria
