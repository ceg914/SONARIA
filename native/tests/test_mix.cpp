// STEP 8: 버스·센드, 지연 보정, 믹싱 이펙터, 자동화, 음량 측정. TSan·ASan 빌드에서도 그대로 돌린다.
#include "dsp_util.hpp"
#include "engine.hpp"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <limits>
#include <thread>

using namespace sonaria;

// 오디오 스레드가 처리하는 동안의 new를 센다
static thread_local bool g_audio = false;
static std::atomic<int> g_news{0};
void* operator new(std::size_t n) {
    if (g_audio) ++g_news;
    if (void* p = std::malloc(n ? n : 1)) return p;
    throw std::bad_alloc();
}
void* operator new(std::size_t n, const std::nothrow_t&) noexcept {
    if (g_audio) ++g_news;
    return std::malloc(n ? n : 1);
}
void operator delete(void* p, const std::nothrow_t&) noexcept { std::free(p); }
void* operator new[](std::size_t n) { return operator new(n); }
void operator delete[](void* p) noexcept { std::free(p); }
void operator delete[](void* p, std::size_t) noexcept { std::free(p); }
void operator delete(void* p) noexcept { std::free(p); }
void operator delete(void* p, std::size_t) noexcept { std::free(p); }

static int fails = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); ++fails; } } while (0)
constexpr double kPi = 3.14159265358979323846;

static int add(Engine& e, const char* kind) {
    BackendConfig c;
    c.kind = kind;
    return e.addTrack(kind, c);
}
// 오디오 트랙마다 같은 버퍼를 깐다
static void clips(Engine& e, const std::vector<int>& tracks, std::vector<float> lr) {
    const int64_t n = static_cast<int64_t>(lr.size() / 2);
    e.loadAudioBuffer(1, std::move(lr), 2);
    std::vector<Engine::RegionSpec> r;
    for (int t : tracks) r.push_back({t, 0, n, 0, 0.0f, 1});
    e.setAudioRegions(r);
}
static std::vector<float> impulse(int n, int at = 100, float v = 0.25f) {
    std::vector<float> x(n * 2, 0.0f);
    x[at * 2] = x[at * 2 + 1] = v;
    return x;
}
static std::vector<float> play(Engine& e, int frames, int block = 512) {
    e.seekSample(0);
    e.play();
    return e.renderOffline(frames, block);
}
static std::vector<float> through(const std::string& type, std::vector<float> x, const std::vector<std::pair<std::string, float>>& ps = {}, bool on = true, int block = 256) {
    auto p = createEffect(type);
    p->prepare({48000.0, 4096});
    for (auto& [k, v] : ps) CHECK(p->setParam(k, v));
    p->setEnabled(on);
    const int n = static_cast<int>(x.size() / 2);
    std::vector<float> l(n), r(n);
    for (int i = 0; i < n; ++i) { l[i] = x[i * 2]; r[i] = x[i * 2 + 1]; }
    for (int at = 0; at < n; at += block) {
        ProcessBlock b{l.data() + at, r.data() + at, std::min(block, n - at)};
        if (on || p->handlesBypass()) p->process(b);
    }
    for (int i = 0; i < n; ++i) { x[i * 2] = l[i]; x[i * 2 + 1] = r[i]; }
    return x;
}
static std::vector<float> tone(double hz, double amp, int n, double ph = 0) {
    std::vector<float> x(n * 2);
    for (int i = 0; i < n; ++i) x[i * 2] = x[i * 2 + 1] = static_cast<float>(amp * std::sin(2 * kPi * hz * i / 48000 + ph));
    return x;
}
static double level(const std::vector<float>& x, double hz, int from) { // 한 주파수의 진폭
    double a = 0, b = 0;
    const int n = static_cast<int>(x.size() / 2) - from;
    for (int i = 0; i < n; ++i) { a += x[(from + i) * 2] * std::cos(2 * kPi * hz * i / 48000); b += x[(from + i) * 2] * std::sin(2 * kPi * hz * i / 48000); }
    return 2 * std::hypot(a, b) / n;
}
static double db(double x) { return 20 * std::log10(std::max(1e-12, x)); }
static bool throws(auto&& f) { try { f(); } catch (const std::exception&) { return true; } return false; }

static void latency() {
    for (int block : {64, 512, 1000}) {
        Engine e;
        const int a = add(e, "audio"), b = add(e, "audio"), g = add(e, "bus"), ret = add(e, "bus");
        clips(e, {a, b}, impulse(24000));
        e.setTrackEffectChain(b, {{"builtin.limiter", "lim"}});
        e.setTrackEffectChain(g, {{"builtin.overdrive", "od"}});
        e.setTrackEffectEnabled(g, "od", false); // 꺼도 지연은 남는다
        e.setTrackEffectChain(ret, {{"builtin.pitch", "p"}});
        e.setTrackEffectParam(ret, "p", "semitones", 0);
        e.setTrackEffectParam(ret, "p", "mix", 0);
        e.setRouting({{a, -1, {{ret, 0.0f, false}}}, {b, g, {}}, {g, -1, {}}, {ret, -1, {}}});
        const int lim = 248, pitch = 1022;
        CHECK(e.outputLatency() == std::max(lim + 16, pitch));
        const auto x = play(e, 4800, block);
        const int at = 100 + e.outputLatency();
        double rest = 0;
        for (int i = 0; i < 4800; ++i) if (i != at) rest = std::max<double>(rest, std::fabs(x[i * 2]));
        if (std::fabs(x[at * 2] - 0.75f) > 1e-5 || rest > 1e-5) std::printf("block %d at=%g rest=%g\n", block, x[at * 2], rest);
        CHECK(std::fabs(x[at * 2] - 0.75f) < 1e-5); // 세 길이 한 샘플에서 만난다
        CHECK(rest < 1e-5);
        // stem은 각자의 지연만큼 늦다
        e.clearAll();
        CHECK(e.outputLatency() == 0);
    }
}

static void routing() {
    Engine e;
    const int a = add(e, "audio"), b = add(e, "audio"), g = add(e, "bus"), h = add(e, "bus");
    clips(e, {a, b}, tone(1000, 0.2, 48000));
    CHECK(throws([&] { e.setRouting({{a, b, {}}}); }));               // 버스가 아니다
    CHECK(throws([&] { e.setRouting({{g, h, {}}, {h, g, {}}}); }));   // 순환
    CHECK(throws([&] { e.setRouting({{g, -1, {{g, 0, false}}}}); })); // 자기 자신
    CHECK(throws([&] { e.setRouting({{a, -1, {{g, 0, false}, {g, 0, true}}}}); }));
    e.setRouting({{a, g, {}}, {b, g, {}}, {g, -1, {}}});
    e.setTrackGainDb(g, -6.0206f);
    auto amp = [&] { return level(play(e, 24000), 1000, 4800); };
    CHECK(std::fabs(amp() - 0.2) < 1e-3);
    e.setTrackMute(g, true);
    CHECK(amp() < 1e-6);
    e.setTrackMute(g, false);
    e.setTrackGainDb(g, 0);
    e.setTrackMute(b, true);
    e.setTrackMute(a, true);
    e.setRouting({{a, -1, {{h, -6.0206f, true}}}, {b, -1, {{g, 0, false}}}}); // a는 페이더 앞, b는 뒤
    CHECK(std::fabs(amp() - 0.1) < 1e-3);
    CHECK(e.setSendLevel(a, h, 0));
    CHECK(std::fabs(amp() - 0.2) < 1e-3);
    CHECK(!e.setSendLevel(a, g, 0));
    e.removeTrack(h); // 받는 버스가 없어지면 센드도 없어진다
    CHECK(amp() < 1e-6);
}

static void bypass() {
    std::vector<float> x(48000);
    uint32_t s = 1;
    for (float& v : x) { s = s * 1664525u + 1013904223u; v = static_cast<float>(static_cast<int32_t>(s)) / 8589934592.0f; }
    for (const auto& type : knownEffectTypes()) {
        const auto caps = effectCapabilities(type);
        auto fresh = createEffect(type);
        fresh->prepare({48000.0, 4096});
        CHECK(caps.latencySamples == fresh->latencySamples() || type == "builtin.pitch");
        const int lat = fresh->latencySamples();
        const auto off = through(type, x, {}, false);
        bool same = true;
        for (size_t i = 0; i < x.size(); ++i) same = same && off[i] == (i < size_t(lat) * 2 ? 0.0f : x[i - lat * 2]);
        CHECK(same);
        for (int extreme = 0; extreme < 3; ++extreme) { // 기본값, 모두 최소, 모두 최대에서 유한하고 터지지 않는다
            std::vector<std::pair<std::string, float>> ps;
            if (extreme) for (const auto& d : effectParamDecls(type)) ps.push_back({d.name, extreme == 1 ? d.minValue : d.maxValue});
            const auto y = through(type, x, ps);
            float pk = 0;
            for (float v : y) pk = std::isfinite(v) ? std::max(pk, std::fabs(v)) : 1e9f;
            if (!(pk < 100.0f)) std::printf("%s extreme %d peak %g\n", type.c_str(), extreme, pk);
            CHECK(pk < 100.0f);
        }
        if (!fresh->handlesBypass()) continue;
        auto bad = x;
        bad[2000] = std::numeric_limits<float>::quiet_NaN();
        bad[3001] = std::numeric_limits<float>::infinity();
        const auto y = through(type, bad);
        bool ok = true;
        for (float v : y) ok = ok && std::isfinite(v);
        double tail = 0;
        for (size_t i = y.size() - 9600; i < y.size(); ++i) tail += y[i] * y[i];
        if (!ok || !(tail > 0)) std::printf("%s NaN 회복 실패\n", type.c_str());
        CHECK(ok && tail > 0); // 상태가 오염되지 않고 소리가 돌아온다
    }
}

static void truth() {
    // 리미터: 샘플 사이 피크까지 천장 아래. 엔진의 측정기(별도 구현)로 잰다
    for (double hz : {997.0, 11999.0, 7013.0}) {
        Engine e;
        const int a = add(e, "audio");
        clips(e, {a}, tone(hz, 0.9, 48000, 0.7));
        e.setMasterEffectChain({{"builtin.limiter", "l"}});
        e.setMasterEffectParam("l", "drive_db", 12);
        play(e, 9600);
        e.meters();
        e.renderOffline(28800, 512);
        const auto m = e.meters();
        if (db(m.masterTruePeak) > -0.9) std::printf("리미터 %g Hz: %g dBTP\n", hz, db(m.masterTruePeak));
        CHECK(db(m.masterTruePeak) <= -0.9 && db(m.masterTruePeak) > -3);
        CHECK(e.takeReduction(-1, "l") > 8);
    }
    // 컴프레서 정적 곡선: 크기가 일정한 신호(±0.5 사각파), 문턱 -18, 비율 3, 무릎 0
    std::vector<float> sq(96000);
    for (int i = 0; i < 48000; ++i) sq[i * 2] = sq[i * 2 + 1] = (i / 24) % 2 ? 0.5f : -0.5f;
    auto y = through("builtin.compressor", sq, {{"knee_db", 0}});
    const double in = db(0.5), want = -18 + (in + 18) / 3;
    CHECK(std::fabs(db(std::fabs(y[90000])) - want) < 0.05);
    // EQ: 1 kHz +6 dB, 켜지 않은 대역은 그대로
    y = through("builtin.eq", tone(1000, 0.1, 48000), {{"mid1_db", 6}, {"mid1_hz", 1000}});
    CHECK(std::fabs(db(level(y, 1000, 9600) / 0.1) - 6) < 0.05);
    CHECK(through("builtin.eq", sq) == sq);
    // 게이트: 문턱 아래는 range만큼, 위는 그대로
    y = through("builtin.gate", tone(1000, 0.001, 48000), {{"range_db", 40}});
    CHECK(std::fabs(db(level(y, 1000, 40000) / 0.001) + 40) < 0.5);
    y = through("builtin.gate", tone(1000, 0.1, 48000));
    CHECK(std::fabs(db(level(y, 1000, 9600) / 0.1)) < 0.1);
    // 옥타버: 880 Hz → 440 Hz
    y = through("builtin.pitch", tone(880, 0.2, 48000), {{"mix", 1}});
    CHECK(level(y, 440, 9600) > 5 * level(y, 880, 9600));
    // 딜레이: 100 ms 뒤에 첫 반복, 200 ms 뒤에 피드백만큼
    y = through("builtin.delay", impulse(24000, 100, 0.5f), {{"time_ms", 100}, {"feedback", 0.5f}, {"tone_hz", 20000}, {"mix", 1}});
    CHECK(std::fabs(y[(100 + 4800) * 2] - 0.5f) < 1e-3 && std::fabs(y[(100 + 9600) * 2]) > 0.15f);
    // 잔향: 60 dB 줄어드는 시간이 decay_s의 ±20%
    y = through("builtin.reverb", impulse(144000, 100, 1.0f), {{"decay_s", 2}, {"damp_hz", 20000}, {"mix", 1}, {"predelay_ms", 0}});
    auto energy = [&](int at) { double s = 0; for (int i = at * 2; i < (at + 9600) * 2; ++i) s += y[i] * y[i]; return 10 * std::log10(s); };
    const double slope = (energy(24000) - energy(96000)) / 1.5; // dB/초
    if (std::fabs(60 / slope - 2) > 0.4) std::printf("잔향 시간 %g\n", 60 / slope);
    CHECK(std::fabs(60 / slope - 2) < 0.4);
    // 드라이브: 배음이 생기고, 접힌 성분(에일리어싱)은 작다
    for (const char* t : {"builtin.overdrive", "builtin.distortion", "builtin.fuzz", "builtin.amp"}) {
        y = through(t, tone(5000, 0.2, 48000));
        const double f = level(y, 5000, 9600), h3 = level(y, 15000, 9600), alias = level(y, 48000 - 35000, 9600);
        if (!(h3 > f * 0.005) || !(alias < f * 0.03)) std::printf("%s: 3배음 %g, 접힘 %g\n", t, h3 / f, alias / f);
        CHECK(h3 > f * 0.005 && alias < f * 0.03);
    }
    // 캐비닛: 사용자 응답 = 그대로 곱해 더한 것
    auto cab = createEffect("builtin.cabinet");
    cab->prepare({48000.0, 4096});
    std::vector<float> ir(20, 0.0f);
    ir[0] = ir[1] = 0.6f;
    ir[14] = ir[15] = 0.8f; // 7샘플 뒤
    CHECK(cab->setResource(ir));
    CHECK(!cab->setResource(std::vector<float>(8, 0.0f)));
    std::vector<float> l(200, 0.0f), r(200, 0.0f);
    l[50] = r[50] = 1;
    for (int at = 0, n; at < 200; at += n) { n = std::min(200 - at, at % 3 ? 17 : 40); ProcessBlock b{l.data() + at, r.data() + at, n}; cab->process(b); }
    CHECK(std::fabs(l[50] - 0.6f) < 1e-5 && std::fabs(r[57] - 0.8f) < 1e-5 && std::fabs(l[56]) < 1e-6);
}

static std::vector<float> autoRender(int block, int threads) {
    Engine e;
    std::vector<int> ids;
    for (int i = 0; i < 4; ++i) ids.push_back(add(e, "testpulse"));
    const int g = add(e, "bus"), ret = add(e, "bus");
    e.setWorkerThreads(threads);
    std::vector<TickEvent> ev;
    for (int t : ids)
        for (int b = 0; b < 8; ++b)
            for (int on = 1; on >= 0; --on) {
                TickEvent x;
                x.tick = b * 480 + (on ? 0 : 300) + t * 7;
                x.track = t;
                x.type = on ? EventType::NoteOn : EventType::NoteOff;
                x.data1 = static_cast<uint8_t>(50 + t * 4 + b);
                x.data2 = 100;
                ev.push_back(x);
            }
    std::stable_sort(ev.begin(), ev.end(), [](auto& a, auto& b) { return a.tick < b.tick; });
    e.setEvents(ev);
    e.setTrackEffectChain(ids[0], {{"builtin.gain", "g"}});
    e.setTrackEffectChain(ids[1], {{"builtin.limiter", "l"}, {"builtin.gain", "g"}});
    e.setTrackEffectChain(ret, {{"builtin.gain", "g"}});
    e.setRouting({{ids[0], g, {{ret, -6, false}}}, {ids[1], g, {}}, {ids[2], -1, {{ret, -3, true}}}, {g, -1, {{ret, -12, false}}}, {ret, -1, {}}});
    std::vector<Engine::AutomationSpec> a;
    for (auto [t, inst, lo, hi] : {std::tuple{ids[0], "g", -20.0f, 6.0f}, std::tuple{ids[1], "g", 6.0f, -20.0f}, std::tuple{ret, "g", 0.0f, -12.0f}}) {
        Engine::AutomationSpec s;
        s.track = t;
        s.inst = inst;
        s.param = "gain_db";
        s.points = {{0, lo}, {1920, hi}};
        a.push_back(s);
    }
    Engine::AutomationSpec m;
    m.track = -1;
    m.points = {{0, -40.0f}, {960, 0.0f}, {3000, -60.0f}};
    a.push_back(m);
    e.setAutomation(a);
    return play(e, 90000, block);
}
static void automation() {
    const auto a = autoRender(512, 1), b = autoRender(512, 4), c = autoRender(191, 3);
    CHECK(a == b); // 스레드 수와 무관
    double worst = 0, peak = 0;
    for (size_t i = 0; i < a.size(); ++i) { worst = std::max<double>(worst, std::fabs(a[i] - c[i])); peak = std::max<double>(peak, std::fabs(a[i])); }
    if (!(peak > 0.01) || worst > peak * 0.02) std::printf("블록 크기 차이 %g / %g\n", worst, peak);
    CHECK(peak > 0.01 && worst <= peak * 0.02);
}

static void loudness() { // 1 kHz, -18 dBFS(두 채널) = -18 LUFS
    Engine e;
    const int a = add(e, "audio");
    clips(e, {a}, tone(1000, std::pow(10, -18 / 20.0), 96000));
    play(e, 9600);
    e.meters();
    e.renderOffline(48000, 480);
    const auto m = e.meters();
    CHECK(m.loudness.size() == 10);
    double s = 0;
    for (float v : m.loudness) s += v / m.loudness.size();
    CHECK(std::fabs(-0.691 + 10 * std::log10(s) + 18) < 0.05);
    CHECK(std::fabs(db(m.masterRms) + 21.01) < 0.05 && std::fabs(db(m.trackRms[a]) + 21.01) < 0.05);
}

static void stress() { // 재생 중 경로·체인·값·트랙 바꾸기
    Engine e;
    const int a = add(e, "testpulse"), b = add(e, "testpulse"), g = add(e, "bus"), h = add(e, "bus");
    e.setWorkerThreads(3);
    std::atomic<bool> run{true};
    std::atomic<bool> bad{false};
    e.attachDevice();
    std::thread audio([&] {
        std::vector<float> l(256), r(256);
        while (run.load()) {
            g_audio = true;
            e.process(l.data(), r.data(), 256);
            g_audio = false;
            for (float v : l) if (!std::isfinite(v)) bad = true;
        }
    });
    e.play();
    for (int i = 0; i < 400; ++i) {
        e.liveNote(a, 40 + i % 40, 100, true, 2000);
        e.setRouting(i % 3 == 0 ? std::vector<Engine::RouteSpec>{{a, g, {{h, -6, i % 2 == 0}}}, {b, -1, {{g, -3, false}}}, {g, h, {}}}
                                : std::vector<Engine::RouteSpec>{{a, h, {}}, {h, g, {}}});
        e.setSendLevel(a, h, static_cast<float>(-(i % 20)));
        if (i % 4 == 0) e.setTrackEffectChain(a, i % 8 ? std::vector<EffectSpec>{{"builtin.limiter", "l"}, {"builtin.reverb", "r"}} : std::vector<EffectSpec>{{"builtin.amp", "x"}});
        if (i % 5 == 0) e.setTrackEffectChain(g, i % 10 ? std::vector<EffectSpec>{{"builtin.cabinet", "c"}} : std::vector<EffectSpec>{{"builtin.pitch", "p"}});
        if (i % 7 == 0) e.setEffectResource(g, "c", std::vector<float>(64 + i % 9 * 2, 0.1f));
        if (i % 6 == 0) { // 센드 양 자동화를 넣고 빼는 것과 마스터 체인 교체도 함께 겹친다
            Engine::AutomationSpec x;
            x.track = a;
            x.sendTo = h;
            x.points = {{0, -24.0f}, {i % 12 ? 960 : 1920, 0.0f}};
            e.setAutomation({x});
            e.setMasterEffectChain(i % 12 ? std::vector<EffectSpec>{{"builtin.limiter", "m"}} : std::vector<EffectSpec>{});
        }
        e.setTrackEffectEnabled(a, "l", i % 2);
        e.takeReduction(a, "l");
        e.meters();
        if (i % 50 == 0) { const int t = add(e, "bus"); e.setRouting({{a, t, {}}}); e.removeTrack(t); }
    }
    run = false;
    audio.join();
    e.detachDevice();
    CHECK(!bad);
    CHECK(g_news.load() == 0); // 오디오 스레드에서 할당이 없다
}

int main() {
    latency();
    routing();
    bypass();
    truth();
    automation();
    loudness();
    stress();
    std::printf(fails ? "실패 %d\n" : "모두 통과\n", fails);
    return fails ? 1 : 0;
}
