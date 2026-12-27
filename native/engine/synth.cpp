// 자체 감산 신시사이저: 발진기 2개 + 잡음 → 상태 변수 필터 → 음량 포락선. LFO는 음마다 따로 돌고 음이 시작될 때 처음부터 간다.
//
// 같은 이벤트면 블록 크기와 상관없이 같은 소리가 나야 한다(실시간 = 내보내기). 그래서 블록 단위로 바뀌는 값을 두지 않는다.
// 필터·LFO 계수는 음의 나이로 16샘플마다 다시 계산하고, 잡음 씨앗은 건반과 세기로 정한다.
//
// 앨리어싱: 2배 샘플레이트에서 polyBLEP 톱니·사각파를 만들고 반대역 FIR로 내린다. 출력이 (kTaps-1)/4 샘플 늦는다.
#include "synth.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstring>
#include <locale>
#include <sstream>
#include <stdexcept>

namespace sonaria {
namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr int kVoices = 32;
constexpr int kCtl = 32;     // 계수를 다시 계산하는 간격(2배 샘플)
constexpr int kTaps = 63;    // 4n+3이면 가운데를 뺀 짝수 간격 계수가 0이다
constexpr float kSilence = 1e-4f;

struct Params {
    std::map<std::string, float> v = {
        {"osc1", 2}, {"osc2", 2}, {"osc2_semi", 0}, {"osc2_cents", 7}, {"mix", 0.5f}, {"noise", 0}, {"width", 0.5f},
        {"attack", 5}, {"decay", 200}, {"sustain", 0.7f}, {"release", 200},
        {"filter", 0}, {"cutoff", 4000}, {"resonance", 0.1f}, {"key_track", 0.5f},
        {"env_amount", 1}, {"env_attack", 5}, {"env_decay", 300}, {"env_sustain", 0.3f}, {"env_release", 200},
        {"lfo_rate", 5}, {"lfo_pitch", 0}, {"lfo_filter", 0}, {"lfo_amp", 0}, {"level", -9}};
    explicit Params(const std::string& s) {
        std::istringstream in(s);
        std::string item;
        while (std::getline(in, item, ';')) {
            if (item.empty()) continue;
            const auto eq = item.find('=');
            const auto it = eq == std::string::npos ? v.end() : v.find(item.substr(0, eq));
            if (it == v.end()) throw std::invalid_argument("신시사이저 설정을 읽을 수 없습니다: " + item);
            std::istringstream num(item.substr(eq + 1));
            num.imbue(std::locale::classic());
            float x = 0;
            if (!(num >> x) || !std::isfinite(x)) throw std::invalid_argument("신시사이저 값이 올바르지 않습니다: " + item);
            it->second = x;
        }
    }
    float get(const char* k, float lo, float hi) const { return std::clamp(v.at(k), lo, hi); }
};

struct Env {
    float a, d, s, r; // 샘플마다의 증가량 또는 계수
    void set(float am, float dm, float sus, float rm, double sr) {
        a = static_cast<float>(1.0 / std::max(1.0, am * 0.001 * sr));
        // 정한 시간에 남은 양이 0.1%(-60 dB)가 되는 지수 감쇠
        d = static_cast<float>(1.0 - std::exp(-6.9078 / std::max(1.0, dm * 0.001 * sr)));
        r = static_cast<float>(1.0 - std::exp(-6.9078 / std::max(1.0, rm * 0.001 * sr)));
        s = sus;
    }
    struct State {
        float x = 0;
        int stage = 0; // 0 올라감, 1 내려감·유지, 2 놓음
    };
    float step(State& e) const noexcept {
        if (e.stage == 0) {
            e.x += a;
            if (e.x >= 1.0f) { e.x = 1.0f; e.stage = 1; }
        } else if (e.stage == 1) {
            e.x += (s - e.x) * d;
        } else {
            e.x -= e.x * r;
        }
        return e.x;
    }
};

// 높이 2인 계단을 부드럽게 하는 보정값. 3차 B-스플라인을 적분한 4점 polyBLEP이다(2점보다 접힌 성분이 작다).
inline double blepHalf(double x) noexcept { // x: 계단까지 남은 샘플(-2~0)
    if (x < -1.0) { const double y = (x + 2.0) * (x + 2.0); return y * y / 12.0; }
    return 1.0 + x * (4.0 / 3.0 - x * x * (2.0 / 3.0 + x / 4.0));
}
inline double blep(double t, double dt) noexcept {
    if (t < 2.0 * dt) return -blepHalf(-t / dt);
    if (t > 1.0 - 2.0 * dt) return blepHalf((t - 1.0) / dt);
    return 0.0;
}

inline float osc(int wave, double ph, double dt, double pw) noexcept {
    switch (wave) {
    case 0: return static_cast<float>(std::sin(2.0 * kPi * ph));
    case 1: return static_cast<float>(4.0 * std::fabs(ph - 0.5) - 1.0);
    case 2: return static_cast<float>(2.0 * ph - 1.0 - blep(ph, dt));
    default: {
        double q = ph - pw;
        if (q < 0) q += 1.0;
        return static_cast<float>((ph < pw ? 1.0 : -1.0) + blep(ph, dt) - blep(q, dt) - (2.0 * pw - 1.0)); // 폭이 달라도 직류가 없게
    }
    }
}

class SynthBackend final : public InstrumentBackend {
public:
    explicit SynthBackend(const BackendConfig& cfg) : p_(cfg.path) {}

    void prepare(double sampleRate, int maxBlock) override {
        sr_ = sampleRate;
        osr_ = sampleRate * 2.0;
        over_.assign(static_cast<size_t>(maxBlock) * 2 + kTaps, 0.0f);
        double sum = 0;
        for (int i = 0; i < kTaps; ++i) { // Blackman 창을 씌운 반대역 저역 통과
            const int m = i - kTaps / 2;
            const double s = m == 0 ? 0.5 : std::sin(kPi * m / 2.0) / (kPi * m);
            const double w = 0.42 - 0.5 * std::cos(2 * kPi * i / (kTaps - 1)) + 0.08 * std::cos(4 * kPi * i / (kTaps - 1));
            fir_[i] = static_cast<float>(s * w);
            sum += fir_[i];
        }
        for (auto& c : fir_) c = static_cast<float>(c / sum);
        w1_ = static_cast<int>(p_.get("osc1", 0, 3));
        w2_ = static_cast<int>(p_.get("osc2", 0, 3));
        ratio2_ = std::pow(2.0, (p_.get("osc2_semi", -36, 36) + p_.get("osc2_cents", -100, 100) / 100.0) / 12.0);
        mix_ = p_.get("mix", 0, 1);
        noise_ = p_.get("noise", 0, 1);
        width_ = p_.get("width", 0.05f, 0.95f);
        amp_.set(p_.get("attack", 0.5f, 10000), p_.get("decay", 1, 20000), p_.get("sustain", 0, 1), p_.get("release", 2, 20000), osr_);
        fenv_.set(p_.get("env_attack", 0.5f, 10000), p_.get("env_decay", 1, 20000), p_.get("env_sustain", 0, 1), p_.get("env_release", 2, 20000), osr_);
        filter_ = static_cast<int>(p_.get("filter", 0, 2));
        cutoff_ = p_.get("cutoff", 20, 20000);
        damp_ = 2.0 - 1.9 * p_.get("resonance", 0, 1);
        track_ = p_.get("key_track", 0, 1);
        envAmt_ = p_.get("env_amount", -6, 6);
        lfoStep_ = p_.get("lfo_rate", 0.01f, 40) / osr_;
        lfoPitch_ = p_.get("lfo_pitch", 0, 1200);
        lfoFilter_ = p_.get("lfo_filter", 0, 6);
        lfoAmp_ = p_.get("lfo_amp", 0, 1);
        gain_ = std::pow(10.0f, p_.get("level", -60, 12) / 20.0f);
        smooth_ = static_cast<float>(1.0 - std::exp(-1.0 / (0.005 * osr_)));
        allSoundOff();
    }

    BackendInfo info() const override {
        BackendInfo i;
        i.engine = "synth";
        i.engineVersion = "1";
        i.sampleAccurateEvents = true;
        i.latencySamples = (kTaps - 1) / 4;
        i.features = {{"note_on", "yes"}, {"pitch_bend", "2"}, {"cc1", "vibrato"}, {"cc11", "yes"}, {"cc64", "yes"},
                      {"polyphony", std::to_string(kVoices)}, {"articulation", "no"}};
        finalizeBackendInfo(i);
        return i;
    }

    int activeVoices() const override { return active_.load(std::memory_order_relaxed); }

    void process(const BlockEvent* ev, int n, float* const* out, int frames) override {
        float* o = over_.data() + kTaps - 1;
        int cur = 0;
        for (int i = 0; i <= n; ++i) {
            const int until = i < n ? std::clamp(ev[i].offset, cur, frames) : frames;
            render(o + cur * 2, (until - cur) * 2);
            cur = until;
            if (i < n) event(ev[i]);
        }
        const float* x = over_.data();
        for (int i = 0; i < frames; ++i, x += 2) {
            float s = fir_[kTaps / 2] * x[kTaps / 2];
            for (int k = 0; k < kTaps / 2; k += 2) s += fir_[k] * (x[k] + x[kTaps - 1 - k]);
            out[0][i] = out[1][i] = s;
        }
        std::memmove(over_.data(), over_.data() + frames * 2, sizeof(float) * (kTaps - 1));
        int a = 0;
        for (const auto& v : voices_) a += v.on;
        active_.store(a, std::memory_order_relaxed);
    }

    void allSoundOff() override {
        for (auto& v : voices_) v = Voice{};
        std::fill(over_.begin(), over_.end(), 0.0f);
        pedal_ = false;
        active_.store(0, std::memory_order_relaxed);
    }

private:
    struct Voice {
        bool on = false, held = false, sus = false;
        int key = 0;
        uint64_t born = 0;
        uint32_t age = 0, rnd = 1;
        double ph1 = 0, ph2 = 0, lfo = 0, dt1 = 0, dt2 = 0;
        float vel = 0, trem = 1;
        Env::State amp, fil;
        float g = 0, a1 = 0, a2 = 0, a3 = 0, z1 = 0, z2 = 0;
    };

    void event(const BlockEvent& e) noexcept {
        if (e.type == EventType::NoteOn && e.data2 > 0) {
            Voice* v = nullptr;
            for (auto& c : voices_)
                if (!c.on) { v = &c; break; }
            if (!v) { // 놓은 음 가운데 가장 작은 음, 없으면 가장 오래된 음을 빼앗는다
                for (auto& c : voices_)
                    if (c.amp.stage == 2 && (!v || c.amp.x < v->amp.x)) v = &c;
                if (!v)
                    for (auto& c : voices_)
                        if (!v || c.born < v->born) v = &c;
            }
            const float level = v->on ? v->amp.x : 0.0f; // 빼앗은 음은 지금 음량에서 이어 올라간다
            *v = Voice{};
            v->on = v->held = true;
            v->key = e.data1;
            v->born = ++clock_;
            v->rnd = 0x9E3779B9u * (e.data1 * 128u + e.data2 + 1u);
            v->vel = e.data2 / 127.0f;
            v->vel *= v->vel;
            v->amp.x = level;
            v->ph2 = 0.25;
        } else if (e.type == EventType::NoteOff || e.type == EventType::NoteOn) {
            Voice* v = nullptr;
            for (auto& c : voices_)
                if (c.on && c.held && c.key == e.data1 && (!v || c.born < v->born)) v = &c;
            if (!v) return;
            v->held = false;
            if (pedal_) v->sus = true;
            else v->amp.stage = v->fil.stage = 2;
        } else if (e.type == EventType::PitchBend) {
            bend_ = e.bend / 8192.0f * 2.0f;
        } else if (e.data1 == 1) {
            wheel_ = e.data2 / 127.0f;
        } else if (e.data1 == 11) {
            expr_ = e.data2 / 127.0f;
        } else if (e.data1 == 64) {
            pedal_ = e.data2 >= 64;
            if (pedal_) return;
            for (auto& c : voices_)
                if (c.on && c.sus) { c.sus = false; c.amp.stage = c.fil.stage = 2; }
        }
    }

    void control(Voice& v) noexcept {
        const float l = static_cast<float>(std::sin(2.0 * kPi * v.lfo));
        const double cents = (lfoPitch_ + 50.0 * wheel_) * l;
        const double f = 440.0 * std::pow(2.0, (v.key - 69 + bend_ + cents / 100.0) / 12.0);
        v.dt1 = std::min(0.24, f / osr_);
        v.dt2 = std::min(0.24, f * ratio2_ / osr_);
        const double oct = envAmt_ * v.fil.x + lfoFilter_ * l + track_ * (v.key - 60) / 12.0;
        const double fc = std::clamp(cutoff_ * std::pow(2.0, oct), 20.0, std::min(20000.0, sr_ * 0.45));
        const double g = std::tan(kPi * fc / osr_);
        v.g = static_cast<float>(g);
        v.a1 = static_cast<float>(1.0 / (1.0 + g * (g + damp_)));
        v.a2 = static_cast<float>(g * v.a1);
        v.a3 = static_cast<float>(g * v.a2);
        v.trem = 1.0f - lfoAmp_ * 0.5f * (1.0f + l);
    }

    void render(float* o, int n) noexcept {
        std::fill(o, o + n, 0.0f);
        if (n <= 0) return;
        for (auto& v : voices_) {
            if (!v.on) continue;
            for (int i = 0; i < n; ++i) {
                if (v.age++ % kCtl == 0) control(v);
                float x = (1.0f - mix_) * osc(w1_, v.ph1, v.dt1, width_) + mix_ * osc(w2_, v.ph2, v.dt2, width_);
                if ((v.ph1 += v.dt1) >= 1.0) v.ph1 -= 1.0;
                if ((v.ph2 += v.dt2) >= 1.0) v.ph2 -= 1.0;
                if ((v.lfo += lfoStep_) >= 1.0) v.lfo -= 1.0;
                if (noise_ > 0) {
                    v.rnd ^= v.rnd << 13;
                    v.rnd ^= v.rnd >> 17;
                    v.rnd ^= v.rnd << 5;
                    x += noise_ * (static_cast<float>(v.rnd) / 2147483648.0f - 1.0f);
                }
                fenv_.step(v.fil);
                const float v3 = x - v.z2; // 사다리꼴 적분 상태 변수 필터: 공진과 이동에서도 안정하다
                const float b = v.a1 * v.z1 + v.a2 * v3;
                const float lp = v.z2 + v.a2 * v.z1 + v.a3 * v3;
                v.z1 = 2.0f * b - v.z1;
                v.z2 = 2.0f * lp - v.z2;
                const float y = filter_ == 0 ? lp : filter_ == 1 ? b : x - static_cast<float>(damp_) * b - lp;
                const float a = amp_.step(v.amp);
                o[i] += y * a * v.vel * v.trem;
                if (v.amp.stage == 2 && a < kSilence) {
                    v = Voice{};
                    break;
                }
            }
        }
        for (int i = 0; i < n; ++i) {
            exprCur_ += (expr_ - exprCur_) * smooth_;
            o[i] *= exprCur_ * gain_;
        }
    }

    Params p_;
    double sr_ = 48000, osr_ = 96000, ratio2_ = 1, cutoff_ = 4000, damp_ = 2, track_ = 0, envAmt_ = 0, lfoStep_ = 0, lfoPitch_ = 0, lfoFilter_ = 0;
    int w1_ = 2, w2_ = 2, filter_ = 0;
    float mix_ = 0, noise_ = 0, width_ = 0.5f, lfoAmp_ = 0, gain_ = 1, smooth_ = 1;
    float bend_ = 0, wheel_ = 0, expr_ = 1, exprCur_ = 1;
    bool pedal_ = false;
    Env amp_{}, fenv_{};
    uint64_t clock_ = 0;
    std::array<Voice, kVoices> voices_{};
    std::array<float, kTaps> fir_{};
    std::vector<float> over_;
    std::atomic<int> active_{0};
};

} // namespace

std::unique_ptr<InstrumentBackend> createSynthBackend(const BackendConfig& cfg) { return std::make_unique<SynthBackend>(cfg); }

} // namespace sonaria
