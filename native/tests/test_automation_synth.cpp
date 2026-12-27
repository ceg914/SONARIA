// STEP 5: 트랙 자동화, 자체 신시사이저, 컨트롤러 값 맞추기. 블록 크기와 스레드 수가 달라도 결과가 같은지 본다.
#include "engine.hpp"

#include <cmath>
#include <cstdio>
#include <thread>

using namespace sonaria;

static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); ++fails; } } while (0)

static std::vector<TickEvent> song(const std::vector<int>& tracks) {
    std::vector<TickEvent> ev;
    auto add = [&](int64_t tick, int tr, EventType ty, int d1, int d2, int bend = 0) {
        TickEvent e;
        e.tick = tick;
        e.track = tr;
        e.type = ty;
        e.data1 = static_cast<uint8_t>(d1);
        e.data2 = static_cast<uint8_t>(d2);
        e.bend = bend;
        ev.push_back(e);
    };
    for (int t : tracks)
        for (int b = 0; b < 8; ++b) {
            for (int k : {0, 4, 7}) {
                add(b * 480 + t * 3, t, EventType::NoteOn, 48 + t * 5 + k, 90);
                add(b * 480 + 400, t, EventType::NoteOff, 48 + t * 5 + k, 0);
            }
            add(b * 480 + 100, t, EventType::PitchBend, 0, 0, b * 900 - 3000);
            add(b * 480 + 50, t, EventType::Controller, 11, 60 + b * 8);
        }
    return ev;
}

static const char* kPatch = "osc1=2;osc2=3;osc2_cents=9;noise=0.1;cutoff=1200;resonance=0.6;lfo_rate=6;lfo_pitch=20;lfo_filter=1;lfo_amp=0.3";

static std::vector<float> render(int block, int threads, int64_t from, bool automation) {
    Engine e(48000.0, 4096, 960);
    std::vector<int> ids;
    for (int i = 0; i < 6; ++i) {
        BackendConfig c;
        c.kind = "synth";
        c.path = kPatch;
        ids.push_back(e.addTrack("s", c));
    }
    e.setEvents(song(ids));
    if (automation) {
        std::vector<Engine::AutomationSpec> a;
        for (int id : ids) {
            a.push_back({id, false, id % 2 == 0, {{0, -30.0f}, {1000, 0.0f}, {1900, -12.0f}, {3500, -3.0f}}});
            a.push_back({id, true, true, {{0, -1.0f}, {3840, 1.0f}}});
        }
        e.setAutomation(a);
    }
    e.setWorkerThreads(threads);
    e.seekTick(from);
    e.play();
    auto x = e.renderOffline(96000, block);
    CHECK(e.shutdown());
    return x;
}

int main() {
    for (bool autom : {false, true})
        for (int64_t from : {0, 1111}) {
            const auto a = render(480, 1, from, autom);
            double energy = 0;
            for (float v : a) energy += v * v;
            CHECK(energy > 1.0);
            for (int block : {64, 333, 1024})
                for (int th : {1, 4}) CHECK(render(block, th, from, autom) == a);
        }
    // 재생 중에 자동화와 이벤트를 계속 바꾼다(sanitizer용)
    Engine e(48000.0, 512, 960);
    BackendConfig c;
    c.kind = "synth";
    std::vector<int> ids;
    for (int i = 0; i < 4; ++i) ids.push_back(e.addTrack("s", c));
    e.setWorkerThreads(3);
    e.setEvents(song(ids));
    e.setLoopTicks(0, 1920, true);
    e.play();
    std::atomic<bool> stop{false};
    std::vector<float> l(512), r(512);
    e.attachDevice();
    std::thread audio([&] {
        while (!stop.load()) {
            e.process(l.data(), r.data(), 256);
            std::this_thread::sleep_for(std::chrono::microseconds(200));
        }
    });
    for (int i = 0; i < 200; ++i) {
        e.setAutomation({{ids[i % 4], i % 3 == 0, true, {{0, 0.0f}, {960, -0.5f}, {1900, i % 3 == 0 ? 1.0f : -20.0f}}}});
        if (i % 5 == 0) e.setEvents(song(ids));
        if (i % 7 == 0) e.setAutomation({});
        if (i % 11 == 0) e.seekTick(i * 7);
    }
    bool threw = false;
    try { e.setAutomation({{0, false, true, {{5, 0.0f}, {5, 1.0f}}}}); } catch (const std::invalid_argument&) { threw = true; }
    CHECK(threw);
    stop.store(true);
    audio.join();
    e.detachDevice();
    CHECK(e.stats().nonFiniteSamples == 0);
    CHECK(e.shutdown());
    std::printf(fails ? "실패 %d\n" : "통과\n", fails);
    return fails ? 1 : 0;
}
