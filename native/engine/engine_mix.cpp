// STEP 8: 버스·센드 경로, 지연 보정, 마스터 음량 측정, 이펙터 자동화.
#include "dsp_util.hpp"
#include "engine.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstring>
#include <stdexcept>
#include <thread>

namespace sonaria {
namespace {
constexpr int kGrid = 64;
inline void storeMax(std::atomic<float>& a, float v) {
    if (v > a.load(std::memory_order_relaxed)) a.store(v, std::memory_order_relaxed);
}
const std::array<float, 68>& interpTaps() { // 4배 보간 필터(위상 4 × 17탭). 가운데는 32
    static const std::array<float, 68> h = [] {
        std::array<float, 68> t{};
        double sum = 0;
        for (int i = 0; i < 65; ++i) {
            const double m = i - 32, x = m / 4.0 * 3.14159265358979323846;
            const double w = 0.42 + 0.5 * std::cos(3.14159265358979323846 * m / 33.0) + 0.08 * std::cos(2 * 3.14159265358979323846 * m / 33.0);
            t[i] = static_cast<float>((m == 0 ? 1.0 : std::sin(x) / x) * w);
            sum += t[i];
        }
        for (float& v : t) v = static_cast<float>(v * 4.0 / sum);
        return t;
    }();
    return h;
}
} // namespace

// ------------------------------------------------------------------ 경로
void Engine::Edge::shift(float* l, float* r, int frames) noexcept {
    if (delay == 0) return;
    for (int i = 0; i < frames; ++i) {
        const float a = dl[w], b = dr[w];
        dl[w] = l[i];
        dr[w] = r[i];
        l[i] = a;
        r[i] = b;
        if (++w == delay) w = 0;
    }
}

void Engine::Edge::run(const float* l, const float* r, float* ol, float* orr, int frames) noexcept {
    const float to = lin.load(std::memory_order_relaxed), d = (to - cur) / static_cast<float>(frames);
    float g = cur;
    for (int i = 0; i < frames; ++i) {
        float a = l ? l[i] : 0.0f, b = l ? r[i] : 0.0f;
        if (delay > 0) {
            std::swap(a, dl[w]);
            std::swap(b, dr[w]);
            if (++w == delay) w = 0;
        }
        g += d;
        if (ol) {
            ol[i] += a * g;
            orr[i] += b * g;
        }
    }
    cur = to;
}

std::unique_ptr<Engine::Routing> Engine::buildRouting(const std::vector<RouteSpec>& routes) const {
    std::array<const Track*, kMaxTracks> tr{};
    bool need = false;
    for (const auto& t : owned_) {
        tr[t->id] = t.get();
        need = need || t->isBus || (t->ownedChain && t->ownedChain->latencySamples() > 0);
    }
    std::array<const RouteSpec*, kMaxTracks> spec{};
    for (const auto& r : routes) {
        if (r.track < 0 || r.track >= kMaxTracks || !tr[r.track]) throw std::invalid_argument("경로의 트랙이 없습니다");
        if (spec[r.track]) throw std::invalid_argument("한 트랙의 경로가 두 번 나왔습니다");
        spec[r.track] = &r;
        auto bus = [&](int id) {
            if (id < 0 || id >= kMaxTracks || !tr[id] || !tr[id]->isBus) throw std::invalid_argument("보낼 곳이 버스가 아닙니다");
        };
        if (r.output != -1) bus(r.output);
        for (size_t i = 0; i < r.sends.size(); ++i) {
            bus(r.sends[i].target);
            if (!std::isfinite(r.sends[i].levelDb) || r.sends[i].levelDb > 24.0f) throw std::invalid_argument("보내는 양이 올바르지 않습니다");
            for (size_t j = 0; j < i; ++j)
                if (r.sends[j].target == r.sends[i].target) throw std::invalid_argument("같은 버스로 가는 센드가 둘입니다");
        }
    }
    // 버스 순서(위상 정렬). 되돌아오는 경로가 있으면 끝까지 줄지 않는다
    std::array<int, kMaxTracks> in{};
    auto each = [&](int id, auto&& f) {
        if (!spec[id]) return;
        for (const auto& s : spec[id]->sends) f(s.target);
        if (spec[id]->output >= 0) f(spec[id]->output);
    };
    int buses = 0;
    for (int i = 0; i < kMaxTracks; ++i)
        if (tr[i]) { buses += tr[i]->isBus; each(i, [&](int d) { ++in[d]; }); }
    auto out = std::make_unique<Routing>();
    std::array<int, kMaxTracks> arriveIn{}; // 노드 입력의 지연
    auto settle = [&](int id) {             // 입력이 모두 정해진 노드
        out->own[id] = arriveIn[id] + (tr[id]->ownedChain ? tr[id]->ownedChain->latencySamples() : 0);
        each(id, [&](int d) { arriveIn[d] = std::max(arriveIn[d], out->own[id]); });
        if (!spec[id] || spec[id]->output < 0) out->latency = std::max(out->latency, out->own[id]);
    };
    for (int i = 0; i < kMaxTracks; ++i)
        if (tr[i] && !tr[i]->isBus) { settle(i); each(i, [&](int d) { --in[d]; }); }
    std::array<bool, kMaxTracks> done{};
    for (bool moved = true; moved;) {
        moved = false;
        for (int i = 0; i < kMaxTracks; ++i)
            if (tr[i] && tr[i]->isBus && !done[i] && in[i] == 0) {
                done[i] = moved = true;
                out->order.push_back(i);
                settle(i);
                each(i, [&](int d) { --in[d]; });
            }
    }
    if (static_cast<int>(out->order.size()) != buses) throw std::invalid_argument("되돌아오는 경로는 만들 수 없습니다");
    if (!need) return nullptr;
    for (int i = 0; i < kMaxTracks; ++i) {
        if (!tr[i]) continue;
        const uint32_t from = static_cast<uint32_t>(out->edges.size());
        auto add = [&](int dst, bool send, bool pre, float lin) {
            const int delay = (dst < 0 ? out->latency : arriveIn[dst]) - out->own[i];
            std::shared_ptr<Edge> e;
            if (ownedRouting_)
                for (const auto& o : ownedRouting_->edges)
                    if (o->src == i && o->dst == dst && o->send == send && o->pre == pre && o->delay == delay) e = o;
            if (!e) {
                e = std::make_shared<Edge>();
                e->src = i;
                e->dst = dst;
                e->send = send;
                e->pre = pre;
                e->delay = delay;
                e->cur = send ? 0.0f : 1.0f;
                e->dl.assign(delay, 0.0f);
                e->dr.assign(delay, 0.0f);
            }
            e->lin.store(lin, std::memory_order_relaxed);
            out->edges.push_back(std::move(e));
            return delay;
        };
        if (spec[i])
            for (const auto& s : spec[i]->sends) {
                add(s.target, true, s.pre, dbToLin(s.levelDb));
                out->pre[i] = out->pre[i] || s.pre;
            }
        out->arrive[i] = out->own[i] + add(spec[i] ? spec[i]->output : -1, false, false, 1.0f);
        out->range[i] = {from, static_cast<uint32_t>(out->edges.size())};
    }
    return out;
}

void Engine::publishRouting(std::unique_ptr<Routing> r) {
    using namespace std::chrono;
    const uint64_t gen = nextGeneration_++;
    if (r) r->generation = gen;
    Routing* raw = r.get();
    routingGraveyard_.emplace_back(gen, std::move(ownedRouting_));
    ownedRouting_ = std::move(r);
    pendingRouting_.store(raw, std::memory_order_release);
    routingGen_.store(gen, std::memory_order_release); // 포인터보다 나중. 받는 쪽은 이 값을 먼저 읽는다
    routingChanged_.store(true, std::memory_order_release);
    const auto deadline = steady_clock::now() + milliseconds(2000);
    while (deviceActive_.load() && routingAck_.load(std::memory_order_acquire) < gen && steady_clock::now() < deadline)
        std::this_thread::sleep_for(milliseconds(1));
    if (!deviceActive_.load()) adoptPending();
    const uint64_t ack = routingAck_.load(std::memory_order_acquire);
    std::erase_if(routingGraveyard_, [&](auto& g) { return !deviceActive_.load() || g.first <= ack; });
}

void Engine::adoptRouting() noexcept {
    if (!routingChanged_.exchange(false, std::memory_order_acq_rel)) return;
    const uint64_t gen = routingGen_.load(std::memory_order_acquire);
    activeRouting_ = pendingRouting_.load(std::memory_order_acquire);
    if (activeRouting_ && !playing_) // 멈춰 있을 때 만든 센드는 처음부터 제 크기로 시작한다(실시간과 내보내기가 같다)
        for (auto& e : activeRouting_->edges) e->cur = e->lin.load(std::memory_order_relaxed);
    routingAck_.store(gen, std::memory_order_release);
}

void Engine::setRouting(const std::vector<RouteSpec>& routes) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    auto r = buildRouting(routes);
    // 나가는 곳이나 센드가 없어지는 트랙만 줄인다. 지연이 달라지면 모두 줄이고 지연선이 빌 때까지 기다린다
    std::array<Track*, kMaxTracks> byId{};
    for (Track* t : ownedTracks()) byId[t->id] = t;
    auto delayOf = [](const Routing* x, int id) { return x ? std::pair{x->own[id], x->arrive[id]} : std::pair{0, 0}; };
    auto keeps = [&](int id, int dst, bool send, bool pre) {
        for (const auto& x : routes)
            if (x.track == id) return send ? std::any_of(x.sends.begin(), x.sends.end(), [&](const auto& v) { return v.target == dst && v.pre == pre; }) : x.output == dst;
        return !send && dst < 0;
    };
    std::vector<Track*> quiet;
    bool moved = false;
    for (int i = 0; i < kMaxTracks; ++i) {
        if (!byId[i]) continue;
        moved = moved || delayOf(r.get(), i) != delayOf(ownedRouting_.get(), i);
        const RouteSpec* old = nullptr;
        for (const auto& x : routeSpecs_) if (x.track == i) old = &x;
        bool same = keeps(i, old ? old->output : -1, false, false);
        if (old) for (const auto& v : old->sends) same = same && keeps(i, v.target, true, v.pre);
        if (!same) quiet.push_back(byId[i]);
    }
    if (moved) quiet = ownedTracks();
    Duck duck(*this, quiet, false, moved && ownedRouting_ ? ownedRouting_->latency : 0);
    routeSpecs_ = routes;
    if (r || ownedRouting_) publishRouting(std::move(r));
    if (moved && ownedRouting_) duck.settle(ownedRouting_->latency);
}

void Engine::refreshRouting() {
    auto has = [&](int id) { return std::any_of(owned_.begin(), owned_.end(), [&](auto& t) { return t->id == id; }); };
    std::erase_if(routeSpecs_, [&](const auto& r) { return !has(r.track); });
    for (auto& r : routeSpecs_) {
        if (r.output >= 0 && !has(r.output)) r.output = -1;
        std::erase_if(r.sends, [&](const auto& s) { return !has(s.target); });
    }
    auto r = buildRouting(routeSpecs_);
    if (!r && !ownedRouting_) return;
    if (r && ownedRouting_ && r->edges == ownedRouting_->edges && r->order == ownedRouting_->order && r->own == ownedRouting_->own) return;
    publishRouting(std::move(r));
}

bool Engine::setSendLevel(int track, int target, float db) {
    if (!std::isfinite(db)) throw std::invalid_argument("보내는 양은 유한값이어야 합니다");
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    if (!ownedRouting_) return false;
    for (auto& r : routeSpecs_)
        if (r.track == track)
            for (auto& s : r.sends)
                if (s.target == target) s.levelDb = db;
    for (auto& e : ownedRouting_->edges)
        if (e->send && e->src == track && e->dst == target) {
            e->lin.store(dbToLin(db), std::memory_order_relaxed);
            return true;
        }
    return false;
}

int Engine::outputLatency() const {
    std::lock_guard<std::mutex> lk(controlMutex_);
    return (ownedRouting_ ? ownedRouting_->latency : 0) + (ownedMasterChain_ ? ownedMasterChain_->latencySamples() : 0);
}

int Engine::trackLatency(int id) const {
    requireTrack(id);
    std::lock_guard<std::mutex> lk(controlMutex_);
    return ownedRouting_ ? ownedRouting_->arrive[id] : 0;
}

EffectProcessor* Engine::findEffect(int id, const std::string& instanceId) const {
    const EffectChain* c = id < 0 ? ownedMasterChain_.get() : trackRef(id).ownedChain.get();
    if (c)
        for (const auto& it : c->items)
            if (it.instanceId == instanceId) return it.proc.get();
    return nullptr;
}

float Engine::takeReduction(int id, const std::string& instanceId) {
    std::unique_lock<std::mutex> lk(controlMutex_, std::try_to_lock); // 화면이 부른다. 구조를 바꾸는 중이면 기다리지 않는다
    if (!lk) return 0.0f;
    EffectProcessor* p = findEffect(id, instanceId);
    return p ? p->takeReduction() : 0.0f;
}

bool Engine::setEffectResource(int id, const std::string& instanceId, const std::vector<float>& lr) {
    ensureAlive();
    std::lock_guard<std::mutex> lk(controlMutex_);
    EffectProcessor* p = findEffect(id, instanceId);
    return p && p->setResource(lr);
}

// ------------------------------------------------------------------ 오디오 스레드
void Engine::sumRouted(float* outL, float* outR, int frames) noexcept {
    const Routing& rt = *activeRouting_;
    for (int b : rt.order)
        if (Track* t = activeSet_->slots[b]) {
            std::memset(t->bufL.data(), 0, sizeof(float) * frames);
            std::memset(t->bufR.data(), 0, sizeof(float) * frames);
        }
    auto sendLane = [&](int id, int dst) -> const Timeline::AutoLane* {
        for (const auto& x : activeTimeline_->sends)
            if (x.track == id && x.target == dst) return &x.lane;
        return nullptr;
    };
    auto send = [&](Track& t, bool dropped) {
        if (!dropped && t.automated) applyAutomation(t, frames);
        const auto [from, to] = rt.range[t.id];
        for (uint32_t k = from; k < to; ++k) {
            Edge& e = *rt.edges[k];
            Track* d = e.dst >= 0 ? activeSet_->slots[e.dst] : nullptr;
            float* ol = e.dst < 0 ? outL : d ? d->bufL.data() : nullptr;
            float* orr = e.dst < 0 ? outR : d ? d->bufR.data() : nullptr;
            if (dropped) {
                e.run(nullptr, nullptr, ol, orr, frames);
            } else if (const Timeline::AutoLane* lane = e.send ? sendLane(t.id, e.dst) : nullptr) {
                runSendAuto(e, *lane, e.pre ? t.preL.data() : t.bufL.data(), e.pre ? t.preR.data() : t.bufR.data(), ol, orr, frames, rt.own[t.id] + e.delay);
            } else if (e.send) {
                e.run(e.pre ? t.preL.data() : t.bufL.data(), e.pre ? t.preR.data() : t.bufR.data(), ol, orr, frames);
            } else { // 출력: 버퍼 자체를 늦춰 stem도 같은 신호가 되게 한다
                e.shift(t.bufL.data(), t.bufR.data(), frames);
                if (ol)
                    for (int i = 0; i < frames; ++i) {
                        ol[i] += t.bufL[i];
                        orr[i] += t.bufR[i];
                    }
            }
        }
        if (from == to && !dropped) // 경로표보다 먼저 들어온 트랙
            for (int i = 0; i < frames; ++i) {
                outL[i] += t.bufL[i];
                outR[i] += t.bufR[i];
            }
    };
    for (Track* t : activeSet_->slots) {
        if (!t || t->isBus) continue;
        const bool dropped = t->abandonedThisBlock || t->late.load(std::memory_order_relaxed);
        if (dropped) stDropBlocks_.fetch_add(1, std::memory_order_relaxed);
        send(*t, dropped);
    }
    for (int b : rt.order)
        if (Track* t = activeSet_->slots[b]) {
            renderTrack(*t, frames, blockGen_);
            send(*t, false);
        }
}

void Engine::applyFx(Track* t, EffectChain& c, float* l, float* r, int frames) noexcept {
    const auto [from, to] = activeTimeline_->fxRange[t ? t->id + 1 : 0];
    for (const auto& it : c.items)
        if (it.proc) it.proc->clearAuto();
    if (from == to) {
        ProcessBlock pb{l, r, frames};
        c.process(pb);
        return;
    }
    // 이 체인에 들어온 소리가 이미 늦은 만큼 자동화도 늦춘다
    const int lag = !activeRouting_ ? 0 : t ? activeRouting_->own[t->id] - c.latencySamples() : activeRouting_->latency;
    auto run = [&](int at, int n, int64_t song, bool moving) {
        while (n > 0) {
            const int64_t s = song - lag;
            const int m = moving ? static_cast<int>(std::min<int64_t>(n, kGrid - ((s % kGrid) + kGrid) % kGrid)) : n;
            for (uint32_t k = from; k < to; ++k) {
                const auto& a = activeTimeline_->fx[k];
                for (const auto& it : c.items)
                    if (it.proc && it.idHash == a.inst) it.proc->setAuto(a.param, a.lane.at(s));
            }
            ProcessBlock pb{l + at, r + at, m};
            c.process(pb);
            at += m;
            n -= m;
            song += m;
        }
    };
    if (numSegs_ == 0) run(0, frames, transportSong_, false);
    for (int i = 0; i < numSegs_; ++i) run(segs_[i].offset, segs_[i].length, segs_[i].song, true);
}

void Engine::applyMasterAutomation(float* l, float* r, int frames) noexcept {
    const auto& lane = activeTimeline_->autoMaster;
    const float k = static_cast<float>(1.0 - std::exp(-1.0 / (0.002 * sampleRate_)));
    const int lag = (activeRouting_ ? activeRouting_->latency : 0) + (activeMasterChain_ ? activeMasterChain_->latencySamples() : 0);
    float cur = masterCur_;
    auto run = [&](int at, int n, int64_t song, bool moving) {
        while (n > 0) {
            const int64_t s = song - lag, off = ((s % kGrid) + kGrid) % kGrid;
            const int m = moving ? static_cast<int>(std::min<int64_t>(n, kGrid - off)) : n;
            const float g0 = dbToLin(lane.at(moving ? s - off : s)), d = moving ? (dbToLin(lane.at(s - off + kGrid)) - g0) / kGrid : 0.0f;
            if (masterSnap_) { cur = g0 + d * static_cast<float>(off); masterSnap_ = false; }
            for (int i = 0; i < m; ++i) {
                cur += (g0 + d * static_cast<float>(off + i) - cur) * k;
                l[at + i] *= cur;
                r[at + i] *= cur;
            }
            at += m;
            n -= m;
            song += m;
        }
    };
    if (numSegs_ == 0) run(0, frames, transportSong_, false);
    for (int i = 0; i < numSegs_; ++i) run(segs_[i].offset, segs_[i].length, segs_[i].song, true);
    masterCur_ = cur;
}

// 센드 양 자동화. 지연선을 지난 소리에 곱하므로 그만큼 늦은 곡 위치의 값을 쓴다
void Engine::runSendAuto(Edge& e, const Timeline::AutoLane& lane, const float* l, const float* r, float* ol, float* orr, int frames, int lag) noexcept {
    const float k = static_cast<float>(1.0 - std::exp(-1.0 / (0.002 * sampleRate_)));
    float cur = e.cur;
    auto run = [&](int at, int n, int64_t song, bool moving) {
        while (n > 0) {
            const int64_t s = song - lag, off = ((s % kGrid) + kGrid) % kGrid;
            const int m = moving ? static_cast<int>(std::min<int64_t>(n, kGrid - off)) : n;
            const float g0 = dbToLin(lane.at(moving ? s - off : s)), d = moving ? (dbToLin(lane.at(s - off + kGrid)) - g0) / kGrid : 0.0f;
            if (e.snap) { cur = g0 + d * static_cast<float>(off); e.snap = false; }
            for (int i = 0; i < m; ++i) {
                float a = l[at + i], b = r[at + i];
                if (e.delay > 0) {
                    std::swap(a, e.dl[e.w]);
                    std::swap(b, e.dr[e.w]);
                    if (++e.w == e.delay) e.w = 0;
                }
                cur += (g0 + d * static_cast<float>(off + i) - cur) * k;
                if (ol) {
                    ol[at + i] += a * cur;
                    orr[at + i] += b * cur;
                }
            }
            at += m;
            n -= m;
            song += m;
        }
    };
    if (numSegs_ == 0) run(0, frames, transportSong_ + lag, false); // 멈춰 있을 때는 그 자리의 값
    for (int i = 0; i < numSegs_; ++i) run(segs_[i].offset, segs_[i].length, segs_[i].song, true);
    e.cur = cur;
}

// ------------------------------------------------------------------ 재생 중 구조 변경의 전환
void Engine::applyDuck(bool on, float& cur, float step, float* l, float* r, int frames) noexcept {
    const float d = on ? -step : step;
    for (int i = 0; i < frames; ++i) {
        cur = std::clamp(cur + d, 0.0f, 1.0f);
        l[i] *= cur;
        r[i] *= cur;
    }
}

std::vector<Engine::Track*> Engine::ownedTracks() const {
    std::vector<Track*> out;
    for (const auto& t : owned_) out.push_back(t.get());
    return out;
}

Engine::Duck::Duck(Engine& eng, const std::vector<Track*>& ts, bool master, int extra) : e(eng) {
    using namespace std::chrono;
    if (!e.deviceActive_.load() || (ts.empty() && !master)) return;
    on = true;
    e.masterDucked_ = false;
    for (Track* t : ts) t->ducked = false;
    for (Track* t : ts) t->duck.store(true, std::memory_order_release);
    if (master) e.masterDuck_.store(true, std::memory_order_release);
    const auto deadline = steady_clock::now() + milliseconds(300); // 콜백이 멎었으면 전환 처리를 포기하고 바꾼다
    auto wait = [&](auto&& ok) {
        while (e.deviceActive_.load() && !ok() && steady_clock::now() < deadline) std::this_thread::sleep_for(milliseconds(1));
    };
    wait([&] { return (!master || e.masterDucked_.load(std::memory_order_acquire)) &&
                      std::all_of(ts.begin(), ts.end(), [](Track* t) { return t->ducked.load(std::memory_order_acquire); }); });
    settle(extra);
}

void Engine::Duck::settle(int frames) {
    using namespace std::chrono;
    if (!on || frames <= 0) return;
    const uint64_t until = e.framesTotal_.load(std::memory_order_acquire) + static_cast<uint64_t>(frames);
    const auto deadline = steady_clock::now() + milliseconds(300);
    while (e.deviceActive_.load() && e.framesTotal_.load(std::memory_order_acquire) < until && steady_clock::now() < deadline)
        std::this_thread::sleep_for(milliseconds(1));
}

Engine::Duck::~Duck() {
    for (const auto& t : e.owned_) t->duck.store(false, std::memory_order_release);
    e.masterDuck_.store(false, std::memory_order_release);
}

void Engine::addRms(int id, const float* l, const float* r, int frames) noexcept {
    float s = 0.0f;
    for (int i = 0; i < frames; ++i) s += l[i] * l[i] + r[i] * r[i];
    rmsSq_[id].store(rmsSq_[id].load(std::memory_order_relaxed) + s, std::memory_order_relaxed);
    rmsN_[id].fetch_add(static_cast<uint32_t>(frames), std::memory_order_relaxed);
}

void Engine::initMeters() {
    // ITU-R BS.1770의 K 가중(고역 선반 + 고역 통과). 48 kHz가 아니어도 같은 응답이 되게 식으로 구한다
    const double pi = 3.14159265358979323846;
    double K = std::tan(pi * 1681.974450955533 / sampleRate_), Q = 0.7071752369554196;
    const double Vh = std::pow(10.0, 3.999843853973347 / 20.0), Vb = std::pow(Vh, 0.4996667741545416);
    double a0 = 1.0 + K / Q + K * K;
    kCoef_[0] = (Vh + Vb * K / Q + K * K) / a0;
    kCoef_[1] = 2.0 * (K * K - Vh) / a0;
    kCoef_[2] = (Vh - Vb * K / Q + K * K) / a0;
    kCoef_[3] = 2.0 * (K * K - 1.0) / a0;
    kCoef_[4] = (1.0 - K / Q + K * K) / a0;
    K = std::tan(pi * 38.13547087602444 / sampleRate_);
    Q = 0.5003270373238773;
    a0 = 1.0 + K / Q + K * K;
    kCoef_[5] = 1.0;
    kCoef_[6] = -2.0;
    kCoef_[7] = 1.0;
    kCoef_[8] = 2.0 * (K * K - 1.0) / a0;
    kCoef_[9] = (1.0 - K / Q + K * K) / a0;
    kBlock_ = static_cast<int>(std::lround(sampleRate_ * 0.1));
    interpTaps();
}

void Engine::measureMaster(const float* l, const float* r, int frames) noexcept {
    const auto& h = interpTaps();
    const float* x[2] = {l, r};
    float tp = 0.0f, sq = 0.0f;
    for (int i = 0; i < frames; ++i) {
        for (int c = 0; c < 2; ++c) {
            double v = x[c][i];
            sq += x[c][i] * x[c][i];
            for (int s = 0; s < 2; ++s) {
                const double* k = kCoef_ + s * 5;
                double* z = &kState_.z[s * 2 + c][0];
                const double y = k[0] * v + z[0];
                z[0] = k[1] * v - k[3] * y + z[1];
                z[1] = k[2] * v - k[4] * y;
                v = y;
            }
            kSum_ += v * v;
            auto& hist = tpHist_[c];
            hist[tpPos_] = x[c][i];
            // 보간값은 이웃 표본 합보다 클 수 없다. 조용한 구간은 건너뛰지 않고 그대로 센다(비용이 일정하다)
            for (int ph = 0; ph < 4; ++ph) {
                float y = 0.0f;
                for (int k = 0; k < 17; ++k) y += h[4 * k + ph] * hist[(tpPos_ - k) & 31];
                tp = std::max(tp, std::fabs(y));
            }
        }
        tpPos_ = (tpPos_ + 1) & 31;
        if (++kFrames_ >= kBlock_) {
            loudQ_.push(static_cast<float>(kSum_ / kFrames_)); // 가득 차면(화면이 읽지 않음) 버린다
            kSum_ = 0;
            kFrames_ = 0;
        }
    }
    storeMax(meterTruePeak_, tp);
    masterSumSq_.store(masterSumSq_.load(std::memory_order_relaxed) + sq, std::memory_order_relaxed);
    masterSumN_.fetch_add(static_cast<uint32_t>(frames), std::memory_order_relaxed);
}

} // namespace sonaria
