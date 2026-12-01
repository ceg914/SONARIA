// testpulse 백엔드로 스케줄러 정확도를 시험한다(음원 attack 영향 없음).
#include "engine.hpp"

#include <cmath>
#include <cstdio>
#include <stdexcept>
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

static std::vector<int64_t> pulses(const std::vector<float>& x) {
    std::vector<int64_t> v;
    for (size_t i = 0; i < x.size() / 2; ++i)
        if (x[i * 2] > 0.0f) v.push_back(static_cast<int64_t>(i));
    return v;
}

int main() {
    // 1) 여러 블록 크기에서 펄스 위치가 tick→sample 변환값과 정확히 일치
    for (int block : {64, 128, 256, 333, 512, 1024, 2048}) {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        int t = e.addTrack("pulse", c);
        std::vector<TickEvent> ev;
        std::vector<int64_t> want;
        for (int i = 0; i < 40; ++i) {
            const int64_t tick = i * 240 + (i % 7); // 블록 경계와 어긋나는 위치 포함
            ev.push_back({tick, t, EventType::NoteOn, 0, 60, 100, 0});
            ev.push_back({tick + 100, t, EventType::NoteOff, 0, 60, 0, 0});
            want.push_back(e.tempoMap().tickToSample(tick));
        }
        e.setTempoMap({{0, 120.0}, {4800, 75.0}}); // 중간 템포 변화
        e.setEvents(ev);
        want.clear();
        for (int i = 0; i < 40; ++i) want.push_back(e.tempoMap().tickToSample(i * 240 + (i % 7)));
        e.play();
        auto out = e.renderOffline(want.back() + 1000, block);
        auto got = pulses(out);
        CHECK(got == want);
        if (got != want) std::printf("  block=%d got=%zu want=%zu\n", block, got.size(), want.size());
    }

    // 2) 루프: [0, 1920) tick을 3회 반복하면 펄스 간격이 정확히 루프 길이
    {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        int t = e.addTrack("pulse", c);
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 100, 0}, {960, t, EventType::NoteOn, 0, 62, 100, 0},
                     {1919, t, EventType::NoteOff, 0, 60, 0, 0}});
        e.setLoopTicks(0, 1920, true);
        e.play();
        auto out = e.renderOffline(48000 * 3, 500);
        auto got = pulses(out);
        // 루프 길이 = 48000 샘플(2박), 펄스 = 0, 24000, 48000, 72000, 96000, 120000
        std::vector<int64_t> want{0, 24000, 48000, 72000, 96000, 120000};
        CHECK(got == want);
        CHECK(e.stats().releasesSent > 0); // 루프 경계에서 62번 음 해제
    }

    // 3) 정지 후 보유 음표 0 (testpulse가 보유 수를 센다)
    {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        int t = e.addTrack("pulse", c);
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 100, 0}, {0, t, EventType::NoteOn, 0, 64, 100, 0},
                     {0, t, EventType::Controller, 0, 64, 127, 0}});
        e.play();
        e.renderOffline(4800, 256);
        CHECK(e.tracks()[0].activeVoices == 2);
        e.stop();
        e.renderOffline(256, 256);
        CHECK(e.tracks()[0].activeVoices == 0);
    }

    // 4) 같은 음높이 겹침: 재발음 1회, 마지막 note off 후 보유 0
    {
        Engine e(48000.0, 4096, 960);
        BackendConfig c;
        c.kind = "testpulse";
        int t = e.addTrack("pulse", c);
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 100, 0}, {480, t, EventType::NoteOn, 0, 60, 90, 0},
                     {960, t, EventType::NoteOff, 0, 60, 0, 0}, {1440, t, EventType::NoteOff, 0, 60, 0, 0},
                     // 연속 음: 끝 = 다음 시작(같은 샘플에서 off가 on보다 먼저)
                     {1920, t, EventType::NoteOn, 0, 62, 100, 0}, {2400, t, EventType::NoteOff, 0, 62, 0, 0},
                     {2400, t, EventType::NoteOn, 0, 62, 100, 0}, {2880, t, EventType::NoteOff, 0, 62, 0, 0}});
        e.play();
        e.renderOffline(48000 * 2, 128);
        CHECK(e.stats().retriggers == 1);
        CHECK(e.tracks()[0].activeVoices == 0);
    }

    // 5) 잘못된 입력은 예외, 엔진 상태는 유지
    {
        Engine e(48000.0, 4096, 960);
        bool threw = false;
        BackendConfig c;
        c.kind = "fluidsynth";
        c.path = "/없는/경로.sf2";
        try { e.addTrack("x", c); } catch (const std::exception&) { threw = true; }
        CHECK(threw);
        threw = false;
        try { e.setEvents({{-5, 0, EventType::NoteOn, 0, 60, 100, 0}}); } catch (const std::invalid_argument&) { threw = true; }
        CHECK(threw);
        threw = false;
        try { e.setTrackGainDb(3, 0.0f); } catch (const std::out_of_range&) { threw = true; }
        CHECK(threw);
        CHECK(e.tracks().empty());
    }

    std::printf("test_engine_core: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
