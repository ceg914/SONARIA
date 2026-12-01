#include "engine.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <map>
#include <stdexcept>
#include <thread>

#if defined(__SSE__) || defined(_M_X64) || defined(_M_IX86)
#include <xmmintrin.h>
#define SONARIA_HAS_MXCSR 1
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
inline float dbToLin(float db) { return std::pow(10.0f, db / 20.0f); }
inline float linToDb(float lin) { return lin <= 0.0f ? -144.0f : 20.0f * std::log10(lin); }
inline bool eventLess(const SeqEvent& a, const SeqEvent& b) {
    if (a.sample != b.sample) return a.sample < b.sample;
    if (a.ev.type != b.ev.type) return static_cast<int>(a.ev.type) < static_cast<int>(b.ev.type);
    return a.order < b.order;
}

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
} // namespace

Engine::Engine(double sampleRate, int maxBlock, int ppq) : sampleRate_(sampleRate), maxBlock_(maxBlock), tempo_(ppq, sampleRate) {
    if (maxBlock < 16 || maxBlock > 16384) throw std::invalid_argument("maxBlock은 16~16384 범위여야 합니다");
    ownedSet_ = std::make_unique<TrackSet>();
    ownedTimeline_ = std::make_unique<Timeline>();
    activeSet_ = ownedSet_.get();
    activeTimeline_ = ownedTimeline_.get();
    pending_.resize(kPendingCapacity);
}

Engine::~Engine() {
    shutdown_.store(true);
    stopWorkers();
    pendingTimeline_.exchange(nullptr);
    pendingSet_.exchange(nullptr);
}

void Engine::ensureAlive() const {
    if (shutdown_.load()) throw std::runtime_error("엔진이 이미 종료되었습니다");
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
        activeTimeline_ = t;
        // 새 타임라인: 재생 중이면 출력 시각은 그대로 두고 현재 곡 위치에서 lookahead만 다시 시작한다.
        if (playing_) resetLookahead(std::max<int64_t>(0, outPos_ - playOffset_), outPos_);
        else evIndex_ = 0;
        timelineAck_.store(t->generation, std::memory_order_release);
    }
}

void Engine::collectGarbage() {
    const uint64_t sAck = setAck_.load(std::memory_order_acquire);
    const uint64_t tAck = timelineAck_.load(std::memory_order_acquire);
    const bool idle = !deviceActive_.load();
    auto erase = [&](auto& vec, uint64_t ack) {
        vec.erase(std::remove_if(vec.begin(), vec.end(), [&](auto& g) { return idle || g.first <= ack; }), vec.end());
    };
    if (idle) adoptPending();
    erase(graveyard_, sAck);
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
    auto backend = createBackend(cfg, sampleRate_, maxBlock_);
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
    t->backend = std::move(backend);
    t->bufL.assign(maxBlock_, 0.0f);
    t->bufR.assign(maxBlock_, 0.0f);
    t->blockEvents.assign(kBlockEventCapacity, BlockEvent{});
    owned_.push_back(std::move(t));
    comp_[id].reset();
    publishTrackSet();
    return id;
}

void Engine::removeTrack(int id) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    auto it = std::find_if(owned_.begin(), owned_.end(), [&](auto& t) { return t->id == id; });
    if (it == owned_.end()) throw std::out_of_range("없는 트랙 ID: " + std::to_string(id));
    std::unique_ptr<Track> victim = std::move(*it);
    owned_.erase(it);
    comp_[id].reset();
    graveyard_.emplace_back(nextGeneration_, std::move(victim));
    publishTrackSet();
}

std::vector<TrackState> Engine::tracks() const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    std::vector<TrackState> v;
    for (auto& t : owned_) {
        TrackState s;
        s.id = t->id;
        s.name = t->name;
        s.info = t->info;
        s.gainDb = linToDb(t->gainLin.load());
        s.pan = t->pan.load();
        s.mute = t->mute.load();
        s.peak = t->peak.exchange(0.0f);
        s.activeVoices = t->backend->activeVoices();
        if (const auto& c = comp_[t->id]) {
            s.compensationEnabled = c->enabled;
            s.compensationMax = *std::max_element(c->noteShift.begin(), c->noteShift.end());
            s.controllerShift = c->controllerShift;
        }
        v.push_back(std::move(s));
    }
    return v;
}

#define SONARIA_FIND_TRACK(id)                                                                             \
    std::lock_guard<std::mutex> lk(controlMutex_);                                                         \
    auto it = std::find_if(owned_.begin(), owned_.end(), [&](auto& t) { return t->id == (id); });          \
    if (it == owned_.end()) throw std::out_of_range("없는 트랙 ID: " + std::to_string(id));

void Engine::setTrackGainDb(int id, float db) {
    if (!std::isfinite(db) || db > 24.0f) throw std::invalid_argument("게인은 유한값이고 +24 dB 이하여야 합니다");
    SONARIA_FIND_TRACK(id)
    (*it)->gainLin.store(db <= -144.0f ? 0.0f : dbToLin(db));
}
void Engine::setTrackPan(int id, float pan) {
    if (!std::isfinite(pan) || pan < -1.0f || pan > 1.0f) throw std::invalid_argument("팬은 -1..1 범위여야 합니다");
    SONARIA_FIND_TRACK(id)
    (*it)->pan.store(pan);
}
void Engine::setTrackMute(int id, bool mute) {
    SONARIA_FIND_TRACK(id)
    (*it)->mute.store(mute);
}
void Engine::setMasterGainDb(float db) {
    if (!std::isfinite(db) || db > 24.0f) throw std::invalid_argument("마스터 게인 값이 올바르지 않습니다");
    masterGain_.store(db <= -144.0f ? 0.0f : dbToLin(db));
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
    std::vector<TickEvent> copy;
    {
        SONARIA_FIND_TRACK(id)
        comp_[id] = table;
        copy = tickEvents_;
    }
    setEvents(copy);
}

// ------------------------------------------------------------------ 제어 스레드: 시퀀스
void Engine::setTempoMap(const std::vector<TempoPoint>& points) {
    ensureAlive();
    std::vector<TickEvent> copy;
    {
        std::lock_guard<std::mutex> lk(controlMutex_);
        tempo_.setPoints(points);
        copy = tickEvents_;
    }
    setEvents(copy);
}

std::unique_ptr<Timeline> Engine::compile(const std::vector<TickEvent>& events) const {
    auto tl = std::make_unique<Timeline>();
    tl->events.reserve(events.size());
    uint64_t order = 0;
    for (size_t i = 0; i < events.size(); ++i) {
        const auto& e = events[i];
        const std::string where = " (이벤트 " + std::to_string(i) + ")";
        if (e.tick < 0) throw std::invalid_argument("음수 tick" + where);
        if (e.track < 0 || e.track >= kMaxTracks) throw std::invalid_argument("트랙 번호 범위 밖" + where);
        if (e.channel > 15) throw std::invalid_argument("MIDI 채널 범위 밖" + where);
        if (e.data1 > 127 || e.data2 > 127) throw std::invalid_argument("MIDI 데이터 범위 밖" + where);
        if (e.type == EventType::PitchBend && (e.bend < -8192 || e.bend > 8191))
            throw std::invalid_argument("피치 벤드 범위(-8192..8191) 밖" + where);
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

    // 보정량 배정: note on = 표[음높이][velocity 대역], note off = 짝 note on과 같은 값(길이 보존),
    // CC·벤드 = controllerShift. 같은 음 note off는 다음 note on보다 늦게 디스패치되지 않게 맞춘다.
    std::map<std::tuple<int, int, int>, std::vector<size_t>> perKey; // (track, ch, key) → 이벤트 인덱스
    for (size_t i = 0; i < tl->events.size(); ++i) {
        auto& s = tl->events[i];
        const auto& table = comp_[s.track];
        if (!table || !table->enabled) continue;
        if (s.ev.type == EventType::NoteOn) {
            s.shift = table->shift(s.ev.data1, s.ev.data2);
            perKey[{s.track, s.ev.channel, s.ev.data1}].push_back(i);
        } else if (s.ev.type == EventType::NoteOff) {
            perKey[{s.track, s.ev.channel, s.ev.data1}].push_back(i);
        } else {
            s.shift = table->controllerShift;
        }
    }
    for (auto& [key, idx] : perKey) {
        std::vector<size_t> openOns; // FIFO 짝짓기
        for (size_t k = 0; k < idx.size(); ++k) {
            auto& s = tl->events[idx[k]];
            if (s.ev.type == EventType::NoteOn) {
                openOns.push_back(idx[k]);
            } else if (!openOns.empty()) {
                s.shift = tl->events[openOns.front()].shift;
                openOns.erase(openOns.begin());
                // 다음 note on(같은 음)보다 늦게 나가지 않도록 보정량을 늘린다
                for (size_t m = k + 1; m < idx.size(); ++m) {
                    const auto& nxt = tl->events[idx[m]];
                    if (nxt.ev.type != EventType::NoteOn) continue;
                    const int64_t dOff = s.sample - s.shift, dOn = nxt.sample - nxt.shift;
                    if (dOff > dOn) s.shift = static_cast<int32_t>(s.sample - dOn);
                    break;
                }
            }
        }
    }
    int32_t mx = 0;
    for (const auto& s : tl->events) mx = std::max(mx, s.shift);
    tl->maxShift = mx;
    tl->lastSample = tl->events.empty() ? 0 : tl->events.back().sample;
    return tl;
}

void Engine::setEvents(const std::vector<TickEvent>& events) {
    ensureAlive();
    std::unique_ptr<Timeline> tl;
    {
        std::lock_guard<std::mutex> lk(controlMutex_);
        tl = compile(events);
        tickEvents_ = events;
    }
    std::lock_guard<std::mutex> lk(controlMutex_);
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

void Engine::sendCommand(const Command& c) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (!commands_.push(c)) throw std::runtime_error("명령 큐가 가득 찼습니다(오디오 스레드 응답 없음)");
}

void Engine::play() { sendCommand({CmdType::Play}); }
void Engine::stop() { sendCommand({CmdType::Stop}); }
void Engine::seekSample(int64_t sample) {
    if (sample < 0) throw std::invalid_argument("음수 위치로 이동할 수 없습니다");
    Command c{CmdType::Seek};
    c.a = sample;
    sendCommand(c);
}
void Engine::seekTick(int64_t tick) { seekSample(tempo_.tickToSample(tick)); }
void Engine::setLoopTicks(int64_t startTick, int64_t endTick, bool enabled) {
    if (enabled && (startTick < 0 || endTick <= startTick)) throw std::invalid_argument("루프 구간이 올바르지 않습니다");
    Command c{CmdType::Loop};
    c.a = enabled ? tempo_.tickToSample(startTick) : 0;
    c.b = enabled ? tempo_.tickToSample(endTick) : 0;
    c.flag = enabled;
    sendCommand(c);
}
void Engine::liveNote(int track, int key, int velocity, bool on) {
    if (track < 0 || track >= kMaxTracks || key < 0 || key > 127 || velocity < 0 || velocity > 127)
        throw std::invalid_argument("미리 듣기 음표 값이 범위를 벗어났습니다");
    Command c{CmdType::LiveNote};
    c.track = track;
    c.key = key;
    c.vel = velocity;
    c.flag = on;
    sendCommand(c);
}
void Engine::panic() { sendCommand({CmdType::Panic}); }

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
    s.masterPeak = stMasterPeak_.load();
    return s;
}
void Engine::resetStats() {
    stBlocks_ = 0; stFrames_ = 0; stDropped_ = 0; stNonFinite_ = 0; stClipped_ = 0; stRetrig_ = 0; stReleases_ = 0;
    stLate_ = 0; stOverflow_ = 0;
    stMasterPeak_ = 0.0f;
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
    if (deviceActive_.load()) throw std::runtime_error("장치가 동작 중에는 작업 스레드 수를 바꿀 수 없습니다(STEP 0.5 제약)");
    stopWorkers();
    workerStop_.store(false);
    for (int i = 0; i < n - 1; ++i) workers_.emplace_back([this] { workerLoop(); });
}

void Engine::stopWorkers() {
    if (workers_.empty()) return;
    workerStop_.store(true);
    workGen_.fetch_add(1, std::memory_order_release);
    workGen_.notify_all();
    for (auto& w : workers_) w.join();
    workers_.clear();
}

namespace {
std::atomic<void (*)(bool)> g_workerHook{nullptr};
}

void Engine::setWorkerThreadHook(void (*hook)(bool started)) noexcept { g_workerHook.store(hook); }

void Engine::workerLoop() {
#if SONARIA_HAS_MXCSR
    _mm_setcsr(_mm_getcsr() | 0x8040u);
#endif
    auto* hook = g_workerHook.load();
    if (hook) hook(true);
    uint32_t seen = workGen_.load(std::memory_order_acquire);
    while (true) {
        workGen_.wait(seen, std::memory_order_acquire);
        seen = workGen_.load(std::memory_order_acquire);
        if (workerStop_.load(std::memory_order_acquire)) break;
        runTasks();
    }
    if (hook) hook(false);
}

void Engine::runTasks() noexcept {
    const int n = numTasks_.load(std::memory_order_acquire);
    const int frames = taskFrames_.load(std::memory_order_acquire);
    while (true) {
        const int i = nextTask_.fetch_add(1, std::memory_order_acq_rel);
        if (i >= n) return;
        renderTrack(*tasks_[i], frames);
        doneCount_.fetch_add(1, std::memory_order_acq_rel);
    }
}

// ------------------------------------------------------------------ 오디오 스레드
void Engine::pushEvent(Track& t, const BlockEvent& e) noexcept {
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
        }
        if (c < 255) ++c;
        pushEvent(t, e);
        break;
    }
    case EventType::NoteOff: {
        uint8_t& c = t.keyCount[e.channel][e.data1];
        if (c == 0) return;
        if (--c == 0) pushEvent(t, e);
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
        std::memset(t->laOpen, 0, sizeof(t->laOpen));
    }
    pendingSize_ = 0; // 아직 디스패치하지 않은 미래 이벤트는 버린다
}

void Engine::startTransport(int64_t songPos) noexcept {
    // pre-roll: 보정된 이벤트가 곡 위치 songPos 이전에 시작할 수 있도록 출력을 maxShift만큼 앞에서 시작한다
    outPos_ = songPos - activeTimeline_->maxShift;
    resetLookahead(songPos, songPos);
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
    for (Track* t : activeSet_->slots)
        if (t) std::memset(t->laOpen, 0, sizeof(t->laOpen));
}

void Engine::pushPending(int64_t d, int track, const BlockEvent& ev) noexcept {
    if (pendingSize_ >= pending_.size()) {
        stOverflow_.fetch_add(1, std::memory_order_relaxed);
        return;
    }
    auto later = [](const PendingEvent& a, const PendingEvent& b) {
        if (a.d != b.d) return a.d > b.d;
        if (a.ev.type != b.ev.type) return static_cast<int>(a.ev.type) > static_cast<int>(b.ev.type);
        return a.seq > b.seq;
    };
    pending_[pendingSize_++] = PendingEvent{d, pendingSeq_++, track, ev};
    std::push_heap(pending_.begin(), pending_.begin() + static_cast<std::ptrdiff_t>(pendingSize_), later);
}

void Engine::cutOpenNotes(int64_t uWrap) noexcept {
    for (Track* t : activeSet_->slots) {
        if (!t) continue;
        for (int ch = 0; ch < 16; ++ch) {
            for (int k = 0; k < 128; ++k) {
                if (t->laOpen[ch][k] == 0) continue;
                for (int n = 0; n < t->laOpen[ch][k]; ++n) {
                    BlockEvent off;
                    off.type = EventType::NoteOff;
                    off.channel = static_cast<uint8_t>(ch);
                    off.data1 = static_cast<uint8_t>(k);
                    pushPending(uWrap - t->laShift[ch][k], t->id, off);
                    stReleases_.fetch_add(1, std::memory_order_relaxed);
                }
                t->laOpen[ch][k] = 0;
            }
        }
        // 루프 경계에서 페달과 벤드를 되돌린다(채널 0)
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
                    Track* t = activeSet_->slots[se.track];
                    ++evIndex_;
                    laSong_ = se.sample;
                    if (!t) {
                        stDropped_.fetch_add(1, std::memory_order_relaxed);
                        continue;
                    }
                    if (se.ev.type == EventType::NoteOn) {
                        uint8_t& o = t->laOpen[se.ev.channel][se.ev.data1];
                        if (o < 255) ++o;
                        t->laShift[se.ev.channel][se.ev.data1] = se.shift;
                    } else if (se.ev.type == EventType::NoteOff) {
                        uint8_t& o = t->laOpen[se.ev.channel][se.ev.data1];
                        if (o > 0) --o;
                    }
                    pushPending(u - se.shift, se.track, se.ev);
                    continue;
                }
                return;
            }
        }
        if (loop) {
            const int64_t uWrap = loopEnd_ + laOffset_;
            if (uWrap < target) {
                cutOpenNotes(uWrap);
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
    auto later = [](const PendingEvent& a, const PendingEvent& b) {
        if (a.d != b.d) return a.d > b.d;
        if (a.ev.type != b.ev.type) return static_cast<int>(a.ev.type) > static_cast<int>(b.ev.type);
        return a.seq > b.seq;
    };
    const int64_t end = blockStart + frames;
    while (pendingSize_ > 0 && pending_[0].d < end) {
        std::pop_heap(pending_.begin(), pending_.begin() + static_cast<std::ptrdiff_t>(pendingSize_), later);
        const PendingEvent pe = pending_[--pendingSize_];
        Track* t = activeSet_->slots[pe.track];
        if (!t) {
            stDropped_.fetch_add(1, std::memory_order_relaxed);
            continue;
        }
        BlockEvent e = pe.ev;
        if (pe.d < blockStart) {
            e.offset = 0;
            stLate_.fetch_add(1, std::memory_order_relaxed);
        } else {
            e.offset = static_cast<int>(pe.d - blockStart);
        }
        scheduleNote(*t, e);
    }
}

void Engine::chaseControllers() noexcept {
    // 시작 위치 이전의 마지막 CC64를 추적한다(음표 chase는 하지 않음)
    const auto& evs = activeTimeline_->events;
    for (Track* t : activeSet_->slots) {
        if (!t) continue;
        int last64 = -1;
        for (size_t i = 0; i < evIndex_; ++i) {
            const auto& e = evs[i];
            if (e.track == t->id && e.ev.type == EventType::Controller && e.ev.data1 == 64 && e.ev.channel == 0)
                last64 = e.ev.data2;
        }
        if (last64 >= 64) {
            BlockEvent ped;
            ped.offset = 0;
            ped.type = EventType::Controller;
            ped.data1 = 64;
            ped.data2 = static_cast<uint8_t>(last64);
            pushEvent(*t, ped);
        }
    }
}

void Engine::drainCommands() noexcept {
    Command c;
    while (commands_.pop(c)) {
        switch (c.type) {
        case CmdType::Play:
            if (!playing_) {
                playing_ = true;
                startTransport(transportSong_);
                chaseControllers();
            }
            break;
        case CmdType::Stop:
            if (playing_) {
                playing_ = false;
                transportSong_ = std::max<int64_t>(0, outPos_ - playOffset_);
                releaseAll(0);
            }
            break;
        case CmdType::Seek:
            transportSong_ = c.a;
            if (playing_) {
                releaseAll(0);
                startTransport(c.a);
                chaseControllers();
            }
            break;
        case CmdType::Loop:
            loopEnabled_ = c.flag;
            loopStart_ = c.a;
            loopEnd_ = c.b;
            break;
        case CmdType::LiveNote:
            if (Track* t = activeSet_->slots[c.track]) {
                BlockEvent e; // 실시간 연주는 보정하지 않고 즉시 보낸다
                e.offset = 0;
                e.type = c.flag && c.vel > 0 ? EventType::NoteOn : EventType::NoteOff;
                e.data1 = static_cast<uint8_t>(c.key);
                e.data2 = static_cast<uint8_t>(c.vel);
                scheduleNote(*t, e);
            }
            break;
        case CmdType::Panic:
            for (Track* t : activeSet_->slots) {
                if (!t) continue;
                t->numBlockEvents = 0; // 같은 블록에 먼저 쌓인 이벤트(예: note off)가 패닉 뒤에 적용되지 않게 버린다
                t->backend->allSoundOff();
                std::memset(t->keyCount, 0, sizeof(t->keyCount));
                std::memset(t->laOpen, 0, sizeof(t->laOpen));
            }
            pendingSize_ = 0;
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

void Engine::renderTrack(Track& t, int frames) noexcept {
    float* bufs[2] = {t.bufL.data(), t.bufR.data()};
    t.backend->process(t.blockEvents.data(), t.numBlockEvents, bufs, frames);
    const float g = t.mute.load(std::memory_order_relaxed) ? 0.0f : t.gainLin.load(std::memory_order_relaxed);
    const float p = t.pan.load(std::memory_order_relaxed);
    const float tl = g * std::min(1.0f, 1.0f - p);
    const float tr = g * std::min(1.0f, 1.0f + p);
    const float dl = (tl - t.curL) / static_cast<float>(frames);
    const float dr = (tr - t.curR) / static_cast<float>(frames);
    float pk = 0.0f;
    float cl = t.curL, cr = t.curR;
    for (int i = 0; i < frames; ++i) {
        cl += dl;
        cr += dr;
        bufs[0][i] *= cl;
        bufs[1][i] *= cr;
        pk = std::max(pk, std::max(std::fabs(bufs[0][i]), std::fabs(bufs[1][i])));
    }
    t.curL = tl;
    t.curR = tr;
    if (pk > t.peak.load(std::memory_order_relaxed)) t.peak.store(pk, std::memory_order_relaxed);
}

void Engine::processChunk(float* outL, float* outR, int frames) noexcept {
    adoptPending();
    for (Track* t : activeSet_->slots)
        if (t) t->numBlockEvents = 0;
    drainCommands();

    if (playing_) {
        const int64_t blockStart = outPos_;
        advanceLookahead(blockStart + frames + activeTimeline_->maxShift);
        dispatchPending(blockStart, frames);
        outPos_ += frames;
        while (wrapCount_ > 0 && outPos_ > wraps_[wrapHead_].first) {
            playOffset_ += wraps_[wrapHead_].second;
            wrapHead_ = (wrapHead_ + 1) % static_cast<int>(wraps_.size());
            --wrapCount_;
        }
    }

    // 트랙 렌더(병렬 가능) → 고정 순서로 합산
    int nTasks = 0;
    for (Track* t : activeSet_->slots)
        if (t) tasks_[nTasks++] = t;
    if (!workers_.empty() && nTasks > 1) {
        taskFrames_.store(frames, std::memory_order_relaxed);
        numTasks_.store(nTasks, std::memory_order_relaxed);
        doneCount_.store(0, std::memory_order_relaxed);
        nextTask_.store(0, std::memory_order_release);
        workGen_.fetch_add(1, std::memory_order_release);
        workGen_.notify_all();
        runTasks();
        while (doneCount_.load(std::memory_order_acquire) < nTasks) cpuRelax();
    } else {
        for (int i = 0; i < nTasks; ++i) renderTrack(*tasks_[i], frames);
    }
    std::memset(outL, 0, sizeof(float) * frames);
    std::memset(outR, 0, sizeof(float) * frames);
    for (int k = 0; k < nTasks; ++k) {
        const float* l = tasks_[k]->bufL.data();
        const float* r = tasks_[k]->bufR.data();
        for (int i = 0; i < frames; ++i) {
            outL[i] += l[i];
            outR[i] += r[i];
        }
    }

    const float mg = masterGain_.load(std::memory_order_relaxed);
    const float dm = (mg - masterCur_) / static_cast<float>(frames);
    float mpk = 0.0f;
    uint64_t nonFinite = 0, clipped = 0;
    for (int i = 0; i < frames; ++i) {
        masterCur_ += dm;
        float l = outL[i] * masterCur_, r = outR[i] * masterCur_;
        if (!std::isfinite(l)) { l = 0.0f; ++nonFinite; }
        if (!std::isfinite(r)) { r = 0.0f; ++nonFinite; }
        if (std::fabs(l) > 1.0f) ++clipped;
        if (std::fabs(r) > 1.0f) ++clipped;
        outL[i] = l;
        outR[i] = r;
        mpk = std::max(mpk, std::max(std::fabs(l), std::fabs(r)));
    }
    masterCur_ = mg;
    if (nonFinite) stNonFinite_.fetch_add(nonFinite, std::memory_order_relaxed);
    if (clipped) stClipped_.fetch_add(clipped, std::memory_order_relaxed);
    if (mpk > stMasterPeak_.load(std::memory_order_relaxed)) stMasterPeak_.store(mpk, std::memory_order_relaxed);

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
    stFrames_.fetch_add(static_cast<uint64_t>(frames), std::memory_order_relaxed);
    posPublished_.store(playing_ ? outPos_ - playOffset_ : transportSong_, std::memory_order_release);
    playingPublished_.store(playing_, std::memory_order_release);
}

} // namespace sonaria
