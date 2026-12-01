// 발음 지연 보정(ILC) 회귀 시험. 지연을 흉내 내는 testpulse에 같은 보정 표를 주면
// 임펄스(=들리는 시점)가 원래 음표 위치와 샘플 단위로 같아야 한다.
#include "engine.hpp"

#include <algorithm>
#include <cstdio>
#include <string>
#include <vector>

static int failures = 0;
#define CHECK(cond)                                                              \
    do {                                                                         \
        if (!(cond)) {                                                           \
            std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond);          \
            ++failures;                                                          \
        }                                                                        \
    } while (0)

using namespace sonaria;

static const char* kSim = "latency=600;per_key=3;per_vel=2"; // 600 + 3*(key-60) + 2*(127-vel) 샘플
static int simLatency(int key, int vel) { return 600 + 3 * (key - 60) + 2 * (127 - vel); }

// 보정 표: velocity 대역마다 대역의 대표 velocity로 계산(시뮬레이터와 같은 값이 되도록 대표값 = 대역 안 모든 값이 같은 경우만 사용)
static std::vector<int32_t> tableFor(int perVelBandVelocity[kVelBands]) {
    std::vector<int32_t> t(128 * kVelBands);
    for (int k = 0; k < 128; ++k)
        for (int b = 0; b < kVelBands; ++b) t[k * kVelBands + b] = std::max(0, simLatency(k, perVelBandVelocity[b]));
    return t;
}

static std::vector<int64_t> pulses(const std::vector<float>& x) {
    std::vector<int64_t> v;
    for (size_t i = 0; i < x.size() / 2; ++i)
        if (x[i * 2] > 0.0f) v.push_back(static_cast<int64_t>(i));
    return v;
}

int main() {
    // 대역 대표 velocity: 시험 음표는 아래 값만 쓴다
    int bandVel[kVelBands] = {16, 32, 48, 64, 80, 96, 112, 127};
    const auto table = tableFor(bandVel);

    // 1) 곡 시작(tick 0) 포함, 여러 블록 크기에서 보정 후 임펄스 = 명목 위치
    for (int block : {64, 256, 333, 1024}) {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        c.path = kSim;
        const int t = e.addTrack("sim", c);
        std::vector<TickEvent> ev;
        std::vector<int64_t> want;
        const int keys[] = {48, 60, 72, 84};
        for (int i = 0; i < 24; ++i) {
            const int64_t tick = i * 160 + (i % 5);
            const uint8_t key = static_cast<uint8_t>(keys[i % 4]);
            const uint8_t vel = static_cast<uint8_t>(bandVel[i % kVelBands]);
            ev.push_back({tick, t, EventType::NoteOn, 0, key, vel, 0});
            ev.push_back({tick + 120, t, EventType::NoteOff, 0, key, 0, 0});
        }
        e.setEvents(ev);
        for (int i = 0; i < 24; ++i) want.push_back(e.tempoMap().tickToSample(i * 160 + (i % 5)));
        // 보정 없음: 지연만큼 늦게 들림
        auto raw = pulses(e.renderFrom(0, 48000 * 3, block));
        CHECK(raw.size() == want.size());
        bool allLate = raw.size() == want.size();
        for (size_t i = 0; allLate && i < raw.size(); ++i)
            allLate = raw[i] == want[i] + simLatency(keys[i % 4], bandVel[i % kVelBands]);
        CHECK(allLate);
        e.stop();
        e.renderOffline(4096, 512);
        // 보정 켜기: 원본 이벤트는 그대로
        e.setTrackCompensation(t, table, true, -1);
        int expectMax = 0;
        for (int i = 0; i < 24; ++i) expectMax = std::max(expectMax, simLatency(keys[i % 4], bandVel[i % kVelBands]));
        CHECK(e.prerollSamples() == expectMax);
        const auto orig = e.events();
        CHECK(orig.size() == ev.size());
        bool same = orig.size() == ev.size();
        for (size_t i = 0; same && i < ev.size(); ++i)
            same = orig[i].tick == ev[i].tick && orig[i].data1 == ev[i].data1 && orig[i].data2 == ev[i].data2;
        CHECK(same);
        auto got = pulses(e.renderFrom(0, 48000 * 3, block));
        CHECK(got == want);
        if (got != want) std::printf("  block=%d got=%zu want=%zu first=%lld/%lld\n", block, got.size(), want.size(),
                                     got.empty() ? -1LL : (long long)got[0], (long long)want[0]);
        CHECK(e.stats().lateDispatches == 0);
        e.stop();
        e.renderOffline(48000, 512);
        CHECK(e.tracks()[0].activeVoices == 0);
    }

    // 2) 루프: [0, 1920 tick) 반복. 루프 시작의 음표가 다음 바퀴에서도 정확히 경계 위치에서 들려야 한다
    {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        c.path = kSim;
        const int t = e.addTrack("sim", c);
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 127, 0}, {960, t, EventType::NoteOn, 0, 72, 64, 0},
                     {1000, t, EventType::NoteOff, 0, 60, 0, 0}, {2500, t, EventType::NoteOff, 0, 72, 0, 0}});
        e.setTrackCompensation(t, table, true, -1);
        e.setLoopTicks(0, 1920, true);
        auto got = pulses(e.renderFrom(0, 48000 * 3, 500));
        std::vector<int64_t> want{0, 24000, 48000, 72000, 96000, 120000};
        CHECK(got == want);
        CHECK(e.stats().releasesSent > 0); // 루프 끝을 넘는 72번 음 해제
        e.stop();
        e.renderOffline(4800, 500);
        CHECK(e.tracks()[0].activeVoices == 0);
    }

    // 3) 재생 중 탐색: 탐색 후 pre-roll 다음부터 곡 위치가 이어지고 임펄스가 명목 위치와 맞아야 한다
    {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        c.path = kSim;
        const int t = e.addTrack("sim", c);
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 127, 0}, {480, t, EventType::NoteOff, 0, 60, 0, 0},
                     {3840, t, EventType::NoteOn, 0, 67, 96, 0}, {4320, t, EventType::NoteOff, 0, 67, 0, 0},
                     {3840 + 960, t, EventType::NoteOn, 0, 72, 48, 0}, {3840 + 1440, t, EventType::NoteOff, 0, 72, 0, 0}});
        e.setTrackCompensation(t, table, true, -1);
        const int64_t pre = e.prerollSamples();
        e.renderFrom(0, 12000, 256);
        e.seekTick(3840);
        auto x = pulses(e.renderOffline(pre + 48000, 256));
        std::vector<int64_t> want{pre, pre + 24000};
        CHECK(x == want);
    }

    // 4) 정지: 아직 디스패치하지 않은 음표는 소리 나지 않고, 정지 후 보유 음표 0
    {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        c.path = "latency=24000"; // 0.5초 지연
        const int t = e.addTrack("sim", c);
        std::vector<int32_t> flat(128 * kVelBands, 24000);
        e.setEvents({{3840, t, EventType::NoteOn, 0, 60, 100, 0}, {4800, t, EventType::NoteOff, 0, 60, 0, 0}});
        e.setTrackCompensation(t, flat, true, 0);
        // 곡 2.0초 음표의 디스패치는 1.5초. 1.4초에 정지하면 소리가 없어야 한다
        auto a = e.renderFrom(0, 67200, 256); // 1.4초
        e.stop();
        auto b = e.renderOffline(48000 * 2, 256);
        CHECK(pulses(a).empty() && pulses(b).empty());
        CHECK(e.tracks()[0].activeVoices == 0);
        CHECK(e.positionSamples() == 67200);
    }

    // 5) 실시간 연주는 보정하지 않는다(지연만큼 늦게 들림)
    {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        c.path = "latency=1000";
        const int t = e.addTrack("sim", c);
        std::vector<int32_t> flat(128 * kVelBands, 1000);
        e.setTrackCompensation(t, flat, true, 0);
        e.liveNote(t, 60, 100, true);
        auto x = pulses(e.renderOffline(4800, 256));
        CHECK(x == std::vector<int64_t>{1000});
        e.liveNote(t, 60, 0, false);
        e.renderOffline(256, 256);
        CHECK(e.tracks()[0].activeVoices == 0);
    }

    // 6) 같은 음 연속(끝=시작)인데 velocity 대역이 달라 보정량이 다를 때: 재발음 없이 순서 유지
    {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        c.path = kSim;
        const int t = e.addTrack("sim", c);
        e.setEvents({{0, t, EventType::NoteOn, 0, 64, 127, 0}, {960, t, EventType::NoteOff, 0, 64, 0, 0},
                     {960, t, EventType::NoteOn, 0, 64, 16, 0}, {1920, t, EventType::NoteOff, 0, 64, 0, 0}});
        e.setTrackCompensation(t, table, true, -1);
        auto x = pulses(e.renderFrom(0, 72000, 128));
        CHECK(x == (std::vector<int64_t>{0, 24000}));
        CHECK(e.stats().retriggers == 0);
        CHECK(e.tracks()[0].activeVoices == 0);
    }

    // 7) 병렬 처리(4스레드) 출력 = 단일 스레드 출력(비트 동일)
    {
        auto run = [&](int threads) {
            Engine e(48000.0, 4096, 960);
            if (threads > 1) e.setWorkerThreads(threads);
            std::vector<TickEvent> ev;
            for (int k = 0; k < 12; ++k) {
                BackendConfig c;
                c.kind = "testpulse";
                c.path = "latency=" + std::to_string(37 * k);
                const int t = e.addTrack("p" + std::to_string(k), c);
                e.setTrackGainDb(t, -1.0f * k);
                for (int i = 0; i < 20; ++i) {
                    ev.push_back({i * 240 + k, t, EventType::NoteOn, 0, static_cast<uint8_t>(40 + k), 100, 0});
                    ev.push_back({i * 240 + k + 100, t, EventType::NoteOff, 0, static_cast<uint8_t>(40 + k), 0, 0});
                }
            }
            e.setEvents(ev);
            return e.renderFrom(0, 48000 * 3, 256);
        };
        const auto a = run(1);
        const auto b = run(4);
        CHECK(a == b);
        CHECK(!pulses(a).empty());
    }

    std::printf("test_compensation: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
