// 오디오 처리 경로의 C++ 동적 할당 계측(전역 operator new/delete 교체). Windows(MSVC)와 Linux에서 같은 코드로 돈다.
// 한계: 다른 DLL(예: FluidSynth)이 C 런타임 malloc으로 할당하면 셀 수 없다. 같은 실행 파일에 정적으로 링크된 코드
// (SONARIA 엔진, sfizz)의 C++ 할당만 센다. Linux의 glibc 가로채기(rt_alloc_probe)가 더 넓게 센다.
// 사용: rt_alloc_probe_cxx <kind> <path> [program] [seconds] [block] [threads] [tracks] [scenario]
//   scenario: base | ilc(보정+루프+재생 중 탐색) | step2(메트로놈·카운트인·오디오 클립·재생 중 교체·믹서·실시간 음표·패닉·마감 정책)
//            | step2_chain(ADDENDUM S2A-09: step2와 같은 설정 + 재생 중 트랙·마스터 이펙터 체인 추가·제거·순서바꿈·
//              파라미터 변경·바이패스를 믹서 명령과 섞음. step2 자체는 바꾸지 않음)
#include "engine.hpp"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <string>
#include <thread>
#include <vector>

static thread_local bool g_inAudio = false;
static thread_local uint64_t g_local = 0;
static std::atomic<uint64_t> g_news{0}, g_workerStarts{0}, g_workerControl{0}, g_audioControl{0};

static void* countedAlloc(std::size_t n) {
    if (g_inAudio) {
        g_news.fetch_add(1, std::memory_order_relaxed);
        ++g_local;
    }
    if (n == 0) n = 1;
    void* p = std::malloc(n);
    if (!p) throw std::bad_alloc();
    return p;
}
void* operator new(std::size_t n) { return countedAlloc(n); }
void* operator new[](std::size_t n) { return countedAlloc(n); }
void* operator new(std::size_t n, const std::nothrow_t&) noexcept {
    try { return countedAlloc(n); } catch (...) { return nullptr; }
}
void* operator new[](std::size_t n, const std::nothrow_t&) noexcept {
    try { return countedAlloc(n); } catch (...) { return nullptr; }
}
void operator delete(void* p) noexcept { std::free(p); }
void operator delete[](void* p) noexcept { std::free(p); }
void operator delete(void* p, std::size_t) noexcept { std::free(p); }
void operator delete[](void* p, std::size_t) noexcept { std::free(p); }

// 작업 스레드 계측 hook + 양성 대조군(시작할 때 일부러 new 한 번)
static void workerHook(bool started) {
    g_inAudio = started;
    if (!started) return;
    g_workerStarts.fetch_add(1);
    const uint64_t before = g_local;
    auto* v = new std::vector<int>(64);
    std::atomic_signal_fence(std::memory_order_seq_cst);
    delete v;
    const uint64_t got = g_local - before;
    g_news.fetch_sub(got);
    g_workerControl.fetch_add(got);
}

using namespace sonaria;

int main(int argc, char** argv) {
    if (argc < 3) {
        std::fprintf(stderr, "사용: rt_alloc_probe_cxx <kind> <path> [program] [seconds] [block] [threads] [tracks] [scenario]\n");
        return 2;
    }
    const std::string kind = argv[1], path = argv[2];
    const int program = argc > 3 ? std::atoi(argv[3]) : 0;
    const double seconds = argc > 4 ? std::atof(argv[4]) : 10.0;
    const int block = argc > 5 ? std::atoi(argv[5]) : 256;
    const int threads = argc > 6 ? std::atoi(argv[6]) : 1;
    const int numTracks = argc > 7 ? std::atoi(argv[7]) : 1;
    const std::string scenario = argc > 8 ? argv[8] : "base";
    Engine::setWorkerThreadHook(&workerHook);
    Engine e(48000.0, 4096, 960);
    BackendConfig c;
    c.kind = kind;
    c.path = path;
    c.program = program;
    std::vector<int> ids;
    for (int n = 0; n < numTracks; ++n) ids.push_back(e.addTrack("probe" + std::to_string(n), c));
    int click = -1, audio = -1;
    std::vector<TickEvent> ev;
    for (int bar = 0; bar < 64; ++bar)
        for (int t : ids)
            for (int k = 0; k < 4; ++k) {
                const int64_t tick = bar * 3840 + k * 960;
                const uint8_t key = static_cast<uint8_t>(48 + (bar * 5 + k * 3 + t) % 36);
                ev.push_back({tick, t, EventType::NoteOn, 0, key, static_cast<uint8_t>(60 + k * 10), 0});
                ev.push_back({tick + 900, t, EventType::NoteOff, 0, key, 0, 0});
            }
    // step2_chain: S2A-09(ADDENDUM)이 쓰는 새 시나리오. step2가 하던 설정을 전부 그대로 하고(기존 S2-08b
    // 커버리지를 바꾸지 않음), 재생 중 루프에만 체인 편집 case를 더 추가한다(아래).
    const bool isStep2 = (scenario == "step2" || scenario == "step2_chain");
    if (isStep2) {
        BackendConfig cc;
        cc.kind = "click";
        click = e.addTrack("click", cc);
        BackendConfig ac;
        ac.kind = "audio";
        audio = e.addTrack("audio", ac);
        for (int b = 0; b < 256; ++b) {
            ev.push_back({b * 960, click, EventType::NoteOn, 0, static_cast<uint8_t>(b % 4 == 0 ? 1 : 0), 100, 0});
            ev.push_back({b * 960 + 10, click, EventType::NoteOff, 0, static_cast<uint8_t>(b % 4 == 0 ? 1 : 0), 0, 0});
        }
        std::vector<float> buf(48000 * 2);
        for (size_t i = 0; i < buf.size(); ++i) buf[i] = 0.1f * static_cast<float>((i * 7919) % 1000) / 1000.0f;
        e.loadAudioBuffer(1, buf, 2);
        e.setAudioRegions({{audio, 0, 48000, 0, -6.0f, 1}, {audio, 7680, 48000, 0, -6.0f, 1}});
    }
    e.setEvents(ev);
    if (scenario == "ilc" || isStep2) {
        std::vector<int32_t> table(128 * kVelBands);
        for (int k = 0; k < 128; ++k)
            for (int b = 0; b < kVelBands; ++b) table[k * kVelBands + b] = (k * 37 + b * 600) % 4800;
        for (int t : ids) e.setTrackCompensation(t, table, true, -1);
        e.setLoopTicks(3840, 3840 * 3, true);
    }
    if (threads > 1) e.setWorkerThreads(threads);
    if (isStep2) {
        e.setDeadlinePolicy(true, 0.75);
        e.setMetronome(click, true);
        Engine::CountIn ci{1, 24000.0, 4, click};
        e.play(ci);
    } else {
        e.play();
    }
    std::vector<float> l(block), r(block);
    std::atomic<bool> audioDone{false};
    std::atomic<uint64_t> afterWarm{0}, warm{0};
    e.attachDevice(); // 오디오 스레드가 따로 돈다(장치와 같게): 스냅샷 게시는 오디오 스레드의 적용을 기다린다
    const int workerThreads = e.workerThreads();
    std::thread audioThread([&] {
        const int64_t total = static_cast<int64_t>(seconds * 48000.0);
        int64_t done = 0;
        g_inAudio = true;
        // 양성 대조군: 오디오 스레드에서 new 한 번(계측이 꺼져 있지 않음을 확인). 전역 계수기 앞뒤 차로 세면 같은 순간
        // 작업 스레드의 대조군 할당이 섞인다(STEP 2 첫 실행에서 확인). 이 스레드의 계수기(g_local)로만 센다.
        const uint64_t before = g_local;
        auto* v = new std::vector<int>(32);
        std::atomic_signal_fence(std::memory_order_seq_cst);
        delete v;
        const uint64_t got = g_local - before;
        g_news.fetch_sub(got);
        g_audioControl.store(got);
        const auto period = std::chrono::microseconds(1000000LL * block / 48000);
        auto next = std::chrono::steady_clock::now();
        while (done < total) {
            e.process(l.data(), r.data(), block);
            done += block;
            // 실제 장치처럼 블록 길이마다 처리해 제어 스레드 동작이 재생 중에 섞이게 한다
            next += period;
            std::this_thread::sleep_until(next);
            if (done >= 48000 && warm.load() == 0) warm.store(g_news.load() + 1);
        }
        g_inAudio = false;
        audioDone.store(true);
    });
    // S2A-09: 트랙·마스터 체인 구조 변경(추가·제거·순서바꿈)을 돌려 쓸 스펙 목록. instance_id를 그대로 유지하는
    // 자리는 buildEffectChain의 인스턴스 재사용 경로(기존 값이 이어짐)를, 자리가 없어지는 전환은 해제 경로를 겪는다.
    const std::vector<EffectSpec> trackChainSpecs[5] = {
        {},
        {{"builtin.gain", "g1"}},
        {{"builtin.gain", "g1"}, {"builtin.soft_clip", "s1"}},
        {{"builtin.soft_clip", "s1"}, {"builtin.gain", "g1"}}, // 순서바꿈
        {{"builtin.soft_clip", "s1"}},                          // g1 제거
    };
    const std::vector<EffectSpec> masterChainSpecs[4] = {
        {},
        {{"builtin.soft_clip", "ms1"}},
        {{"builtin.gain", "mg1"}, {"builtin.soft_clip", "ms1"}},
        {{"builtin.gain", "mg1"}},
    };
    // 제어 스레드: 재생 중 명령과 교체
    int k = 0;
    while (!audioDone.load()) {
        std::this_thread::sleep_for(std::chrono::milliseconds(scenario == "base" ? 200 : 70));
        if (scenario == "ilc") e.seekTick((k * 1777) % (3840 * 8));
        if (isStep2) {
            const int mod = scenario == "step2_chain" ? 13 : 7;
            switch (k % mod) {
            case 0: e.setEvents(ev); break; // 재생 중 타임라인 교체
            case 1: e.setTrackGainDb(ids[0], -3.0f - static_cast<float>(k % 5)); break;
            case 2: e.setTrackMute(ids.back(), (k / mod) % 2 == 0); break;
            case 3: e.liveNote(ids[0], 72, 90, true, 2400); break;
            case 4: e.seekTick((k * 1777) % (3840 * 8)); break;
            case 5: e.setMetronome(click, (k / mod) % 2 == 0); break;
            case 6: if (k % 21 == 6) e.panic(); else e.setTrackPan(ids[0], -0.5f); break;
            // 이 아래는 scenario=="step2_chain"일 때만 온다(mod=13이라 case 0~6은 기존 step2와 같다, S2A-09)
            // S2A-09: 체인 추가·제거·순서바꿈(트랙)
            case 7: e.setTrackEffectChain(ids[0], trackChainSpecs[k % 5]); break;
            // S2A-09: 파라미터 변경(트랙, 재생성 없이 기존 인스턴스의 원자값만 바꿈)
            case 8:
                e.setTrackEffectParam(ids[0], "g1", "gain_db", -6.0f + static_cast<float>(k % 9));
                e.setTrackEffectParam(ids[0], "s1", "drive_db", static_cast<float>(k % 25));
                break;
            // S2A-09: 바이패스 켜짐/꺼짐(트랙)
            case 9:
                e.setTrackEffectEnabled(ids[0], "g1", (k / mod) % 2 == 0);
                e.setTrackEffectEnabled(ids[0], "s1", (k / mod) % 2 != 0);
                break;
            // S2A-09: 체인 추가·제거·순서바꿈(마스터)
            case 10: e.setMasterEffectChain(masterChainSpecs[k % 4]); break;
            // S2A-09: 파라미터 변경(마스터)
            case 11:
                e.setMasterEffectParam("mg1", "gain_db", -4.0f + static_cast<float>(k % 7));
                e.setMasterEffectParam("ms1", "drive_db", static_cast<float>(k % 20));
                break;
            // S2A-09: 바이패스 켜짐/꺼짐(마스터)
            case 12: e.setMasterEffectEnabled("ms1", (k / mod) % 2 == 0); break;
            }
        }
        ++k;
    }
    if (scenario == "step2_chain") {
        e.setTrackEffectChain(ids[0], {});
        e.setMasterEffectChain({});
    }
    audioThread.join();
    e.detachDevice();
    const uint64_t w = warm.load();
    afterWarm = w ? g_news.load() - (w - 1) : 0;
    const auto st = e.stats();
    const bool clean = e.shutdown(5000);
    std::printf("{\"kind\": \"%s\", \"scenario\": \"%s\", \"threads\": %d, \"tracks\": %d, \"seconds\": %.1f, "
                "\"news_total\": %llu, \"news_after_first_second\": %llu, \"audio_positive_control\": %llu, "
                "\"worker_positive_control\": %llu, \"worker_starts\": %llu, \"timeline_swaps_playing\": %llu, "
                "\"worker_deadline_misses\": %llu, \"clean_shutdown\": %s}\n",
                kind.c_str(), scenario.c_str(), workerThreads, numTracks, seconds,
                static_cast<unsigned long long>(g_news.load()), static_cast<unsigned long long>(afterWarm.load()),
                static_cast<unsigned long long>(g_audioControl.load()), static_cast<unsigned long long>(g_workerControl.load()),
                static_cast<unsigned long long>(g_workerStarts.load()), static_cast<unsigned long long>(st.timelineSwapsPlaying),
                static_cast<unsigned long long>(st.workerDeadlineMisses), clean ? "true" : "false");
    return 0;
}
