// STEP 8: 믹싱·기타·마스터링 이펙터. 처리 함수는 실시간 규칙(할당·잠금·로그 없음)을 지키고, 큰 버퍼는 prepare에서만 잡는다.
// 모든 이펙터가 ParamEffect의 틀을 쓴다: 32샘플 묶음으로 파라미터를 부드럽게 옮기고, 켜고 끌 때 5 ms로 섞고,
// 지연이 있으면 원음도 같은 만큼 늦춘다(끈 상태에서도 지연이 변하지 않아 지연 보정이 그대로 맞는다).
#include "dsp_util.hpp"
#include "effects.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>

namespace sonaria {
namespace {

constexpr int kSub = 32;
constexpr double kPi = 3.14159265358979323846;

inline float sat(float x) noexcept { // tanh를 닮은 유리식. |x|>=3에서 ±1
    if (x >= 3.0f) return 1.0f;
    if (x <= -3.0f) return -1.0f;
    return x * (27.0f + x * x) / (27.0f + 9.0f * x * x);
}
inline float sine(float phase) noexcept { // phase 0~1. 최대 오차 약 0.001
    const float x = phase < 0.5f ? 4.0f * phase - 1.0f : 3.0f - 4.0f * phase; // 삼각파 -1~1
    const float y = x * (1.5707963f - x * x * (0.6459640f - x * x * (0.0796926f - x * x * 0.0046817f)));
    return y;
}

struct Biquad {
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
    double z1[2] = {}, z2[2] = {};
    bool on = false;
    void clear() noexcept { z1[0] = z1[1] = z2[0] = z2[1] = 0; }
    void off() noexcept { on = false; clear(); }
    void set(double B0, double B1, double B2, double A0, double A1, double A2) noexcept {
        b0 = B0 / A0; b1 = B1 / A0; b2 = B2 / A0; a1 = A1 / A0; a2 = A2 / A0; on = true;
    }
    void lowpass(double sr, double f, double q) noexcept {
        const double w = 2 * kPi * std::min(f, sr * 0.49) / sr, c = std::cos(w), al = std::sin(w) / (2 * q);
        set((1 - c) / 2, 1 - c, (1 - c) / 2, 1 + al, -2 * c, 1 - al);
    }
    void highpass(double sr, double f, double q) noexcept {
        const double w = 2 * kPi * std::min(f, sr * 0.49) / sr, c = std::cos(w), al = std::sin(w) / (2 * q);
        set((1 + c) / 2, -(1 + c), (1 + c) / 2, 1 + al, -2 * c, 1 - al);
    }
    void peak(double sr, double f, double q, double db) noexcept {
        const double A = std::pow(10.0, db / 40.0), w = 2 * kPi * std::min(f, sr * 0.49) / sr, c = std::cos(w), al = std::sin(w) / (2 * q);
        set(1 + al * A, -2 * c, 1 - al * A, 1 + al / A, -2 * c, 1 - al / A);
    }
    void shelf(double sr, double f, double db, bool high) noexcept {
        const double A = std::pow(10.0, db / 40.0), w = 2 * kPi * std::min(f, sr * 0.49) / sr, c = std::cos(w);
        const double al = std::sin(w) / 2 * std::sqrt(2.0), s = 2 * std::sqrt(A) * al, k = high ? -1.0 : 1.0;
        set(A * ((A + 1) - k * (A - 1) * c + s), k * 2 * A * ((A - 1) - k * (A + 1) * c), A * ((A + 1) - k * (A - 1) * c - s),
            (A + 1) + k * (A - 1) * c + s, -k * 2 * ((A - 1) + k * (A + 1) * c), (A + 1) + k * (A - 1) * c - s);
    }
    float tick(float x, int ch) noexcept {
        const double y = b0 * x + z1[ch];
        z1[ch] = b1 * x - a1 * y + z2[ch];
        z2[ch] = b2 * x - a2 * y;
        return static_cast<float>(y);
    }
    void run(float* x, int n, int ch) noexcept {
        if (!on) return;
        for (int i = 0; i < n; ++i) x[i] = tick(x[i], ch);
    }
};

// 고정 길이 지연선. 길이는 2의 거듭제곱
struct Ring {
    std::vector<float> d;
    int mask = 0, w = 0;
    void alloc(int n) { int s = 1; while (s < n + 4) s <<= 1; d.assign(s, 0.0f); mask = s - 1; w = 0; }
    void clear() noexcept { std::fill(d.begin(), d.end(), 0.0f); }
    void push(float x) noexcept { d[w] = x; w = (w + 1) & mask; }
    float at(int k) const noexcept { return d[(w - k) & mask]; } // k=1: 방금 넣은 값
    float lerp(float k) const noexcept {
        const int i = static_cast<int>(k);
        const float f = k - static_cast<float>(i);
        return at(i) * (1.0f - f) + at(i + 1) * f;
    }
};

// 4배 오버샘플링(선형 위상 FIR 65탭). 올리고 내리는 지연 합계는 원래 샘플레이트로 16샘플
struct Over4 {
    static constexpr int kTaps = 65, kPhase = 17, kLatency = 16;
    static const std::array<float, kTaps>& taps() {
        static const std::array<float, kTaps> h = [] {
            std::array<float, kTaps> t{};
            double sum = 0;
            std::array<double, kTaps> v{};
            for (int i = 0; i < kTaps; ++i) {
                const double m = i - 32, x = m / 4.0;
                const double s = m == 0 ? 1.0 : std::sin(kPi * x) / (kPi * x);
                v[i] = s * (0.42 + 0.5 * std::cos(kPi * m / 33.0) + 0.08 * std::cos(2 * kPi * m / 33.0));
                sum += v[i];
            }
            for (int i = 0; i < kTaps; ++i) t[i] = static_cast<float>(v[i] / sum);
            return t;
        }();
        return h;
    }
    float in[2][kPhase * 2] = {}, hi[2][kTaps * 2] = {};
    int wi[2] = {}, wh[2] = {};
    void clear() noexcept { std::memset(in, 0, sizeof in); std::memset(hi, 0, sizeof hi); wi[0] = wi[1] = wh[0] = wh[1] = 0; }
    template <class F> float tick(float x, int c, const std::array<float, kTaps>& h, F&& f) noexcept {
        wi[c] = wi[c] == 0 ? kPhase - 1 : wi[c] - 1;
        in[c][wi[c]] = in[c][wi[c] + kPhase] = x;
        const float* p = in[c] + wi[c];
        for (int ph = 0; ph < 4; ++ph) {
            float y = 0;
            for (int k = 0; 4 * k + ph < kTaps; ++k) y += h[4 * k + ph] * p[k];
            wh[c] = wh[c] == 0 ? kTaps - 1 : wh[c] - 1;
            hi[c][wh[c]] = hi[c][wh[c] + kTaps] = f(4.0f * y);
            // 내릴 때는 마지막이 아닌 첫 위상에서 읽어야 전체 지연이 정확히 16이 된다
            if (ph == 0) {
                const float* q = hi[c] + wh[c];
                float o = 0;
                for (int k = 0; k < kTaps; ++k) o += h[k] * q[k];
                out = o;
            }
        }
        return out;
    }
    float out = 0;
};

// ---------------------------------------------------------------- 공통 틀
struct Meta {
    const char* typeId;
    std::vector<ParamDecl> params;
    TailPolicy tail = TailPolicy::None;
};

class ParamEffect : public EffectProcessor {
public:
    explicit ParamEffect(const Meta& m) : meta_(m) {
        for (size_t i = 0; i < m.params.size(); ++i) {
            tgt_[i].store(m.params[i].defaultValue);
            hash_[i] = effectHash(m.params[i].name.c_str());
            if (m.params[i].name == "mix") mixIdx_ = static_cast<int>(i);
        }
    }
    void prepare(const ProcessSpec& ps) override {
        sr_ = ps.sampleRate;
        setup();
        if (latencySamples() > 0)
            for (auto& r : dry_) r.alloc(latencySamples() + kSub);
        k_ = static_cast<float>(1.0 - std::exp(-kSub / (0.010 * sr_)));
        fade_ = static_cast<float>(1.0 / (0.005 * sr_));
    }
    bool handlesBypass() const noexcept override { return true; }
    void setAuto(uint32_t h, float v) noexcept override {
        for (size_t i = 0; i < meta_.params.size(); ++i)
            if (hash_[i] == h) { auto_[i] = std::clamp(v, meta_.params[i].minValue, meta_.params[i].maxValue); autoMask_ |= 1u << i; }
    }
    void process(ProcessBlock& b) noexcept override {
        const bool en = enabled();
        const float goal = en ? 1.0f : 0.0f;
        const int np = static_cast<int>(meta_.params.size());
        if (!primed_) {
            for (int i = 0; i < np; ++i) cur_[i] = goalOf(i);
            on_ = goal;
            primed_ = true;
            update();
        }
        const int lat = latencySamples();
        for (int at = 0; at < b.frames; at += kSub) {
            const int n = std::min(kSub, b.frames - at);
            float* x[2] = {b.l + at, b.r + at};
            if (on_ == 0.0f && goal == 0.0f) { // 꺼짐: 지연이 없으면 버퍼를 건드리지 않는다
                if (lat > 0)
                    for (int c = 0; c < 2; ++c)
                        for (int i = 0; i < n; ++i) { dry_[c].push(x[c][i]); x[c][i] = dry_[c].at(lat + 1); }
                idle_ = true;
                continue;
            }
            if (idle_) { clear(); idle_ = false; }
            bool moved = false;
            for (int i = 0; i < np; ++i) {
                const float t = goalOf(i);
                if (cur_[i] == t) continue;
                const float span = meta_.params[i].maxValue - meta_.params[i].minValue;
                cur_[i] += (t - cur_[i]) * k_;
                if (std::fabs(t - cur_[i]) < 1e-5f * span) cur_[i] = t;
                moved = true;
            }
            if (moved) update();
            float in = 0.0f;
            for (int i = 0; i < n; ++i) in += x[0][i] * 0.0f + x[1][i] * 0.0f;
            if (!(in == 0.0f)) // 들어온 NaN·Inf는 지연선에 넣지 않는다
                for (int c = 0; c < 2; ++c)
                    for (int i = 0; i < n; ++i) if (!std::isfinite(x[c][i])) x[c][i] = 0.0f;
            float d[2][kSub];
            for (int c = 0; c < 2; ++c)
                for (int i = 0; i < n; ++i) {
                    if (lat > 0) { dry_[c].push(x[c][i]); d[c][i] = dry_[c].at(lat + 1); }
                    else d[c][i] = x[c][i];
                }
            run(x[0], x[1], n);
            float chk = 0.0f;
            for (int i = 0; i < n; ++i) chk += x[0][i] * 0.0f + x[1][i] * 0.0f;
            if (!(chk == 0.0f)) { // NaN·Inf가 상태에 남으면 계속 나온다. 비우고 이 묶음은 무음으로 한다
                clear();
                for (int c = 0; c < 2; ++c) { std::fill(x[c], x[c] + n, 0.0f); if (lat > 0) dry_[c].clear(); }
                continue;
            }
            const float mix = mixIdx_ >= 0 ? cur_[mixIdx_] : 1.0f;
            if (on_ == goal && mix == 1.0f) continue;
            for (int i = 0; i < n; ++i) {
                if (on_ != goal) on_ = goal > on_ ? std::min(goal, on_ + fade_) : std::max(goal, on_ - fade_);
                const float w = mix * on_;
                for (int c = 0; c < 2; ++c) x[c][i] = d[c][i] + (x[c][i] - d[c][i]) * w;
            }
        }
    }
    void reset() noexcept override { clear(); primed_ = false; }
    EffectCapabilities capabilities() const override {
        EffectCapabilities c;
        c.typeId = meta_.typeId;
        c.latencySamples = latencySamples();
        c.tail = meta_.tail;
        return c;
    }
    std::vector<ParamDecl> paramDecls() const override { return meta_.params; }
    bool setParam(const std::string& name, float v) noexcept override {
        for (size_t i = 0; i < meta_.params.size(); ++i)
            if (meta_.params[i].name == name) {
                tgt_[i].store(std::clamp(v, meta_.params[i].minValue, meta_.params[i].maxValue), std::memory_order_relaxed);
                return true;
            }
        return false;
    }
    float getParam(const std::string& name) const noexcept override {
        for (size_t i = 0; i < meta_.params.size(); ++i)
            if (meta_.params[i].name == name) return tgt_[i].load(std::memory_order_relaxed);
        return 0.0f;
    }

protected:
    virtual void setup() {}               // 비실시간. sr_이 정해진 뒤
    virtual void update() noexcept {}     // 파라미터가 움직였을 때
    virtual void run(float* l, float* r, int n) noexcept = 0;
    virtual void clear() noexcept {}
    float goalOf(int i) const noexcept { return (autoMask_ >> i) & 1u ? auto_[i] : tgt_[i].load(std::memory_order_relaxed); }
    float coef(float ms) const noexcept { return static_cast<float>(std::exp(-1000.0 / (std::max(0.01f, ms) * sr_))); }

    const Meta& meta_;
    double sr_ = 48000.0;
    std::array<float, 16> cur_{};

private:
    std::array<std::atomic<float>, 16> tgt_{};
    std::array<float, 16> auto_{};
    std::array<uint32_t, 16> hash_{};
    Ring dry_[2];
    float k_ = 1.0f, fade_ = 1.0f, on_ = 1.0f;
    int mixIdx_ = -1;
    bool primed_ = false, idle_ = false;
};

const ParamDecl kMix{"mix", 1.0f, 0.0f, 1.0f};
const ParamDecl kMixHalf{"mix", 0.5f, 0.0f, 1.0f};
const ParamDecl kLevel{"level_db", 0.0f, -24.0f, 12.0f};

// ---------------------------------------------------------------- EQ
const Meta kEq{"builtin.eq", {{"low_cut_hz", 20, 20, 1000}, {"low_db", 0, -18, 18}, {"low_hz", 120, 30, 500},
    {"mid1_db", 0, -18, 18}, {"mid1_hz", 500, 80, 4000}, {"mid1_q", 1, 0.3f, 8}, {"mid2_db", 0, -18, 18}, {"mid2_hz", 2500, 300, 12000},
    {"mid2_q", 1, 0.3f, 8}, {"high_db", 0, -18, 18}, {"high_hz", 8000, 1500, 16000}, {"high_cut_hz", 20000, 1000, 20000}}};
class Eq final : public ParamEffect {
public:
    Eq() : ParamEffect(kEq) {}
protected:
    Biquad f_[6];
    void update() noexcept override {
        const auto& p = cur_;
        if (p[0] > 20.0f) f_[0].highpass(sr_, p[0], 0.7071); else f_[0].off();
        if (p[1] != 0.0f) f_[1].shelf(sr_, p[2], p[1], false); else f_[1].off();
        if (p[3] != 0.0f) f_[2].peak(sr_, p[4], p[5], p[3]); else f_[2].off();
        if (p[6] != 0.0f) f_[3].peak(sr_, p[7], p[8], p[6]); else f_[3].off();
        if (p[9] != 0.0f) f_[4].shelf(sr_, p[10], p[9], true); else f_[4].off();
        if (p[11] < 20000.0f) f_[5].lowpass(sr_, p[11], 0.7071); else f_[5].off();
    }
    void run(float* l, float* r, int n) noexcept override { for (auto& f : f_) { f.run(l, n, 0); f.run(r, n, 1); } }
    void clear() noexcept override { for (auto& f : f_) f.clear(); }
};

// ---------------------------------------------------------------- 다이내믹
const Meta kComp{"builtin.compressor", {{"threshold_db", -18, -60, 0}, {"ratio", 3, 1, 20}, {"knee_db", 6, 0, 24}, {"attack_ms", 10, 0.1f, 200},
    {"release_ms", 120, 10, 2000}, {"makeup_db", 0, -12, 24}, kMix}};
class Compressor final : public ParamEffect {
public:
    Compressor() : ParamEffect(kComp) {}
    float takeReduction() noexcept override { return red_.exchange(0.0f, std::memory_order_relaxed); }
protected:
    float gr_ = 0, at_ = 0, re_ = 0;
    std::atomic<float> red_{0.0f};
    void update() noexcept override { at_ = coef(cur_[3]); re_ = coef(cur_[4]); }
    void clear() noexcept override { gr_ = 0; }
    void run(float* l, float* r, int n) noexcept override {
        const float th = cur_[0], s = 1.0f - 1.0f / cur_[1], kn = cur_[2], mk = cur_[5];
        float top = red_.load(std::memory_order_relaxed);
        for (int i = 0; i < n; ++i) {
            const float over = linToDb(std::max(std::fabs(l[i]), std::fabs(r[i]))) - th;
            float want = 0;
            if (kn > 0.0f && std::fabs(over) < kn * 0.5f) want = s * (over + kn * 0.5f) * (over + kn * 0.5f) / (2.0f * kn);
            else if (over > 0.0f) want = s * over;
            gr_ = want + (gr_ - want) * (want > gr_ ? at_ : re_);
            top = std::max(top, gr_);
            const float g = dbToLin(mk - gr_);
            l[i] *= g;
            r[i] *= g;
        }
        red_.store(top, std::memory_order_relaxed);
    }
};

const Meta kGate{"builtin.gate", {{"threshold_db", -50, -90, 0}, {"range_db", 60, 0, 90}, {"attack_ms", 1, 0.1f, 50}, {"hold_ms", 40, 0, 500},
    {"release_ms", 120, 5, 2000}}};
class Gate final : public ParamEffect {
public:
    Gate() : ParamEffect(kGate) {}
protected:
    float g_ = 1, env_ = 0;
    int hold_ = 0;
    bool open_ = false;
    void clear() noexcept override { g_ = 1; env_ = 0; hold_ = 0; open_ = false; }
    void run(float* l, float* r, int n) noexcept override {
        const float on = dbToLin(cur_[0]), off = on * 0.7f, floor = dbToLin(-cur_[1]), a = coef(cur_[2]), e = coef(cur_[4]), d = coef(10.0f);
        const int h = static_cast<int>(cur_[3] * 0.001 * sr_);
        for (int i = 0; i < n; ++i) {
            const float pk = std::max(std::fabs(l[i]), std::fabs(r[i]));
            env_ = std::max(pk, env_ * d); // 10 ms로 줄어드는 최댓값
            if (env_ >= on) { open_ = true; hold_ = h; }
            else if (env_ < off && --hold_ < 0) { open_ = false; hold_ = 0; }
            const float want = open_ ? 1.0f : floor;
            g_ = want + (g_ - want) * (want > g_ ? a : e);
            l[i] *= g_;
            r[i] *= g_;
        }
    }
};

// 앞보기 리미터. 샘플 사이 피크는 4배 보간으로 잡는다. 지연은 5 ms + 보간 지연
const Meta kLimit{"builtin.limiter", {{"drive_db", 0, 0, 24}, {"ceiling_db", -1, -12, 0}, {"release_ms", 100, 10, 1000}}};
class Limiter final : public ParamEffect {
public:
    Limiter() : ParamEffect(kLimit) {}
    int latencySamples() const noexcept override { return look_ + 8; }
    float takeReduction() noexcept override { return red_.exchange(0.0f, std::memory_order_relaxed); }
protected:
    int look_ = 240;
    Ring a_[2], in_[2];
    std::vector<float> box_, qv_;
    std::vector<int64_t> qi_;
    int qh_ = 0, qn_ = 0, bp_ = 0;
    int64_t t_ = 0;
    double sum_ = 0;
    float env_ = 1;
    std::atomic<float> red_{0.0f};
    void setup() override {
        look_ = static_cast<int>(std::lround(0.005 * sr_));
        for (auto& r : a_) r.alloc(look_ + 16);
        for (auto& r : in_) r.alloc(32);
        box_.assign(look_, 1.0f);
        qv_.assign(look_ + 2, 1.0f);
        qi_.assign(look_ + 2, 0);
        clear();
    }
    void clear() noexcept override {
        for (auto& r : a_) r.clear();
        for (auto& r : in_) r.clear();
        std::fill(box_.begin(), box_.end(), 1.0f);
        sum_ = look_;
        qh_ = qn_ = bp_ = 0;
        env_ = 1;
    }
    float peakOf(const Ring& r) const noexcept { // 8샘플 앞 둘레의 4배 보간 최댓값
        const auto& h = Over4::taps();
        float m = std::max(std::fabs(r.at(9)), std::fabs(r.at(8)));
        for (int ph = 1; ph < 4; ++ph) {
            float y = 0;
            for (int k = 0; 4 * k + ph < Over4::kTaps; ++k) y += h[4 * k + ph] * r.at(k + 1);
            m = std::max(m, std::fabs(4.0f * y));
        }
        return m;
    }
    void run(float* l, float* r, int n) noexcept override {
        const float drive = dbToLin(cur_[0]), ceil = dbToLin(cur_[1]) * 0.995f, rel = coef(cur_[2]);
        const int cap = static_cast<int>(qv_.size());
        float low = 1.0f;
        for (int i = 0; i < n; ++i, ++t_) {
            const float x = l[i] * drive, y = r[i] * drive;
            in_[0].push(x);
            in_[1].push(y);
            const float pk = std::max(peakOf(in_[0]), peakOf(in_[1]));
            const float need = pk > ceil ? ceil / pk : 1.0f;
            while (qn_ > 0 && qv_[(qh_ + qn_ - 1) % cap] >= need) --qn_; // 최근 look_+1개의 최솟값
            qv_[(qh_ + qn_) % cap] = need;
            qi_[(qh_ + qn_) % cap] = t_;
            ++qn_;
            while (qi_[qh_] < t_ - look_) { qh_ = (qh_ + 1) % cap; --qn_; }
            const float mn = qv_[qh_];
            env_ = mn < env_ ? mn : std::min(mn, 1.0f + (env_ - 1.0f) * rel);
            sum_ += env_ - box_[bp_];
            box_[bp_] = env_;
            if (++bp_ == look_) { bp_ = 0; sum_ = 0; for (float v : box_) sum_ += v; }
            const float g = static_cast<float>(sum_ / look_);
            low = std::min(low, g);
            a_[0].push(x);
            a_[1].push(y);
            l[i] = a_[0].at(look_ + 9) * g;
            r[i] = a_[1].at(look_ + 9) * g;
        }
        const float red = -linToDb(low);
        if (red > red_.load(std::memory_order_relaxed)) red_.store(red, std::memory_order_relaxed);
    }
};

// ---------------------------------------------------------------- 드라이브
const Meta kBoost{"builtin.boost", {{"gain_db", 6, 0, 24}, {"tone_db", 0, -12, 12}}};
class Boost final : public ParamEffect {
public:
    Boost() : ParamEffect(kBoost) {}
protected:
    Biquad f_;
    void update() noexcept override { if (cur_[1] != 0.0f) f_.shelf(sr_, 2000, cur_[1], true); else f_.off(); }
    void run(float* l, float* r, int n) noexcept override {
        const float g = dbToLin(cur_[0]);
        f_.run(l, n, 0);
        f_.run(r, n, 1);
        for (int i = 0; i < n; ++i) { l[i] *= g; r[i] *= g; }
    }
    void clear() noexcept override { f_.clear(); }
};

const std::vector<ParamDecl> kDriveParams{{"drive", 0.5f, 0, 1}, {"tone", 0.5f, 0, 1}, kLevel, kMix};
const Meta kOver{"builtin.overdrive", kDriveParams}, kDist{"builtin.distortion", kDriveParams}, kFuzz{"builtin.fuzz", kDriveParams};
class Drive final : public ParamEffect {
public:
    Drive(const Meta& m, int mode) : ParamEffect(m), mode_(mode) {}
    int latencySamples() const noexcept override { return Over4::kLatency; }
protected:
    int mode_;
    Over4 os_;
    Biquad pre_, tone_, dc_;
    float g_ = 1, out_ = 1;
    void update() noexcept override {
        static const float lo[3] = {6, 14, 30}, hi[3] = {40, 54, 66}, cut[3] = {320, 110, 45}, trim[3] = {-6, -9, -11};
        g_ = dbToLin(lo[mode_] + (hi[mode_] - lo[mode_]) * cur_[0]);
        out_ = dbToLin(trim[mode_] + cur_[2]);
        pre_.highpass(sr_, cut[mode_], 0.6);
        tone_.lowpass(sr_, 900.0 * std::pow(12.0, cur_[1]), 0.6);
        dc_.highpass(sr_, 12, 0.7071);
    }
    void clear() noexcept override { os_.clear(); pre_.clear(); tone_.clear(); dc_.clear(); }
    float shape(float x) const noexcept {
        if (mode_ == 0) return x > 0 ? sat(x) : 0.8f * sat(x * 1.1f);
        if (mode_ == 1) return sat(1.6f * std::clamp(x, -1.0f, 1.0f));
        const float y = x + 0.25f;
        return y > 0 ? std::min(1.0f, y) : std::max(-0.7f, 1.8f * y);
    }
    void run(float* l, float* r, int n) noexcept override {
        const auto& h = Over4::taps();
        float* x[2] = {l, r};
        for (int c = 0; c < 2; ++c) {
            pre_.run(x[c], n, c);
            for (int i = 0; i < n; ++i) x[c][i] = os_.tick(x[c][i] * g_, c, h, [this](float v) { return shape(v); });
            dc_.run(x[c], n, c);
            tone_.run(x[c], n, c);
            for (int i = 0; i < n; ++i) x[c][i] *= out_;
        }
    }
};

// 앰프: 입력 필터 → 두 단 포화 → 톤 스택 → 출력 포화. voice 0 클린, 1 크런치, 2 리드, 3 베이스. 특정 제품을 본뜬 것이 아니다
const Meta kAmp{"builtin.amp", {{"voice", 1, 0, 3}, {"gain", 0.5f, 0, 1}, {"bass_db", 0, -12, 12}, {"mid_db", 0, -12, 12}, {"treble_db", 0, -12, 12},
    {"presence_db", 0, -12, 12}, kLevel, kMix}};
class Amp final : public ParamEffect {
public:
    Amp() : ParamEffect(kAmp) {}
    int latencySamples() const noexcept override { return Over4::kLatency; }
protected:
    Over4 os_;
    Biquad pre_, bright_, t_[4], dc_;
    float g1_ = 1, g2_ = 1, out_ = 1, lp_[2] = {}, hp_[2] = {}, kl_ = 0, kh_ = 0;
    void update() noexcept override {
        static const float lo[4] = {-4, 8, 20, 2}, hi[4] = {18, 36, 50, 30}, second[4] = {0, 6, 14, 3}, trim[4] = {-2, -8, -11, -5};
        static const float cut[4] = {60, 90, 140, 28}, midHz[4] = {600, 700, 750, 450}, loHz[4] = {110, 110, 100, 70}, hiHz[4] = {3200, 3000, 2800, 2200};
        const int v = std::clamp(static_cast<int>(std::lround(cur_[0])), 0, 3);
        g1_ = dbToLin(lo[v] + (hi[v] - lo[v]) * cur_[1]);
        g2_ = dbToLin(second[v]);
        out_ = dbToLin(trim[v] + cur_[6]);
        pre_.highpass(sr_, cut[v], 0.7071);
        bright_.shelf(sr_, 1500, v == 3 ? 2.0 : 5.0, true);
        t_[0].shelf(sr_, loHz[v], cur_[2], false);
        t_[1].peak(sr_, midHz[v], 0.7, cur_[3] - (v == 3 ? 1.5 : 3.0));
        t_[2].shelf(sr_, hiHz[v], cur_[4], true);
        t_[3].peak(sr_, 4200, 0.8, cur_[5]);
        dc_.highpass(sr_, 15, 0.7071);
        kl_ = static_cast<float>(1.0 - std::exp(-2 * kPi * 9000 / (4 * sr_)));
        kh_ = static_cast<float>(1.0 - std::exp(-2 * kPi * 25 / (4 * sr_)));
    }
    void clear() noexcept override {
        os_.clear();
        pre_.clear();
        bright_.clear();
        dc_.clear();
        for (auto& f : t_) f.clear();
        lp_[0] = lp_[1] = hp_[0] = hp_[1] = 0;
    }
    void run(float* l, float* r, int n) noexcept override {
        const auto& h = Over4::taps();
        float* x[2] = {l, r};
        for (int c = 0; c < 2; ++c) {
            pre_.run(x[c], n, c);
            bright_.run(x[c], n, c);
            for (int i = 0; i < n; ++i)
                x[c][i] = os_.tick(x[c][i] * g1_, c, h, [&](float v) {
                    float a = sat(v + 0.2f) - 0.1982f; // 약간 비대칭(짝수 배음)
                    lp_[c] += (a - lp_[c]) * kl_;
                    hp_[c] += (lp_[c] - hp_[c]) * kh_;
                    return sat((lp_[c] - hp_[c]) * g2_);
                });
            dc_.run(x[c], n, c);
            for (auto& f : t_) f.run(x[c], n, c);
            for (int i = 0; i < n; ++i) x[c][i] = sat(x[c][i]) * out_;
        }
    }
};

// 캐비닛: 짧은 임펄스 응답을 바로 곱해 더한다(지연 없음). 내장 응답은 필터식으로 만든 것이고 녹음이 아니다.
// 사용자 응답(setResource)이 있으면 model 대신 쓴다
constexpr int kMaxIr = 4096;
const Meta kCab{"builtin.cabinet", {{"model", 0, 0, 3}, kLevel, kMix}, TailPolicy::Fixed};
class Cabinet final : public ParamEffect {
public:
    Cabinet() : ParamEffect(kCab) {}
    bool setResource(const std::vector<float>& lr) override { // interleaved 2채널. 비어 있으면 내장으로
        auto ir = std::make_unique<Ir>();
        const int n = std::min<int>(kMaxIr, static_cast<int>(lr.size() / 2));
        ir->n = n;
        double e = 0;
        for (int c = 0; c < 2; ++c) {
            ir->h[c].resize(n);
            for (int i = 0; i < n; ++i) {
                float v = lr[i * 2 + c];
                if (!std::isfinite(v)) return false;
                if (static_cast<int>(lr.size() / 2) > n && i > n - 256) v *= static_cast<float>(n - i) / 256.0f;
                ir->h[c][i] = v;
                e += double(v) * v;
            }
        }
        if (n > 0) {
            if (e <= 0) return false;
            const float g = static_cast<float>(1.0 / std::sqrt(e / 2)); // 에너지 1로 맞춘다
            for (auto& ch : ir->h) for (float& v : ch) v *= g;
        }
        user_.store(ir.get(), std::memory_order_release);
        kept_.push_back(std::move(ir)); // 오디오 스레드가 아직 읽을 수 있어 이펙터가 없어질 때까지 둔다
        return true;
    }
protected:
    struct Ir { std::vector<float> h[2]; int n = 0; };
    Ir built_[4];
    std::vector<std::unique_ptr<Ir>> kept_;
    std::atomic<const Ir*> user_{nullptr};
    const Ir* now_ = nullptr;
    int last_ = 0; // 지난 묶음의 길이. 다음 묶음 앞에서 그만큼 밀어낸다
    std::vector<float> hist_[2];
    void setup() override {
        for (int m = 0; m < 4; ++m) built_[m] = make(m);
        for (auto& h : hist_) h.assign(kMaxIr + kSub, 0.0f);
    }
    Ir make(int m) const { // 0 기타 4x12, 1 기타 1x12, 2 베이스 4x10, 3 베이스 1x15 느낌
        static const double hp[4] = {75, 95, 45, 38}, res[4] = {115, 140, 75, 60}, dip[4] = {420, 500, 550, 380}, pk[4] = {2800, 3300, 2200, 1500}, lp[4] = {4800, 5600, 4600, 3200};
        Biquad f[7];
        f[0].highpass(sr_, hp[m], 0.8);
        f[1].peak(sr_, res[m], 1.4, 4);
        f[2].peak(sr_, dip[m], 0.9, -4);
        f[3].peak(sr_, pk[m], 1.2, 5);
        f[4].lowpass(sr_, lp[m], 0.54);
        f[5].lowpass(sr_, lp[m], 1.31);
        f[6].peak(sr_, pk[m] * 0.62, 3.0, -3);
        Ir ir;
        ir.n = std::min(kMaxIr, static_cast<int>(sr_ * 0.0213));
        double e = 0;
        std::vector<float> h(ir.n);
        for (int i = 0; i < ir.n; ++i) {
            float v = i == 0 ? 1.0f : 0.0f;
            for (auto& q : f) v = q.tick(v, 0);
            if (i > ir.n - 256) v *= static_cast<float>(ir.n - i) / 256.0f;
            h[i] = v;
            e += double(v) * v;
        }
        for (float& v : h) v *= static_cast<float>(1.0 / std::sqrt(e));
        ir.h[0] = ir.h[1] = h;
        return ir;
    }
    void clear() noexcept override { for (auto& h : hist_) std::fill(h.begin(), h.end(), 0.0f); }
    static void conv(const Ir& ir, int c, const float* x, float* y, int n) noexcept { // x[-k]를 읽는다
        std::fill(y, y + n, 0.0f);
        const float* h = ir.h[c].data();
        for (int k = 0; k < ir.n; ++k) {
            const float g = h[k];
            const float* s = x - k;
            for (int i = 0; i < n; ++i) y[i] += g * s[i];
        }
    }
    void run(float* l, float* r, int n) noexcept override {
        const Ir* u = user_.load(std::memory_order_acquire);
        const Ir* ir = u && u->n > 0 ? u : &built_[std::clamp(static_cast<int>(std::lround(cur_[0])), 0, 3)];
        const float g = dbToLin(cur_[1]);
        float* x[2] = {l, r};
        for (int c = 0; c < 2; ++c) {
            float* h = hist_[c].data();
            std::memmove(h, h + last_, sizeof(float) * kMaxIr);
            std::memcpy(h + kMaxIr, x[c], sizeof(float) * n);
            float y[kSub];
            conv(*ir, c, h + kMaxIr, y, n);
            if (now_ && now_ != ir) {
                float o[kSub];
                conv(*now_, c, h + kMaxIr, o, n);
                for (int i = 0; i < n; ++i) y[i] = o[i] + (y[i] - o[i]) * static_cast<float>(i + 1) / static_cast<float>(n);
            }
            for (int i = 0; i < n; ++i) x[c][i] = y[i] * g;
        }
        now_ = ir;
        last_ = n;
    }
};

// ---------------------------------------------------------------- 변조
const Meta kWah{"builtin.wah", {{"position", 0.5f, 0, 1}, {"envelope", 0, 0, 1}, {"q", 4, 1, 12}, kMix}};
class Wah final : public ParamEffect {
public:
    Wah() : ParamEffect(kWah) {}
protected:
    float env_ = 0, z_[2][2] = {};
    void clear() noexcept override { env_ = 0; std::memset(z_, 0, sizeof z_); }
    void run(float* l, float* r, int n) noexcept override {
        const float a = coef(5), d = coef(150), k = 1.0f / cur_[2];
        float* x[2] = {l, r};
        for (int i = 0; i < n; ++i) {
            const float pk = std::max(std::fabs(l[i]), std::fabs(r[i]));
            env_ = pk + (env_ - pk) * (pk > env_ ? a : d);
            const float pos = std::min(1.0f, cur_[0] + cur_[1] * std::min(1.0f, env_ * 4.0f));
            const float hz = 350.0f + 1900.0f * pos * pos;
            const float w = static_cast<float>(kPi * hz / sr_), g = w * (1.0f + w * w / 3.0f); // tan 근사
            const float a1 = 1.0f / (1.0f + g * (g + k));
            for (int c = 0; c < 2; ++c) { // 대역 통과(최대 이득 약 2배)
                const float v3 = x[c][i] - z_[c][1], v1 = a1 * (z_[c][0] + g * v3), v2 = z_[c][1] + g * v1;
                z_[c][0] = 2 * v1 - z_[c][0];
                z_[c][1] = 2 * v2 - z_[c][1];
                x[c][i] = v1 * k * 2.0f + v2 * 0.3f;
            }
        }
    }
};

const Meta kChorus{"builtin.chorus", {{"rate_hz", 0.8f, 0.05f, 8}, {"depth", 0.5f, 0, 1}, {"width", 1, 0, 1}, kMixHalf}};
const Meta kFlanger{"builtin.flanger", {{"rate_hz", 0.25f, 0.02f, 5}, {"depth", 0.7f, 0, 1}, {"width", 0.5f, 0, 1}, {"feedback", 0.5f, 0, 0.95f}, kMixHalf}};
class ModDelay final : public ParamEffect {
public:
    ModDelay(const Meta& m, bool fl) : ParamEffect(m), fl_(fl) {}
protected:
    bool fl_;
    Ring d_[2];
    float ph_ = 0;
    void setup() override { for (auto& r : d_) r.alloc(static_cast<int>(0.05 * sr_)); }
    void clear() noexcept override { for (auto& r : d_) r.clear(); ph_ = 0; }
    void run(float* l, float* r, int n) noexcept override {
        const float inc = static_cast<float>(cur_[0] / sr_), ms = static_cast<float>(sr_ * 0.001), fb = fl_ ? cur_[3] : 0.0f;
        const float base = (fl_ ? 0.6f : 12.0f) * ms, sw = (fl_ ? 5.0f : 6.0f) * cur_[1] * ms;
        float* x[2] = {l, r};
        for (int i = 0; i < n; ++i) {
            for (int c = 0; c < 2; ++c) {
                float p = ph_ + (c ? 0.25f * cur_[2] : 0.0f);
                if (p >= 1.0f) p -= 1.0f;
                const float t = base + sw * (0.5f + 0.5f * sine(p));
                const float w = d_[c].lerp(std::max(1.0f, t));
                d_[c].push(x[c][i] + w * fb);
                x[c][i] = w;
            }
            ph_ += inc;
            if (ph_ >= 1.0f) ph_ -= 1.0f;
        }
    }
};

const Meta kPhaser{"builtin.phaser", {{"rate_hz", 0.4f, 0.02f, 8}, {"depth", 0.8f, 0, 1}, {"feedback", 0.4f, 0, 0.9f}, kMixHalf}};
class Phaser final : public ParamEffect {
public:
    Phaser() : ParamEffect(kPhaser) {}
protected:
    float ph_ = 0, z_[2][6] = {}, fb_[2] = {};
    void clear() noexcept override { ph_ = 0; std::memset(z_, 0, sizeof z_); fb_[0] = fb_[1] = 0; }
    void run(float* l, float* r, int n) noexcept override {
        const float inc = static_cast<float>(cur_[0] / sr_);
        float* x[2] = {l, r};
        for (int i = 0; i < n; ++i) {
            const float s = 0.5f + 0.5f * sine(ph_), hz = 250.0f + 2600.0f * cur_[1] * s * s;
            const float w = static_cast<float>(kPi * hz / sr_), g = w * (1.0f + w * w / 3.0f), a = (g - 1.0f) / (g + 1.0f);
            for (int c = 0; c < 2; ++c) {
                float v = x[c][i] + fb_[c] * cur_[2];
                for (float& z : z_[c]) { const float y = a * v + z; z = v - a * y; v = y; }
                fb_[c] = v;
                x[c][i] = v;
            }
            ph_ += inc;
            if (ph_ >= 1.0f) ph_ -= 1.0f;
        }
    }
};

const Meta kTrem{"builtin.tremolo", {{"rate_hz", 5, 0.1f, 20}, {"depth", 0.6f, 0, 1}, {"pan", 0, 0, 1}}};
class Tremolo final : public ParamEffect {
public:
    Tremolo() : ParamEffect(kTrem) {}
protected:
    float ph_ = 0;
    void clear() noexcept override { ph_ = 0; }
    void run(float* l, float* r, int n) noexcept override {
        const float inc = static_cast<float>(cur_[0] / sr_);
        for (int i = 0; i < n; ++i) {
            float q = ph_ + 0.5f * cur_[2];
            if (q >= 1.0f) q -= 1.0f;
            l[i] *= 1.0f - cur_[1] * (0.5f + 0.5f * sine(ph_));
            r[i] *= 1.0f - cur_[1] * (0.5f + 0.5f * sine(q));
            ph_ += inc;
            if (ph_ >= 1.0f) ph_ -= 1.0f;
        }
    }
};

// 피치 시프터·옥타버: 두 읽기 위치를 번갈아 섞는다. 긴 음에는 떨림이 남는 단순한 방식이다. 지연은 창 길이의 절반
const Meta kPitch{"builtin.pitch", {{"semitones", -12, -24, 24}, {"cents", 0, -100, 100}, kLevel, kMixHalf}};
class Pitch final : public ParamEffect {
public:
    Pitch() : ParamEffect(kPitch) {}
    int latencySamples() const noexcept override { return win_ / 2; }
protected:
    int win_ = 2048;
    Ring d_[2];
    double ph_ = 0;
    float inc_ = 0, g_ = 1;
    void setup() override { win_ = 2 * static_cast<int>(std::lround(sr_ * 0.0213)); for (auto& r : d_) r.alloc(win_ + 8); }
    void clear() noexcept override { for (auto& r : d_) r.clear(); ph_ = 0; }
    void update() noexcept override {
        inc_ = static_cast<float>((1.0 - std::pow(2.0, (cur_[0] + cur_[1] * 0.01) / 12.0)) / win_);
        g_ = dbToLin(cur_[2]);
    }
    void run(float* l, float* r, int n) noexcept override {
        float* x[2] = {l, r};
        for (int i = 0; i < n; ++i) {
            const float p = static_cast<float>(ph_), q = p < 0.5f ? p + 0.5f : p - 0.5f;
            const float w = p < 0.5f ? 2.0f * p : 2.0f - 2.0f * p; // 삼각 창 두 개의 합은 1
            for (int c = 0; c < 2; ++c) {
                d_[c].push(x[c][i]);
                x[c][i] = g_ * (d_[c].lerp(1.0f + p * win_) * w + d_[c].lerp(1.0f + q * win_) * (1.0f - w));
            }
            ph_ += inc_;
            if (ph_ >= 1.0) ph_ -= 1.0;
            if (ph_ < 0.0) ph_ += 1.0;
        }
    }
};

const Meta kWidth{"builtin.width", {{"width", 1, 0, 2}, {"mono_below_hz", 20, 20, 400}}};
class Width final : public ParamEffect {
public:
    Width() : ParamEffect(kWidth) {}
protected:
    Biquad hp_;
    void update() noexcept override { if (cur_[1] > 20.0f) hp_.highpass(sr_, cur_[1], 0.7071); else hp_.off(); }
    void clear() noexcept override { hp_.clear(); }
    void run(float* l, float* r, int n) noexcept override {
        if (cur_[0] == 1.0f && !hp_.on) return;
        for (int i = 0; i < n; ++i) {
            const float m = 0.5f * (l[i] + r[i]);
            float s = 0.5f * (l[i] - r[i]) * cur_[0];
            if (hp_.on) s = hp_.tick(s, 0);
            l[i] = m + s;
            r[i] = m - s;
        }
    }
};

// ---------------------------------------------------------------- 공간
const Meta kDelay{"builtin.delay", {{"time_ms", 375, 1, 2000}, {"feedback", 0.35f, 0, 0.95f}, {"tone_hz", 6000, 500, 20000}, {"ping_pong", 0, 0, 1},
    {"mix", 0.3f, 0, 1}}, TailPolicy::Infinite};
class Delay final : public ParamEffect {
public:
    Delay() : ParamEffect(kDelay) {}
protected:
    Ring d_[2];
    float lp_[2] = {};
    void setup() override { for (auto& r : d_) r.alloc(static_cast<int>(2.01 * sr_)); }
    void clear() noexcept override { for (auto& r : d_) r.clear(); lp_[0] = lp_[1] = 0; }
    void run(float* l, float* r, int n) noexcept override {
        const float t = std::max(1.0f, static_cast<float>(cur_[0] * 0.001 * sr_)), fb = cur_[1], pp = cur_[3];
        const float k = static_cast<float>(1.0 - std::exp(-2 * kPi * cur_[2] / sr_));
        for (int i = 0; i < n; ++i) {
            const float a = d_[0].lerp(t), b = d_[1].lerp(t);
            lp_[0] += (a - lp_[0]) * k;
            lp_[1] += (b - lp_[1]) * k;
            const float m = 0.5f * (l[i] + r[i]);
            d_[0].push(l[i] + (m - l[i]) * pp + fb * (lp_[0] + (lp_[1] - lp_[0]) * pp));
            d_[1].push(r[i] * (1.0f - pp) + fb * (lp_[1] + (lp_[0] - lp_[1]) * pp));
            l[i] = a;
            r[i] = b;
        }
    }
};

const Meta kReverb{"builtin.reverb", {{"predelay_ms", 15, 0, 200}, {"decay_s", 1.8f, 0.1f, 12}, {"size", 0.6f, 0, 1}, {"damp_hz", 6000, 800, 20000},
    {"low_cut_hz", 120, 20, 800}, {"width", 1, 0, 1}, {"mix", 0.25f, 0, 1}}, TailPolicy::Infinite};
class Reverb final : public ParamEffect {
public:
    Reverb() : ParamEffect(kReverb) {}
protected:
    static constexpr int N = 8;
    Ring line_[N], pre_[2], ap_[4];
    float lp_[N] = {}, g_[N] = {}, damp_ = 0;
    int len_[N] = {};
    Biquad hp_;
    void setup() override {
        for (auto& r : line_) r.alloc(static_cast<int>(0.13 * sr_));
        for (auto& r : pre_) r.alloc(static_cast<int>(0.21 * sr_));
        for (auto& r : ap_) r.alloc(static_cast<int>(0.02 * sr_));
    }
    void clear() noexcept override {
        for (auto& r : line_) r.clear();
        for (auto& r : pre_) r.clear();
        for (auto& r : ap_) r.clear();
        std::fill(lp_, lp_ + N, 0.0f);
        hp_.clear();
    }
    void update() noexcept override {
        static const double ms[N] = {31.7, 37.3, 41.9, 47.1, 53.3, 59.9, 67.7, 73.9};
        for (int i = 0; i < N; ++i) {
            len_[i] = static_cast<int>(ms[i] * (0.35 + 1.3 * cur_[2]) * 0.001 * sr_) | 1;
            g_[i] = static_cast<float>(std::pow(10.0, -3.0 * len_[i] / (cur_[1] * sr_)));
        }
        damp_ = static_cast<float>(1.0 - std::exp(-2 * kPi * cur_[3] / sr_));
        hp_.highpass(sr_, cur_[4], 0.7071);
    }
    static float allpass(Ring& r, int k, float x) noexcept {
        const float z = r.at(k), y = z - 0.6f * x;
        r.push(x + 0.6f * y);
        return y;
    }
    void run(float* l, float* r, int n) noexcept override {
        const int pd = 1 + static_cast<int>(cur_[0] * 0.001 * sr_);
        const int k[4] = {static_cast<int>(0.0047 * sr_), static_cast<int>(0.0036 * sr_), static_cast<int>(0.0127 * sr_), static_cast<int>(0.0093 * sr_)};
        for (int i = 0; i < n; ++i) {
            pre_[0].push(hp_.tick(l[i], 0));
            pre_[1].push(hp_.tick(r[i], 1));
            const float a = allpass(ap_[1], k[1], allpass(ap_[0], k[0], pre_[0].at(pd)));
            const float b = allpass(ap_[3], k[3], allpass(ap_[2], k[2], pre_[1].at(pd)));
            float v[N], sum = 0;
            for (int j = 0; j < N; ++j) {
                lp_[j] += (line_[j].at(len_[j]) - lp_[j]) * damp_;
                v[j] = lp_[j] * g_[j];
                sum += v[j];
            }
            sum *= 2.0f / N; // 하우스홀더 행렬: 에너지를 지키며 여덟 선을 섞는다
            for (int j = 0; j < N; ++j) line_[j].push(v[j] - sum + (j & 1 ? b : a) * 0.5f);
            const float L = v[0] + v[2] - v[4] + v[6] + v[1] - v[7], R = v[1] + v[3] - v[5] + v[7] + v[0] - v[6];
            const float m = 0.5f * (L + R), s = 0.5f * (L - R) * cur_[5];
            l[i] = 0.6f * (m + s);
            r[i] = 0.6f * (m - s);
        }
    }
};

template <class T, class... A> void add(A... a) {
    static const auto make = [=] { return std::make_unique<T>(a...); };
    registerEffectType(make()->capabilities().typeId, [] { return std::unique_ptr<EffectProcessor>(make()); },
                       [] { return make()->capabilities(); }, [] { return make()->paramDecls(); });
}

} // namespace

void registerMixEffects() {
    add<Eq>();
    add<Compressor>();
    add<Gate>();
    add<Limiter>();
    add<Boost>();
    registerEffectType("builtin.overdrive", [] { return std::make_unique<Drive>(kOver, 0); }, [] { return Drive(kOver, 0).capabilities(); }, [] { return kDriveParams; });
    registerEffectType("builtin.distortion", [] { return std::make_unique<Drive>(kDist, 1); }, [] { return Drive(kDist, 1).capabilities(); }, [] { return kDriveParams; });
    registerEffectType("builtin.fuzz", [] { return std::make_unique<Drive>(kFuzz, 2); }, [] { return Drive(kFuzz, 2).capabilities(); }, [] { return kDriveParams; });
    add<Amp>();
    add<Cabinet>();
    add<Wah>();
    registerEffectType("builtin.chorus", [] { return std::make_unique<ModDelay>(kChorus, false); }, [] { return ModDelay(kChorus, false).capabilities(); }, [] { return kChorus.params; });
    registerEffectType("builtin.flanger", [] { return std::make_unique<ModDelay>(kFlanger, true); }, [] { return ModDelay(kFlanger, true).capabilities(); }, [] { return kFlanger.params; });
    add<Phaser>();
    add<Tremolo>();
    add<Pitch>();
    add<Width>();
    add<Delay>();
    add<Reverb>();
}

} // namespace sonaria
