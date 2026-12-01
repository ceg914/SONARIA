// tick → sample 변환 시험(CTest). 실패 시 0이 아닌 종료 코드.
#include "tempo_map.hpp"

#include <cmath>
#include <cstdio>
#include <stdexcept>

static int failures = 0;
#define CHECK(cond)                                                              \
    do {                                                                         \
        if (!(cond)) {                                                           \
            std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond);          \
            ++failures;                                                          \
        }                                                                        \
    } while (0)

int main() {
    using sonaria::TempoMap;
    TempoMap m(960, 48000.0);
    // 120 BPM 한 박 = 24,000 샘플 (STEP_0_SPEC 4.3 예시)
    CHECK(m.tickToSample(960) == 24000);
    CHECK(m.tickToSample(0) == 0);
    CHECK(m.tickToSample(960 * 4 * 100) == 24000 * 4 * 100);
    // 셋잇단 8분음표: 960/3 = 320 tick = 8000 샘플
    CHECK(m.tickToSample(320) == 8000);
    // 1 tick = 25 샘플(120 BPM, 960 PPQ, 48 kHz)
    CHECK(m.tickToSample(1) == 25);

    // 템포 변화: 0~3840 tick 120 BPM, 이후 90 BPM
    m.setPoints({{0, 120.0}, {3840, 90.0}});
    CHECK(m.tickToSample(3840) == 96000);
    // 90 BPM 한 박 = 32,000 샘플
    CHECK(m.tickToSample(3840 + 960) == 96000 + 32000);
    CHECK(m.sampleToTick(96000 + 32000) == 3840 + 960);

    // 정수로 나누어떨어지지 않는 템포: 137 BPM 한 박 = 21021.897... 샘플
    m.setPoints({{0, 137.0}});
    const double exact = m.tickToSampleExact(960);
    CHECK(std::fabs(exact - 48000.0 * 60.0 / 137.0) < 1e-9);
    CHECK(m.tickToSample(960) == 21022);
    // 긴 곡(1시간 분량)에서도 누적 오차가 0.5샘플 미만
    const int64_t ticks = static_cast<int64_t>(137.0 * 60.0) * 960; // 60분
    const double want = static_cast<double>(ticks) * 48000.0 * 60.0 / (137.0 * 960.0);
    CHECK(std::fabs(m.tickToSampleExact(ticks) - want) < 0.5);

    // 잘못된 입력
    bool threw = false;
    try { m.setPoints({{10, 120.0}}); } catch (const std::invalid_argument&) { threw = true; }
    CHECK(threw);
    threw = false;
    try { m.setPoints({{0, 120.0}, {0, 90.0}}); } catch (const std::invalid_argument&) { threw = true; }
    CHECK(threw);
    threw = false;
    try { m.setPoints({{0, NAN}}); } catch (const std::invalid_argument&) { threw = true; }
    CHECK(threw);
    threw = false;
    try { (void)m.tickToSample(-1); } catch (const std::invalid_argument&) { threw = true; }
    CHECK(threw);

    std::printf("test_tempo_map: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
