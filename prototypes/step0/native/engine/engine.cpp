#include "engine.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <stdexcept>
#include <thread>

namespace fc {

namespace {
constexpr int kBlockEventCapacity = 4096;
inline float dbToLin(float db) { return std::pow(10.0f, db / 20.0f); }
inline float linToDb(float lin) { return lin <= 0.0f ? -144.0f : 20.0f * std::log10(lin); }
inline bool eventLess(const SeqEvent& a, const SeqEvent& b) {
    if (a.sample != b.sample) return a.sample < b.sample;
    if (a.ev.type != b.ev.type) return static_cast<int>(a.ev.type) < static_cast<int>(b.ev.type);
    return a.order < b.order;
}
} // namespace

Engine::Engine(double sampleRate, int maxBlock, int ppq) : sampleRate_(sampleRate), maxBlock_(maxBlock), tempo_(ppq, sampleRate) {
    if (maxBlock < 16 || maxBlock > 16384) throw std::invalid_argument("maxBlock은 16~16384 범위여야 합니다");
    ownedSet_ = std::make_unique<TrackSet>();
    ownedTimeline_ = std::make_unique<Timeline>();
    activeSet_ = ownedSet_.get();
    activeTimeline_ = ownedTimeline_.get();
}

Engine::~Engine() {
    shutdown_.store(true);
    // 장치는 Engine보다 먼저 닫혀야 한다(바인딩 계층이 보장).
    Timeline* p = pendingTimeline_.exchange(nullptr);
    TrackSet* s = pendingSet_.exchange(nullptr);
    (void)p;
    (void)s; // 소유권은 *Store 벡터에 있다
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
        if (steady_clock::now() > deadline) return; // 장치 정지/장애: 쓰레기 수거를 미룬다
        std::this_thread::sleep_for(milliseconds(1));
    }
    // 장치 비활성: 제어 스레드가 직접 수락
    adoptPending();
}

void Engine::adoptPending() noexcept {
    if (TrackSet* set = pendingSet_.exchange(nullptr, std::memory_order_acq_rel)) {
        activeSet_ = set;
        setAck_.store(set->generation, std::memory_order_release);
    }
    if (Timeline* t = pendingTimeline_.exchange(nullptr, std::memory_order_acq_rel)) {
        activeTimeline_ = t;
        relocate(pos_); // 새 타임라인에서 이벤트 커서 재계산
        timelineAck_.store(t->generation, std::memory_order_release);
    }
}

void Engine::collectGarbage() {
    // graveyard 항목의 세대 = 그 항목을 더 이상 참조하지 않는 첫 스냅샷의 세대.
    // TrackSet과 Timeline은 수락 세대를 따로 확인한다(한쪽만 수락된 상태가 있을 수 있음).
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
    TrackSet* replaced = pendingSet_.exchange(raw, std::memory_order_acq_rel);
    (void)replaced; // 아직 수락 전이던 세트는 setGraveyard_에서 함께 해제된다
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
    // 음원 로딩은 잠금 밖, 제어 스레드에서 수행(오디오 스레드는 계속 동작).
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
    const uint64_t freeAt = nextGeneration_; // 다음에 게시되는 세트부터 참조하지 않음
    graveyard_.emplace_back(freeAt, std::move(victim));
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
        v.push_back(std::move(s));
    }
    return v;
}

#define FC_FIND_TRACK(id)                                                                                  \
    std::lock_guard<std::mutex> lk(controlMutex_);                                                         \
    auto it = std::find_if(owned_.begin(), owned_.end(), [&](auto& t) { return t->id == (id); });          \
    if (it == owned_.end()) throw std::out_of_range("없는 트랙 ID: " + std::to_string(id));

void Engine::setTrackGainDb(int id, float db) {
    if (!std::isfinite(db) || db > 24.0f) throw std::invalid_argument("게인은 유한값이고 +24 dB 이하여야 합니다");
    FC_FIND_TRACK(id)
    (*it)->gainLin.store(db <= -144.0f ? 0.0f : dbToLin(db));
}
void Engine::setTrackPan(int id, float pan) {
    if (!std::isfinite(pan) || pan < -1.0f || pan > 1.0f) throw std::invalid_argument("팬은 -1..1 범위여야 합니다");
    FC_FIND_TRACK(id)
    (*it)->pan.store(pan);
}
void Engine::setTrackMute(int id, bool mute) {
    FC_FIND_TRACK(id)
    (*it)->mute.store(mute);
}
void Engine::setMasterGainDb(float db) {
    if (!std::isfinite(db) || db > 24.0f) throw std::invalid_argument("마스터 게인 값이 올바르지 않습니다");
    masterGain_.store(db <= -144.0f ? 0.0f : dbToLin(db));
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

void Engine::setEvents(const std::vector<TickEvent>& events) {
    ensureAlive();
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
        s.ev.type = (e.type == EventType::NoteOn && e.data2 == 0) ? EventType::NoteOff : e.type;
        s.ev.channel = e.channel;
        s.ev.data1 = e.data1;
        s.ev.data2 = e.data2;
        s.ev.bend = e.bend;
        tl->events.push_back(s);
    }
    std::stable_sort(tl->events.begin(), tl->events.end(), eventLess);
    tl->lastSample = tl->events.empty() ? 0 : tl->events.back().sample;
    std::lock_guard<std::mutex> lk(controlMutex_);
    tickEvents_ = events;
    publishTimeline(std::move(tl));
}

void Engine::sendCommand(const Command& c) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (!commands_.push(c)) throw std::runtime_error("명령 큐가 가득 찼습니다(오디오 스레드 응답 없음)");
    if (!deviceActive_.load()) {
        // 장치가 없으면 다음 오프라인 렌더/process에서 처리된다.
    }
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
    s.masterPeak = stMasterPeak_.load();
    return s;
}
void Engine::resetStats() {
    stBlocks_ = 0; stFrames_ = 0; stDropped_ = 0; stNonFinite_ = 0; stClipped_ = 0; stRetrig_ = 0; stReleases_ = 0;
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

// ------------------------------------------------------------------ 오디오 스레드
void Engine::pushEvent(Track& t, const BlockEvent& e) noexcept {
    if (t.numBlockEvents >= kBlockEventCapacity) {
        stDropped_.fetch_add(1, std::memory_order_relaxed);
        return;
    }
    t.blockEvents[t.numBlockEvents++] = e;
}

void Engine::scheduleNote(Track& t, BlockEvent e) noexcept {
    switch (e.type) {
    case EventType::NoteOn: {
        uint8_t& c = t.keyCount[e.channel][e.data1];
        if (c > 0) { // 같은 음높이 겹침: 재발음(앞 음을 끊고 새로 시작)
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
        if (c == 0) return; // 짝 없는 note off 무시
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
                BlockEvent ped; // 서스테인 페달 해제와 피치 벤드 중앙 복귀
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
}

void Engine::relocate(int64_t sample) noexcept {
    pos_ = sample;
    const auto& evs = activeTimeline_->events;
    auto it = std::lower_bound(evs.begin(), evs.end(), sample,
                               [](const SeqEvent& e, int64_t s) { return e.sample < s; });
    evIndex_ = static_cast<size_t>(it - evs.begin());
}

void Engine::drainCommands(int /*frames*/) noexcept {
    Command c;
    while (commands_.pop(c)) {
        switch (c.type) {
        case CmdType::Play: playing_ = true; break;
        case CmdType::Stop:
            if (playing_) {
                playing_ = false;
                releaseAll(0);
            }
            break;
        case CmdType::Seek: {
            releaseAll(0);
            relocate(c.a);
            // 탐색 위치 이전의 마지막 CC64를 추적(chase)한다. 음표 chase는 하지 않는다.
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
            break;
        }
        case CmdType::Loop:
            loopEnabled_ = c.flag;
            loopStart_ = c.a;
            loopEnd_ = c.b;
            break;
        case CmdType::LiveNote:
            if (Track* t = activeSet_->slots[c.track]) {
                BlockEvent e;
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
                t->backend->allSoundOff();
                std::memset(t->keyCount, 0, sizeof(t->keyCount));
            }
            break;
        }
    }
}

void Engine::process(float* outL, float* outR, int frames) noexcept {
    int done = 0;
    while (done < frames) {
        const int n = std::min(maxBlock_, frames - done);
        processChunk(outL + done, outR + done, n);
        done += n;
    }
}

void Engine::processChunk(float* outL, float* outR, int frames) noexcept {
    adoptPending();
    for (Track* t : activeSet_->slots)
        if (t) t->numBlockEvents = 0;
    drainCommands(frames);

    // 이벤트 수집(루프 경계에서 구간 분할)
    int done = 0;
    while (playing_ && done < frames) {
        int seg = frames - done;
        bool wrap = false;
        if (loopEnabled_ && loopEnd_ > loopStart_ && pos_ < loopEnd_ && pos_ + seg >= loopEnd_) {
            seg = static_cast<int>(loopEnd_ - pos_);
            wrap = true;
        }
        const auto& evs = activeTimeline_->events;
        const int64_t segEnd = pos_ + seg;
        while (evIndex_ < evs.size() && evs[evIndex_].sample < segEnd) {
            const SeqEvent& se = evs[evIndex_++];
            if (se.sample < pos_) continue;
            Track* t = activeSet_->slots[se.track];
            if (!t) {
                stDropped_.fetch_add(1, std::memory_order_relaxed);
                continue;
            }
            BlockEvent e = se.ev;
            e.offset = done + static_cast<int>(se.sample - pos_);
            scheduleNote(*t, e);
        }
        pos_ = segEnd;
        done += seg;
        if (wrap) {
            // 루프 끝: 남은 음표와 페달을 해제한 뒤 시작점으로 이동한다.
            // 블록 끝과 정확히 겹치면 offset = frames - 1에 둔다(1샘플 이른 해제, 문서화된 제약).
            releaseAll(std::min(done, frames - 1));
            relocate(loopStart_);
            if (seg == 0) break; // 방어: 길이 0 루프
        }
    }

    // 렌더 및 믹스
    std::memset(outL, 0, sizeof(float) * frames);
    std::memset(outR, 0, sizeof(float) * frames);
    for (Track* t : activeSet_->slots) {
        if (!t) continue;
        float* bufs[2] = {t->bufL.data(), t->bufR.data()};
        t->backend->process(t->blockEvents.data(), t->numBlockEvents, bufs, frames);
        const float g = t->mute.load(std::memory_order_relaxed) ? 0.0f : t->gainLin.load(std::memory_order_relaxed);
        const float p = t->pan.load(std::memory_order_relaxed);
        const float tl = g * std::min(1.0f, 1.0f - p); // 스테레오 밸런스 법칙: 중앙 = 단위 이득
        const float tr = g * std::min(1.0f, 1.0f + p);
        const float dl = (tl - t->curL) / static_cast<float>(frames);
        const float dr = (tr - t->curR) / static_cast<float>(frames);
        float pk = 0.0f;
        float cl = t->curL, cr = t->curR;
        for (int i = 0; i < frames; ++i) {
            cl += dl;
            cr += dr;
            const float l = bufs[0][i] * cl;
            const float r = bufs[1][i] * cr;
            outL[i] += l;
            outR[i] += r;
            pk = std::max(pk, std::max(std::fabs(l), std::fabs(r)));
        }
        t->curL = tl;
        t->curR = tr;
        float prev = t->peak.load(std::memory_order_relaxed);
        if (pk > prev) t->peak.store(pk, std::memory_order_relaxed);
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
    posPublished_.store(pos_, std::memory_order_release);
    playingPublished_.store(playing_, std::memory_order_release);
}

} // namespace fc
