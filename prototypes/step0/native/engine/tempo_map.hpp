// STEP 0 PoC: 정수 tick(PPQ) → 템포 맵 → 샘플 위치 변환.
// 제품 코드가 아니다. 계단식 템포 변화만 지원하며 선형 램프는 STEP 1에서 결정한다.
#pragma once

#include <cstdint>
#include <vector>

namespace sonaria {

struct TempoPoint {
    int64_t tick = 0;   // 이 tick부터 적용
    double bpm = 120.0; // 4분음표 기준 BPM
};

class TempoMap {
public:
    TempoMap(int ppq = 960, double sampleRate = 48000.0);

    // 첫 지점은 tick 0이어야 하며 tick은 엄격히 증가해야 한다. 위반 시 std::invalid_argument.
    void setPoints(const std::vector<TempoPoint>& points);
    const std::vector<TempoPoint>& points() const { return points_; }

    int ppq() const { return ppq_; }
    double sampleRate() const { return sampleRate_; }

    // 반올림한 샘플 위치(가장 가까운 정수, .5는 위로).
    int64_t tickToSample(int64_t tick) const;
    // 반올림 전 실수 위치. 시험에서 오차 분석용.
    double tickToSampleExact(int64_t tick) const;
    double tickToSeconds(int64_t tick) const;
    // 역변환: 해당 샘플 위치 이하의 가장 큰 tick.
    int64_t sampleToTick(int64_t sample) const;

private:
    struct Segment {
        int64_t tick;
        double bpm;
        double startSample; // 누적 정확값
        double samplesPerTick;
    };
    void rebuild();

    int ppq_;
    double sampleRate_;
    std::vector<TempoPoint> points_;
    std::vector<Segment> segments_;
};

} // namespace sonaria
