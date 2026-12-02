// STEP 2 엔진 시험(testpulse·click·audio 백엔드, 음원 불필요):
// 음 소유 해제와 재생 중 편집, 템포 변경 중 위치 유지, 메트로놈·카운트인, 레벨 미터, 오디오 클립,
// 실시간 음표 길이, 패닉, 작업 스레드 마감 초과 정책.
#include "engine.hpp"

#include <chrono>
#include <cmath>
#include <cstdio>
#include <stdexcept>
#include <thread>
#include <vector>
#if defined(__linux__)
#include <pthread.h>
#include <sched.h>
#elif defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

static int failures = 0;
#define CHECK(cond)                                                              \
    do {                                                                         \
        if (!(cond)) {                                                           \
            std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond);          \
            ++failures;                                                          \
        }                                                                        \
    } while (0)

using namespace sonaria;

namespace {
BackendConfig kind(const char* k, const char* path = "") {
    BackendConfig c;
    c.kind = k;
    c.path = path;
    return c;
}
// 채널 0의 양수 샘플 위치(testpulse 임펄스)
std::vector<int64_t> pulses(const std::vector<float>& x, int64_t base = 0) {
    std::vector<int64_t> v;
    for (size_t i = 0; i < x.size() / 2; ++i)
        if (x[i * 2] > 0.0f) v.push_back(base + static_cast<int64_t>(i));
    return v;
}
// 실제 장치 콜백 스레드처럼 높은 우선순위로(Linux SCHED_FIFO, Windows TIME_CRITICAL). 권한이 없으면 그대로.
bool audioThreadPriority() {
#if defined(__linux__)
    sched_param sp{};
    sp.sched_priority = 80;
    return pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp) == 0;
#elif defined(_WIN32)
    return SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL) != 0;
#else
    return false;
#endif
}
// 무음 뒤 소리가 시작하는 위치(click 시작 검출)
std::vector<int64_t> onsets(const std::vector<float>& x) {
    std::vector<int64_t> v;
    bool on = false;
    int quiet = 0;
    for (size_t i = 0; i < x.size() / 2; ++i) {
        const bool nz = std::fabs(x[i * 2]) > 1e-9f;
        if (nz && !on) {
            v.push_back(static_cast<int64_t>(i));
            on = true;
        }
        quiet = nz ? 0 : quiet + 1;
        if (quiet > 64) on = false;
    }
    return v;
}
int held(Engine& e, int track) {
    for (const auto& t : e.tracks())
        if (t.id == track) return t.activeVoices;
    return -1;
}
std::vector<float> stem(Engine& e, int64_t frames, int block, int track) {
    std::vector<float> master(static_cast<size_t>(frames) * 2);
    std::vector<std::vector<float>> stems;
    e.renderChunk(master.data(), frames, block, {track}, &stems);
    return stems[0];
}
} // namespace

int main() {
    const int64_t beat = 24000; // 120 BPM, 48 kHz, 960 ppq: 1박 = 960 tick = 24,000샘플

    // 1) 울리고 있는 음을 재생 중 삭제해도 예약된 해제가 남아 남은 음이 없다
    {
        Engine e(48000.0, 4096, 960);
        int t = e.addTrack("p", kind("testpulse"));
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 100, 0}, {1920, t, EventType::NoteOff, 0, 60, 0, 0}});
        e.play();
        e.renderOffline(12000, 256);
        CHECK(held(e, t) == 1);
        e.setEvents({}); // 음 삭제
        e.renderOffline(48000, 256);
        CHECK(held(e, t) == 0);
        CHECK(e.stats().noteOffsSent == 1);
        CHECK(e.stats().heldNotes == 0);
    }

    // 2) 같은 이벤트로 재생 중 교체해도 중복 발음이 없다(보정 없음·있음)
    for (bool ilc : {false, true}) {
        Engine e(48000.0, 4096, 960);
        int t = e.addTrack("p", kind("testpulse"));
        std::vector<TickEvent> ev{{0, t, EventType::NoteOn, 0, 60, 100, 0}, {480, t, EventType::NoteOff, 0, 60, 0, 0},
                                  {960, t, EventType::NoteOn, 0, 62, 100, 0}, {1440, t, EventType::NoteOff, 0, 62, 0, 0},
                                  {1920, t, EventType::NoteOn, 0, 64, 100, 0}, {2400, t, EventType::NoteOff, 0, 64, 0, 0}};
        e.setEvents(ev);
        if (ilc) e.setTrackCompensation(t, std::vector<int32_t>(128 * kVelBands, 4800), true, -1);
        e.play();
        std::vector<float> out = e.renderOffline(beat - 2000, 256); // 둘째 음 직전(ILC면 이미 디스패치됨)
        for (int k = 0; k < 5; ++k) {
            e.setEvents(ev);
            auto part = e.renderOffline(3000, 256);
            out.insert(out.end(), part.begin(), part.end());
        }
        auto rest = e.renderOffline(beat * 4, 256);
        out.insert(out.end(), rest.begin(), rest.end());
        const auto st = e.stats();
        CHECK(st.noteOnsSent == 3);
        CHECK(st.noteOffsSent == 3);
        CHECK(st.timelineSwapsPlaying == 5);
        CHECK(held(e, t) == 0);
        // 출력은 pre-roll(보정량)만큼 앞에서 시작하므로 출력 위치 = 곡 위치
        CHECK((pulses(out) == std::vector<int64_t>{0, beat, 2 * beat}));
    }

    // 3) 재생 위치 뒤에 추가한 음은 울리고, 이미 지난 위치에 추가한 음은 울리지 않는다
    {
        Engine e(48000.0, 4096, 960);
        int t = e.addTrack("p", kind("testpulse"));
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 100, 0}, {240, t, EventType::NoteOff, 0, 60, 0, 0}});
        e.play();
        auto out = e.renderOffline(beat, 256);
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 100, 0}, {240, t, EventType::NoteOff, 0, 60, 0, 0},
                     {480, t, EventType::NoteOn, 0, 61, 100, 0}, {720, t, EventType::NoteOff, 0, 61, 0, 0},   // 지난 위치
                     {1920, t, EventType::NoteOn, 0, 62, 100, 0}, {2400, t, EventType::NoteOff, 0, 62, 0, 0}}); // 앞
        auto rest = e.renderOffline(beat * 3, 256);
        out.insert(out.end(), rest.begin(), rest.end());
        CHECK((pulses(out) == std::vector<int64_t>{0, 2 * beat}));
        CHECK(held(e, t) == 0);
    }

    // 4) 같은 음 겹침이 교체를 지나도 재발음 1회, 끝에서 보유 0
    {
        Engine e(48000.0, 4096, 960);
        int t = e.addTrack("p", kind("testpulse"));
        std::vector<TickEvent> ev{{0, t, EventType::NoteOn, 0, 60, 100, 0}, {480, t, EventType::NoteOn, 0, 60, 90, 0},
                                  {1440, t, EventType::NoteOff, 0, 60, 0, 0}, {1920, t, EventType::NoteOff, 0, 60, 0, 0}};
        e.setEvents(ev);
        e.play();
        e.renderOffline(beat * 3 / 4, 256); // tick 720
        e.setEvents(ev);
        e.renderOffline(beat, 256); // tick 1680: 첫 해제(1440)는 지났고 둘째 음은 아직 울림
        CHECK(held(e, t) == 1);
        e.renderOffline(beat * 2, 256);
        CHECK(held(e, t) == 0);
        CHECK(e.stats().retriggers == 1);
    }

    // 5) 재생 중 템포를 바꾸면 같은 tick 위치에서 이어진다
    {
        Engine e(48000.0, 4096, 960);
        int t = e.addTrack("p", kind("testpulse"));
        e.setEvents({{3840, t, EventType::NoteOn, 0, 60, 100, 0}, {4000, t, EventType::NoteOff, 0, 60, 0, 0}});
        e.play();
        auto out = e.renderOffline(2 * beat, 256); // tick 1920
        e.setTempoMap({{0, 60.0}});                // tick당 50샘플
        auto rest = e.renderOffline(4 * beat * 2, 256);
        out.insert(out.end(), rest.begin(), rest.end());
        // 남은 1,920 tick × 50 = 96,000샘플 뒤
        CHECK((pulses(out) == std::vector<int64_t>{2 * beat + 96000}));
    }

    // 6) 카운트인(4박): 클릭 위치와 곡 첫 음 위치, 카운트인 중 표시 위치는 음수
    {
        Engine e(48000.0, 4096, 960);
        int click = e.addTrack("click", kind("click"));
        int t = e.addTrack("p", kind("testpulse"));
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 100, 0}, {480, t, EventType::NoteOff, 0, 60, 0, 0}});
        Engine::CountIn ci;
        ci.beats = 4;
        ci.beatSamples = static_cast<double>(beat);
        ci.beatsPerBar = 4;
        ci.clickTrack = click;
        e.play(ci);
        std::vector<float> master(static_cast<size_t>(6 * beat) * 2);
        std::vector<std::vector<float>> stems;
        e.renderChunk(master.data(), beat, 256, {click, t}, &stems);
        CHECK(e.positionSamples() < 0);
        auto clicks = stems[0];
        auto pulse = stems[1];
        e.renderChunk(master.data(), 5 * beat, 256, {click, t}, &stems);
        clicks.insert(clicks.end(), stems[0].begin(), stems[0].end());
        pulse.insert(pulse.end(), stems[1].begin(), stems[1].end());
        CHECK((onsets(clicks) == std::vector<int64_t>{0, beat, 2 * beat, 3 * beat}));
        CHECK((pulses(pulse) == std::vector<int64_t>{4 * beat}));
        CHECK(clicks[0] > 0.0f && std::fabs(clicks[0] - clicks[beat * 2]) < 1e-6f); // 첫 샘플 = 진폭(강박·약박 같음)
        CHECK(std::fabs(clicks[20] - clicks[beat * 2 + 20]) > 1e-3f);              // 주파수가 달라 이후 파형이 다름
    }

    // 7) 카운트인 중 정지하면 시작하려던 위치를 유지한다
    {
        Engine e(48000.0, 4096, 960);
        int click = e.addTrack("click", kind("click"));
        e.seekTick(3840);
        Engine::CountIn ci{2, static_cast<double>(beat), 4, click};
        e.play(ci);
        e.renderOffline(beat, 256);
        e.stop();
        e.renderOffline(256, 256);
        CHECK(e.positionSamples() == e.tempoMap().tickToSample(3840));
    }

    // 8) 메트로놈: 채널 0 클릭은 켜져 있을 때만 울린다
    {
        Engine e(48000.0, 4096, 960);
        int click = e.addTrack("click", kind("click"));
        std::vector<TickEvent> ev;
        for (int b = 0; b < 8; ++b) {
            ev.push_back({b * 960, click, EventType::NoteOn, 0, static_cast<uint8_t>(b % 4 == 0 ? 1 : 0), 100, 0});
            ev.push_back({b * 960 + 10, click, EventType::NoteOff, 0, static_cast<uint8_t>(b % 4 == 0 ? 1 : 0), 0, 0});
        }
        e.setEvents(ev);
        e.setMetronome(click, false);
        e.play();
        auto off = e.renderOffline(4 * beat, 256);
        CHECK(onsets(off).empty());
        e.setMetronome(click, true);
        auto on = e.renderOffline(4 * beat, 256);
        CHECK((onsets(on) == std::vector<int64_t>{0, beat, 2 * beat, 3 * beat}));
    }

    // 9) 레벨 미터: -6 dBFS 사인 오디오 클립 → 트랙·마스터 피크 -6.0 ± 0.1 dB
    {
        Engine e(48000.0, 4096, 960);
        int a = e.addTrack("audio", kind("audio"));
        const float amp = std::pow(10.0f, -6.0f / 20.0f);
        std::vector<float> sine(48000);
        for (size_t i = 0; i < sine.size(); ++i) sine[i] = amp * static_cast<float>(std::sin(2.0 * 3.14159265358979 * 1000.0 * i / 48000.0));
        e.loadAudioBuffer(1, sine, 1);
        e.setAudioRegions({{a, 0, 48000, 0, 0.0f, 1}});
        e.play();
        e.meters();
        e.renderOffline(24000, 256);
        auto m = e.meters();
        const double tl = 20.0 * std::log10(m.trackPeak[a * 2]), ml = 20.0 * std::log10(m.masterL);
        CHECK(std::fabs(tl + 6.0) <= 0.1);
        CHECK(std::fabs(ml + 6.0) <= 0.1);
        CHECK(m.present[a]);
        e.renderOffline(48000, 256);
        e.meters();
        e.renderOffline(4800, 256);
        auto quiet = e.meters();
        CHECK(quiet.masterL < std::pow(10.0f, -60.0f / 20.0f));
    }

    // 10) 오디오 클립: 시작 위치·탐색·반복 경계가 샘플 단위로 맞고 0 dB 출력 = 원본(비트 동일)
    {
        Engine e(48000.0, 4096, 960);
        int a = e.addTrack("audio", kind("audio"));
        std::vector<float> st(2 * 48000);
        for (int i = 0; i < 48000; ++i) {
            st[i * 2] = static_cast<float>(i + 1) / 65536.0f;
            st[i * 2 + 1] = -static_cast<float>(i + 1) / 65536.0f;
        }
        e.loadAudioBuffer(7, st, 2);
        e.setAudioRegions({{a, 960, 48000, 0, 0.0f, 7}}); // tick 960 = 24,000샘플에서 시작
        e.play();
        auto out = e.renderOffline(3 * beat, 333);
        bool exact = true;
        for (int64_t i = 0; i < 3 * beat; ++i) {
            const float wl = (i >= beat && i < beat + 48000) ? st[(i - beat) * 2] : 0.0f;
            const float wr = (i >= beat && i < beat + 48000) ? st[(i - beat) * 2 + 1] : 0.0f;
            if (out[i * 2] != wl || out[i * 2 + 1] != wr) { exact = false; break; }
        }
        CHECK(exact);
        e.stop();
        e.seekTick(1440); // 36,000샘플 = 클립 안 12,000번째 프레임
        e.play();
        auto s2 = e.renderOffline(100, 64);
        CHECK(s2[0] == st[12000 * 2] && s2[99 * 2] == st[12099 * 2]);
        e.stop();
        e.seekTick(0);
        e.setLoopTicks(0, 1920, true); // 반복 끝 48,000 → 클립은 24,000프레임에서 잘린 뒤 처음으로
        e.play();
        auto lp = e.renderOffline(2 * 48000, 500);
        CHECK(lp[(48000 - 1) * 2] == st[(24000 - 1) * 2]);
        CHECK(lp[48000 * 2] == 0.0f);
        CHECK(lp[(48000 + beat) * 2] == st[0]);
    }

    // 11) 실시간 음표 길이: 정지 상태에서도 정한 길이 뒤에 해제
    {
        Engine e(48000.0, 4096, 960);
        int t = e.addTrack("p", kind("testpulse"));
        e.liveNote(t, 60, 100, true, 4800);
        e.renderOffline(256, 256);
        CHECK(held(e, t) == 1);
        e.renderOffline(4800, 256);
        CHECK(held(e, t) == 0);
    }

    // 12) 패닉: 다음 블록에서 보유 0, 이후 재생 계속
    {
        Engine e(48000.0, 4096, 960);
        int t = e.addTrack("p", kind("testpulse"));
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 100, 0}, {0, t, EventType::NoteOn, 0, 64, 100, 0},
                     {7680, t, EventType::NoteOff, 0, 60, 0, 0}, {7680, t, EventType::NoteOff, 0, 64, 0, 0},
                     {3840, t, EventType::NoteOn, 0, 67, 100, 0}, {4000, t, EventType::NoteOff, 0, 67, 0, 0}});
        e.play();
        e.renderOffline(beat, 256);
        CHECK(held(e, t) == 2);
        e.panic();
        e.renderOffline(256, 256);
        CHECK(held(e, t) == 0);
        CHECK(e.stats().heldNotes == 0);
        auto out = e.renderOffline(4 * beat, 256);
        CHECK(!pulses(out).empty()); // tick 3840 음은 울린다
        e.renderOffline(4 * beat, 256);
        CHECK(held(e, t) == 0);
    }

    // 13) 마감 초과 정책: 작업 스레드에서 늦은 트랙은 그 블록에서 빠지고 콜백은 예산 근처에서 끝난다
    {
        Engine e(48000.0, 4096, 960);
        std::vector<int> ids;
        for (int k = 0; k < 4; ++k)
            ids.push_back(e.addTrack("p", kind("testpulse", k == 0 ? "render_delay_us=50000;delay_start=20;delay_count=20;delay_every=3" : "")));
        std::vector<TickEvent> ev;
        for (int b = 0; b < 16; ++b)
            for (int t : ids) {
                ev.push_back({b * 480, t, EventType::NoteOn, 0, static_cast<uint8_t>(60 + t), 100, 0});
                ev.push_back({b * 480 + 240, t, EventType::NoteOff, 0, static_cast<uint8_t>(60 + t), 0, 0});
            }
        e.setEvents(ev);
        e.setWorkerThreads(4);
        e.setDeadlinePolicy(true, 0.75);
        e.setAudioThreadRenders(false); // 느린 트랙이 반드시 작업 스레드에 걸리게 한다
        e.play();
        bool rt = false;
        std::vector<float> l(256), r(256);
        double worst = 0.0;
        int over = 0;
        // 실제 장치처럼 블록 길이(5.33 ms)마다 한 번씩 처리한다
        const auto period = std::chrono::duration_cast<std::chrono::steady_clock::duration>(std::chrono::duration<double>(256.0 / 48000.0));
        auto next = std::chrono::steady_clock::now();
        double worstLate = 0.0; // 시험 계획 S2-07f 기준: 늦은 트랙이 작업 스레드에 있던(마감 초과가 생긴) 블록의 콜백 시간
        uint64_t prevMiss = 0;
        std::thread audio([&] {
        rt = audioThreadPriority();
        for (int b = 0; b < 600; ++b) {
            const auto t0 = std::chrono::steady_clock::now();
            e.process(l.data(), r.data(), 256);
            const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
            worst = std::max(worst, ms);
            const uint64_t miss = e.stats().workerDeadlineMisses;
            if (miss != prevMiss) worstLate = std::max(worstLate, ms);
            prevMiss = miss;
            if (ms > 40.0) ++over; // 지연 작업에 묶인 콜백(50 ms)
            next += period;
            std::this_thread::sleep_until(next);
        }
        });
        audio.join();
        const auto st = e.stats();
        std::printf("deadline: rt=%d misses=%llu dropped=%llu worst=%.1f ms worst_late_block=%.2f ms audio_thread_slow=%d\n", rt ? 1 : 0,
                    static_cast<unsigned long long>(st.workerDeadlineMisses),
                    static_cast<unsigned long long>(st.trackBlocksDropped), worst, worstLate, over);
        CHECK(st.workerDeadlineMisses >= 20); // 지연 20번이 모두 마감 초과로 처리됨
        CHECK(over == 0);                     // 콜백은 지연에 묶이지 않음
        CHECK(worst < 20.0);                  // 판정(예산 안)은 파이썬 시험(S2-07f)이 worst_late_block으로 한다
        // 지연 주입이 끝나면 정상화: 마지막 음이 끝난 뒤 보유 0
        for (int b = 0; b < 400; ++b) {
            e.process(l.data(), r.data(), 256);
            next += period;
            std::this_thread::sleep_until(next);
        }
        int sum = 0;
        for (int t : ids) sum += held(e, t);
        CHECK(sum == 0);
        CHECK(e.shutdown(2000));
    }

    // 14) 응답 없는 작업 스레드(3초 지연)가 있어도 콜백은 멈추지 않고, 종료는 제한 시간 안에 반환한다(엔진은 의도적으로 남김)
    {
        auto* e = new Engine(48000.0, 4096, 960);
        for (int k = 0; k < 4; ++k) e->addTrack("p", kind("testpulse", "render_delay_us=3000000;delay_start=10;delay_count=1"));
        e->setWorkerThreads(4);
        e->setDeadlinePolicy(true, 0.75);
        e->setAudioThreadRenders(false);
        e->play();
        std::vector<float> l(256), r(256);
        const auto period = std::chrono::duration_cast<std::chrono::steady_clock::duration>(std::chrono::duration<double>(256.0 / 48000.0));
        auto next = std::chrono::steady_clock::now();
        double worst = 0.0, worstLate = 0.0;
        uint64_t prevMiss = 0;
        bool rt = false;
        std::thread audio([&] {
        rt = audioThreadPriority();
        for (int b = 0; b < 40; ++b) {
            const auto t0 = std::chrono::steady_clock::now();
            e->process(l.data(), r.data(), 256);
            const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
            worst = std::max(worst, ms);
            const uint64_t miss = e->stats().workerDeadlineMisses;
            if (miss != prevMiss) worstLate = std::max(worstLate, ms);
            prevMiss = miss;
            next += period;
            std::this_thread::sleep_until(next);
        }
        });
        audio.join();
        const auto t0 = std::chrono::steady_clock::now();
        const bool clean = e->shutdown(500);
        const double ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
        std::printf("stuck workers: rt=%d worst callback %.1f ms, worst_late_block=%.2f ms, misses=%llu, shutdown clean=%d in %.0f ms\n",
                    rt ? 1 : 0, worst, worstLate, static_cast<unsigned long long>(e->stats().workerDeadlineMisses), clean ? 1 : 0, ms);
        CHECK(worst < 20.0);
        CHECK(!clean);
        CHECK(ms < 1000.0);
        // 의도적 누수: 작업 스레드가 아직 엔진 메모리를 쓰고 있다(delete하지 않음)
    }

    // 15) 병렬 결과가 단일 스레드와 비트 동일(마감 정책이 없는 오프라인)
    {
        auto run = [](int threads) {
            Engine e(48000.0, 4096, 960);
            std::vector<int> ids;
            for (int k = 0; k < 8; ++k) ids.push_back(e.addTrack("p", kind("testpulse", "latency=3")));
            std::vector<TickEvent> ev;
            for (int b = 0; b < 32; ++b)
                for (int t : ids) {
                    ev.push_back({b * 240 + t * 7, t, EventType::NoteOn, 0, static_cast<uint8_t>(50 + t), static_cast<uint8_t>(40 + t * 9), 0});
                    ev.push_back({b * 240 + t * 7 + 100, t, EventType::NoteOff, 0, static_cast<uint8_t>(50 + t), 0, 0});
                }
            e.setEvents(ev);
            for (int t : ids) e.setTrackPan(t, -1.0f + t * 0.25f);
            e.setWorkerThreads(threads);
            e.play();
            return e.renderOffline(48000 * 4, 256);
        };
        CHECK(run(1) == run(4));
    }

    // 16) clearAll: 트랙·이벤트·클립이 사라지고 재사용 가능
    {
        Engine e(48000.0, 4096, 960);
        int t = e.addTrack("p", kind("testpulse"));
        e.setEvents({{0, t, EventType::NoteOn, 0, 60, 100, 0}});
        e.play();
        e.renderOffline(1024, 256);
        e.clearAll();
        e.renderOffline(1024, 256);
        CHECK(e.tracks().empty());
        CHECK(e.events().empty());
        CHECK(!e.isPlaying());
        int t2 = e.addTrack("q", kind("testpulse"));
        CHECK(t2 == 0);
        e.setEvents({{0, t2, EventType::NoteOn, 0, 60, 100, 0}, {100, t2, EventType::NoteOff, 0, 60, 0, 0}});
        e.play();
        auto out = e.renderOffline(4800, 256);
        CHECK((pulses(out) == std::vector<int64_t>{0}));
    }

    std::printf("test_step2_engine: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
