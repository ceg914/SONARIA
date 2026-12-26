// ENGINE-S1(TD-71): 작업 스레드와 엔진 종료의 순서 시험. 본체에 계측을 더하지 않고 공개된 setWorkerThreadHook만 쓴다.
//   test_engine_shutdown                 전체
//   test_engine_shutdown <이름>          하나만
//   test_engine_shutdown immediate <N>   생성·종료 N회
//   test_engine_shutdown never           스레드를 끝까지 붙잡고 해제(수동 진단용. 해제된 메모리를 쓰지 않고 멈춰야 한다)
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <new>
#include <string>
#include <system_error>
#include <thread>
#include <vector>

#include "device.hpp"
#include "engine.hpp"

#if defined(__SANITIZE_ADDRESS__) || defined(__SANITIZE_THREAD__)
#define SONARIA_SANITIZED 1
#endif
// 스레드 생성 실패 주입: glibc의 pthread_create를 이 실행 파일에서 가로챈다. sanitizer도 같은 함수를 가로채므로 그 빌드에서는 뺀다.
#if defined(__linux__) && !defined(SONARIA_SANITIZED)
#define SONARIA_TEST_CREATE_FAIL 1
#include <dlfcn.h>
#include <pthread.h>
#include <cerrno>
static std::atomic<int> g_failCreateAt{0}; // n이면 앞으로 n번째 생성이 EAGAIN으로 실패
extern "C" int pthread_create(pthread_t* t, const pthread_attr_t* a, void* (*fn)(void*), void* arg) noexcept {
    using Fn = int (*)(pthread_t*, const pthread_attr_t*, void* (*)(void*), void*);
    static const Fn real = reinterpret_cast<Fn>(dlsym(RTLD_NEXT, "pthread_create"));
    if (g_failCreateAt.load() > 0 && g_failCreateAt.fetch_sub(1) == 1) return EAGAIN;
    return real(t, a, fn, arg);
}
#endif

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
void sleepMs(int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }

// 문: 닫혀 있으면 작업 스레드가 workGen_을 처음 보기 전에 멈춰 있다.
std::atomic<bool> g_gateOpen{true};
std::atomic<int> g_started{0}, g_ended{0};
void hook(bool started) {
    if (!started) {
        g_ended.fetch_add(1);
        return;
    }
    g_started.fetch_add(1);
    g_started.notify_all();
    g_gateOpen.wait(false);
}
void closeGate() {
    g_started = 0;
    g_ended = 0;
    g_gateOpen = false;
}
void openGate() {
    g_gateOpen = true;
    g_gateOpen.notify_all();
}
void waitStarted(int n) {
    for (int v = g_started.load(); v < n; v = g_started.load()) g_started.wait(v);
}

BackendConfig pulse(const char* opts = "") {
    BackendConfig c;
    c.kind = "testpulse";
    c.path = opts;
    return c;
}
void addNotes(Engine& e, int tracks, const char* opts = "") {
    std::vector<TickEvent> ev;
    for (int k = 0; k < tracks; ++k) {
        const int t = e.addTrack("p", pulse(opts));
        ev.push_back({0, t, EventType::NoteOn, 0, 60, 100, 0});
        ev.push_back({480, t, EventType::NoteOff, 0, 60, 0, 0});
    }
    e.setEvents(ev);
}
int processThreads() {
#if defined(__linux__)
    int n = -1;
    if (FILE* f = std::fopen("/proc/self/status", "r")) {
        char line[256];
        while (std::fgets(line, sizeof line, f))
            if (std::sscanf(line, "Threads: %d", &n) == 1) break;
        std::fclose(f);
    }
    return n;
#else
    return -1;
#endif
}

// 생성 직후 종료. 스레드 진입과 정지 요청이 실제로 경쟁한다.
void immediate(int n) {
    double worst = 0.0;
    int bad = 0;
    for (int i = 0; i < n; ++i) {
        auto e = std::make_unique<Engine>(48000.0, 256, 960);
        e->setWorkerThreads(2 + i % 3);
        const auto t0 = Clock::now();
        if (i % 3 == 0) bad += !e->shutdown(5000);
        if (i % 3 == 1) e->setWorkerThreads(1); // 멈추지 못하면 예외
        e.reset();
        worst = std::max(worst, since(t0));
        if (bad > 3) break; // 수정 전 코드에서는 5초씩 걸린다
    }
    std::printf("immediate: n=%d bad=%d worst=%.1f ms\n", n, bad, worst * 1000.0);
    CHECK(bad == 0);
    CHECK(worst < 1.0);
}

// 정지 요청을 먼저 보내고(첫 shutdown이 false인 것이 증거) 스레드를 들여보낸다. 지연에 기대지 않는다.
void beforeEntry() {
    closeGate();
    auto e = std::make_unique<Engine>(48000.0, 256, 960);
    e->setWorkerThreads(4);
    waitStarted(3);
    CHECK(!e->shutdown(20)); // 스레드가 문 앞에 있으니 끝날 수 없다
    openGate();
    const bool ok = e->shutdown(3000);
    CHECK(ok);
    CHECK(!ok || g_ended.load() == 3);
    if (!ok) (void)e.release(); // 수정 전: 해제하면 스레드가 살아 있는 채로 std::thread가 소멸한다
}

// 소멸자가 기다리는 동안 스레드가 들어온다. 멤버는 스레드가 끝난 뒤에 해제되어야 한다.
double destroyWhileEntering(Engine* e) {
    closeGate();
    e->setWorkerThreads(4);
    waitStarted(3);
    std::thread opener([] {
        sleepMs(200);
        openGate();
    });
    const auto t0 = Clock::now();
    e->~Engine();
    const double s = since(t0);
    opener.join();
    return s;
}
void destroyEntry() {
    void* mem = ::operator new(sizeof(Engine), std::align_val_t(alignof(Engine)));
    const double s = destroyWhileEntering(new (mem) Engine(48000.0, 256, 960));
    std::printf("destroy_entry: %.2f s\n", s);
    CHECK(s < 5.0);
    CHECK(g_ended.load() == 3);
    ::operator delete(mem, std::align_val_t(alignof(Engine)));
}

// 스택에 엔진을 이어서 만드는 test_step2_engine처럼 같은 주소에 다음 엔진을 만든다.
// 앞 엔진의 스레드가 남아 있으면 다음 엔진의 알림에 깨어나 남의 멤버를 읽는다(TD-71의 세그폴트).
void reuse() {
    void* mem = ::operator new(sizeof(Engine), std::align_val_t(alignof(Engine)));
    const double s = destroyWhileEntering(new (mem) Engine(48000.0, 256, 960));
    CHECK(s < 5.0);
    for (int i = 0; i < 20; ++i) {
        auto* b = new (mem) Engine(48000.0, 256, 960);
        g_started = 0;
        b->setWorkerThreads(2);
        waitStarted(1);
        sleepMs(5); // b의 스레드는 기다리는 상태로 들어간다(b 자신이 신호를 놓치는 경우와 섞이지 않게)
        CHECK(b->shutdown(3000));
        b->~Engine();
    }
    ::operator delete(mem, std::align_val_t(alignof(Engine)));
}

void idle() {
    closeGate();
    openGate();
    Engine e(48000.0, 256, 960);
    addNotes(e, 8);
    e.setWorkerThreads(4);
    waitStarted(3);
    e.play();
    e.renderOffline(48000, 256);
    sleepMs(20); // 작업 스레드가 다시 기다리도록
    CHECK(e.shutdown(3000));
    CHECK(g_ended.load() == 3);
}

// 작업 스레드가 트랙을 렌더하는 중(40 ms 지연)에 종료한다. 렌더가 끝난 뒤 멈춰야 한다.
void busy() {
    Engine e(48000.0, 256, 960);
    addNotes(e, 3, "render_delay_us=40000;delay_start=0;delay_count=1000");
    e.setWorkerThreads(4);
    e.setAudioThreadRenders(false);
    e.setDeadlinePolicy(true, 0.5);
    e.play();
    std::vector<float> l(256), r(256);
    uint64_t late = 0;
    for (int b = 0; b < 200 && late == 0; ++b) {
        e.process(l.data(), r.data(), 256);
        late = e.stats().workerDeadlineMisses;
        sleepMs(1);
    }
    CHECK(late > 0);
    CHECK(e.shutdown(3000));
}

void repeat() {
    Engine e(48000.0, 256, 960);
    e.setWorkerThreads(4);
    for (int i = 0; i < 3; ++i) CHECK(e.shutdown(3000));
    bool threw = false;
    try {
        e.setWorkerThreads(2);
    } catch (const std::runtime_error&) {
        threw = true;
    }
    CHECK(threw); // 종료한 엔진은 다시 스레드를 만들지 않는다
}

// 렌더가 막혀 shutdown이 false를 준 뒤에도, 스레드가 돌아오면 다시 부르거나 해제할 수 있다.
void lateFinish() {
    for (int again = 0; again < 2; ++again) {
        auto e = std::make_unique<Engine>(48000.0, 256, 960);
        addNotes(*e, 3, "render_delay_us=600000;delay_start=0;delay_count=1");
        e->setWorkerThreads(4);
        e->setAudioThreadRenders(false);
        e->setDeadlinePolicy(true, 0.5);
        e->play();
        std::vector<float> l(256), r(256);
        for (int b = 0; b < 20; ++b) {
            e->process(l.data(), r.data(), 256);
            sleepMs(1);
        }
        CHECK(!e->shutdown(50));
        if (again) CHECK(e->shutdown(5000));
        e.reset(); // again == 0: 소멸자가 직접 기다려 합류한다
    }
}

void createFail() {
#if SONARIA_TEST_CREATE_FAIL
    Engine warm(48000.0, 256, 960);
    warm.setWorkerThreads(2); // 가로채기가 실제로 걸리는지 보기 전에 dlsym을 끝내 둔다
    auto e = std::make_unique<Engine>(48000.0, 256, 960);
    bool threw = false;
    g_failCreateAt = 2;
    try {
        e->setWorkerThreads(4);
    } catch (const std::system_error&) {
        threw = true;
    }
    g_failCreateAt = 0;
    CHECK(threw);
    const auto t0 = Clock::now();
    bool retried = true;
    try {
        e->setWorkerThreads(4);
    } catch (const std::exception& x) {
        std::printf("create_fail retry: %s\n", x.what());
        retried = false;
    }
    CHECK(retried);
    const bool ok = e->shutdown(1000);
    CHECK(ok);
    CHECK(since(t0) < 1.0);
    if (!ok) (void)e.release();
#else
    std::printf("create_fail: 이 빌드에서는 돌리지 않음\n");
#endif
}

// 첫 작업을 게시한 뒤에 들어온 스레드도 그 작업을 가져가야 한다. 오디오 스레드는 렌더를 돕지 않는다.
void firstBlock() {
    closeGate();
    Engine e(48000.0, 256, 960);
    addNotes(e, 2);
    e.setWorkerThreads(2);
    e.setAudioThreadRenders(false);
    waitStarted(1);
    e.play();
    std::thread opener([] {
        sleepMs(200);
        openGate();
    });
    const auto t0 = Clock::now();
    const auto out = e.renderOffline(256, 256);
    const double s = since(t0);
    opener.join();
    float peak = 0.0f;
    for (float x : out) peak = std::max(peak, std::fabs(x));
    std::printf("first_block: %.2f s peak=%.3f\n", s, peak);
    CHECK(s < 5.0);
    CHECK(peak > 0.0f);
}

void recreate() {
    std::thread([] {}).join(); // sanitizer가 첫 스레드 때 띄우는 자기 스레드를 기준에 넣는다
    const int before = processThreads();
    for (int i = 0; i < 20; ++i) {
        Engine e(48000.0, 256, 960);
        addNotes(e, 4);
        for (int n : {4, 2, 8, 1, 3}) {
            e.setWorkerThreads(n);
            CHECK(e.workerThreads() == n);
        }
        AudioOutput out(e);
        StreamConfig cfg;
        cfg.null = true;
        cfg.sampleRate = 48000.0;
        cfg.framesPerBuffer = 256;
        out.open(cfg);
        out.start();
        e.play();
        if (i % 2) sleepMs(10);
        out.close();
        CHECK(e.shutdown(3000));
    }
    // join한 스레드가 /proc에서 빠지기까지 짧은 틈이 있다
    for (int i = 0; i < 100 && processThreads() != before; ++i) sleepMs(10);
    CHECK(processThreads() == before);
}

void never() {
    closeGate();
    auto* e = new Engine(48000.0, 256, 960);
    e->setWorkerThreads(4);
    waitStarted(3);
    delete e; // 10초. 여기서 돌아오면 스레드가 살아 있는데 엔진이 해제된 것이다
    std::printf("FAIL: 스레드가 살아 있는데 엔진이 해제됨\n");
    std::fflush(stdout);
    openGate(); // 스레드가 해제된 엔진을 읽는다
    sleepMs(500);
    ++failures;
}
} // namespace

int main(int argc, char** argv) {
    const std::string only = argc > 1 ? argv[1] : "";
    const int n = argc > 2 ? std::atoi(argv[2]) : 1000;
    Engine::setWorkerThreadHook(hook);
    auto run = [&](const char* name, auto fn) {
        if (!only.empty() && only != name) return;
        const int f0 = failures;
        const auto t0 = Clock::now();
        fn();
        std::printf("%-13s %s %.2f s\n", name, failures == f0 ? "PASS" : "FAIL", since(t0));
        std::fflush(stdout);
    };
    run("immediate", [&] { immediate(n); });
    run("before_entry", beforeEntry);
    run("destroy_entry", destroyEntry);
    run("reuse", reuse);
    run("idle", idle);
    run("busy", busy);
    run("repeat", repeat);
    run("late_finish", lateFinish);
    run("create_fail", createFail);
    run("first_block", firstBlock);
    run("recreate", recreate);
    if (only == "never") run("never", never);
    std::printf("test_engine_shutdown: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
