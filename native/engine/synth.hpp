// 자체 감산 신시사이저(STEP 5 5-08). 설정은 BackendConfig.path의 "이름=값;이름=값" 문자열로 받는다.
#pragma once

#include "backend.hpp"

namespace sonaria {
std::unique_ptr<InstrumentBackend> createSynthBackend(const BackendConfig& cfg);
} // namespace sonaria
