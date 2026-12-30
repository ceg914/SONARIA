#include "engine.hpp"
#include "dsp_util.hpp"

#include <algorithm>
#include <map>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <exception>
#include <stdexcept>
#include <thread>

#if defined(__SSE__) || defined(_M_X64) || defined(_M_IX86)
#include <xmmintrin.h>
#define SONARIA_HAS_MXCSR 1
#endif
#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#elif defined(__linux__)
#include <pthread.h>
#include <sched.h>
#endif

static_assert(
#if defined(_MSVC_LANG)
    _MSVC_LANG >= 202002L,
#else
    __cplusplus >= 202002L,
#endif
    "SONARIA 엔진은 C++20으로 빌드해야 합니다");

namespace sonaria {

namespace {
constexpr int kBlockEventCapacity = 4096;
constexpr size_t kPendingCapacity = 16384;
constexpr size_t kReleaseCapacity = 65536;
constexpr int kOfflineWatchdogMs = 10000;
inline bool eventLess(const SeqEvent& a, const SeqEvent& b) {
    if (a.sample != b.sample) return a.sample < b.sample;
    if (a.ev.type != b.ev.type) return static_cast<int>(a.ev.type) < static_cast<int>(b.ev.type);
    return a.order < b.order;
}
inline int32_t controllerDefault(int key) { return key == 11 ? 127 : key == 7 ? 100 : key == 10 ? 64 : 0; }

inline BlockEvent controllerEvent(int key, int32_t value) {
    BlockEvent e;
    if (key == 128) {
        e.type = EventType::PitchBend;
        e.bend = value;
    } else {
        e.type = EventType::Controller;
        e.data1 = static_cast<uint8_t>(key);
        e.data2 = static_cast<uint8_t>(value);
    }
    return e;
}

template <typename P>
inline bool pendingLater(const P& a, const P& b) {
    if (a.d != b.d) return a.d > b.d;
    if (a.ev.type != b.ev.type) return static_cast<int>(a.ev.type) > static_cast<int>(b.ev.type);
    return a.seq > b.seq;
}
inline void storeMax(std::atomic<float>& a, float v) {
    if (v > a.load(std::memory_order_relaxed)) a.store(v, std::memory_order_relaxed);
}

// 작업 청구 값: 세대(28) | 프레임(15) | 작업 수(7) | 다음 인덱스(7)
inline uint64_t packClaim(uint32_t gen, int frames, int n, int idx) {
    return (static_cast<uint64_t>(gen & 0x0FFFFFFFu) << 29) | (static_cast<uint64_t>(frames & 0x7FFF) << 14) |
           (static_cast<uint64_t>(n & 0x7F) << 7) | static_cast<uint64_t>(idx & 0x7F);
}
inline uint32_t claimGen(uint64_t c) { return static_cast<uint32_t>((c >> 29) & 0x0FFFFFFFu); }
inline int claimFrames(uint64_t c) { return static_cast<int>((c >> 14) & 0x7FFF); }
inline int claimN(uint64_t c) { return static_cast<int>((c >> 7) & 0x7F); }
inline int claimIdx(uint64_t c) { return static_cast<int>(c & 0x7F); }

// denormal을 0으로 처리(FTZ/DAZ). 호출 스레드의 MXCSR을 블록 처리 동안만 바꾸고 되돌린다.
struct ScopedFlushDenormals {
#if SONARIA_HAS_MXCSR
    unsigned int saved;
    ScopedFlushDenormals() : saved(_mm_getcsr()) { _mm_setcsr(saved | 0x8040u); }
    ~ScopedFlushDenormals() { _mm_setcsr(saved); }
#endif
};

inline void cpuRelax() {
#if SONARIA_HAS_MXCSR
    _mm_pause();
#else
    std::this_thread::yield();
#endif
}

// 작업 스레드 실시간 우선순위. Windows: MMCSS "Pro Audio"(avrt.dll을 동적으로 불러 링크 의존을 만들지 않음),
// Linux: SCHED_FIFO(권한이 없으면 실패). 실패해도 일반 우선순위로 동작한다.
bool applyThreadRealtime() {
#if defined(_WIN32)
    HMODULE h = LoadLibraryW(L"avrt.dll");
    if (!h) return false;
    using Fn = HANDLE(WINAPI*)(LPCWSTR, LPDWORD);
    auto fn = reinterpret_cast<Fn>(reinterpret_cast<void*>(GetProcAddress(h, "AvSetMmThreadCharacteristicsW")));
    if (!fn) return false;
    DWORD idx = 0;
    return fn(L"Pro Audio", &idx) != nullptr;
#elif defined(__linux__)
    sched_param sp{};
    sp.sched_priority = 70;
    return pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp) == 0;
#else
    return false;
#endif
}
} // namespace

Engine::Engine(double sampleRate, int maxBlock, int ppq)
    : sampleRate_(sampleRate), maxBlock_(maxBlock), ppq_(ppq), tempo_(ppq, sampleRate) {
    if (maxBlock < 16 || maxBlock > 16384) throw std::invalid_argument("maxBlock은 16~16384 범위여야 합니다");
    initMeters();
    registerBuiltinEffects(); // 프로세스 전역 레지스트리, 여러 번 불러도 안전(같은 내용으로 덮어씀)
    ownedSet_ = std::make_unique<TrackSet>();
    ownedTimeline_ = std::make_unique<Timeline>(ppq, sampleRate);
    activeSet_ = ownedSet_.get();
    activeTimeline_ = ownedTimeline_.get();
    pending_.resize(kPendingCapacity);
    releases_.resize(kReleaseCapacity);
}

Engine::~Engine() {
    shutdown_.store(true);
    if (!stopWorkers(10000)) {
        // 작업 스레드가 백엔드 안에서 돌아오지 않는다. shutdown()이 false면 소유자가 엔진을 해제하지 않아야 하므로 여기까지
        // 오면 안 된다. 스레드를 떼고 멤버를 해제하면 나중에 엉뚱한 곳에서 죽으므로(TD-71) 원인이 보이는 자리에서 멈춘다.
        std::fputs("SONARIA: 작업 스레드가 멈추지 않은 엔진을 해제하려 했습니다. shutdown()이 false면 엔진을 해제하면 안 됩니다\n", stderr);
        std::terminate();
    }
    pendingTimeline_.exchange(nullptr);
    pendingSet_.exchange(nullptr);
}

bool Engine::shutdown(int timeoutMs) {
    shutdown_.store(true);
    return stopWorkers(timeoutMs);
}

void Engine::ensureAlive() const {
    if (shutdown_.load()) throw std::runtime_error("엔진이 이미 종료되었습니다");
}

// 오프라인 렌더의 블록 사이에서만 부른다. 덜 된 결과를 성공으로 돌려주지 않도록 예외로 멈춘다(TD-81).
void Engine::checkRenderStop() const {
    if (shutdown_.load(std::memory_order_relaxed)) throw std::runtime_error("엔진이 종료되어 렌더를 멈췄습니다");
}

void Engine::requireTrack(int id) const {
    if (id < 0 || id >= kMaxTracks || !((trackMask_.load(std::memory_order_acquire) >> id) & 1u))
        throw std::out_of_range("없는 트랙 ID: " + std::to_string(id));
}

// ------------------------------------------------------------------ 제어 스레드: 스냅샷 게시
void Engine::waitForAudioAck(uint64_t generation, bool isSet) {
    using namespace std::chrono;
    const auto deadline = steady_clock::now() + milliseconds(2000);
    auto& ack = isSet ? setAck_ : timelineAck_;
    while (deviceActive_.load()) {
        if (ack.load(std::memory_order_acquire) >= generation) return;
        if (steady_clock::now() > deadline) return;
        std::this_thread::sleep_for(milliseconds(1));
    }
    adoptPending();
}

void Engine::adoptPending() noexcept {
    if (TrackSet* set = pendingSet_.exchange(nullptr, std::memory_order_acq_rel)) {
        activeSet_ = set;
        setAck_.store(set->generation, std::memory_order_release);
    }
    if (Timeline* t = pendingTimeline_.exchange(nullptr, std::memory_order_acq_rel)) {
        const Timeline* old = activeTimeline_;
        activeTimeline_ = t;
        applyLoopSamples();
        if (playing_) {
            rescheduleAfterSwap(old);
            chaseAfterSwap_ = true; // 블록 이벤트를 비운 뒤에 보낸다(process)
        } else {
            evIndex_ = 0;
            if (!(old->tempo.points() == t->tempo.points()) && transportSong_ > 0)
                transportSong_ = t->tempo.tickToSampleClamped(old->tempo.sampleToTickClamped(transportSong_));
        }
        timelineAck_.store(t->generation, std::memory_order_release);
    }
    if (EffectChain* mc = pendingMasterChain_.exchange(nullptr, std::memory_order_acq_rel)) {
        activeMasterChain_ = mc;
        masterChainAck_.store(mc->generation, std::memory_order_release);
    }
    adoptRouting();
}

void Engine::collectGarbage() {
    const uint64_t sAck = setAck_.load(std::memory_order_acquire);
    const uint64_t tAck = timelineAck_.load(std::memory_order_acquire);
    const bool idle = !deviceActive_.load();
    auto erase = [&](auto& vec, uint64_t ack) {
        vec.erase(std::remove_if(vec.begin(), vec.end(), [&](auto& g) { return idle || g.first <= ack; }), vec.end());
    };
    if (idle) adoptPending();
    // 마감을 넘겨 작업 스레드가 아직 렌더 중인 트랙은 끝날 때까지 해제하지 않는다
    graveyard_.erase(std::remove_if(graveyard_.begin(), graveyard_.end(),
                                    [&](auto& g) {
                                        const Track& t = *g.second;
                                        const bool busy = t.late.load(std::memory_order_acquire) &&
                                                          t.doneGen.load(std::memory_order_acquire) !=
                                                              t.lateGen.load(std::memory_order_acquire);
                                        return (idle || g.first <= sAck) && !busy;
                                    }),
                     graveyard_.end());
    erase(setGraveyard_, sAck);
    erase(tlGraveyard_, tAck);
}

void Engine::publishTrackSet() {
    auto set = std::make_unique<TrackSet>();
    for (auto& t : owned_) set->slots[t->id] = t.get();
    set->generation = nextGeneration_++;
    const uint64_t gen = set->generation;
    TrackSet* raw = set.get();
    setGraveyard_.emplace_back(gen, std::move(ownedSet_));
    ownedSet_ = std::move(set);
    pendingSet_.exchange(raw, std::memory_order_acq_rel);
    waitForAudioAck(gen, true);
    collectGarbage();
}

void Engine::publishTimeline(std::unique_ptr<Timeline> tl) {
    // 지금까지 쓴 컨트롤러가 새 타임라인에 없으면 기본값 항목으로 남긴다. 레인을 지워도 마지막 값이 악기에 남지 않는다
    for (const auto& c : ownedTimeline_->ctrl)
        if (std::none_of(tl->ctrl.begin(), tl->ctrl.end(), [&](const auto& n) { return n.track == c.track && n.key == c.key; }))
            tl->ctrl.push_back({c.track, c.key, c.def, 0, c.def});
    tl->generation = nextGeneration_++;
    const uint64_t gen = tl->generation;
    Timeline* raw = tl.get();
    tlGraveyard_.emplace_back(gen, std::move(ownedTimeline_));
    ownedTimeline_ = std::move(tl);
    pendingTimeline_.exchange(raw, std::memory_order_acq_rel);
    waitForAudioAck(gen, false);
    collectGarbage();
}

void Engine::attachDevice() {
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (deviceActive_.load()) throw std::runtime_error("이미 다른 장치가 엔진에 연결되어 있습니다");
    adoptPending();
    deviceActive_.store(true);
}

void Engine::detachDevice() {
    std::lock_guard<std::mutex> lk(controlMutex_);
    deviceActive_.store(false);
    adoptPending();
    collectGarbage();
}

// ------------------------------------------------------------------ 제어 스레드: 트랙
int Engine::addTrack(const std::string& name, const BackendConfig& cfg) {
    ensureAlive();
    auto backend = createBackend(cfg, sampleRate_, maxBlock_); // 음원 로딩은 잠금 밖(다른 제어 호출을 막지 않음)
    std::lock_guard<std::mutex> lk(controlMutex_);
    int id = -1;
    for (int i = 0; i < kMaxTracks; ++i) {
        bool used = std::any_of(owned_.begin(), owned_.end(), [&](auto& t) { return t->id == i; });
        if (!used) { id = i; break; }
    }
    if (id < 0) throw std::runtime_error("트랙 수 한도(64)를 초과했습니다");
    auto t = std::make_unique<Track>();
    t->id = id;
    t->name = name;
    t->info = backend->info();
    t->isAudio = cfg.kind == "audio";
    t->isBus = cfg.kind == "bus";
    t->preL.assign(maxBlock_, 0.0f);
    t->preR.assign(maxBlock_, 0.0f);
    t->backend = std::move(backend);
    t->bufL.assign(maxBlock_, 0.0f);
    t->bufR.assign(maxBlock_, 0.0f);
    t->blockEvents.assign(kBlockEventCapacity, BlockEvent{});
    t->deferred.assign(kBlockEventCapacity, BlockEvent{});
    owned_.push_back(std::move(t));
    comp_[id].reset();
    ctl_[id].gainDb.store(0.0f);
    ctl_[id].pan.store(0.0f);
    ctl_[id].mute.store(false);
    meterTrack_[id * 2].store(0.0f);
    meterTrack_[id * 2 + 1].store(0.0f);
    publishTrackSet();
    refreshRouting();
    trackMask_.fetch_or(uint64_t(1) << id, std::memory_order_acq_rel);
    return id;
}

void Engine::removeTrack(int id) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    auto it = std::find_if(owned_.begin(), owned_.end(), [&](auto& t) { return t->id == id; });
    if (it == owned_.end()) throw std::out_of_range("없는 트랙 ID: " + std::to_string(id));
    trackMask_.fetch_and(~(uint64_t(1) << id), std::memory_order_acq_rel);
    std::unique_ptr<Track> victim = std::move(*it);
    owned_.erase(it);
    comp_[id].reset();
    std::erase_if(automationSpecs_, [&](const auto& a) { return a.track == id || a.sendTo == id; });
    graveyard_.emplace_back(nextGeneration_, std::move(victim));
    publishTrackSet();
    refreshRouting();
}

void Engine::clearAll() {
    ensureAlive();
    sendCommand({CmdType::Stop});
    sendCommand({CmdType::Panic});
    Command seek{CmdType::Seek};
    seek.a = 0;
    sendCommand(seek);
    Command loop{CmdType::Loop};
    loop.flag = false;
    sendCommand(loop);
    std::lock_guard<std::mutex> lk(controlMutex_);
    trackMask_.store(0, std::memory_order_release);
    for (auto& t : owned_) graveyard_.emplace_back(nextGeneration_, std::move(t));
    owned_.clear();
    for (auto& c : comp_) c.reset();
    tickEvents_.clear();
    regionSpecs_.clear();
    automationSpecs_.clear();
    audioBuffers_.clear();
    tempo_.setPoints({TempoPoint{0, 120.0}});
    // STEP 2 ADDENDUM: 마스터 인서트 체인도 비운다. 트랙 체인은 Track 객체가 소유자라 graveyard로 가면서
    // 같이 사라지지만, 마스터 체인은 트랙과 무관한 엔진 레벨 상태라 여기서 직접 비워야 한다(비우지 않으면
    // 새 프로젝트를 열 때 — 또는 아무 프로젝트도 없을 때 — 옛 마스터 체인이 그대로 남는다).
    {
        auto chain = std::make_unique<EffectChain>();
        chain->generation = nextGeneration_++;
        EffectChain* raw = chain.get();
        masterChainGraveyard_.emplace_back(chain->generation, std::move(ownedMasterChain_));
        ownedMasterChain_ = std::move(chain);
        pendingMasterChain_.exchange(raw, std::memory_order_acq_rel);
    }
    publishTrackSet();
    refreshRouting();
    publishTimeline(compile({}));
}

std::vector<TrackState> Engine::tracks() const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    std::vector<TrackState> v;
    for (auto& t : owned_) {
        TrackState s;
        s.id = t->id;
        s.name = t->name;
        s.info = t->info;
        s.gainDb = ctl_[t->id].gainDb.load();
        s.pan = ctl_[t->id].pan.load();
        s.mute = ctl_[t->id].mute.load();
        s.peak = t->peak.exchange(0.0f);
        s.activeVoices = t->backend->activeVoices();
        s.sampleFailures = t->backend->sampleFailures();
        if (const auto& c = comp_[t->id]) {
            s.compensationEnabled = c->enabled;
            s.compensationMax = *std::max_element(c->noteShift.begin(), c->noteShift.end());
            s.controllerShift = c->controllerShift;
        }
        v.push_back(std::move(s));
    }
    return v;
}

void Engine::setTrackGainDb(int id, float db) {
    if (!std::isfinite(db) || db > 24.0f) throw std::invalid_argument("게인은 유한값이고 +24 dB 이하여야 합니다");
    requireTrack(id);
    ctl_[id].gainDb.store(db <= -144.0f ? -144.0f : db);
    Command c{CmdType::Gain};
    c.track = id;
    c.f = dbToLin(db);
    sendCommand(c);
}
void Engine::setTrackPan(int id, float pan) {
    if (!std::isfinite(pan) || pan < -1.0f || pan > 1.0f) throw std::invalid_argument("팬은 -1..1 범위여야 합니다");
    requireTrack(id);
    ctl_[id].pan.store(pan);
    Command c{CmdType::Pan};
    c.track = id;
    c.f = pan;
    sendCommand(c);
}
void Engine::setTrackMute(int id, bool mute) {
    requireTrack(id);
    ctl_[id].mute.store(mute);
    Command c{CmdType::Mute};
    c.track = id;
    c.flag = mute;
    sendCommand(c);
}
void Engine::setMasterGainDb(float db) {
    if (!std::isfinite(db) || db > 24.0f) throw std::invalid_argument("마스터 게인 값이 올바르지 않습니다");
    masterGain_.store(dbToLin(db));
}

void Engine::setTrackCompensation(int id, const std::vector<int32_t>& noteShift, bool enabled, int32_t controllerShift) {
    ensureAlive();
    if (noteShift.size() != size_t(128 * kVelBands))
        throw std::invalid_argument("보정 표는 128 × 8개 값이어야 합니다(음높이 × velocity 대역)");
    const int32_t limit = static_cast<int32_t>(sampleRate_); // 1초 상한
    for (int32_t v : noteShift)
        if (v < 0 || v > limit) throw std::invalid_argument("보정량은 0 이상 1초 이하여야 합니다");
    if (controllerShift > limit) throw std::invalid_argument("controllerShift가 너무 큽니다");
    auto table = std::make_shared<CompensationTable>();
    table->enabled = enabled;
    std::copy(noteShift.begin(), noteShift.end(), table->noteShift.begin());
    if (controllerShift < 0) {
        std::vector<int32_t> nz;
        for (int32_t v : noteShift)
            if (v > 0) nz.push_back(v);
        std::sort(nz.begin(), nz.end());
        table->controllerShift = nz.empty() ? 0 : nz[nz.size() / 2];
    } else {
        table->controllerShift = controllerShift;
    }
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (std::none_of(owned_.begin(), owned_.end(), [&](auto& t) { return t->id == id; }))
        throw std::out_of_range("없는 트랙 ID: " + std::to_string(id));
    comp_[id] = table;
    publishTimeline(compile(tickEvents_));
}

// ------------------------------------------------------------------ 제어 스레드: 인서트 이펙터 체인(STEP 2 ADDENDUM)
// controlMutex_를 거는 쪽에서만 owned_를 건드리므로, trackRef는 그 잠금이 걸린 채로만 부른다.
Engine::Track& Engine::trackRef(int id) {
    auto it = std::find_if(owned_.begin(), owned_.end(), [&](auto& t) { return t->id == id; });
    if (it == owned_.end()) throw std::out_of_range("없는 트랙 ID: " + std::to_string(id));
    return **it;
}
const Engine::Track& Engine::trackRef(int id) const {
    auto it = std::find_if(owned_.begin(), owned_.end(), [&](auto& t) { return t->id == id; });
    if (it == owned_.end()) throw std::out_of_range("없는 트랙 ID: " + std::to_string(id));
    return **it;
}

// 장치가 돌고 있으면(deviceActive_) 오디오 스레드가 controlMutex_ 없이 renderTrack을 부르므로 ack를
// 기다린다(기존 waitForAudioAck와 같은 방식). 장치가 없으면(유휴 또는 controlMutex_를 쥔 오프라인 렌더 중)
// 아무도 동시에 renderTrack을 부르지 않으므로 바로 받아간다.
void Engine::waitForTrackChainAck(Track& t, uint64_t gen) {
    using namespace std::chrono;
    const auto deadline = steady_clock::now() + milliseconds(2000);
    while (deviceActive_.load()) {
        if (t.chainAck.load(std::memory_order_acquire) >= gen) return;
        if (steady_clock::now() > deadline) return;
        std::this_thread::sleep_for(milliseconds(1));
    }
    if (EffectChain* nc = t.pendingChain.exchange(nullptr, std::memory_order_acq_rel)) {
        t.activeChain = nc;
        t.chainAck.store(nc->generation, std::memory_order_release);
    }
}

// 기존 Track 그레이브야드와 같은 규칙: 이 트랙이 아직 "late"(작업 스레드가 옛 체인으로 렌더 중일 수 있음)면
// 지우지 않고 다음 기회로 미룬다.
void Engine::collectTrackChainGarbage(Track& t) {
    const bool idle = !deviceActive_.load();
    if (idle) { // 안전망: wait 쪽에서 이미 받아갔겠지만, 장치 없이 바로 이 함수만 불렸을 경우를 대비
        if (EffectChain* nc = t.pendingChain.exchange(nullptr, std::memory_order_acq_rel)) {
            t.activeChain = nc;
            t.chainAck.store(nc->generation, std::memory_order_release);
        }
    }
    const uint64_t ack = t.chainAck.load(std::memory_order_acquire);
    const bool busy = t.late.load(std::memory_order_acquire) &&
                      t.doneGen.load(std::memory_order_acquire) != t.lateGen.load(std::memory_order_acquire);
    if (busy) return;
    t.chainGraveyard.erase(std::remove_if(t.chainGraveyard.begin(), t.chainGraveyard.end(),
                                          [&](auto& g) { return idle || g.first <= ack; }),
                           t.chainGraveyard.end());
}

void Engine::waitForMasterChainAck(uint64_t gen) {
    using namespace std::chrono;
    const auto deadline = steady_clock::now() + milliseconds(2000);
    while (deviceActive_.load()) {
        if (masterChainAck_.load(std::memory_order_acquire) >= gen) return;
        if (steady_clock::now() > deadline) return;
        std::this_thread::sleep_for(milliseconds(1));
    }
    adoptPending(); // 마스터 체인은 항상 오디오 스레드 쪽(adoptPending)에서만 교체한다. 유휴면 여기서 받아간다
}

void Engine::collectMasterChainGarbage() {
    const uint64_t ack = masterChainAck_.load(std::memory_order_acquire);
    const bool idle = !deviceActive_.load();
    masterChainGraveyard_.erase(std::remove_if(masterChainGraveyard_.begin(), masterChainGraveyard_.end(),
                                               [&](auto& g) { return idle || g.first <= ack; }),
                               masterChainGraveyard_.end());
}

std::vector<EffectSpec> Engine::chainToSpec(const EffectChain* c) {
    std::vector<EffectSpec> out;
    if (!c) return out;
    out.reserve(c->items.size());
    for (const auto& it : c->items) out.push_back(EffectSpec{it.typeId, it.instanceId});
    return out;
}

void Engine::setTrackEffectChain(int id, const std::vector<EffectSpec>& spec) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    Track& t = trackRef(id);
    ProcessSpec ps{sampleRate_, maxBlock_};
    auto chain = buildEffectChain(spec, t.ownedChain.get(), ps); // 검증 실패 시 예외, t는 바뀌지 않음
    const int was = t.ownedChain ? t.ownedChain->latencySamples() : 0;
    const bool moved = was != chain->latencySamples(); // 지연이 달라지면 다른 트랙의 지연선도 새로 만든다
    Duck duck(*this, moved ? ownedTracks() : std::vector<Track*>{&t}, false, moved && ownedRouting_ ? ownedRouting_->latency : 0);
    chain->generation = nextGeneration_++;
    const uint64_t gen = chain->generation;
    EffectChain* raw = chain.get();
    t.chainGraveyard.emplace_back(gen, std::move(t.ownedChain));
    t.ownedChain = std::move(chain);
    t.pendingChain.exchange(raw, std::memory_order_acq_rel);
    waitForTrackChainAck(t, gen);
    collectTrackChainGarbage(t);
    refreshRouting(); // 지연이 달라졌으면 경로의 지연 보정도 다시
    duck.settle(t.ownedChain->latencySamples() + (moved && ownedRouting_ ? ownedRouting_->latency : 0));
}

void Engine::setMasterEffectChain(const std::vector<EffectSpec>& spec) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    ProcessSpec ps{sampleRate_, maxBlock_};
    auto chain = buildEffectChain(spec, ownedMasterChain_.get(), ps);
    Duck duck(*this, {}, true, 0);
    chain->generation = nextGeneration_++;
    const uint64_t gen = chain->generation;
    EffectChain* raw = chain.get();
    masterChainGraveyard_.emplace_back(gen, std::move(ownedMasterChain_));
    ownedMasterChain_ = std::move(chain);
    pendingMasterChain_.exchange(raw, std::memory_order_acq_rel);
    waitForMasterChainAck(gen);
    collectMasterChainGarbage();
    duck.settle(ownedMasterChain_->latencySamples());
}

bool Engine::setTrackEffectParam(int id, const std::string& instanceId, const std::string& param, float value) {
    if (!std::isfinite(value)) throw std::invalid_argument("이펙터 파라미터는 유한값이어야 합니다");
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    Track& t = trackRef(id);
    if (!t.ownedChain) return false;
    for (auto& it : t.ownedChain->items)
        if (it.instanceId == instanceId) return it.proc && it.proc->setParam(param, value);
    return false;
}

bool Engine::setMasterEffectParam(const std::string& instanceId, const std::string& param, float value) {
    if (!std::isfinite(value)) throw std::invalid_argument("이펙터 파라미터는 유한값이어야 합니다");
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (!ownedMasterChain_) return false;
    for (auto& it : ownedMasterChain_->items)
        if (it.instanceId == instanceId) return it.proc && it.proc->setParam(param, value);
    return false;
}

bool Engine::setTrackEffectEnabled(int id, const std::string& instanceId, bool on) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    Track& t = trackRef(id);
    if (!t.ownedChain) return false;
    for (auto& it : t.ownedChain->items) {
        if (it.instanceId != instanceId) continue;
        if (!it.proc) return false;
        it.proc->setEnabled(on);
        return true;
    }
    return false;
}

bool Engine::setMasterEffectEnabled(const std::string& instanceId, bool on) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (!ownedMasterChain_) return false;
    for (auto& it : ownedMasterChain_->items) {
        if (it.instanceId != instanceId) continue;
        if (!it.proc) return false;
        it.proc->setEnabled(on);
        return true;
    }
    return false;
}

std::vector<EffectSpec> Engine::trackEffectChain(int id) const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    return chainToSpec(trackRef(id).ownedChain.get());
}

std::vector<EffectSpec> Engine::masterEffectChain() const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    return chainToSpec(ownedMasterChain_.get());
}

float Engine::trackEffectParam(int id, const std::string& instanceId, const std::string& param) const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    const Track& t = trackRef(id);
    if (!t.ownedChain) return 0.0f;
    for (auto& it : t.ownedChain->items)
        if (it.instanceId == instanceId) return it.proc ? it.proc->getParam(param) : 0.0f;
    return 0.0f;
}

float Engine::masterEffectParam(const std::string& instanceId, const std::string& param) const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (!ownedMasterChain_) return 0.0f;
    for (auto& it : ownedMasterChain_->items)
        if (it.instanceId == instanceId) return it.proc ? it.proc->getParam(param) : 0.0f;
    return 0.0f;
}

bool Engine::trackEffectEnabled(int id, const std::string& instanceId) const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    const Track& t = trackRef(id);
    if (!t.ownedChain) return false;
    for (auto& it : t.ownedChain->items)
        if (it.instanceId == instanceId) return it.proc && it.proc->enabled();
    return false;
}

bool Engine::masterEffectEnabled(const std::string& instanceId) const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (!ownedMasterChain_) return false;
    for (auto& it : ownedMasterChain_->items)
        if (it.instanceId == instanceId) return it.proc && it.proc->enabled();
    return false;
}

// ------------------------------------------------------------------ 제어 스레드: 시퀀스
void Engine::setTempoMap(const std::vector<TempoPoint>& points) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    TempoMap backup = tempo_;
    tempo_.setPoints(points);
    try {
        publishTimeline(compile(tickEvents_));
    } catch (...) {
        tempo_ = backup;
        throw;
    }
}

std::unique_ptr<Timeline> Engine::compile(const std::vector<TickEvent>& events) const {
    auto tl = std::make_unique<Timeline>(ppq_, sampleRate_);
    tl->tempo = tempo_;
    tl->events.reserve(events.size());
    uint64_t order = 0;
    for (size_t i = 0; i < events.size(); ++i) {
        const auto& e = events[i];
        if (e.tick < 0) throw std::invalid_argument("음수 tick (이벤트 " + std::to_string(i) + ")");
        if (e.track < 0 || e.track >= kMaxTracks) throw std::invalid_argument("트랙 번호 범위 밖 (이벤트 " + std::to_string(i) + ")");
        if (e.channel > 15) throw std::invalid_argument("MIDI 채널 범위 밖 (이벤트 " + std::to_string(i) + ")");
        if (e.data1 > 127 || e.data2 > 127) throw std::invalid_argument("MIDI 데이터 범위 밖 (이벤트 " + std::to_string(i) + ")");
        if (e.type == EventType::PitchBend && (e.bend < -8192 || e.bend > 8191))
            throw std::invalid_argument("피치 벤드 범위(-8192..8191) 밖 (이벤트 " + std::to_string(i) + ")");
        SeqEvent s;
        s.sample = tempo_.tickToSample(e.tick);
        s.order = order++;
        s.track = e.track;
        s.shift = 0;
        s.ev.type = (e.type == EventType::NoteOn && e.data2 == 0) ? EventType::NoteOff : e.type;
        s.ev.channel = e.channel;
        s.ev.data1 = e.data1;
        s.ev.data2 = e.data2;
        s.ev.bend = e.bend;
        tl->events.push_back(s);
    }
    std::stable_sort(tl->events.begin(), tl->events.end(), eventLess);
    tl->collectControllers();

    // 보정량 배정: note on = 표[음높이][velocity 대역], note off = 짝 note on과 같은 값(길이 보존),
    // CC·벤드 = controllerShift. 같은 음 note off는 다음 note on보다 늦게 디스패치되지 않게 맞춘다.
    auto& evs = tl->events;
    for (auto& s : evs) {
        const auto& table = comp_[s.track];
        if (!table || !table->enabled) continue;
        if (s.ev.type == EventType::NoteOn) s.shift = table->shift(s.ev.data1, s.ev.data2);
        else if (s.ev.type != EventType::NoteOff) s.shift = table->controllerShift;
    }
    // 음 짝짓기: (트랙, 채널, 음높이)별로 시간 순서대로 FIFO. 정렬 키로 묶어 map 없이 처리한다.
    std::vector<uint32_t> idx;
    idx.reserve(evs.size());
    for (uint32_t i = 0; i < evs.size(); ++i)
        if (evs[i].ev.type == EventType::NoteOn || evs[i].ev.type == EventType::NoteOff) idx.push_back(i);
    auto keyOf = [&](uint32_t i) {
        const auto& s = evs[i];
        return (static_cast<uint32_t>(s.track) << 11) | (static_cast<uint32_t>(s.ev.channel) << 7) | s.ev.data1;
    };
    std::stable_sort(idx.begin(), idx.end(), [&](uint32_t a, uint32_t b) { return keyOf(a) < keyOf(b); });
    std::vector<uint32_t> open;
    for (size_t g = 0; g < idx.size();) {
        size_t h = g;
        const uint32_t key = keyOf(idx[g]);
        while (h < idx.size() && keyOf(idx[h]) == key) ++h;
        const auto& table = comp_[evs[idx[g]].track];
        const bool comp = table && table->enabled;
        open.clear();
        size_t head = 0;
        for (size_t k = g; k < h; ++k) {
            auto& s = evs[idx[k]];
            if (s.ev.type == EventType::NoteOn) {
                open.push_back(idx[k]);
                continue;
            }
            if (head >= open.size()) continue; // 짝 없는 note off: 스트림에서 그대로 보낸다(보유 수 검사로 무시될 수 있음)
            SeqEvent& on = evs[open[head++]];
            if (comp) {
                s.shift = on.shift;
                for (size_t m = k + 1; m < h; ++m) {
                    const auto& nxt = evs[idx[m]];
                    if (nxt.ev.type != EventType::NoteOn) continue;
                    const int64_t dOff = s.sample - s.shift, dOn = nxt.sample - nxt.shift;
                    if (dOff > dOn) s.shift = static_cast<int32_t>(s.sample - dOn);
                    break;
                }
            }
            s.paired = true;
            on.offSample = s.sample;
            on.offShift = s.shift;
        }
        g = h;
    }
    int32_t mx = 0;
    for (const auto& s : evs) mx = std::max(mx, s.shift);
    tl->maxShift = mx;
    tl->lastSample = evs.empty() ? 0 : evs.back().sample;

    // 오디오 클립
    for (const auto& r : regionSpecs_) {
        auto it = audioBuffers_.find(r.bufferId);
        if (it == audioBuffers_.end()) throw std::invalid_argument("오디오 클립 원본이 없습니다: " + std::to_string(r.bufferId));
        const AudioBuffer* buf = it->second.get();
        AudioRegion a;
        a.track = r.track;
        a.startTick = r.startTick;
        a.startSample = tempo_.tickToSample(r.startTick);
        a.sourceOffset = std::clamp<int64_t>(r.sourceOffset, 0, buf->frames);
        a.length = std::min<int64_t>(r.length, buf->frames - a.sourceOffset);
        a.gain = dbToLin(r.gainDb);
        a.bufferId = r.bufferId;
        a.buf = buf;
        if (a.length <= 0) continue;
        tl->regions.push_back(a);
        if (std::find(tl->keepAlive.begin(), tl->keepAlive.end(), it->second) == tl->keepAlive.end())
            tl->keepAlive.push_back(it->second);
        tl->lastSample = std::max(tl->lastSample, a.startSample + a.length);
    }
    std::stable_sort(tl->regions.begin(), tl->regions.end(), [](const AudioRegion& a, const AudioRegion& b) {
        return a.track != b.track ? a.track < b.track : a.startSample < b.startSample;
    });
    for (uint32_t i = 0; i < tl->regions.size();) {
        uint32_t j = i;
        while (j < tl->regions.size() && tl->regions[j].track == tl->regions[i].track) ++j;
        tl->regionRange[tl->regions[i].track] = {i, j};
        i = j;
    }
    for (const auto& a : automationSpecs_) {
        if (!a.inst.empty()) {
            Timeline::FxLane f{a.track, effectHash(a.inst.c_str()), effectHash(a.param.c_str()), {}};
            f.lane.linear = a.linear;
            for (const auto& [tick, v] : a.points) f.lane.points.push_back({tempo_.tickToSample(tick), v});
            if (!f.lane.points.empty()) tl->fx.push_back(std::move(f));
            continue;
        }
        if (a.sendTo >= 0) {
            Timeline::SendLane x{a.track, a.sendTo, {}};
            x.lane.linear = a.linear;
            for (const auto& [tick, v] : a.points) x.lane.points.push_back({tempo_.tickToSample(tick), v});
            if (!x.lane.points.empty()) tl->sends.push_back(std::move(x));
            continue;
        }
        auto& lane = a.track < 0 ? tl->autoMaster : (a.pan ? tl->autoPan : tl->autoGain)[a.track];
        lane.linear = a.linear;
        lane.points.clear();
        for (const auto& [tick, v] : a.points) lane.points.push_back({tempo_.tickToSample(tick), v});
    }
    std::stable_sort(tl->fx.begin(), tl->fx.end(), [](const auto& a, const auto& b) { return a.track < b.track; });
    for (uint32_t i = 0; i < tl->fx.size(); ++i) {
        auto& g = tl->fxRange[tl->fx[i].track + 1];
        if (g.first == g.second) g = {i, i};
        g.second = i + 1;
    }
    return tl;
}

float Timeline::AutoLane::at(int64_t song) const noexcept {
    const auto it = std::upper_bound(points.begin(), points.end(), song, [](int64_t s, const AutoPoint& p) { return s < p.sample; });
    if (it == points.begin()) return it->value; // 첫 지점보다 앞이면 첫 값
    const auto& a = *(it - 1);
    if (!linear || it == points.end()) return a.value;
    return a.value + (it->value - a.value) * static_cast<float>(static_cast<double>(song - a.sample) / static_cast<double>(it->sample - a.sample));
}

void Engine::setAutomation(const std::vector<AutomationSpec>& lanes) {
    ensureAlive();
    for (const auto& a : lanes) {
        if (a.track < -1 || a.track >= kMaxTracks || (a.track < 0 && (a.pan || a.sendTo >= 0)) || a.sendTo >= kMaxTracks) throw std::invalid_argument("자동화 트랙 번호 범위 밖");
        int64_t prev = -1;
        for (const auto& [tick, v] : a.points) {
            if (tick <= prev) throw std::invalid_argument("자동화 지점은 0 이상이고 시간순이어야 합니다");
            if (!std::isfinite(v) || (!a.inst.empty() ? false : a.pan ? std::fabs(v) > 1.0f : v > 24.0f)) throw std::invalid_argument("자동화 값이 올바르지 않습니다");
            prev = tick;
        }
    }
    std::lock_guard<std::mutex> lk(controlMutex_);
    auto backup = automationSpecs_;
    automationSpecs_ = lanes;
    try {
        publishTimeline(compile(tickEvents_));
    } catch (...) {
        automationSpecs_ = backup;
        throw;
    }
}

void Engine::setEvents(const std::vector<TickEvent>& events) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    auto tl = compile(events); // 검증 실패면 예외, 기존 타임라인 유지
    tickEvents_ = events;
    publishTimeline(std::move(tl));
}

std::vector<TickEvent> Engine::events() const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    return tickEvents_;
}

int32_t Engine::prerollSamples() const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    return ownedTimeline_ ? ownedTimeline_->maxShift : 0;
}

void Engine::loadAudioBuffer(int id, std::vector<float> interleaved, int channels) {
    ensureAlive();
    if (channels < 1 || channels > 2) throw std::invalid_argument("오디오 클립은 모노 또는 스테레오여야 합니다");
    if (interleaved.size() % static_cast<size_t>(channels)) throw std::invalid_argument("채널 수와 샘플 수가 맞지 않습니다");
    for (float v : interleaved)
        if (!std::isfinite(v)) throw std::invalid_argument("오디오 클립에 유한하지 않은 값이 있습니다");
    auto b = std::make_shared<AudioBuffer>();
    b->channels = channels;
    b->frames = static_cast<int64_t>(interleaved.size() / channels);
    b->data = std::move(interleaved);
    std::lock_guard<std::mutex> lk(controlMutex_);
    audioBuffers_[id] = std::move(b); // 이전 버퍼는 그것을 쓰는 타임라인이 해제될 때 함께 해제된다
}

void Engine::unloadAudioBuffer(int id) {
    std::lock_guard<std::mutex> lk(controlMutex_);
    for (const auto& r : regionSpecs_)
        if (r.bufferId == id) throw std::invalid_argument("배치된 오디오 클립이 쓰는 원본은 내릴 수 없습니다");
    audioBuffers_.erase(id);
}

void Engine::setAudioRegions(const std::vector<RegionSpec>& regions) {
    ensureAlive();
    for (const auto& r : regions) {
        if (r.track < 0 || r.track >= kMaxTracks) throw std::invalid_argument("오디오 클립 트랙 번호 범위 밖");
        if (r.startTick < 0 || r.length <= 0 || r.sourceOffset < 0) throw std::invalid_argument("오디오 클립 위치·길이가 올바르지 않습니다");
        if (!std::isfinite(r.gainDb) || r.gainDb > 24.0f) throw std::invalid_argument("오디오 클립 게인이 올바르지 않습니다");
    }
    std::lock_guard<std::mutex> lk(controlMutex_);
    auto backup = regionSpecs_;
    regionSpecs_ = regions;
    try {
        publishTimeline(compile(tickEvents_));
    } catch (...) {
        regionSpecs_ = backup;
        throw;
    }
}

// ------------------------------------------------------------------ 명령
void Engine::sendCommand(const Command& c) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(commandMutex_);
    if (!commands_.push(c)) throw std::runtime_error("명령 큐가 가득 찼습니다(오디오 스레드 응답 없음)");
}

void Engine::play() { sendCommand({CmdType::Play}); }
void Engine::play(const CountIn& ci) {
    if (ci.beats < 0 || ci.beats > 64) throw std::invalid_argument("카운트인 박 수는 0~64여야 합니다");
    if (ci.beats > 0 && (!(ci.beatSamples >= 1.0) || !std::isfinite(ci.beatSamples)))
        throw std::invalid_argument("카운트인 박 길이가 올바르지 않습니다");
    Command c{CmdType::Play};
    c.a = ci.beats;
    c.x = ci.beatSamples;
    c.c = std::max(1, ci.beatsPerBar);
    c.track = ci.clickTrack;
    sendCommand(c);
}
void Engine::stop() { sendCommand({CmdType::Stop}); }
void Engine::seekSample(int64_t sample) {
    if (sample < 0) throw std::invalid_argument("음수 위치로 이동할 수 없습니다");
    Command c{CmdType::Seek};
    c.a = sample;
    sendCommand(c);
}
void Engine::seekTick(int64_t tick) {
    if (tick < 0) throw std::invalid_argument("음수 위치로 이동할 수 없습니다");
    Command c{CmdType::Seek};
    c.a = tick;
    c.flag = true; // 오디오 스레드가 현재 타임라인의 템포 맵으로 바꾼다
    sendCommand(c);
}
void Engine::setLoopTicks(int64_t startTick, int64_t endTick, bool enabled) {
    if (enabled && (startTick < 0 || endTick <= startTick)) throw std::invalid_argument("루프 구간이 올바르지 않습니다");
    Command c{CmdType::Loop};
    c.a = enabled ? startTick : 0;
    c.b = enabled ? endTick : 0;
    c.flag = enabled;
    sendCommand(c);
}
void Engine::liveNote(int track, int key, int velocity, bool on, int64_t durationSamples) {
    if (track < 0 || track >= kMaxTracks || key < 0 || key > 127 || velocity < 0 || velocity > 127 || durationSamples < 0)
        throw std::invalid_argument("미리 듣기 음표 값이 범위를 벗어났습니다");
    Command c{CmdType::LiveNote};
    c.track = track;
    c.key = key;
    c.vel = velocity;
    c.flag = on;
    c.a = durationSamples;
    sendCommand(c);
}
void Engine::panic() { sendCommand({CmdType::Panic}); }
void Engine::setMetronome(int clickTrack, bool on) {
    Command c{CmdType::Metronome};
    c.track = clickTrack;
    c.flag = on;
    sendCommand(c);
}

EngineStats Engine::stats() const {
    EngineStats s;
    s.blocks = stBlocks_.load();
    s.framesProcessed = stFrames_.load();
    s.droppedEvents = stDropped_.load();
    s.nonFiniteSamples = stNonFinite_.load();
    s.clippedSamples = stClipped_.load();
    s.retriggers = stRetrig_.load();
    s.releasesSent = stReleases_.load();
    s.lateDispatches = stLate_.load();
    s.pendingOverflow = stOverflow_.load();
    s.noteOnsSent = stNoteOns_.load();
    s.noteOffsSent = stNoteOffs_.load();
    s.skippedPastEvents = stSkippedPast_.load();
    s.timelineSwapsPlaying = stSwaps_.load();
    s.workerDeadlineMisses = stDeadline_.load();
    s.trackBlocksDropped = stDropBlocks_.load();
    s.workerTimeouts = stTimeouts_.load();
    s.heldNotes = stHeld_.load();
    s.masterPeak = stMasterPeak_.load();
    return s;
}
void Engine::resetStats() {
    stBlocks_ = 0; stFrames_ = 0; stDropped_ = 0; stNonFinite_ = 0; stClipped_ = 0; stRetrig_ = 0; stReleases_ = 0;
    stLate_ = 0; stOverflow_ = 0; stNoteOns_ = 0; stNoteOffs_ = 0; stSkippedPast_ = 0; stSwaps_ = 0; stDeadline_ = 0;
    stDropBlocks_ = 0; stTimeouts_ = 0;
    stMasterPeak_ = 0.0f;
}

MeterReading Engine::meters() {
    MeterReading m;
    const uint64_t mask = trackMask_.load(std::memory_order_acquire);
    for (int i = 0; i < kMaxTracks; ++i) {
        m.present[i] = (mask >> i) & 1u;
        m.trackPeak[i * 2] = meterTrack_[i * 2].exchange(0.0f, std::memory_order_relaxed);
        m.trackPeak[i * 2 + 1] = meterTrack_[i * 2 + 1].exchange(0.0f, std::memory_order_relaxed);
    }
    m.masterL = meterMasterL_.exchange(0.0f, std::memory_order_relaxed);
    m.masterR = meterMasterR_.exchange(0.0f, std::memory_order_relaxed);
    auto rms = [](std::atomic<float>& sq, std::atomic<uint32_t>& n) {
        const float s = sq.exchange(0.0f, std::memory_order_relaxed);
        const uint32_t k = n.exchange(0, std::memory_order_relaxed);
        return k ? std::sqrt(s / (2.0f * static_cast<float>(k))) : 0.0f;
    };
    for (int i = 0; i < kMaxTracks; ++i) m.trackRms[i] = rms(rmsSq_[i], rmsN_[i]);
    m.masterRms = rms(masterSumSq_, masterSumN_);
    m.masterTruePeak = meterTruePeak_.exchange(0.0f, std::memory_order_relaxed);
    for (float v; loudQ_.pop(v);) m.loudness.push_back(v);
    return m;
}

void Engine::enableCapture(int64_t maxFrames) {
    std::lock_guard<std::mutex> lk(controlMutex_);
    captureOn_.store(false);
    if (deviceActive_.load()) std::this_thread::sleep_for(std::chrono::milliseconds(100));
    capture_.assign(static_cast<size_t>(maxFrames) * 2, 0.0f);
    captureMax_ = maxFrames;
    captureFrames_.store(0);
    captureOn_.store(true);
}
std::vector<float> Engine::takeCapture() {
    std::lock_guard<std::mutex> lk(controlMutex_);
    captureOn_.store(false);
    std::this_thread::sleep_for(std::chrono::milliseconds(deviceActive_.load() ? 50 : 0));
    std::vector<float> out(capture_.begin(), capture_.begin() + captureFrames_.load() * 2);
    capture_.clear();
    captureFrames_.store(0);
    return out;
}

std::vector<float> Engine::renderOffline(int64_t frames, int block) {
    ensureAlive();
    if (frames < 0 || frames > int64_t(48000) * 60 * 60) throw std::invalid_argument("렌더 길이가 올바르지 않습니다");
    if (block < 1 || block > maxBlock_) throw std::invalid_argument("렌더 블록 크기가 maxBlock 범위를 벗어났습니다");
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (deviceActive_.load()) throw std::runtime_error("장치 재생 중에는 오프라인 렌더를 할 수 없습니다");
    std::vector<float> out(static_cast<size_t>(frames) * 2);
    std::vector<float> l(block), r(block);
    int64_t done = 0;
    while (done < frames) {
        checkRenderStop();
        const int n = static_cast<int>(std::min<int64_t>(block, frames - done));
        process(l.data(), r.data(), n);
        for (int i = 0; i < n; ++i) {
            out[(done + i) * 2] = l[i];
            out[(done + i) * 2 + 1] = r[i];
        }
        done += n;
    }
    collectGarbage();
    return out;
}

void Engine::renderChunk(float* master, int64_t frames, int block, const std::vector<int>& trackIds,
                         std::vector<std::vector<float>>* stems) {
    ensureAlive();
    if (frames < 0) throw std::invalid_argument("렌더 길이가 올바르지 않습니다");
    if (block < 1 || block > maxBlock_) throw std::invalid_argument("렌더 블록 크기가 maxBlock 범위를 벗어났습니다");
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (deviceActive_.load()) throw std::runtime_error("장치 재생 중에는 오프라인 렌더를 할 수 없습니다");
    if (stems) {
        stems->resize(trackIds.size());
        for (auto& s : *stems) s.assign(static_cast<size_t>(frames) * 2, 0.0f);
    }
    std::vector<float> l(block), r(block);
    int64_t done = 0;
    while (done < frames) {
        checkRenderStop();
        const int n = static_cast<int>(std::min<int64_t>(block, frames - done));
        process(l.data(), r.data(), n);
        for (int i = 0; i < n; ++i) {
            master[(done + i) * 2] = l[i];
            master[(done + i) * 2 + 1] = r[i];
        }
        if (stems) {
            for (size_t k = 0; k < trackIds.size(); ++k) {
                const int id = trackIds[k];
                Track* t = (id >= 0 && id < kMaxTracks) ? activeSet_->slots[id] : nullptr;
                if (!t || t->late.load() || t->abandonedThisBlock) continue;
                float* dst = (*stems)[k].data() + done * 2;
                for (int i = 0; i < n; ++i) {
                    dst[i * 2] = t->bufL[i];
                    dst[i * 2 + 1] = t->bufR[i];
                }
            }
        }
        done += n;
    }
    collectGarbage();
}

std::vector<float> Engine::renderFrom(int64_t startSample, int64_t frames, int block) {
    ensureAlive();
    if (startSample < 0) throw std::invalid_argument("음수 시작 위치");
    const int64_t pre = prerollSamples();
    seekSample(startSample);
    play();
    auto all = renderOffline(pre + frames, block);
    return std::vector<float>(all.begin() + pre * 2, all.end());
}

// ------------------------------------------------------------------ 병렬 처리(제어 스레드에서 시작/정지)
void Engine::setWorkerThreads(int n) {
    ensureAlive();
    if (n < 1 || n > 32) throw std::invalid_argument("작업 스레드 수는 1~32여야 합니다");
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (deviceActive_.load()) throw std::runtime_error("장치가 동작 중에는 작업 스레드 수를 바꿀 수 없습니다");
    if (!stopWorkers(5000)) throw std::runtime_error("작업 스레드가 응답하지 않습니다");
    workerStop_.store(false);
    workerRtApplied_.store(0);
    // 시작 세대는 스레드를 만들기 전에 여기서 읽어 넘긴다. 스레드가 스스로 읽으면, 늦게 들어온 스레드가 이미 올라간 값을
    // 기준으로 삼아 그 정지 요청이나 첫 작업 게시를 놓치고 계속 기다린다(TD-71).
    const uint32_t startGen = workGen_.load(std::memory_order_relaxed);
    try {
        workers_.reserve(static_cast<size_t>(n - 1));
        for (int i = 0; i < n - 1; ++i) {
            workerExited_.push_back(std::make_unique<std::atomic<bool>>(false));
            workers_.emplace_back([this, i, startGen] { workerLoop(i, startGen); });
        }
    } catch (...) {
        // 만들지 못한 스레드의 종료 표시를 빼고(남기면 정지가 끝나지 않는다) 이미 만든 스레드를 거둔다.
        workerExited_.resize(workers_.size());
        stopWorkers(5000);
        throw;
    }
}

void Engine::setDeadlinePolicy(bool forceDeadline, double fraction) {
    if (!(fraction > 0.05 && fraction <= 1.0)) throw std::invalid_argument("마감 비율은 0.05~1.0이어야 합니다");
    forceDeadline_.store(forceDeadline);
    deadlineFraction_.store(fraction);
}

bool Engine::stopWorkers(int timeoutMs) {
    if (workers_.empty()) return true;
    workerStop_.store(true);
    workGen_.fetch_add(1, std::memory_order_release);
    workGen_.notify_all();
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeoutMs);
    while (true) {
        bool all = true;
        for (auto& f : workerExited_) all &= f->load(std::memory_order_acquire);
        if (all) break;
        if (std::chrono::steady_clock::now() > deadline) return false;
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
        workGen_.notify_all();
    }
    for (auto& w : workers_) w.join();
    workers_.clear();
    workerExited_.clear();
    return true;
}

namespace {
std::atomic<void (*)(bool)> g_workerHook{nullptr};
}

void Engine::setWorkerThreadHook(void (*hook)(bool started)) noexcept { g_workerHook.store(hook); }

void Engine::workerLoop(int index, uint32_t seen) {
#if SONARIA_HAS_MXCSR
    _mm_setcsr(_mm_getcsr() | 0x8040u);
#endif
    if (workerRealtime_.load() && applyThreadRealtime()) workerRtApplied_.fetch_add(1);
    auto* hook = g_workerHook.load();
    if (hook) hook(true);
    while (true) {
        workGen_.wait(seen, std::memory_order_acquire);
        seen = workGen_.load(std::memory_order_acquire);
        if (workerStop_.load(std::memory_order_acquire)) break;
        runTasks();
    }
    if (hook) hook(false);
    workerExited_[index]->store(true, std::memory_order_release);
}

void Engine::runTasks() noexcept {
    uint64_t c = claim_.load(std::memory_order_acquire);
    while (true) {
        const int n = claimN(c), i = claimIdx(c);
        if (i >= n) return;
        Track* t = tasks_[i].load(std::memory_order_relaxed); // 추측 읽기(아래 CAS가 성공해야 유효, engine.hpp 참고)
        // 청구 값의 세대까지 같아야 성공한다. 그 사이 오디오 스레드가 다음 블록으로 넘어갔으면 실패하고 다시 읽는다.
        if (!claim_.compare_exchange_weak(c, c + 1, std::memory_order_acq_rel, std::memory_order_acquire)) continue;
        renderTrack(*t, claimFrames(c), claimGen(c));
        c = claim_.load(std::memory_order_acquire);
    }
}

// ------------------------------------------------------------------ 오디오 스레드
void Engine::pushEvent(Track& t, const BlockEvent& e) noexcept {
    if (e.type == EventType::NoteOn) stNoteOns_.fetch_add(1, std::memory_order_relaxed);
    else if (e.type == EventType::NoteOff) stNoteOffs_.fetch_add(1, std::memory_order_relaxed);
    if (t.late.load(std::memory_order_relaxed)) {
        // 작업 스레드가 이 트랙을 아직 렌더 중: 다시 합류할 때 블록 0번 위치로 보낸다(note off를 잃지 않음)
        if (t.numDeferred >= kBlockEventCapacity) {
            stDropped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }
        BlockEvent d = e;
        d.offset = 0;
        t.deferred[t.numDeferred++] = d;
        return;
    }
    if (t.numBlockEvents >= kBlockEventCapacity) {
        stDropped_.fetch_add(1, std::memory_order_relaxed);
        return;
    }
    t.blockEvents[t.numBlockEvents++] = e;
    t.usedChannels |= static_cast<uint16_t>(1u << e.channel);
}

void Engine::scheduleNote(Track& t, BlockEvent e) noexcept {
    switch (e.type) {
    case EventType::NoteOn: {
        uint8_t& c = t.keyCount[e.channel][e.data1];
        if (c > 0) {
            BlockEvent off = e;
            off.type = EventType::NoteOff;
            pushEvent(t, off);
            stRetrig_.fetch_add(1, std::memory_order_relaxed);
        } else {
            stHeld_.fetch_add(1, std::memory_order_relaxed);
        }
        if (c < 255) ++c;
        pushEvent(t, e);
        break;
    }
    case EventType::NoteOff: {
        uint8_t& c = t.keyCount[e.channel][e.data1];
        if (c == 0) return;
        if (--c == 0) {
            pushEvent(t, e);
            stHeld_.fetch_sub(1, std::memory_order_relaxed);
        }
        break;
    }
    default: pushEvent(t, e); break;
    }
}

void Engine::releaseAll(int offset) noexcept {
    for (Track* t : activeSet_->slots) {
        if (!t) continue;
        for (int ch = 0; ch < 16; ++ch) {
            bool used = false;
            for (int k = 0; k < 128; ++k) {
                if (t->keyCount[ch][k] == 0) continue;
                BlockEvent off;
                off.offset = offset;
                off.type = EventType::NoteOff;
                off.channel = static_cast<uint8_t>(ch);
                off.data1 = static_cast<uint8_t>(k);
                pushEvent(*t, off);
                t->keyCount[ch][k] = 0;
                stReleases_.fetch_add(1, std::memory_order_relaxed);
                used = true;
            }
            if (ch == 0 || used) {
                BlockEvent ped;
                ped.offset = offset;
                ped.type = EventType::Controller;
                ped.channel = static_cast<uint8_t>(ch);
                ped.data1 = 64;
                ped.data2 = 0;
                pushEvent(*t, ped);
                BlockEvent pb;
                pb.offset = offset;
                pb.type = EventType::PitchBend;
                pb.channel = static_cast<uint8_t>(ch);
                pb.bend = 0;
                pushEvent(*t, pb);
            }
        }
    }
    stHeld_.store(0, std::memory_order_relaxed);
    pendingSize_ = 0;  // 아직 디스패치하지 않은 미래 이벤트는 버린다
    releasesSize_ = 0; // 보유 음을 모두 해제했으므로 해제 예약도 비운다
}

void Engine::applyLoopSamples() noexcept {
    if (!loopEnabled_) {
        loopStart_ = loopEnd_ = 0;
        return;
    }
    loopStart_ = activeTimeline_->tempo.tickToSampleClamped(loopStartTick_);
    loopEnd_ = activeTimeline_->tempo.tickToSampleClamped(loopEndTick_);
    const auto& evs = activeTimeline_->events;
    if (activeTimeline_->ctrl.empty()) return;
    const auto it = std::lower_bound(evs.begin(), evs.end(), loopStart_, [](const SeqEvent& e, int64_t s) { return e.sample < s; });
    activeTimeline_->controllersAt(static_cast<size_t>(it - evs.begin()));
    for (auto& c : activeTimeline_->ctrl) c.atLoop = c.last;
}

void Engine::startTransport(int64_t songPos, const Command* ci) noexcept {
    // pre-roll: 보정된 이벤트가 곡 위치 songPos 이전에 시작할 수 있도록 출력을 maxShift만큼 앞에서 시작한다.
    // 카운트인이 있으면 카운트인 길이와 pre-roll 중 긴 쪽만큼 앞에서 시작한다.
    int64_t countLen = 0;
    if (ci && ci->a > 0 && ci->x >= 1.0) countLen = std::llround(static_cast<double>(ci->a) * ci->x);
    const int64_t pre = std::max<int64_t>(activeTimeline_->maxShift, countLen);
    outPos_ = songPos - pre;
    playStartSong_ = songPos;
    playStartU_ = songPos;
    resetLookahead(songPos, songPos);
    skipBefore_ = std::numeric_limits<int64_t>::min();
    releasesSize_ = 0;
    for (Track* t : activeSet_->slots)
        if (t) t->autoSnap = true;
    masterSnap_ = true;
    if (activeRouting_)
        for (auto& e : activeRouting_->edges) e->snap = true;
    if (countLen > 0 && ci->track >= 0 && ci->track < kMaxTracks && activeSet_->slots[ci->track]) {
        for (int k = 0; k < ci->a; ++k) {
            BlockEvent ev;
            ev.type = EventType::NoteOn;
            ev.channel = 1; // 카운트인 채널: 메트로놈을 꺼도 울린다
            ev.data1 = (k % ci->c == 0) ? 1 : 0; // 1 = 강박
            ev.data2 = 100;
            const int64_t d = songPos - countLen + std::llround(static_cast<double>(k) * ci->x);
            pushPending(d, ci->track, ev, d + 1);
        }
    }
}

void Engine::resetLookahead(int64_t songPos, int64_t uAtSong) noexcept {
    laSong_ = songPos;
    laOffset_ = uAtSong - songPos;
    playOffset_ = laOffset_;
    wrapHead_ = wrapCount_ = 0;
    pendingSize_ = 0;
    const auto& evs = activeTimeline_->events;
    auto it = std::lower_bound(evs.begin(), evs.end(), songPos, [](const SeqEvent& e, int64_t s) { return e.sample < s; });
    evIndex_ = static_cast<size_t>(it - evs.begin());
}

// 재생 중 타임라인 교체(편집·템포 변경): 출력 시각은 그대로 두고 현재 곡 위치에서 lookahead를 다시 시작한다.
// - 이미 발음한 음은 예약된 해제를 그대로 유지한다(releases_ 힙은 비우지 않음) → 남은 음 없음
// - 디스패치 위치가 이미 지난 이벤트는 보내지 않는다(skipBefore_) → 중복 발음 없음
// - 템포가 바뀌었으면 같은 tick(박자 위치)을 유지하도록 곡 위치를 옮긴다
void Engine::rescheduleAfterSwap(const Timeline* old) noexcept {
    int64_t s = outPos_ - playOffset_;
    if (!(old->tempo.points() == activeTimeline_->tempo.points()) && s > 0)
        s = activeTimeline_->tempo.tickToSampleClamped(old->tempo.sampleToTickClamped(s));
    resetLookahead(s, outPos_);
    skipBefore_ = outPos_;
    stSwaps_.fetch_add(1, std::memory_order_relaxed);
}

void Engine::pushHeap(std::vector<PendingEvent>& heap, size_t& size, const PendingEvent& pe) noexcept {
    heap[size++] = pe;
    std::push_heap(heap.begin(), heap.begin() + static_cast<std::ptrdiff_t>(size), pendingLater<PendingEvent>);
}

void Engine::pushPending(int64_t d, int track, const BlockEvent& ev, int64_t offD) noexcept {
    if (pendingSize_ >= pending_.size()) {
        stOverflow_.fetch_add(1, std::memory_order_relaxed);
        return;
    }
    pushHeap(pending_, pendingSize_, PendingEvent{d, pendingSeq_++, track, ev, offD});
}

void Engine::pushRelease(int64_t d, int track, uint8_t ch, uint8_t key) noexcept {
    BlockEvent off;
    off.type = EventType::NoteOff;
    off.channel = ch;
    off.data1 = key;
    if (releasesSize_ >= releases_.size()) {
        // 예약 공간이 없으면 즉시 해제한다(음이 짧아질 수는 있어도 남지 않게)
        stOverflow_.fetch_add(1, std::memory_order_relaxed);
        if (Track* t = activeSet_->slots[track]) scheduleNote(*t, off);
        return;
    }
    pushHeap(releases_, releasesSize_, PendingEvent{d, pendingSeq_++, track, off, kNoOff});
}

void Engine::advanceLookahead(int64_t target) noexcept {
    const auto& evs = activeTimeline_->events;
    while (true) {
        const bool loop = loopEnabled_ && loopEnd_ > loopStart_ && laSong_ < loopEnd_;
        if (evIndex_ < evs.size()) {
            const SeqEvent& se = evs[evIndex_];
            if (!(loop && se.sample >= loopEnd_)) {
                const int64_t u = se.sample + laOffset_;
                if (u < target) {
                    ++evIndex_;
                    laSong_ = se.sample;
                    if (se.ev.type == EventType::NoteOff && se.paired) continue; // 해제는 note on이 예약한다
                    const int64_t d = u - se.shift;
                    if (d < skipBefore_) {
                        stSkippedPast_.fetch_add(1, std::memory_order_relaxed);
                        continue;
                    }
                    if (!activeSet_->slots[se.track]) {
                        stDropped_.fetch_add(1, std::memory_order_relaxed);
                        continue;
                    }
                    int64_t offD = kNoOff;
                    if (se.ev.type == EventType::NoteOn) {
                        if (se.offSample != kNoOff) offD = se.offSample + laOffset_ - se.offShift;
                        if (loop && (se.offSample == kNoOff || se.offSample >= loopEnd_)) {
                            // 반복 경계를 넘는 음은 경계에서 해제한다(STEP 0 정책과 같음)
                            const int64_t cut = loopEnd_ + laOffset_ - se.shift;
                            if (cut < offD) {
                                offD = cut;
                                stReleases_.fetch_add(1, std::memory_order_relaxed);
                            }
                        }
                        if (offD != kNoOff && offD < d) offD = d;
                    }
                    pushPending(d, se.track, se.ev, offD);
                    continue;
                }
                return;
            }
        }
        if (loop) {
            const int64_t uWrap = loopEnd_ + laOffset_;
            if (uWrap < target) {
                // 루프 경계에서 페달과 벤드를 되돌린다(채널 0)
                for (Track* t : activeSet_->slots) {
                    if (!t) continue;
                    BlockEvent ped;
                    ped.type = EventType::Controller;
                    ped.data1 = 64;
                    ped.data2 = 0;
                    pushPending(uWrap, t->id, ped);
                    BlockEvent pb;
                    pb.type = EventType::PitchBend;
                    pb.bend = 0;
                    pushPending(uWrap, t->id, pb);
                }
                // 그다음 루프 시작 위치의 값으로 맞춘다. 첫 바퀴에서 시작 위치로 들어올 때와 같은 상태가 된다(STEP 5)
                for (const auto& c : activeTimeline_->ctrl) {
                    if (!activeSet_->slots[c.track] || (c.key == 64 && c.atLoop < 64) || (c.key == 128 && c.atLoop == 0)) continue;
                    pushPending(uWrap, c.track, controllerEvent(c.key, c.atLoop));
                }
                if (wrapCount_ < static_cast<int>(wraps_.size())) {
                    wraps_[(wrapHead_ + wrapCount_) % wraps_.size()] = {uWrap, loopEnd_ - loopStart_};
                    ++wrapCount_;
                }
                laOffset_ += loopEnd_ - loopStart_;
                laSong_ = loopStart_;
                auto it = std::lower_bound(evs.begin(), evs.end(), loopStart_,
                                           [](const SeqEvent& e, int64_t s) { return e.sample < s; });
                evIndex_ = static_cast<size_t>(it - evs.begin());
                continue;
            }
            return;
        }
        return;
    }
}

void Engine::dispatchPending(int64_t blockStart, int frames) noexcept {
    const int64_t end = blockStart + frames;
    while (true) {
        const bool hasP = pendingSize_ > 0 && pending_[0].d < end;
        const bool hasR = releasesSize_ > 0 && releases_[0].d < end;
        if (!hasP && !hasR) break;
        bool fromRelease = hasR && (!hasP || pendingLater(pending_[0], releases_[0]));
        PendingEvent pe;
        if (fromRelease) {
            std::pop_heap(releases_.begin(), releases_.begin() + static_cast<std::ptrdiff_t>(releasesSize_),
                          pendingLater<PendingEvent>);
            pe = releases_[--releasesSize_];
        } else {
            std::pop_heap(pending_.begin(), pending_.begin() + static_cast<std::ptrdiff_t>(pendingSize_),
                          pendingLater<PendingEvent>);
            pe = pending_[--pendingSize_];
        }
        Track* t = activeSet_->slots[pe.track];
        if (!t) {
            stDropped_.fetch_add(1, std::memory_order_relaxed);
            continue;
        }
        // 메트로놈(채널 0)이 꺼져 있으면 클릭을 보내지 않는다. 카운트인(채널 1)은 항상 보낸다.
        if (!fromRelease && pe.track == metronomeTrack_ && !metronomeOn_ && pe.ev.channel == 0) continue;
        BlockEvent e = pe.ev;
        if (pe.d < blockStart) {
            e.offset = 0;
            stLate_.fetch_add(1, std::memory_order_relaxed);
        } else {
            e.offset = static_cast<int>(pe.d - blockStart);
        }
        scheduleNote(*t, e);
        if (!fromRelease && e.type == EventType::NoteOn && pe.offD != kNoOff)
            pushRelease(std::max(pe.offD, pe.d), pe.track, e.channel, e.data1);
    }
}

void Engine::dispatchLive(int frames) noexcept {
    const int64_t end = liveClock_ + frames;
    for (int i = 0; i < numLiveReleases_;) {
        const LiveRelease& r = liveReleases_[i];
        if (r.at < end) {
            if (Track* t = activeSet_->slots[r.track]) {
                BlockEvent off;
                off.type = EventType::NoteOff;
                off.data1 = static_cast<uint8_t>(r.key);
                off.offset = static_cast<int>(std::max<int64_t>(0, r.at - liveClock_));
                scheduleNote(*t, off);
            }
            liveReleases_[i] = liveReleases_[--numLiveReleases_];
            continue;
        }
        ++i;
    }
}

void Timeline::collectControllers() {
    std::map<std::pair<int, int>, uint32_t> at;
    for (size_t i = 0; i < events.size(); ++i) {
        const auto& e = events[i];
        if (e.ev.channel != 0 || (e.ev.type != EventType::Controller && e.ev.type != EventType::PitchBend)) continue;
        const int key = e.ev.type == EventType::PitchBend ? 128 : e.ev.data1;
        const auto [it, made] = at.try_emplace({e.track, key}, static_cast<uint32_t>(ctrl.size()));
        if (made) ctrl.push_back({e.track, key, controllerDefault(key), 0, controllerDefault(key)});
        ctrlEvents.emplace_back(static_cast<uint32_t>(i), it->second);
    }
}

void Timeline::controllersAt(size_t eventIndex) noexcept {
    for (auto& c : ctrl) c.last = c.def;
    for (const auto& [i, k] : ctrlEvents) {
        if (i >= eventIndex) break;
        ctrl[k].last = ctrl[k].key == 128 ? events[i].ev.bend : events[i].ev.data2;
    }
}

void Engine::pushController(Track& t, int key, int32_t value) noexcept { pushEvent(t, controllerEvent(key, value)); }

void Engine::chaseControllers() noexcept {
    // 시작 위치 이전의 마지막 컨트롤러 값을 보낸다. 앞에 값이 없으면 기본값이다(음표 chase는 하지 않음).
    // 뒤쪽에서 앞으로 옮겨도 나중 값이 남지 않는다. 페달과 벤드의 0은 releaseAll이 이미 보냈다.
    Timeline& tl = *activeTimeline_;
    tl.controllersAt(evIndex_);
    for (const auto& c : tl.ctrl) {
        Track* t = activeSet_->slots[c.track];
        if (!t || (c.key == 64 && c.last < 64) || (c.key == 128 && c.last == 0)) continue;
        pushController(*t, c.key, c.last);
    }
}

void Engine::drainCommands() noexcept {
    Command c;
    while (commands_.pop(c)) {
        switch (c.type) {
        case CmdType::Play:
            if (!playing_) {
                playing_ = true;
                startTransport(transportSong_, &c);
                chaseControllers();
            }
            break;
        case CmdType::Stop:
            if (playing_) {
                playing_ = false;
                // 카운트인·pre-roll 중에 멈추면 시작하려던 위치를 유지한다
                const int64_t cur = outPos_ - playOffset_;
                transportSong_ = outPos_ < playStartU_ ? playStartSong_ : std::max<int64_t>(0, cur);
                releaseAll(0);
            }
            break;
        case CmdType::Seek: {
            const int64_t s = c.flag ? activeTimeline_->tempo.tickToSampleClamped(c.a) : c.a;
            transportSong_ = s;
            if (playing_) {
                releaseAll(0);
                startTransport(s, nullptr);
                chaseControllers();
            }
            break;
        }
        case CmdType::Loop:
            loopEnabled_ = c.flag;
            loopStartTick_ = c.a;
            loopEndTick_ = c.b;
            applyLoopSamples();
            break;
        case CmdType::LiveNote:
            if (Track* t = activeSet_->slots[c.track]) {
                BlockEvent e; // 실시간 연주는 보정하지 않고 즉시 보낸다
                e.offset = 0;
                e.type = c.flag && c.vel > 0 ? EventType::NoteOn : EventType::NoteOff;
                e.data1 = static_cast<uint8_t>(c.key);
                e.data2 = static_cast<uint8_t>(c.vel);
                scheduleNote(*t, e);
                if (e.type == EventType::NoteOn && c.a > 0) {
                    if (numLiveReleases_ < static_cast<int>(liveReleases_.size()))
                        liveReleases_[numLiveReleases_++] = LiveRelease{c.track, c.key, liveClock_ + c.a};
                    else
                        liveReleases_[numLiveReleases_ - 1] = LiveRelease{c.track, c.key, liveClock_};
                }
            }
            break;
        case CmdType::Panic:
            for (Track* t : activeSet_->slots) {
                if (!t) continue;
                if (t->late.load(std::memory_order_acquire)) {
                    t->numDeferred = 0; // 작업 스레드가 렌더 중: 합류할 때 소리를 끈다
                    t->pendingPanic = true;
                } else {
                    t->numBlockEvents = 0; // 같은 블록에 먼저 쌓인 이벤트(예: note off)가 패닉 뒤에 적용되지 않게 버린다
                    t->backend->allSoundOff();
                }
                std::memset(t->keyCount, 0, sizeof(t->keyCount));
            }
            stHeld_.store(0, std::memory_order_relaxed);
            pendingSize_ = 0;
            releasesSize_ = 0;
            numLiveReleases_ = 0;
            break;
        case CmdType::Gain:
            if (Track* t = activeSet_->slots[c.track]) t->gainLin.store(c.f, std::memory_order_relaxed);
            break;
        case CmdType::Pan:
            if (Track* t = activeSet_->slots[c.track]) t->pan.store(c.f, std::memory_order_relaxed);
            break;
        case CmdType::Mute:
            if (Track* t = activeSet_->slots[c.track]) t->mute.store(c.flag, std::memory_order_relaxed);
            break;
        case CmdType::MasterGain:
            break;
        case CmdType::Metronome:
            metronomeTrack_ = c.track;
            metronomeOn_ = c.flag;
            break;
        }
    }
}

void Engine::process(float* outL, float* outR, int frames) noexcept {
    ScopedFlushDenormals ftz;
    int done = 0;
    while (done < frames) {
        const int n = std::min(maxBlock_, frames - done);
        processChunk(outL + done, outR + done, n);
        done += n;
    }
}

void Engine::mixRegions(Track& t, int frames) noexcept {
    const Timeline& tl = *activeTimeline_;
    const auto [b, e] = tl.regionRange[t.id];
    if (b >= e || numSegs_ == 0) return;
    for (int s = 0; s < numSegs_; ++s) {
        const Segment& sg = segs_[s];
        const int64_t s0 = sg.song, s1 = sg.song + sg.length;
        for (uint32_t k = b; k < e; ++k) {
            const AudioRegion& r = tl.regions[k];
            if (r.startSample >= s1) break; // 시작 위치 정렬
            const int64_t lo = std::max(s0, r.startSample), hi = std::min(s1, r.startSample + r.length);
            if (lo >= hi) continue;
            const int64_t src = r.sourceOffset + (lo - r.startSample);
            const int dst = sg.offset + static_cast<int>(lo - s0);
            const int n = static_cast<int>(hi - lo);
            const float* d = r.buf->data.data();
            const int ch = r.buf->channels;
            if (ch == 1) {
                for (int i = 0; i < n; ++i) {
                    const float v = d[src + i] * r.gain;
                    t.bufL[dst + i] += v;
                    t.bufR[dst + i] += v;
                }
            } else {
                for (int i = 0; i < n; ++i) {
                    t.bufL[dst + i] += d[(src + i) * ch] * r.gain;
                    t.bufR[dst + i] += d[(src + i) * ch + 1] * r.gain;
                }
            }
        }
    }
}

// 자동화가 있는 트랙의 음량·팬. 곡 위치의 64샘플 격자마다 목표를 구해 그 사이를 잇고, 샘플마다 같은 완만함으로 따라간다.
// 오디오 스레드에서만 부른다. 마감을 넘긴 작업 스레드가 타임라인과 구간을 읽지 않게 하려는 것이다.
// 블록 경계를 쓰지 않으므로 실시간과 내보내기의 블록 크기가 달라도 결과가 같다. 정지 중에는 마지막 값을 지킨다.
void Engine::applyAutomation(Track& t, int frames) noexcept {
    const auto& lg = activeTimeline_->autoGain[t.id];
    const auto& lp = activeTimeline_->autoPan[t.id];
    constexpr int64_t kGrid = 64;
    const bool mute = t.mute.load(std::memory_order_relaxed);
    const float fader = t.gainLin.load(std::memory_order_relaxed), panner = t.pan.load(std::memory_order_relaxed);
    const float k = static_cast<float>(1.0 - std::exp(-1.0 / (0.002 * sampleRate_))); // 2 ms: 계단에서도 딱 소리가 나지 않는다
    float gl = 0, gr = 0;
    auto target = [&](int64_t song) {
        const float g = mute ? 0.0f : lg.points.empty() ? fader : dbToLin(lg.at(song));
        const float p = lp.points.empty() ? panner : lp.at(song);
        gl = g * std::min(1.0f, 1.0f - p);
        gr = g * std::min(1.0f, 1.0f + p);
    };
    float cl = t.curL, cr = t.curR, pkL = 0.0f, pkR = 0.0f;
    float* L = t.bufL.data();
    float* R = t.bufR.data();
    auto run = [&](int from, int n, int64_t song, bool moving) {
        int i = 0;
        while (i < n) {
            const int64_t s = moving ? song + i : song;
            const int64_t g0 = s >= 0 ? s / kGrid * kGrid : -((-s + kGrid - 1) / kGrid) * kGrid;
            const int m = moving ? static_cast<int>(std::min<int64_t>(n - i, g0 + kGrid - s)) : n - i;
            target(moving ? g0 : s);
            const float l0 = gl, r0 = gr;
            float dl = 0.0f, dr = 0.0f;
            if (moving) {
                target(g0 + kGrid);
                dl = (gl - l0) / kGrid;
                dr = (gr - r0) / kGrid;
            }
            const int at = moving ? static_cast<int>(s - g0) : 0;
            if (t.autoSnap) {
                cl = l0 + dl * static_cast<float>(at);
                cr = r0 + dr * static_cast<float>(at);
                t.autoSnap = false;
            }
            for (int j = 0; j < m; ++j) {
                cl += (l0 + dl * static_cast<float>(at + j) - cl) * k;
                cr += (r0 + dr * static_cast<float>(at + j) - cr) * k;
                float& x = L[from + i + j];
                float& y = R[from + i + j];
                x *= cl;
                y *= cr;
                pkL = std::max(pkL, std::fabs(x));
                pkR = std::max(pkR, std::fabs(y));
            }
            i += m;
        }
    };
    const int lag = activeRouting_ ? activeRouting_->own[t.id] : 0; // 이펙터 지연만큼 늦게 온 소리에 맞춘다
    if (numSegs_ == 0) run(0, frames, transportSong_, false);
    for (int i = 0; i < numSegs_; ++i) run(segs_[i].offset, segs_[i].length, segs_[i].song - lag, true);
    addRms(t.id, L, R, frames);
    t.curL = cl;
    t.curR = cr;
    const float pk = std::max(pkL, pkR);
    if (pk > t.peak.load(std::memory_order_relaxed)) t.peak.store(pk, std::memory_order_relaxed);
    storeMax(meterTrack_[t.id * 2], pkL);
    storeMax(meterTrack_[t.id * 2 + 1], pkR);
}

void Engine::renderTrack(Track& t, int frames, uint32_t gen) noexcept {
    // 같은 블록 안에서 나중에 넣은 이벤트(실시간 해제 등)가 앞 위치면 위치 순으로 다시 정렬한다(삽입 정렬, 할당 없음)
    for (int i = 1; i < t.numBlockEvents; ++i) {
        if (t.blockEvents[i].offset >= t.blockEvents[i - 1].offset) continue;
        BlockEvent x = t.blockEvents[i];
        int j = i - 1;
        while (j >= 0 && t.blockEvents[j].offset > x.offset) {
            t.blockEvents[j + 1] = t.blockEvents[j];
            --j;
        }
        t.blockEvents[j + 1] = x;
    }
    float* bufs[2] = {t.bufL.data(), t.bufR.data()};
    if (!t.isBus) t.backend->process(t.blockEvents.data(), t.numBlockEvents, bufs, frames); // 버스는 받은 소리가 이미 버퍼에 있다
    if (t.isAudio) mixRegions(t, frames);
    // STEP 2 ADDENDUM: 트랙 인서트 체인. mixRegions 뒤·게인/팬 램프 앞(프리페이더)에서 적용한다.
    // 이 트랙을 렌더하는 스레드(오디오 스레드 또는 이 트랙을 claim한 작업 스레드)만 이 블록을 실행하므로
    // pendingChain 교체·activeChain 사용에 추가 동기화가 필요 없다(한 트랙을 동시에 두 스레드가 렌더하지 않음).
    if (EffectChain* nc = t.pendingChain.exchange(nullptr, std::memory_order_acq_rel)) {
        t.activeChain = nc;
        t.chainAck.store(nc->generation, std::memory_order_release);
    }
    if (t.activeChain && !t.activeChain->items.empty()) {
        applyFx(&t, *t.activeChain, bufs[0], bufs[1], frames);
    }
    if (const bool dk = t.duck.load(std::memory_order_acquire); dk || t.duckCur < 1.0f) {
        applyDuck(dk, t.duckCur, static_cast<float>(1.0 / (0.005 * sampleRate_)), bufs[0], bufs[1], frames);
        t.ducked.store(dk && t.duckCur <= 0.0f, std::memory_order_release);
    }
    if (t.wantPre) {
        std::memcpy(t.preL.data(), bufs[0], sizeof(float) * frames);
        std::memcpy(t.preR.data(), bufs[1], sizeof(float) * frames);
    }
    if (t.automated) { // 음량·팬은 오디오 스레드가 합산할 때 한다(applyAutomation)
        t.doneGen.store(gen, std::memory_order_release);
        return;
    }
    const float g = t.mute.load(std::memory_order_relaxed) ? 0.0f : t.gainLin.load(std::memory_order_relaxed);
    const float p = t.pan.load(std::memory_order_relaxed);
    const float tl = g * std::min(1.0f, 1.0f - p);
    const float tr = g * std::min(1.0f, 1.0f + p);
    if (t.fresh) {
        t.fresh = false;
        t.curL = tl;
        t.curR = tr;
    }
    const float dl = (tl - t.curL) / static_cast<float>(frames);
    const float dr = (tr - t.curR) / static_cast<float>(frames);
    float pkL = 0.0f, pkR = 0.0f;
    float cl = t.curL, cr = t.curR;
    for (int i = 0; i < frames; ++i) {
        cl += dl;
        cr += dr;
        bufs[0][i] *= cl;
        bufs[1][i] *= cr;
        pkL = std::max(pkL, std::fabs(bufs[0][i]));
        pkR = std::max(pkR, std::fabs(bufs[1][i]));
    }
    t.curL = tl;
    t.curR = tr;
    addRms(t.id, bufs[0], bufs[1], frames);
    const float pk = std::max(pkL, pkR);
    if (pk > t.peak.load(std::memory_order_relaxed)) t.peak.store(pk, std::memory_order_relaxed);
    storeMax(meterTrack_[t.id * 2], pkL);
    storeMax(meterTrack_[t.id * 2 + 1], pkR);
    t.doneGen.store(gen, std::memory_order_release);
}

void Engine::computeSegments(int64_t blockStart, int frames) noexcept {
    numSegs_ = 0;
    if (!playing_) return;
    int64_t u = blockStart;
    const int64_t end = blockStart + frames;
    int64_t po = playOffset_;
    int wi = wrapHead_, wc = wrapCount_;
    while (u < end && numSegs_ < static_cast<int>(segs_.size())) {
        while (wc > 0 && wraps_[wi].first <= u) {
            po += wraps_[wi].second;
            wi = (wi + 1) % static_cast<int>(wraps_.size());
            --wc;
        }
        int64_t segEnd = end;
        if (wc > 0 && wraps_[wi].first < segEnd) segEnd = wraps_[wi].first;
        segs_[numSegs_++] = Segment{static_cast<int>(u - blockStart), static_cast<int>(segEnd - u), u - po};
        u = segEnd;
    }
}

void Engine::processChunk(float* outL, float* outR, int frames) noexcept {
    using clock = std::chrono::steady_clock;
    const auto blockStartTime = clock::now();
    adoptPending();
    // 마감을 넘겼던 트랙: 작업 스레드가 끝냈으면 다시 합류(쌓인 이벤트를 블록 0번 위치로), 아니면 이번 블록도 건너뛴다
    for (Track* t : activeSet_->slots) {
        if (!t) continue;
        t->abandonedThisBlock = false;
        if (t->late.load(std::memory_order_acquire)) {
            if (t->doneGen.load(std::memory_order_acquire) == t->lateGen.load(std::memory_order_relaxed)) {
                t->late.store(false, std::memory_order_release);
                t->numBlockEvents = 0;
                if (t->pendingPanic) {
                    t->backend->allSoundOff();
                    t->pendingPanic = false;
                }
                for (int i = 0; i < t->numDeferred; ++i) t->blockEvents[t->numBlockEvents++] = t->deferred[i];
                t->numDeferred = 0;
            }
        } else {
            t->numBlockEvents = 0;
            // 마감 때 아무도 렌더하지 못한 블록의 이벤트(다음 블록 0번 위치로)
            for (int i = 0; i < t->numDeferred; ++i) t->blockEvents[t->numBlockEvents++] = t->deferred[i];
            t->numDeferred = 0;
        }
    }
    if (chaseAfterSwap_) {
        chaseAfterSwap_ = false;
        activeTimeline_->controllersAt(evIndex_);
        for (const auto& c : activeTimeline_->ctrl)
            if (Track* t = activeSet_->slots[c.track]) pushController(*t, c.key, c.last);
    }
    drainCommands();

    if (playing_) {
        const int64_t blockStart = outPos_;
        advanceLookahead(blockStart + frames + activeTimeline_->maxShift);
        dispatchPending(blockStart, frames);
        computeSegments(blockStart, frames);
        outPos_ += frames;
        while (wrapCount_ > 0 && outPos_ > wraps_[wrapHead_].first) {
            playOffset_ += wraps_[wrapHead_].second;
            wrapHead_ = (wrapHead_ + 1) % static_cast<int>(wraps_.size());
            --wrapCount_;
        }
    } else {
        numSegs_ = 0;
    }
    dispatchLive(frames);
    liveClock_ += frames;

    // 트랙 렌더(병렬 가능) → 고정 순서로 합산. 오디오 클립 트랙은 오디오 스레드에서 직접 렌더한다.
    int nTasks = 0;
    for (Track* t : activeSet_->slots)
        if (t && !t->late.load(std::memory_order_relaxed)) {
            t->wantPre = activeRouting_ && activeRouting_->pre[t->id];
            t->automated = !activeTimeline_->autoGain[t->id].points.empty() || !activeTimeline_->autoPan[t->id].points.empty();
        }
    for (Track* t : activeSet_->slots)
        if (t && !t->late.load(std::memory_order_relaxed) && !t->isAudio && !t->isBus) tasks_[nTasks++].store(t, std::memory_order_relaxed);
    if (++blockGen_ > 0x0FFFFFFFu) blockGen_ = 1;
    const uint32_t gen = blockGen_;
    const bool helps = audioHelps_.load(std::memory_order_relaxed);
    if (!workers_.empty() && (nTasks > 1 || (!helps && nTasks > 0))) {
        claim_.store(packClaim(gen, frames, nTasks, 0), std::memory_order_release);
        workGen_.fetch_add(1, std::memory_order_release);
        workGen_.notify_all();
        if (helps) runTasks();
        for (Track* t : activeSet_->slots)
            if (t && t->isAudio && !t->late.load(std::memory_order_relaxed)) renderTrack(*t, frames, gen);
        const bool deadlineMode = deviceActive_.load(std::memory_order_relaxed) || forceDeadline_.load(std::memory_order_relaxed);
        const auto budget = std::chrono::duration<double>(static_cast<double>(frames) / sampleRate_ *
                                                          deadlineFraction_.load(std::memory_order_relaxed));
        const auto deadline = deadlineMode ? blockStartTime + std::chrono::duration_cast<clock::duration>(budget)
                                           : blockStartTime + std::chrono::milliseconds(kOfflineWatchdogMs);
        uint32_t spins = 0;
        while (true) {
            bool all = true;
            for (int k = 0; k < nTasks; ++k)
                if (tasks_[k].load(std::memory_order_relaxed)->doneGen.load(std::memory_order_acquire) != gen) { all = false; break; }
            if (all) break;
            if ((++spins & 63u) == 0 && clock::now() > deadline) {
                // 아직 아무도 가져가지 않은 작업은 청구를 닫아(인덱스 = n) 이번 블록에서 빼고, 이벤트는 다음 블록으로 넘긴다.
                // 작업 스레드가 가져갔지만 끝내지 못한 트랙은 끝날 때까지 건너뛴다(late).
                int closedFrom = nTasks;
                uint64_t c = claim_.load(std::memory_order_acquire);
                while (claimGen(c) == gen && claimIdx(c) < claimN(c)) {
                    if (claim_.compare_exchange_weak(c, packClaim(gen, frames, nTasks, nTasks), std::memory_order_acq_rel,
                                                     std::memory_order_acquire)) {
                        closedFrom = claimIdx(c);
                        break;
                    }
                }
                for (int k = 0; k < nTasks; ++k) {
                    Track* t = tasks_[k].load(std::memory_order_relaxed);
                    if (t->doneGen.load(std::memory_order_acquire) == gen) continue;
                    t->abandonedThisBlock = true;
                    (deadlineMode ? stDeadline_ : stTimeouts_).fetch_add(1, std::memory_order_relaxed);
                    if (k >= closedFrom) {
                        for (int i = 0; i < t->numBlockEvents && t->numDeferred < kBlockEventCapacity; ++i) {
                            BlockEvent d = t->blockEvents[i];
                            d.offset = 0;
                            t->deferred[t->numDeferred++] = d;
                        }
                        continue;
                    }
                    t->lateGen.store(gen, std::memory_order_relaxed);
                    t->late.store(true, std::memory_order_release);
                }
                break;
            }
            cpuRelax();
        }
    } else {
        for (int i = 0; i < nTasks; ++i) renderTrack(*tasks_[i].load(std::memory_order_relaxed), frames, gen);
        for (Track* t : activeSet_->slots)
            if (t && t->isAudio && !t->late.load(std::memory_order_relaxed)) renderTrack(*t, frames, gen);
    }
    std::memset(outL, 0, sizeof(float) * frames);
    std::memset(outR, 0, sizeof(float) * frames);
    if (activeRouting_) sumRouted(outL, outR, frames);
    else for (Track* t : activeSet_->slots) { // 슬롯 순서로 합산(스레드 수와 관계없이 같은 결과)
        if (!t || t->isBus) continue;
        if (t->abandonedThisBlock || t->late.load(std::memory_order_relaxed)) {
            stDropBlocks_.fetch_add(1, std::memory_order_relaxed);
            continue;
        }
        if (t->automated) applyAutomation(*t, frames);
        const float* l = t->bufL.data();
        const float* r = t->bufR.data();
        for (int i = 0; i < frames; ++i) {
            outL[i] += l[i];
            outR[i] += r[i];
        }
    }

    // STEP 2 ADDENDUM: 마스터 인서트 체인. 트랙 합산 뒤·마스터 게인 램프 앞에서 적용한다. 마스터 처리는
    // 언제나 이 오디오 스레드 안에서만 일어나(작업 스레드에 나누지 않음) activeMasterChain_에 추가 동기화가
    // 필요 없다. adoptPending()이 pendingMasterChain_ 교체를 이미 맡는다(이 함수 맨 위에서 호출됨).
    if (activeMasterChain_ && !activeMasterChain_->items.empty()) {
        applyFx(nullptr, *activeMasterChain_, outL, outR, frames);
    }
    if (const bool dk = masterDuck_.load(std::memory_order_acquire); dk || masterDuckCur_ < 1.0f) {
        applyDuck(dk, masterDuckCur_, static_cast<float>(1.0 / (0.005 * sampleRate_)), outL, outR, frames);
        masterDucked_.store(dk && masterDuckCur_ <= 0.0f, std::memory_order_release);
    }
    const bool autoMaster = !activeTimeline_->autoMaster.points.empty();
    if (autoMaster) applyMasterAutomation(outL, outR, frames);

    const float mg = autoMaster ? masterCur_ : masterGain_.load(std::memory_order_relaxed);
    const float dm = (mg - masterCur_) / static_cast<float>(frames);
    float pkL = 0.0f, pkR = 0.0f;
    uint64_t nonFinite = 0, clipped = 0;
    for (int i = 0; i < frames; ++i) {
        masterCur_ += dm;
        float l = outL[i], r = outR[i];
        if (!autoMaster) { l *= masterCur_; r *= masterCur_; }
        if (!std::isfinite(l)) { l = 0.0f; ++nonFinite; }
        if (!std::isfinite(r)) { r = 0.0f; ++nonFinite; }
        if (std::fabs(l) > 1.0f) ++clipped;
        if (std::fabs(r) > 1.0f) ++clipped;
        outL[i] = l;
        outR[i] = r;
        pkL = std::max(pkL, std::fabs(l));
        pkR = std::max(pkR, std::fabs(r));
    }
    masterCur_ = mg;
    measureMaster(outL, outR, frames);
    if (nonFinite) stNonFinite_.fetch_add(nonFinite, std::memory_order_relaxed);
    if (clipped) stClipped_.fetch_add(clipped, std::memory_order_relaxed);
    storeMax(stMasterPeak_, std::max(pkL, pkR));
    storeMax(meterMasterL_, pkL);
    storeMax(meterMasterR_, pkR);

    if (captureOn_.load(std::memory_order_acquire)) {
        int64_t w = captureFrames_.load(std::memory_order_relaxed);
        const int64_t n = std::min<int64_t>(frames, captureMax_ - w);
        for (int64_t i = 0; i < n; ++i) {
            capture_[(w + i) * 2] = outL[i];
            capture_[(w + i) * 2 + 1] = outR[i];
        }
        captureFrames_.store(w + n, std::memory_order_release);
    }

    stBlocks_.fetch_add(1, std::memory_order_relaxed);
    framesTotal_.fetch_add(static_cast<uint64_t>(frames), std::memory_order_release);
    stFrames_.fetch_add(static_cast<uint64_t>(frames), std::memory_order_relaxed);
    posPublished_.store(playing_ ? outPos_ - playOffset_ : transportSong_, std::memory_order_release);
    playingPublished_.store(playing_, std::memory_order_release);
}

} // namespace sonaria
