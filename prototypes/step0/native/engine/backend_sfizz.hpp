// sfizz 백엔드 팩토리. 이 헤더와 backend.hpp는 C++17에서도 컴파일되어야 한다(sfizz 대상은 C++17로 격리).
#pragma once

#include "backend.hpp"

#include <memory>

namespace sonaria {
std::unique_ptr<InstrumentBackend> createSfizzBackend(const BackendConfig& cfg);
}
