// ENGINE-S1.1(TD-81): 렌더링 등 진행 중인 호출과 엔진 종료의 순서 시험. 바인딩이 쓰는 EngineHandle을 그대로 시험한다.
//   test_engine_concurrency                 전체(짧은 횟수)
//   test_engine_concurrency <이름> [N]      하나만
// 순서는 렌더 위치(positionSamples)와 장벽으로 정한다. 렌더를 붙잡을 때는 testpulse의 render_delay_us를 쓴다.
#include <algorithm>
#include <atomic>
#include <barrier>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#include "engine_handle.hpp"

using namespace sonaria;
using Clock = std::chrono::steady_clock;

namespace {
int failures = 0;
#define CHECK(cond)                                                     \
    do {                                                                \
        if (!(cond)) {                                                  \
            std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); \
            std::fflush(stdout);                                        \
            ++failures;                                                 \
        }                                                               \
    } while (0)

double since(Clock::time_point t) { return std::chrono::duration<double>(Clock::now() - t).count(); }

enum Outcome { kDone = 0, kStopped = 1, kRefused = 2, kOther = 3 };
struct Tally {
    int n[4] = {0, 0, 0, 0};
    void print(const char* name) const {
        std::printf("%s: 완료 %d, 종료로 중단 %d, 거절 %d, 기타 %d\n", name, n[0], n[1], n[2], n[3]);
    }
};

std::unique_ptr<EngineHandle> make(int threads, const std::string& spec = "", int tracks = 2) {
    auto h = std::make_unique<EngineHandle>(48000.0, 256, 960);
    std::vector<TickEvent> ev;
    for (int i = 0; i < tracks; ++i) {
        BackendConfig c;
        c.kind = "testpulse";
        c.path = spec;
        const int id = h->e()->addTrack("t", c);
        TickEvent on;
        on.tick = 0;
        on.track = id;
        on.type = EventType::NoteOn;
        on.data1 = 60;
        on.data2 = 100;
        ev.push_back(on);
    }
    h->e()->setEvents(ev);
    if (threads > 1) h->e()->setWorkerThreads(threads);
    h->e()->play();
    return h;
}

// 렌더 하나의 결과. 끝까지 하지 않았으면 예외여야 한다(짧은 결과를 성공으로 주면 안 된다).
Outcome renderOnce(EngineHandle& h, int64_t frames, int block) {
    try {
        std::vector<float> out(static_cast<size_t>(frames) * 2);
        h.e()->renderChunk(out.data(), frames, block, {}, nullptr);
        return kDone;
    } catch (const std::runtime_error& ex) {
        return std::string(ex.what()).find("렌더를 멈췄습니다") != std::string::npos ? kStopped : kRefused;
    } catch (...) {
        return kOther;
    }
}

// A, B: 블록을 처리하는 중에 종료. 위치가 0을 넘은 뒤 종료하고, 블록마다 0.2 ms를 쉬어 남은 렌더가 3초 넘게 걸린다.
void midRender(int n) {
    Tally t;
    double worst = 0;
    for (int i = 0; i < n; ++i) {
        auto h = make(i % 2 ? 4 : 1, "render_delay_us=200;delay_count=100000000", 1);
        Engine* raw = &*h->e();
        std::atomic<int> got{-1};
        std::thread r([&] { got = renderOnce(*h, 48000 * 20, 64); });
        while (raw->positionSamples() <= 0) std::this_thread::yield();
        const auto t0 = Clock::now();
        CHECK(h->shutdown(20000));
        worst = std::max(worst, since(t0));
        r.join();
        ++t.n[got.load()];
        CHECK(got.load() == kStopped);
        CHECK(!h->alive());
    }
    t.print("mid_render");
    std::printf("mid_render: 종료 최대 %.1f ms\n", worst * 1000);
}

// A, C, D, J: 짧은 렌더와 종료를 장벽에서 함께 출발시킨다. 끝까지 했거나, 멈췄거나, 거절됐거나 셋 중 하나다.
void startStop(int n) {
    Tally t;
    std::atomic<int> spin{0};
    for (int i = 0; i < n; ++i) {
        auto h = make(i % 4 == 0 ? 2 : 1, "", 1);
        std::barrier<> go(2);
        Outcome got = kOther;
        std::thread r([&] {
            go.arrive_and_wait();
            got = renderOnce(*h, 64 * (1 + i % 32), 64);
        });
        go.arrive_and_wait();
        for (int k = 0; k < (i * 37) % 4000; ++k) spin.fetch_add(1, std::memory_order_relaxed); // 종료 시점을 조금씩 옮긴다
        CHECK(h->shutdown(20000));
        r.join();
        ++t.n[got];
        CHECK(got != kOther);
    }
    t.print("start_stop");
}

// C, D: 마지막 블록에 들어갔거나 막 끝난 렌더. 위치로 확인한 뒤 종료한다.
void lastBlock(int n) {
    Tally t;
    for (int i = 0; i < n; ++i) {
        auto h = make(2);
        Engine* raw = &*h->e();
        Outcome got = kOther;
        std::thread r([&] { got = renderOnce(*h, 64 * 100, 64); });
        while (raw->positionSamples() < 64 * (i % 2 ? 100 : 99)) std::this_thread::yield();
        CHECK(h->shutdown(20000));
        r.join();
        ++t.n[got];
        CHECK(got == kDone || (i % 2 == 0 && got == kStopped));
    }
    t.print("last_block");
}

// G: 종료 네 개가 함께 온다. 모두 true이고 해제는 한 번이다.
void doubleShutdown(int n) {
    for (int i = 0; i < n; ++i) {
        auto h = make(4);
        std::barrier<> go(4);
        std::atomic<int> ok{0};
        std::vector<std::thread> ts;
        for (int k = 0; k < 4; ++k)
            ts.emplace_back([&] {
                go.arrive_and_wait();
                ok += h->shutdown(20000);
            });
        for (auto& x : ts) x.join();
        CHECK(ok.load() == 4);
        CHECK(h->shutdown(0));
    }
}

// J: 종료한 뒤의 호출은 예외로 거절한다.
void afterShutdown() {
    auto h = make(2);
    CHECK(renderOnce(*h, 256, 64) == kDone);
    CHECK(h->shutdown(5000));
    CHECK(renderOnce(*h, 256, 64) == kRefused);
    bool threw = false;
    try {
        h->o()->close();
    } catch (const std::runtime_error&) {
        threw = true;
    }
    CHECK(threw);
}

// K: 백엔드가 블록 하나를 1초 동안 붙잡는다. 짧은 제한 시간의 종료는 false이고, 다시 부르면 실제로 끝낸 뒤 true다.
// 첫 false 뒤에 바로 true가 나오면 틀린 성공 보고다. 종료 요청이 느린 블록에 들어가기 전에 오면 렌더가 그 앞에서 멈춰
// 첫 종료가 true다. 이것도 맞는 결과라 나누어 세고, 느린 블록에 걸린 경우가 나올 때까지 새 엔진으로 되풀이한다.
void slowBackend() {
    int before = 0, inside = 0;
    for (int i = 0; i < 50 && inside == 0; ++i) {
        auto h = make(1, "render_delay_us=1000000;delay_start=1;delay_count=1", 1);
        Engine* raw = &*h->e();
        Outcome got = kOther;
        std::atomic<bool> finished{false};
        std::thread r([&] {
            got = renderOnce(*h, 48000 * 20, 64);
            finished = true;
        });
        while (raw->positionSamples() <= 0) std::this_thread::yield();
        const auto t0 = Clock::now();
        const bool first = h->shutdown(50);
        CHECK(since(t0) < 0.8);
        if (first) {
            ++before;
        } else {
            ++inside;
            CHECK(h->shutdown(20000));
            CHECK(since(t0) > 0.5); // 렌더가 돌아오기 전에 성공을 알리면 안 된다
        }
        r.join();
        CHECK(finished.load());
        CHECK(got == kStopped);
    }
    std::printf("slow_backend: 느린 블록 앞에서 멈춤 %d, 느린 블록 안 %d\n", before, inside);
    CHECK(inside == 1);
}

// K: 작업 스레드가 백엔드에 붙잡혀 렌더는 돌아왔지만 종료는 못 하는 경우(마감 정책). 실패 뒤 재호출.
// 부하가 크면 작업 스레드가 느린 블록에 들어가기 전에 렌더가 끝나 붙잡힌 스레드가 없다. 이때 첫 종료의 true는 맞는 결과라
// 나누어 세고, 붙잡힌 경우가 나올 때까지 새 엔진으로 되풀이한다. 끝까지 안 나오면 실패다.
void stuckWorker() {
    int before = 0, inside = 0;
    for (int i = 0; i < 100 && inside == 0; ++i) {
        auto h = make(2, "render_delay_us=1000000;delay_start=1;delay_count=1", 1);
        h->e()->setAudioThreadRenders(false);
        h->e()->setDeadlinePolicy(true, 0.5);
        CHECK(renderOnce(*h, 64 * 64, 64) == kDone);
        const auto t0 = Clock::now();
        const bool first = h->shutdown(50);
        CHECK(since(t0) < 0.8);
        if (first) {
            ++before;
            continue;
        }
        ++inside;
        CHECK(h->shutdown(20000));
        CHECK(since(t0) > 0.5);
        CHECK(EngineHandle::leaked().load() == 0);
    }
    std::printf("stuck_worker: 붙잡히기 전에 끝남 %d, 붙잡힘 %d\n", before, inside);
    CHECK(inside == 1);
}

// L: 렌더가 예외로 끝난 뒤의 종료.
void afterError() {
    auto h = make(4);
    bool threw = false;
    try {
        float x[2];
        h->e()->renderChunk(x, 1, 100000, {}, nullptr);
    } catch (const std::invalid_argument&) {
        threw = true;
    }
    CHECK(threw);
    CHECK(h->shutdown(5000));
}

// 장치가 도는 엔진에서 GUI처럼 짧은 호출을 되풀이하는 동안 종료한다.
void deviceControls(int n) {
    for (int i = 0; i < n; ++i) {
        auto h = make(2);
        StreamConfig cfg;
        cfg.null = true;
        cfg.sampleRate = 48000.0;
        cfg.framesPerBuffer = 64;
        h->o()->open(cfg);
        h->o()->start();
        std::atomic<int> calls{0};
        std::vector<std::thread> ts;
        for (int k = 0; k < 2; ++k)
            ts.emplace_back([&, k] {
                try {
                    while (true) {
                        if (k == 0) {
                            (void)h->e()->meters();
                            h->e()->setMasterGainDb(-1.0f);
                        } else {
                            (void)h->o()->stats(false);
                            h->e()->setEvents({});
                        }
                        ++calls;
                    }
                } catch (const std::runtime_error&) {
                }
            });
        while (calls.load() < 10) std::this_thread::yield();
        CHECK(h->shutdown(20000));
        for (auto& t : ts) t.join();
    }
}
} // namespace

int main(int argc, char** argv) {
    const std::string only = argc > 1 ? argv[1] : "";
    const int n = argc > 2 ? std::atoi(argv[2]) : 0;
    auto run = [&](const char* name, auto fn) {
        if (!only.empty() && only != name) return;
        const int f0 = failures;
        const auto t0 = Clock::now();
        fn();
        std::printf("%-15s %s %.2f s\n", name, failures == f0 ? "PASS" : "FAIL", since(t0));
        std::fflush(stdout);
    };
    run("mid_render", [&] { midRender(n ? n : 100); });
    run("start_stop", [&] { startStop(n ? n : 1000); });
    run("last_block", [&] { lastBlock(n ? n : 100); });
    run("double_shutdown", [&] { doubleShutdown(n ? n : 100); });
    run("after_shutdown", afterShutdown);
    run("slow_backend", slowBackend);
    run("stuck_worker", stuckWorker);
    run("after_error", afterError);
    run("device_controls", [&] { deviceControls(n ? n : 20); });
    std::printf("test_engine_concurrency: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
