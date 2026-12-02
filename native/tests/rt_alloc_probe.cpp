// 오디오 처리 경로(Engine::process)에서 발생하는 동적 메모리 할당을 센다.
// glibc의 malloc 계열을 실행 파일에서 가로챈다(Linux 전용 계측 도구, 제품 코드 아님).
// 사용: rt_alloc_probe <kind> <path> [program] [seconds] [block] [ilc 0|1|2|3] [threads] [tracks]
//   ilc=2(STEP 2): 보정·반복 + 메트로놈·카운트인, 오디오 클립, 재생 중 타임라인 교체, 믹서 명령, 실시간 음표,
//   패닉, 마감 정책(강제), 미터 읽기, 재생 중 트랙 추가·제거
//   ilc=3(ADDENDUM S2A-09): ilc=2와 같은 설정(ilc=2 자체는 바꾸지 않음) + 재생 중 트랙·마스터 이펙터 체인
//   추가·제거·순서바꿈·파라미터 변경·바이패스를 믹서 명령과 섞음
//   kind = testpulse | fluidsynth | sfizz | liquidsfz
//   ilc=1: 트랙마다 보정 표(0~4,800샘플)를 켜고 루프(2마디)와 재생 중 탐색을 섞는다(STEP 0.5)
//   threads>1: 트랙 병렬 처리. 작업 스레드의 할당도 함께 센다(Engine::setWorkerThreadHook)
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
static thread_local uint64_t g_localMallocs __attribute__((tls_model("initial-exec"))) = 0; // 스레드별(대조군 정산용)
static std::atomic<uint64_t> g_mallocs{0}, g_frees{0};
static std::atomic<uint64_t> g_workerStarts{0}, g_workerControl{0};

// 작업 스레드 계측 hook. 시작할 때 일부러 한 번 할당해 작업 스레드 계측이 실제로 잡히는지 확인한다(양성 대조군).
// 이 대조군 할당은 g_mallocs에서 빼고 g_workerControl에 따로 센다.
static void workerHook(bool started) {
    g_inAudio = started;
    if (!started) return;
    g_workerStarts.fetch_add(1);
    const uint64_t before = g_localMallocs;  // 이 스레드의 할당만 센다(여러 작업 스레드가 동시에 시작해도 섞이지 않음)
    auto* v = new std::vector<int>(64);
    asm volatile("" : : "r"(v) : "memory");
    delete v;
    const uint64_t got = g_localMallocs - before;
    g_mallocs.fetch_sub(got);
    g_workerControl.fetch_add(got);
}

extern "C" {
void* malloc(size_t n) {
    if (g_inAudio) { g_mallocs.fetch_add(1, std::memory_order_relaxed); ++g_localMallocs; }
    return __libc_malloc(n);
}
void free(void* p) {
    if (p && g_inAudio) g_frees.fetch_add(1, std::memory_order_relaxed);
    __libc_free(p);
}
void* calloc(size_t a, size_t b) {
    if (g_inAudio) { g_mallocs.fetch_add(1, std::memory_order_relaxed); ++g_localMallocs; }
    return __libc_calloc(a, b);
}
void* realloc(void* p, size_t n) {
    if (g_inAudio) { g_mallocs.fetch_add(1, std::memory_order_relaxed); ++g_localMallocs; }
    return __libc_realloc(p, n);
}
int posix_memalign(void** out, size_t align, size_t n) {
    if (g_inAudio) { g_mallocs.fetch_add(1, std::memory_order_relaxed); ++g_localMallocs; }
    void* p = __libc_memalign(align, n);
    if (!p) return 12; // ENOMEM
    *out = p;
    return 0;
}
void* aligned_alloc(size_t align, size_t n) {
    if (g_inAudio) { g_mallocs.fetch_add(1, std::memory_order_relaxed); ++g_localMallocs; }
    return __libc_memalign(align, n);
}
void* memalign(size_t align, size_t n) {
    if (g_inAudio) { g_mallocs.fetch_add(1, std::memory_order_relaxed); ++g_localMallocs; }
    return __libc_memalign(align, n);
}
}

int main(int argc, char** argv) {
    if (argc < 3) {
        std::fprintf(stderr, "usage: %s <kind> <path> [program] [seconds] [block] [ilc] [threads] [tracks]\n", argv[0]);
        return 2;
    }
    const std::string kind = argv[1];
    const std::string path = argv[2];
    const int program = argc > 3 ? std::atoi(argv[3]) : 0;
    const int seconds = argc > 4 ? std::atoi(argv[4]) : 20;
    const int block = argc > 5 ? std::atoi(argv[5]) : 256;
    const int ilc = argc > 6 ? std::atoi(argv[6]) : 0; // 0 = 끔, 1 = 보정·반복·탐색, 2 = STEP 2 시나리오
    const int threads = argc > 7 ? std::atoi(argv[7]) : 1;
    const int numTracks = argc > 8 ? std::atoi(argv[8]) : 1;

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
    sonaria::Engine::setWorkerThreadHook(&workerHook);
    sonaria::Engine e(48000.0, 4096, 960);
    sonaria::BackendConfig c;
    c.kind = kind;
    c.path = path;
    c.program = program;
    std::vector<int> ids;
    for (int n = 0; n < numTracks; ++n) ids.push_back(e.addTrack("probe" + std::to_string(n), c));
    std::vector<sonaria::TickEvent> ev;
    // 8분음표 간격, 화음 3성, 페달·피치 벤드 포함
    for (int t : ids) {
        for (int i = 0; i < seconds * 4; ++i) {
            const int64_t tick = i * 480;
            for (int k : {0, 4, 7}) {
                const uint8_t key = static_cast<uint8_t>(48 + (i * 5 + k + t) % 36);
                ev.push_back({tick, t, sonaria::EventType::NoteOn, 0, key, static_cast<uint8_t>(40 + (i * 13) % 87), 0});
                ev.push_back({tick + 600, t, sonaria::EventType::NoteOff, 0, key, 0, 0});
            }
            if (i % 8 == 0) ev.push_back({tick, t, sonaria::EventType::Controller, 0, 64, 127, 0});
            if (i % 8 == 6) ev.push_back({tick, t, sonaria::EventType::Controller, 0, 64, 0, 0});
            ev.push_back({tick + 120, t, sonaria::EventType::PitchBend, 0, 0, 0, (i % 3 - 1) * 2000});
        }
    }
    e.setEvents(ev);
    int32_t preroll = 0;
    // ilc==3: step2_chain(ADDENDUM S2A-09). step2(ilc==2)가 하던 설정을 전부 그대로 하고(기존 S2-08a
    // 커버리지를 바꾸지 않음), 재생 중 루프에만 체인 편집 case를 더 추가한다(withChainEdits, 아래).
    const bool step2 = ilc == 2 || ilc == 3;
    const bool withChainEdits = ilc == 3;
    int click = -1, audioTrack = -1;
    if (step2) {
        sonaria::BackendConfig cc;
        cc.kind = "click";
        click = e.addTrack("click", cc);
        sonaria::BackendConfig ac;
        ac.kind = "audio";
        audioTrack = e.addTrack("audio", ac);
        std::vector<float> buf(48000 * 2);
        for (size_t i = 0; i < buf.size(); ++i) buf[i] = 0.05f * static_cast<float>((i * 7919) % 1000) / 1000.0f;
        e.loadAudioBuffer(1, buf, 2);
        e.setAudioRegions({{audioTrack, 0, 48000, 0, -6.0f, 1}, {audioTrack, 7680, 48000, 0, -6.0f, 1}});
        for (int b = 0; b < seconds * 2; ++b) {
            ev.push_back({b * 960, click, sonaria::EventType::NoteOn, 0, static_cast<uint8_t>(b % 4 == 0 ? 1 : 0), 100, 0});
            ev.push_back({b * 960 + 10, click, sonaria::EventType::NoteOff, 0, static_cast<uint8_t>(b % 4 == 0 ? 1 : 0), 0, 0});
        }
        e.setEvents(ev);
        e.setDeadlinePolicy(true, 0.75);
        e.setMetronome(click, true);
    }
    if (ilc) {
        std::vector<int32_t> table(128 * 8);
        for (int k = 0; k < 128; ++k)
            for (int b = 0; b < 8; ++b) table[k * 8 + b] = (k * 37 + b * 211) % 4801; // 0~100 ms
        for (int t : ids) e.setTrackCompensation(t, table, true, -1);
        e.setLoopTicks(960 * 4, 960 * 12, true); // 2마디 루프(120 BPM 기본 템포 기준 4초)
        preroll = e.prerollSamples();
    }
    if (threads > 1) e.setWorkerThreads(threads);
    if (step2) {
        sonaria::Engine::CountIn ci{1, 24000.0, 4, click};
        e.play(ci);
    } else {
        e.play();
    }

    std::vector<float> l(block), r(block);
    const int64_t total = int64_t(seconds) * 48000;
    const int64_t warm = 48000; // 첫 1초는 별도 집계(초기화성 할당 구분)
    uint64_t warmMallocs = 0;
    std::atomic<bool> audioDone{false};
    // S2A-09: 트랙·마스터 체인 구조 변경(추가·제거·순서바꿈)을 돌려 쓸 스펙 목록(rt_alloc_probe_cxx와 같은 목록)
    const std::vector<sonaria::EffectSpec> trackChainSpecs[5] = {
        {},
        {{"builtin.gain", "g1"}},
        {{"builtin.gain", "g1"}, {"builtin.soft_clip", "s1"}},
        {{"builtin.soft_clip", "s1"}, {"builtin.gain", "g1"}}, // 순서바꿈
        {{"builtin.soft_clip", "s1"}},                          // g1 제거
    };
    const std::vector<sonaria::EffectSpec> masterChainSpecs[4] = {
        {},
        {{"builtin.soft_clip", "ms1"}},
        {{"builtin.gain", "mg1"}, {"builtin.soft_clip", "ms1"}},
        {{"builtin.gain", "mg1"}},
    };
    std::thread control([&] { // 재생 중 탐색(ILC: 미디스패치 이벤트 폐기·pre-roll 재계산 경로)
        if (!ilc) return;
        int64_t tick = 960;
        int k = 0;
        while (!audioDone.load()) {
            std::this_thread::sleep_for(std::chrono::milliseconds(step2 ? 90 : 700));
            if (!step2) {
                e.seekTick(tick);
                tick = (tick + 1440) % (960 * 16);
                continue;
            }
            const int mod = withChainEdits ? 15 : 9;
            switch (k++ % mod) { // STEP 2: 제어 스레드의 여러 동작(할당은 제어 스레드에서만 일어나야 한다)
            case 0: e.setEvents(ev); break;                                  // 재생 중 타임라인 교체
            case 1: e.setTrackGainDb(ids[0], -3.0f - static_cast<float>(k % 5)); break;
            case 2: e.setTrackMute(ids.back(), (k / mod) % 2 == 0); break;
            case 3: e.liveNote(ids[0], 72, 90, true, 2400); break;
            case 4: e.seekTick(tick); tick = (tick + 1440) % (960 * 16); break;
            case 5: e.setMetronome(click, (k / mod) % 2 == 0); break;
            case 6: { auto m = e.meters(); (void)m; e.setTrackPan(ids[0], -0.5f); break; }
            case 7: { // 재생 중 트랙 추가·제거(악기 로딩은 제어 스레드)
                sonaria::BackendConfig tc;
                tc.kind = "testpulse";
                const int id = e.addTrack("temp", tc);
                e.removeTrack(id);
                break;
            }
            case 8: if (k % 27 == 8) e.panic(); break;
            // 이 아래는 withChainEdits(ilc==3)일 때만 온다(mod=15라 case 0~8은 기존 step2와 같다, S2A-09)
            // S2A-09: 체인 추가·제거·순서바꿈(트랙)
            case 9: e.setTrackEffectChain(ids[0], trackChainSpecs[k % 5]); break;
            // S2A-09: 파라미터 변경(트랙, 재생성 없이 기존 인스턴스의 원자값만 바꿈)
            case 10:
                e.setTrackEffectParam(ids[0], "g1", "gain_db", -6.0f + static_cast<float>(k % 9));
                e.setTrackEffectParam(ids[0], "s1", "drive_db", static_cast<float>(k % 25));
                break;
            // S2A-09: 바이패스 켜짐/꺼짐(트랙)
            case 11:
                e.setTrackEffectEnabled(ids[0], "g1", (k / mod) % 2 == 0);
                e.setTrackEffectEnabled(ids[0], "s1", (k / mod) % 2 != 0);
                break;
            // S2A-09: 체인 추가·제거·순서바꿈(마스터)
            case 12: e.setMasterEffectChain(masterChainSpecs[k % 4]); break;
            // S2A-09: 파라미터 변경(마스터)
            case 13:
                e.setMasterEffectParam("mg1", "gain_db", -4.0f + static_cast<float>(k % 7));
                e.setMasterEffectParam("ms1", "drive_db", static_cast<float>(k % 20));
                break;
            // S2A-09: 바이패스 켜짐/꺼짐(마스터)
            case 14: e.setMasterEffectEnabled("ms1", (k / mod) % 2 == 0); break;
            }
        }
    });
    // 오디오 스레드가 따로 돈다는 것을 엔진에 알린다(장치가 붙은 것과 같게). 그러지 않으면 제어 스레드의 스냅샷 게시가
    // 오디오 스레드를 기다리지 않고 직접 적용해 경쟁 상태가 된다(STEP 2에서 재생 중 교체를 넣으며 계측기를 고침).
    e.attachDevice();
    std::thread audio([&] {
        int64_t done = 0;
        while (done < total) {
            g_inAudio = true;
            e.process(l.data(), r.data(), block);
            g_inAudio = false;
            done += block;
            if (done >= warm && warmMallocs == 0) warmMallocs = g_mallocs.load() + 1; // +1: 0과 구분
            // 실시간 장치처럼 블록 사이에 쉬어 sfizz/liquidsfz 백그라운드 로더가 동작하게 한다.
            // STEP 2 시나리오는 제어 스레드 동작이 재생 중에 충분히 섞이도록 실제 블록 길이마다 처리한다.
            if (step2) std::this_thread::sleep_for(std::chrono::microseconds(1000000LL * block / 48000));
            else std::this_thread::sleep_for(std::chrono::microseconds(200));
        }
    });
    audio.join();
    audioDone.store(true);
    control.join();
    if (withChainEdits) {
        e.setTrackEffectChain(ids[0], {});
        e.setMasterEffectChain({});
    }
    e.detachDevice();
    const uint64_t m = g_mallocs.load(), f = g_frees.load();
    const auto st = e.stats();
    const uint64_t afterWarm = m - (warmMallocs ? warmMallocs - 1 : 0);
    std::printf("{\"kind\": \"%s\", \"block\": %d, \"seconds\": %d, \"blocks\": %lld, \"mallocs_total\": %llu, "
                "\"frees_total\": %llu, \"mallocs_first_second\": %llu, \"mallocs_after_first_second\": %llu, "
                "\"active_voices_end\": %d, \"control_mallocs_own\": %llu, \"control_mallocs_shared_lib\": %llu, "
                "\"ilc\": %s, \"preroll_samples\": %d, \"threads\": %d, \"tracks\": %d, \"late_dispatches\": %llu, "
                "\"pending_overflow\": %llu, \"worker_hook_starts\": %llu, \"control_mallocs_worker\": %llu}\n",
                kind.c_str(), block, seconds, static_cast<long long>(total / block),
                static_cast<unsigned long long>(m), static_cast<unsigned long long>(f),
                static_cast<unsigned long long>(warmMallocs ? warmMallocs - 1 : 0),
                static_cast<unsigned long long>(afterWarm), e.tracks()[0].activeVoices,
                static_cast<unsigned long long>(controlOwn), static_cast<unsigned long long>(controlShared),
                withChainEdits ? "\"step2_chain\"" : (step2 ? "\"step2\"" : (ilc ? "true" : "false")), preroll, e.workerThreads(), numTracks,
                static_cast<unsigned long long>(st.lateDispatches), static_cast<unsigned long long>(st.pendingOverflow),
                static_cast<unsigned long long>(g_workerStarts.load()), static_cast<unsigned long long>(g_workerControl.load()));
    return 0;
}
