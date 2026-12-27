#include "effects.hpp"
#include "dsp_util.hpp"

#include <cmath>
#include <mutex>
#include <unordered_map>

namespace sonaria {

namespace {

// ---------------------------------------------------------------- Gain/Trim
// 파라미터: gain_db(-24..+24, 기본 0). 선형 이득 = dbToLin(gain_db), 0 dB는 정확히 1.0f.
class GainEffect final : public EffectProcessor {
public:
    void prepare(const ProcessSpec&) override {}

    void process(ProcessBlock& blk) noexcept override {
        const float target = autoMask_ ? auto_ : targetLin_.load(std::memory_order_relaxed);
        // 생성 뒤 이 인스턴스가 처음 맞는 process(): 1.0(항등)에서 목표값으로 램프하지 않고 바로 스냅한다.
        // 그렇게 하지 않으면, 재생 전 idle 콜백이 process()를 먼저 불러 램프를 소비시키는 경우(실시간)와
        // 바로 실제 오디오 블록에서 처음 불리는 경우(오프라인 렌더)의 첫 블록이 서로 달라져 S2A-11(오프라인=
        // 실시간) 결정성이 깨진다(실측으로 확인). "새로 넣은 이펙터"는 넣는 순간부터 그 목표값이어야 한다는
        // 의미로도 이게 맞다 — 스무딩은 "값이 바뀔 때" 클릭을 막는 것이고, 생성 자체는 값 변경이 아니다.
        if (!primed_) {
            curL_ = target;
            primed_ = true;
        }
        if (curL_ == target && target == 1.0f) return; // 0 dB에서 안정된 경우: 곱하기조차 하지 않는다(S2A-01 바이패스 동치)
        const float d = (target - curL_) / static_cast<float>(blk.frames > 0 ? blk.frames : 1);
        float c = curL_;
        for (int i = 0; i < blk.frames; ++i) {
            c += d;
            blk.l[i] *= c;
            blk.r[i] *= c;
        }
        curL_ = target;
    }

    void setAuto(uint32_t h, float v) noexcept override {
        if (h == effectHash("gain_db")) { auto_ = dbToLin(v); autoMask_ = 1; }
    }

    void reset() noexcept override { curL_ = targetLin_.load(std::memory_order_relaxed); }

    EffectCapabilities capabilities() const override {
        EffectCapabilities c;
        c.typeId = "builtin.gain";
        c.latencySamples = 0;
        c.tail = TailPolicy::None;
        c.rtSafe = true;
        c.deterministic = true;
        return c;
    }

    std::vector<ParamDecl> paramDecls() const override {
        return {{"gain_db", 0.0f, -24.0f, 24.0f}};
    }

    bool setParam(const std::string& name, float value) noexcept override {
        if (name != "gain_db") return false;
        gainDb_.store(value, std::memory_order_relaxed);
        targetLin_.store(dbToLin(value), std::memory_order_release);
        return true;
    }

    float getParam(const std::string& name) const noexcept override {
        return name == "gain_db" ? gainDb_.load(std::memory_order_relaxed) : 0.0f;
    }

private:
    std::atomic<float> gainDb_{0.0f};
    std::atomic<float> targetLin_{1.0f};
    float auto_ = 1.0f;
    float curL_ = 1.0f;      // 오디오/작업 스레드(이 트랙을 맡은 스레드) 전용, 블록 사이에 이어짐
    bool primed_ = false;    // 위와 같음: 첫 process() 여부
};

// ---------------------------------------------------------------- Soft Clip
// 파라미터: drive_db(0..+24, 기본 0). u = x * dbToLin(drive_db);
// |u|<=1이면 y = 1.5u - 0.5u^3, 아니면 y = sign(u). 다항식만 쓴다(STEP_2_TEST_PLAN 12.1: tanh 금지).
class SoftClipEffect final : public EffectProcessor {
public:
    void prepare(const ProcessSpec&) override {}

    void process(ProcessBlock& blk) noexcept override {
        // drive 0 dB(항등 선형 이득)라도 전달 함수 자체가 비선형(1.5x-0.5x^3 != x)이라 Gain처럼 "안정되면
        // 건드리지 않는" 빠른 경로는 없다. 이 효과가 "건드리지 않음"을 보장하는 유일한 길은
        // 바이패스(enabled=false)뿐이다(STEP_2_TEST_PLAN 12.1). ADDENDUM도 Soft Clip의 원신호 동일성은
        // 요구하지 않는다고 명시한다.
        const float target = autoMask_ ? auto_ : targetLin_.load(std::memory_order_relaxed);
        if (!primed_) { // GainEffect::process 쪽 주석 참고(S2A-11 결정성: 생성 뒤 첫 호출은 램프 없이 스냅)
            curDrive_ = target;
            primed_ = true;
        }
        const float d = (target - curDrive_) / static_cast<float>(blk.frames > 0 ? blk.frames : 1);
        float c = curDrive_;
        for (int i = 0; i < blk.frames; ++i) {
            c += d;
            blk.l[i] = clip(blk.l[i] * c);
            blk.r[i] = clip(blk.r[i] * c);
        }
        curDrive_ = target;
    }

    void setAuto(uint32_t h, float v) noexcept override {
        if (h == effectHash("drive_db")) { auto_ = dbToLin(v); autoMask_ = 1; }
    }

    void reset() noexcept override { curDrive_ = targetLin_.load(std::memory_order_relaxed); }

    EffectCapabilities capabilities() const override {
        EffectCapabilities c;
        c.typeId = "builtin.soft_clip";
        c.latencySamples = 0;
        c.tail = TailPolicy::None;
        c.rtSafe = true;
        c.deterministic = true;
        return c;
    }

    std::vector<ParamDecl> paramDecls() const override {
        return {{"drive_db", 0.0f, 0.0f, 24.0f}};
    }

    bool setParam(const std::string& name, float value) noexcept override {
        if (name != "drive_db") return false;
        driveDb_.store(value, std::memory_order_relaxed);
        targetLin_.store(dbToLin(value), std::memory_order_release);
        return true;
    }

    float getParam(const std::string& name) const noexcept override {
        return name == "drive_db" ? driveDb_.load(std::memory_order_relaxed) : 0.0f;
    }

    static float clip(float u) noexcept {
        if (u > 1.0f) return 1.0f;
        if (u < -1.0f) return -1.0f;
        return 1.5f * u - 0.5f * u * u * u;
    }

private:
    std::atomic<float> driveDb_{0.0f};
    std::atomic<float> targetLin_{1.0f};
    float auto_ = 1.0f;
    float curDrive_ = 1.0f;
    bool primed_ = false;
};

// ---------------------------------------------------------------- 레지스트리
std::mutex g_registryMutex;
std::unordered_map<std::string, EffectTypeEntry> g_registry;

} // namespace

void registerEffectType(const std::string& typeId, EffectFactory factory, EffectCapabilities (*capsFn)(),
                        std::vector<ParamDecl> (*paramsFn)()) {
    std::lock_guard<std::mutex> lk(g_registryMutex);
    g_registry[typeId] = EffectTypeEntry{std::move(factory), capsFn, paramsFn};
}

bool hasEffectType(const std::string& typeId) {
    std::lock_guard<std::mutex> lk(g_registryMutex);
    return g_registry.find(typeId) != g_registry.end();
}

std::unique_ptr<EffectProcessor> createEffect(const std::string& typeId) {
    std::lock_guard<std::mutex> lk(g_registryMutex);
    auto it = g_registry.find(typeId);
    if (it == g_registry.end()) return nullptr;
    return it->second.factory();
}

EffectCapabilities effectCapabilities(const std::string& typeId) {
    std::lock_guard<std::mutex> lk(g_registryMutex);
    auto it = g_registry.find(typeId);
    if (it == g_registry.end()) {
        EffectCapabilities c;
        c.typeId = typeId;
        return c;
    }
    return it->second.capsFn();
}

std::vector<ParamDecl> effectParamDecls(const std::string& typeId) {
    std::lock_guard<std::mutex> lk(g_registryMutex);
    auto it = g_registry.find(typeId);
    if (it == g_registry.end()) return {};
    return it->second.paramsFn();
}

std::vector<std::string> knownEffectTypes() {
    std::lock_guard<std::mutex> lk(g_registryMutex);
    std::vector<std::string> out;
    out.reserve(g_registry.size());
    for (const auto& kv : g_registry) out.push_back(kv.first);
    return out;
}

void registerBuiltinEffects() {
    registerEffectType(
        "builtin.gain", [] { return std::make_unique<GainEffect>(); },
        [] { return GainEffect{}.capabilities(); }, [] { return GainEffect{}.paramDecls(); });
    registerEffectType(
        "builtin.soft_clip", [] { return std::make_unique<SoftClipEffect>(); },
        [] { return SoftClipEffect{}.capabilities(); }, [] { return SoftClipEffect{}.paramDecls(); });
    registerMixEffects();
}

std::unique_ptr<EffectChain> buildEffectChain(const std::vector<EffectSpec>& spec, const EffectChain* prev,
                                              const ProcessSpec& ps) {
    if (spec.size() > static_cast<size_t>(kMaxChainEffects))
        throw std::invalid_argument("이펙터 체인은 최대 " + std::to_string(kMaxChainEffects) + "개까지입니다");
    // 알려진 타입(레지스트리에 있는 타입)만 지연 검사를 한다. 모르는 타입은 조용히 바이패스(proc=nullptr)할
    // 뿐이라 거부하지 않는다(12.2: 미지원·누락 효과는 상태를 보존하고 안전하게 바이패스).
    for (const auto& s : spec) {
        if (!hasEffectType(s.typeId)) continue;
        if (!isChainCapability(effectCapabilities(s.typeId)))
            throw std::invalid_argument("실시간 체인에 추가할 수 없는 이펙터입니다: " + s.typeId);
    }
    // prev는 읽기만 한다(그 항목의 shared_ptr을 "복사"할 뿐 prev 자체는 바꾸지 않는다). prev는 다른 스레드가
    // 지금 이 순간 process() 중일 수 있는 살아있는 체인이라, 여기서 prev의 내용을 바꾸면(이전에는 move로
    // 재사용했었다) 그 스레드와 경쟁한다(TSan으로 재현: effects.hpp 참고).
    auto chain = std::make_unique<EffectChain>();
    chain->items.reserve(spec.size());
    for (const auto& s : spec) {
        EffectInstance inst;
        inst.typeId = s.typeId;
        inst.instanceId = s.instanceId;
        inst.idHash = effectHash(s.instanceId.c_str());
        const EffectInstance* found = nullptr;
        if (prev) {
            for (const auto& old : prev->items) {
                if (old.instanceId == s.instanceId) {
                    found = &old;
                    break;
                }
            }
        }
        if (found && found->proc) {
            inst.proc = found->proc; // 기존 인스턴스 재사용(복사): 파라미터·스무딩 상태를 가진 같은 객체를 공유
        } else {
            std::unique_ptr<EffectProcessor> fresh = createEffect(s.typeId); // 새 instance_id(모르는 typeId면 nullptr)
            if (fresh) {
                fresh->prepare(ps);
                inst.proc = std::shared_ptr<EffectProcessor>(std::move(fresh));
            }
        }
        chain->items.push_back(std::move(inst));
    }
    return chain;
}

} // namespace sonaria
