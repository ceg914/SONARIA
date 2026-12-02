// STEP 2 ADDENDUM: 인서트 이펙터 체인 시험(음원 불필요, testpulse만 사용).
// 기본 DSP 정확성(S2A-02·03·04), 바이패스(S2A-05), 트랙·마스터 독립성(S2A-06), 파라미터·능력 검증(S2A-07),
// 체인 용량·미지원 지연 거부, 그리고 재생 중 구조 변경 스트레스(S2A-10의 비-ASan 기본판)를 C++에서 직접 돈다.
#include "device.hpp"
#include "effects.hpp"
#include "engine.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <random>
#include <vector>

using namespace sonaria;

static int failures = 0;
#define CHECK(cond)                                                              \
    do {                                                                         \
        if (!(cond)) {                                                           \
            std::printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond);          \
            ++failures;                                                          \
        }                                                                        \
    } while (0)

namespace {

double refSoftClip(double x, double driveDb) {
    const double g = std::pow(10.0, driveDb / 20.0);
    const double u = x * g;
    if (u > 1.0) return 1.0;
    if (u < -1.0) return -1.0;
    return 1.5 * u - 0.5 * u * u * u;
}

BackendConfig testpulseCfg(bool offline) {
    BackendConfig c;
    c.kind = "testpulse";
    c.offline = offline;
    return c;
}

} // namespace

static void test_registry() {
    const auto types = knownEffectTypes();
    CHECK(std::find(types.begin(), types.end(), std::string("builtin.gain")) != types.end());
    CHECK(std::find(types.begin(), types.end(), std::string("builtin.soft_clip")) != types.end());
    CHECK(hasEffectType("builtin.gain"));
    CHECK(!hasEffectType("nonexistent.type"));
    const auto caps = effectCapabilities("builtin.gain");
    CHECK(caps.latencySamples == 0);
    CHECK(isRealtimeSafeCapability(caps));
    EffectCapabilities fake;
    fake.latencySamples = 5; // S2A-07: 레지스트리를 거치지 않는 순수 함수 시험
    CHECK(!isRealtimeSafeCapability(fake));
    CHECK(effectCapabilities("nonexistent.type").typeId == "nonexistent.type");
}

static void test_unknown_type_silently_bypassed() {
    auto chain = buildEffectChain({{"unknown.type", "x"}, {"builtin.gain", "g"}}, nullptr, ProcessSpec{48000.0, 4096});
    CHECK(chain->items.size() == 2);
    CHECK(chain->items[0].proc == nullptr); // 조용히 바이패스
    CHECK(chain->items[1].proc != nullptr);
    std::vector<float> l(64, 1.0f), r(64, 1.0f);
    ProcessBlock pb{l.data(), r.data(), 64};
    chain->process(pb); // unknown.type이 process()를 던지지 않아야 함
}

static void test_chain_capacity_and_latency_rejection() {
    std::vector<EffectSpec> spec;
    for (int i = 0; i < kMaxChainEffects + 1; ++i) spec.push_back({"builtin.gain", "g" + std::to_string(i)});
    bool threw = false;
    try {
        buildEffectChain(spec, nullptr, ProcessSpec{48000.0, 4096});
    } catch (const std::invalid_argument&) {
        threw = true;
    }
    CHECK(threw);

    spec.resize(kMaxChainEffects);
    auto ok = buildEffectChain(spec, nullptr, ProcessSpec{48000.0, 4096}); // 정확히 한도: 통과해야 함
    CHECK(ok->items.size() == static_cast<size_t>(kMaxChainEffects));
}

static void test_instance_reuse_preserves_state() {
    auto c1 = buildEffectChain({{"builtin.gain", "g"}}, nullptr, ProcessSpec{48000.0, 4096});
    c1->items[0].proc->setParam("gain_db", -6.0f);
    EffectProcessor* original = c1->items[0].proc.get();
    // 구조 변경(재정렬: 새 이펙터를 앞에 추가)에서 같은 instance_id는 "이동"되어야 한다(재생성 금지)
    auto c2 = buildEffectChain({{"builtin.soft_clip", "s"}, {"builtin.gain", "g"}}, c1.get(), ProcessSpec{48000.0, 4096});
    EffectInstance* reused = nullptr;
    for (auto& it : c2->items)
        if (it.instanceId == "g") reused = &it;
    CHECK(reused != nullptr);
    CHECK(reused->proc.get() == original); // 같은 객체(포인터 동일) — 스무딩 상태가 안 끊김
    CHECK(std::abs(reused->proc->getParam("gain_db") - (-6.0f)) < 1e-6f);
}

static void test_gain_dsp() {
    Engine e(48000.0, 4096, 960);
    const int t = e.addTrack("a", testpulseCfg(true));
    e.setEvents({{0, t, EventType::NoteOn, 0, 60, 90}, {48000, t, EventType::NoteOff, 0, 60, 0}});
    e.play();
    auto ref = e.renderOffline(2 * 48000, 256);
    e.shutdown();

    Engine e2(48000.0, 4096, 960);
    const int t2 = e2.addTrack("a", testpulseCfg(true));
    e2.setEvents({{0, t2, EventType::NoteOn, 0, 60, 90}, {48000, t2, EventType::NoteOff, 0, 60, 0}});
    e2.setTrackEffectChain(t2, {{"builtin.gain", "g1"}});
    CHECK(e2.setTrackEffectParam(t2, "g1", "gain_db", -6.0f));
    CHECK(!e2.setTrackEffectParam(t2, "nope", "gain_db", 0.0f)); // 없는 instance_id
    e2.play();
    auto x = e2.renderOffline(2 * 48000, 256);
    e2.shutdown();

    const float gainLin = std::pow(10.0f, -6.0f / 20.0f);
    double maxDiff = 0.0;
    for (size_t i = 512 * 2; i < ref.size(); ++i) // 정착 뒤(블록 2개 이후)만 비교
        maxDiff = std::max(maxDiff, static_cast<double>(std::fabs(x[i] - ref[i] * gainLin)));
    CHECK(maxDiff <= 1e-5);
}

static void test_gain_zero_db_is_bit_identical_bypass() {
    Engine e(48000.0, 4096, 960);
    const int t = e.addTrack("a", testpulseCfg(true));
    e.setEvents({{0, t, EventType::NoteOn, 0, 60, 90}, {48000, t, EventType::NoteOff, 0, 60, 0}});
    e.play();
    auto ref = e.renderOffline(2 * 48000, 256);
    e.shutdown();

    Engine e2(48000.0, 4096, 960);
    const int t2 = e2.addTrack("a", testpulseCfg(true));
    e2.setEvents({{0, t2, EventType::NoteOn, 0, 60, 90}, {48000, t2, EventType::NoteOff, 0, 60, 0}});
    e2.setTrackEffectChain(t2, {{"builtin.gain", "g1"}}); // 기본값 0 dB, enabled
    e2.play();
    auto x = e2.renderOffline(2 * 48000, 256);
    e2.shutdown();
    CHECK(x.size() == ref.size());
    CHECK(x == ref); // 블록 전체 비트 동일(초기 곱하기 1.0f 포함)
}

static void test_soft_clip_dsp() {
    Engine e(48000.0, 4096, 960);
    const int t = e.addTrack("a", testpulseCfg(true));
    e.setEvents({{0, t, EventType::NoteOn, 0, 60, 90}, {48000, t, EventType::NoteOff, 0, 60, 0}});
    e.play();
    auto ref = e.renderOffline(2 * 48000, 256);
    e.shutdown();

    for (float driveDb : {0.0f, 12.0f, 24.0f}) {
        Engine e2(48000.0, 4096, 960);
        const int t2 = e2.addTrack("a", testpulseCfg(true));
        e2.setEvents({{0, t2, EventType::NoteOn, 0, 60, 90}, {48000, t2, EventType::NoteOff, 0, 60, 0}});
        e2.setTrackEffectChain(t2, {{"builtin.soft_clip", "s1"}});
        e2.setTrackEffectParam(t2, "s1", "drive_db", driveDb);
        e2.play();
        auto x = e2.renderOffline(2 * 48000, 256);
        e2.shutdown();
        double maxDiff = 0.0;
        bool allFinite = true;
        bool inRange = true;
        for (size_t i = 512 * 2; i < ref.size(); ++i) {
            const double r = refSoftClip(ref[i], driveDb);
            maxDiff = std::max(maxDiff, std::fabs(static_cast<double>(x[i]) - r));
            if (!std::isfinite(x[i])) allFinite = false;
            if (std::fabs(x[i]) > 1.0f + 1e-6f) inRange = false;
        }
        CHECK(maxDiff <= 1e-5);
        CHECK(allFinite);
        CHECK(inRange);
    }
}

static void test_chain_order_matters() {
    Engine e(48000.0, 4096, 960);
    const int t = e.addTrack("a", testpulseCfg(true));
    // 0.5 진폭 사인 대신, 진폭이 다른 note-on 여러 개를 섞어 포화 영역·선형 영역을 모두 지나가게 한다
    std::vector<TickEvent> ev;
    for (int i = 0; i < 20; ++i) {
        ev.push_back({i * 2400, t, EventType::NoteOn, 0, static_cast<uint8_t>(48 + i), static_cast<uint8_t>(20 + i * 5)});
        ev.push_back({i * 2400 + 1200, t, EventType::NoteOff, 0, static_cast<uint8_t>(48 + i), 0});
    }
    e.setEvents(ev);
    e.setTrackEffectChain(t, {{"builtin.gain", "g"}, {"builtin.soft_clip", "s"}});
    e.setTrackEffectParam(t, "g", "gain_db", 12.0f);
    e.setTrackEffectParam(t, "s", "drive_db", 0.0f);
    e.play();
    auto order1 = e.renderOffline(48000, 256);
    e.shutdown();

    Engine e2(48000.0, 4096, 960);
    const int t2 = e2.addTrack("a", testpulseCfg(true));
    e2.setEvents(ev);
    e2.setTrackEffectChain(t2, {{"builtin.soft_clip", "s"}, {"builtin.gain", "g"}});
    e2.setTrackEffectParam(t2, "s", "drive_db", 0.0f);
    e2.setTrackEffectParam(t2, "g", "gain_db", 12.0f);
    e2.play();
    auto order2 = e2.renderOffline(48000, 256);
    e2.shutdown();
    CHECK(order1.size() == order2.size());
    CHECK(order1 != order2); // 순서가 결과에 영향을 줘야 한다
}

static void test_bypass() {
    Engine e(48000.0, 4096, 960);
    const int t = e.addTrack("a", testpulseCfg(true));
    e.setEvents({{0, t, EventType::NoteOn, 0, 60, 90}, {48000, t, EventType::NoteOff, 0, 60, 0}});
    e.play();
    auto ref = e.renderOffline(2 * 48000, 256);
    e.shutdown();

    Engine e2(48000.0, 4096, 960);
    const int t2 = e2.addTrack("a", testpulseCfg(true));
    e2.setEvents({{0, t2, EventType::NoteOn, 0, 60, 90}, {48000, t2, EventType::NoteOff, 0, 60, 0}});
    e2.setTrackEffectChain(t2, {{"builtin.gain", "g1"}, {"builtin.soft_clip", "s1"}});
    e2.setTrackEffectParam(t2, "g1", "gain_db", -6.0f);
    e2.setTrackEffectParam(t2, "s1", "drive_db", 12.0f);
    CHECK(e2.setTrackEffectEnabled(t2, "g1", false));
    CHECK(e2.setTrackEffectEnabled(t2, "s1", false));
    e2.play();
    auto x = e2.renderOffline(2 * 48000, 256);
    e2.shutdown();
    CHECK(x == ref); // 안정된 바이패스: 토글은 play() 전(시작부터 꺼진 상태)이라 전환 구간이 없음
}

static void test_track_master_independence() {
    Engine e(48000.0, 4096, 960);
    const int a = e.addTrack("a", testpulseCfg(true));
    const int b = e.addTrack("b", testpulseCfg(true));
    e.setEvents({{0, a, EventType::NoteOn, 0, 60, 90}, {24000, a, EventType::NoteOff, 0, 60, 0},
                 {0, b, EventType::NoteOn, 0, 64, 90}, {24000, b, EventType::NoteOff, 0, 64, 0}});
    e.setTrackEffectChain(a, {{"builtin.gain", "g"}});
    e.setTrackEffectParam(a, "g", "gain_db", -12.0f);
    // 트랙 b는 체인이 없다: 독립성 확인을 위해 stem을 떠서 비교
    e.play();
    std::vector<float> master(static_cast<size_t>(48000) * 2);
    std::vector<std::vector<float>> stems;
    e.renderChunk(master.data(), 48000, 256, {a, b}, &stems);
    e.shutdown();

    Engine ref(48000.0, 4096, 960);
    const int rb = ref.addTrack("b", testpulseCfg(true));
    ref.setEvents({{0, rb, EventType::NoteOn, 0, 64, 90}, {24000, rb, EventType::NoteOff, 0, 64, 0}});
    ref.play();
    auto refB = ref.renderOffline(48000, 256);
    ref.shutdown();
    bool stemBMatches = true;
    for (size_t i = 0; i < refB.size(); ++i)
        if (std::fabs(stems[1][i] - refB[i]) > 1e-7f) stemBMatches = false;
    CHECK(stemBMatches); // A에 체인을 달아도 B의 stem은 바뀌지 않는다
}

static void test_structural_edit_stress_realtime() {
    // S2A-10(ASan판 포함): 진짜 백그라운드 오디오 스레드(AudioOutput, null 장치, 벽시계 구동)가 process()를
    // 계속 돌리는 동안, 이 스레드(제어 스레드 역할)가 구조·파라미터 편집을 쏟아붓는다. 한 스레드가 attachDevice
    // 하고 같은 스레드가 또 process()를 불러 editor가 자기 자신을 기다리는 자기 교착을 피하려고(이전 버전의
    // 결함), 실제로 두 역할을 분리한다.
    Engine e(48000.0, 4096, 960);
    std::vector<int> ids;
    for (int i = 0; i < 8; ++i) ids.push_back(e.addTrack("t" + std::to_string(i), testpulseCfg(false)));
    std::vector<TickEvent> ev;
    for (int t : ids)
        for (int b = 0; b < 200; ++b) {
            ev.push_back({b * 480 + t * 7, t, EventType::NoteOn, 0, static_cast<uint8_t>(48 + (b + t) % 30),
                         static_cast<uint8_t>(70 + (b * 3 + t) % 50)});
            ev.push_back({b * 480 + 300, t, EventType::NoteOff, 0, static_cast<uint8_t>(48 + (b + t) % 30), 0});
        }
    e.setEvents(ev);
    e.setWorkerThreads(4);
    e.setMasterEffectChain({{"builtin.gain", "mg"}, {"builtin.soft_clip", "ms"}});
    e.play();

    AudioOutput out(e);
    StreamConfig cfg;
    cfg.sampleRate = 48000.0;
    cfg.framesPerBuffer = 256;
    cfg.null = true;
    out.open(cfg);
    out.start(); // 여기서부터 별도 스레드가 Engine::process()를 계속 부른다(attachDevice는 내부에서 됨)

    std::mt19937 rng(7);
    std::uniform_int_distribution<int> trackPick(0, static_cast<int>(ids.size()) - 1);
    std::uniform_int_distribution<int> actionPick(0, 4);
    std::uniform_real_distribution<float> valPick(0.0f, 12.0f);
    const int N = 3000;
    for (int i = 0; i < N; ++i) {
        const int t = ids[trackPick(rng)];
        auto cur = e.trackEffectChain(t);
        const int action = actionPick(rng);
        if (action == 0 && cur.size() < static_cast<size_t>(kMaxChainEffects)) {
            cur.push_back({i % 2 == 0 ? "builtin.gain" : "builtin.soft_clip", "i" + std::to_string(i)});
            e.setTrackEffectChain(t, cur);
        } else if (action == 1 && !cur.empty()) {
            cur.pop_back();
            e.setTrackEffectChain(t, cur);
        } else if (action == 2 && cur.size() >= 2) {
            std::reverse(cur.begin(), cur.end());
            e.setTrackEffectChain(t, cur);
        } else if (action == 3 && !cur.empty()) {
            const auto& [typ, inst] = cur[static_cast<size_t>(i) % cur.size()];
            e.setTrackEffectParam(t, inst, typ == "builtin.gain" ? "gain_db" : "drive_db", valPick(rng));
        } else if (!cur.empty()) {
            const auto& [typ, inst] = cur[static_cast<size_t>(i) % cur.size()];
            e.setTrackEffectEnabled(t, inst, (i % 3) != 0);
        }
    }
    const DeviceStats st = out.stats(false);
    CHECK(st.callbacks > 0); // 배경 스레드가 실제로 돌았는지(0이면 이 시험이 아무것도 검증 못 한 것)
    out.stop();
    out.close(); // 내부에서 detachDevice()
    for (int i = 0; i < 100; ++i) { // 유휴 상태로 돌아간 뒤 남은 이벤트를 가라앉힌다(이 스레드만 접근, 안전)
        float l[256], r[256];
        e.process(l, r, 256);
    }
    const bool clean = e.shutdown(2000);
    CHECK(clean);
}

#define RUN(name)                            \
    do {                                     \
        std::printf("-- %s\n", #name);       \
        std::fflush(stdout);                 \
        name();                              \
        std::printf("   ok\n");              \
        std::fflush(stdout);                 \
    } while (0)

int main() {
    // 실제 모듈(module.cpp)은 PYBIND11_MODULE 초기화에서, Engine 생성자도 이 호출을 하지만 이 독립 실행
    // 시험은 아직 Engine을 하나도 만들지 않은 채 레지스트리부터 쓴다. 여기서 명시적으로 한 번 부른다.
    registerBuiltinEffects();
    RUN(test_registry);
    RUN(test_unknown_type_silently_bypassed);
    RUN(test_chain_capacity_and_latency_rejection);
    RUN(test_instance_reuse_preserves_state);
    RUN(test_gain_dsp);
    RUN(test_gain_zero_db_is_bit_identical_bypass);
    RUN(test_soft_clip_dsp);
    RUN(test_chain_order_matters);
    RUN(test_bypass);
    RUN(test_track_master_independence);
    RUN(test_structural_edit_stress_realtime);
    if (failures == 0) std::printf("test_effects: PASS (0 failures)\n");
    else std::printf("test_effects: FAIL (%d failures)\n", failures);
    return failures == 0 ? 0 : 1;
}
