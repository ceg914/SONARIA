// 오디오 처리 경로(Engine::process)에서 발생하는 동적 메모리 할당을 센다.
// glibc의 malloc 계열을 실행 파일에서 가로챈다(Linux 전용 계측 도구, 제품 코드 아님).
// 사용: rt_alloc_probe <kind> <path> [program] [seconds] [block]
//   kind = testpulse | fluidsynth | sfizz | liquidsfz
#include "engine.hpp"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <thread>
#include <vector>
#if SONARIA_WITH_FLUIDSYNTH
#include <fluidsynth.h>
#endif

extern "C" {
void* __libc_malloc(size_t);
void __libc_free(void*);
void* __libc_calloc(size_t, size_t);
void* __libc_realloc(void*, size_t);
void* __libc_memalign(size_t, size_t);
}

static thread_local bool g_inAudio __attribute__((tls_model("initial-exec"))) = false;
static std::atomic<uint64_t> g_mallocs{0}, g_frees{0};

extern "C" {
void* malloc(size_t n) {
    if (g_inAudio) g_mallocs.fetch_add(1, std::memory_order_relaxed);
    return __libc_malloc(n);
}
void free(void* p) {
    if (p && g_inAudio) g_frees.fetch_add(1, std::memory_order_relaxed);
    __libc_free(p);
}
void* calloc(size_t a, size_t b) {
    if (g_inAudio) g_mallocs.fetch_add(1, std::memory_order_relaxed);
    return __libc_calloc(a, b);
}
void* realloc(void* p, size_t n) {
    if (g_inAudio) g_mallocs.fetch_add(1, std::memory_order_relaxed);
    return __libc_realloc(p, n);
}
int posix_memalign(void** out, size_t align, size_t n) {
    if (g_inAudio) g_mallocs.fetch_add(1, std::memory_order_relaxed);
    void* p = __libc_memalign(align, n);
    if (!p) return 12; // ENOMEM
    *out = p;
    return 0;
}
void* aligned_alloc(size_t align, size_t n) {
    if (g_inAudio) g_mallocs.fetch_add(1, std::memory_order_relaxed);
    return __libc_memalign(align, n);
}
void* memalign(size_t align, size_t n) {
    if (g_inAudio) g_mallocs.fetch_add(1, std::memory_order_relaxed);
    return __libc_memalign(align, n);
}
}

int main(int argc, char** argv) {
    if (argc < 3) {
        std::fprintf(stderr, "usage: %s <kind> <path> [program] [seconds] [block]\n", argv[0]);
        return 2;
    }
    const std::string kind = argv[1];
    const std::string path = argv[2];
    const int program = argc > 3 ? std::atoi(argv[3]) : 0;
    const int seconds = argc > 4 ? std::atoi(argv[4]) : 20;
    const int block = argc > 5 ? std::atoi(argv[5]) : 256;

    // 양성 대조군: 계측이 실제로 할당을 잡는지 확인(실행 파일 내부 + 공유 라이브러리 내부)
    uint64_t controlOwn = 0, controlShared = 0;
    {
        g_inAudio = true;
        auto* v = new std::vector<int>(64);
        delete v;
        g_inAudio = false;
        controlOwn = g_mallocs.exchange(0);
#if SONARIA_WITH_FLUIDSYNTH
        g_inAudio = true;
        fluid_settings_t* s = new_fluid_settings();
        g_inAudio = false;
        delete_fluid_settings(s);
        controlShared = g_mallocs.exchange(0);
#endif
        g_frees.store(0);
    }
    sonaria::Engine e(48000.0, 4096, 960);
    sonaria::BackendConfig c;
    c.kind = kind;
    c.path = path;
    c.program = program;
    const int t = e.addTrack("probe", c);
    std::vector<sonaria::TickEvent> ev;
    // 8분음표 간격, 화음 3성, 페달·피치 벤드 포함
    for (int i = 0; i < seconds * 4; ++i) {
        const int64_t tick = i * 480;
        for (int k : {0, 4, 7}) {
            const uint8_t key = static_cast<uint8_t>(48 + (i * 5 + k) % 36);
            ev.push_back({tick, t, sonaria::EventType::NoteOn, 0, key, static_cast<uint8_t>(40 + (i * 13) % 87), 0});
            ev.push_back({tick + 600, t, sonaria::EventType::NoteOff, 0, key, 0, 0});
        }
        if (i % 8 == 0) ev.push_back({tick, t, sonaria::EventType::Controller, 0, 64, 127, 0});
        if (i % 8 == 6) ev.push_back({tick, t, sonaria::EventType::Controller, 0, 64, 0, 0});
        ev.push_back({tick + 120, t, sonaria::EventType::PitchBend, 0, 0, 0, (i % 3 - 1) * 2000});
    }
    e.setEvents(ev);
    e.play();

    std::vector<float> l(block), r(block);
    const int64_t total = int64_t(seconds) * 48000;
    const int64_t warm = 48000; // 첫 1초는 별도 집계(초기화성 할당 구분)
    uint64_t warmMallocs = 0;
    std::thread audio([&] {
        int64_t done = 0;
        while (done < total) {
            g_inAudio = true;
            e.process(l.data(), r.data(), block);
            g_inAudio = false;
            done += block;
            if (done >= warm && warmMallocs == 0) warmMallocs = g_mallocs.load() + 1; // +1: 0과 구분
            // 실시간 장치처럼 블록 사이에 쉬어 sfizz/liquidsfz 백그라운드 로더가 동작하게 한다
            std::this_thread::sleep_for(std::chrono::microseconds(200));
        }
    });
    audio.join();
    const uint64_t m = g_mallocs.load(), f = g_frees.load();
    const uint64_t afterWarm = m - (warmMallocs ? warmMallocs - 1 : 0);
    std::printf("{\"kind\": \"%s\", \"block\": %d, \"seconds\": %d, \"blocks\": %lld, \"mallocs_total\": %llu, "
                "\"frees_total\": %llu, \"mallocs_first_second\": %llu, \"mallocs_after_first_second\": %llu, "
                "\"active_voices_end\": %d, \"control_mallocs_own\": %llu, \"control_mallocs_shared_lib\": %llu}\n",
                kind.c_str(), block, seconds, static_cast<long long>(total / block),
                static_cast<unsigned long long>(m), static_cast<unsigned long long>(f),
                static_cast<unsigned long long>(warmMallocs ? warmMallocs - 1 : 0),
                static_cast<unsigned long long>(afterWarm), e.tracks()[0].activeVoices,
                static_cast<unsigned long long>(controlOwn), static_cast<unsigned long long>(controlShared));
    return 0;
}
