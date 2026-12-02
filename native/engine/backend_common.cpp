// 백엔드 공용 도우미. C++17/C++20 대상 모두에서 쓰므로 C++17 기능만 사용한다.
#include "backend.hpp"

#include <filesystem>
#include <stdexcept>
#include <system_error>

namespace sonaria {

void requireFile(const std::string& path) {
    std::error_code ec;
    // UTF-8 경로를 그대로 쓴다(Windows에서도 한글 경로가 깨지지 않도록 u8 경로로 해석)
    const std::filesystem::path p = std::filesystem::u8path(path);
    if (path.empty() || !std::filesystem::is_regular_file(p, ec))
        throw std::invalid_argument("음원 파일을 찾을 수 없습니다: " + path);
}

void finalizeBackendInfo(BackendInfo& i) {
    i.features["drum_key_labels"] = i.keyLabels.empty() ? "no" : "yes";
}

} // namespace sonaria
