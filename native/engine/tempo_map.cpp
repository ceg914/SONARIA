#include "tempo_map.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <string>

namespace sonaria {

TempoMap::TempoMap(int ppq, double sampleRate) : ppq_(ppq), sampleRate_(sampleRate) {
    if (ppq <= 0) throw std::invalid_argument("ppq는 양수여야 합니다");
    if (!(sampleRate > 0.0) || !std::isfinite(sampleRate))
        throw std::invalid_argument("샘플레이트가 올바르지 않습니다");
    points_ = {TempoPoint{0, 120.0}};
    rebuild();
}

void TempoMap::setPoints(const std::vector<TempoPoint>& points) {
    if (points.empty()) throw std::invalid_argument("템포 지점이 비어 있습니다");
    if (points.front().tick != 0) throw std::invalid_argument("첫 템포 지점은 tick 0이어야 합니다");
    for (size_t i = 0; i < points.size(); ++i) {
        const auto& p = points[i];
        if (!std::isfinite(p.bpm) || p.bpm < 1.0 || p.bpm > 1000.0)
            throw std::invalid_argument("BPM 범위(1~1000)를 벗어났습니다: index " + std::to_string(i));
        if (i > 0 && p.tick <= points[i - 1].tick)
            throw std::invalid_argument("템포 지점 tick은 엄격히 증가해야 합니다: index " + std::to_string(i));
    }
    points_ = points;
    rebuild();
}

void TempoMap::rebuild() {
    segments_.clear();
    double start = 0.0;
    for (size_t i = 0; i < points_.size(); ++i) {
        Segment s;
        s.tick = points_[i].tick;
        s.bpm = points_[i].bpm;
        s.samplesPerTick = (60.0 * sampleRate_) / (s.bpm * static_cast<double>(ppq_));
        s.startSample = start;
        segments_.push_back(s);
        if (i + 1 < points_.size()) {
            start += static_cast<double>(points_[i + 1].tick - s.tick) * s.samplesPerTick;
        }
    }
}

double TempoMap::tickToSampleExact(int64_t tick) const {
    if (tick < 0) throw std::invalid_argument("음수 tick은 변환할 수 없습니다");
    auto it = std::upper_bound(segments_.begin(), segments_.end(), tick,
                               [](int64_t t, const Segment& s) { return t < s.tick; });
    const Segment& s = *(it - 1);
    return s.startSample + static_cast<double>(tick - s.tick) * s.samplesPerTick;
}

int64_t TempoMap::tickToSample(int64_t tick) const {
    return static_cast<int64_t>(std::floor(tickToSampleExact(tick) + 0.5));
}

double TempoMap::tickToSeconds(int64_t tick) const { return tickToSampleExact(tick) / sampleRate_; }

int64_t TempoMap::sampleToTick(int64_t sample) const {
    if (sample < 0) throw std::invalid_argument("음수 샘플 위치는 변환할 수 없습니다");
    return sampleToTickClamped(sample);
}

// STEP 2(TD-09): "tickToSample(t) <= sample인 가장 큰 t". 파이썬 시간 모델(sonaria.model.timebase)과 같은 정의다.
// 실수 나눗셈으로 후보를 구한 뒤 반올림한 tickToSample로 앞뒤를 맞춘다. 할당·예외 없음(오디오 스레드에서도 쓴다).
int64_t TempoMap::sampleToTickClamped(int64_t sample) const noexcept {
    if (sample <= 0) return 0;
    const double x = static_cast<double>(sample);
    auto it = std::upper_bound(segments_.begin(), segments_.end(), x,
                               [](double v, const Segment& s) { return v < s.startSample; });
    const Segment& s = *(it - 1);
    int64_t t = s.tick + static_cast<int64_t>(std::floor((x - s.startSample) / s.samplesPerTick));
    if (t < 0) t = 0;
    while (tickToSampleClamped(t + 1) <= sample) ++t;
    while (t > 0 && tickToSampleClamped(t) > sample) --t;
    return t;
}

int64_t TempoMap::tickToSampleClamped(int64_t tick) const noexcept {
    if (tick <= 0) return 0;
    auto it = std::upper_bound(segments_.begin(), segments_.end(), tick,
                               [](int64_t t, const Segment& s) { return t < s.tick; });
    const Segment& s = *(it - 1);
    return static_cast<int64_t>(std::floor(s.startSample + static_cast<double>(tick - s.tick) * s.samplesPerTick + 0.5));
}

} // namespace sonaria
