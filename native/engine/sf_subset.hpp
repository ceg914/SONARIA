// 사운드폰트에서 프리셋 하나만 읽기. FluidSynth는 신스마다 모든 프리셋과 존 구조를 만든다(GM 사운드폰트는 트랙당 약 9 MB).
// 파일 끝의 목차(pdta)를 쓰는 프리셋의 것으로 바꾼 가상 파일을 읽게 한다. 샘플(sdta)은 위치까지 원본 그대로라서
// FluidSynth의 샘플 캐시(파일명과 샘플 위치가 키)로 트랙끼리 계속 공유된다.
#pragma once

#include <cstdint>
#include <string>
#include <utility>
#include <vector>

namespace sonaria {

struct SfSubset {
    std::string path;                                   // UTF-8 원본 경로
    std::vector<std::pair<int, std::string>> presets;   // 원본의 전체 목록: (bank*128+program, 이름)
    std::vector<uint8_t> tail;                          // 새 pdta LIST 청크. 비어 있으면 원본을 그대로 읽어야 한다
    bool unsafe = false;                                // 원본에 범위를 벗어난 모듈레이터가 있다. 원본을 그대로 읽히면 안 된다
    int64_t tailPos = 0;                                // 원본에서 pdta가 시작하는 위치

    int64_t size() const { return tailPos + static_cast<int64_t>(tail.size()); }
};

// 구조가 예상과 다르거나 프리셋이 없으면 tail이 비어 있다. 이때 부르는 쪽은 원본을 읽는다(오류 처리는 FluidSynth의 것을 따른다).
SfSubset makeSfSubset(const std::string& path, int bank, int program);

} // namespace sonaria
