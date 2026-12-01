// 정수 tick(PPQ) → 템포 맵 → 샘플 위치 변환. 계단식 템포 변화만 지원한다(선형 변화는 TD-13, STEP 4).
#pragma once

#include <cstdint>
#include <vector>

namespace sonaria {

struct TempoPoint {
    int64_t tick = 0;   // 이 tick부터 적용
    double bpm = 120.0; // 4분음표 기준 BPM
    bool operator==(const TempoPoint& o) const { return tick == o.tick && bpm == o.bpm; }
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
    // 역변환: tickToSample(t) <= sample인 가장 큰 tick(STEP 2, TD-09). 음수 샘플은 예외.
    int64_t sampleToTick(int64_t sample) const;
    // 예외 없는 판(음수는 0으로). 오디오 스레드에서 템포 맵이 바뀔 때 위치를 옮기는 데 쓴다.
    int64_t sampleToTickClamped(int64_t sample) const noexcept;
    int64_t tickToSampleClamped(int64_t tick) const noexcept;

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
