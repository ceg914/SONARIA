// STEP 2 ADDENDUM: 트랙·마스터 인서트 이펙터 체인.
// C++20 전용(엔진과 바인딩만 포함한다). sfizz 서브디렉터리(C++17)는 이 헤더를 모른다(AD-14 경계 유지).
//
// 설계(docs/EFFECT_CHAIN_ARCHITECTURE.md 참고):
//  - EffectProcessor: prepare/capabilities는 비실시간(제어 스레드). process는 실시간(오디오·작업 스레드).
//  - 파라미터는 영속 인스턴스의 원자값으로 갱신한다(재생성 금지: 재생성하면 스무딩 상태가 끊겨 클릭이 난다).
//  - 구조 변경(추가·삭제·순서바꿈)만 새 EffectChain 스냅샷을 만든다. 그때도 이미 있던 instance_id는
//    기존 EffectProcessor를 이동(move)해 재사용하므로 파라미터 상태가 그대로 이어진다.
//  - 바이패스(enabled=false)인 모듈은 process()를 부르지 않는다(버퍼를 전혀 건드리지 않음).
#pragma once

#include <array>
#include <atomic>
#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace sonaria {

constexpr int kMaxChainEffects = 8;
constexpr int kMaxEffectLatency = 8192;

constexpr uint32_t effectHash(const char* s) noexcept { // FNV-1a
    uint32_t h = 2166136261u;
    for (; *s; ++s) h = (h ^ static_cast<uint8_t>(*s)) * 16777619u;
    return h;
}

struct ProcessSpec {
    double sampleRate = 48000.0;
    int maxBlock = 4096;
};

// 분리 버퍼(L, R). 엔진의 기존 관례(인터리브하지 않음)와 맞춘다.
struct ProcessBlock {
    float* l = nullptr;
    float* r = nullptr;
    int frames = 0;
};

enum class TailPolicy : uint8_t { None = 0, Fixed = 1, Infinite = 2 };

struct EffectCapabilities {
    std::string typeId;
    int latencySamples = 0;      // 0이 아니면 실시간 체인에 추가할 수 없다(12.1 "미지원 지연 거부")
    TailPolicy tail = TailPolicy::None;
    int tailSamples = 0;         // Fixed일 때만 의미 있음
    bool rtSafe = true;
    bool deterministic = true;
    int minChannels = 2;
    int maxChannels = 2;
};

// 순수 함수(레지스트리와 무관): 이 능력이면 실시간 체인에 넣어도 되는가. S2A-07은 이 함수에
// 가짜 EffectCapabilities(latencySamples>0)를 직접 넣어 거부되는지만 본다. 레지스트리에는
// 그런 타입을 등록하지 않는다(실제 UI 목록에 나타나지 않게, STEP_2_TEST_PLAN 12장).
inline bool isRealtimeSafeCapability(const EffectCapabilities& caps) noexcept {
    return caps.latencySamples == 0 && caps.rtSafe && caps.deterministic;
}

// 지연 보정이 있는 체인(STEP 8)에 넣어도 되는가.
inline bool isChainCapability(const EffectCapabilities& caps) noexcept {
    return caps.latencySamples >= 0 && caps.latencySamples <= kMaxEffectLatency && caps.rtSafe && caps.deterministic;
}

// 파라미터 하나의 선언(범위·기본값·단위는 Python 쪽 레지스트리가 UI·검증에 쓴다. 엔진은 값만 저장한다).
struct ParamDecl {
    std::string name;
    float defaultValue = 0.0f;
    float minValue = 0.0f;
    float maxValue = 0.0f;
};

class EffectProcessor {
public:
    virtual ~EffectProcessor() = default;

    virtual void prepare(const ProcessSpec&) = 0;       // 비실시간
    virtual void process(ProcessBlock&) noexcept = 0;   // 실시간
    virtual void reset() noexcept = 0;                  // 비실시간(제어 스레드 전용): 스무딩 상태를 기본값으로
    virtual EffectCapabilities capabilities() const = 0; // 비실시간
    virtual std::vector<ParamDecl> paramDecls() const = 0; // 비실시간

    // 파라미터는 제어 스레드가 쓰고 오디오/작업 스레드가 읽는 원자값으로 구현한다(각 구현이 책임진다).
    // 이름이 없으면 거짓(검증은 호출자 책임, 범위는 Python 레지스트리가 먼저 거른다).
    virtual bool setParam(const std::string& name, float value) noexcept = 0;
    virtual float getParam(const std::string& name) const noexcept = 0;

    // ---- STEP 8. 지연은 prepare 뒤 바뀌지 않는다(제어 스레드가 지연 보정을 계산한다).
    virtual int latencySamples() const noexcept { return 0; }
    // 참이면 꺼져 있어도 process()를 부르고, 켜고 끄는 처리(섞기, 원음 지연)를 이펙터가 맡는다.
    virtual bool handlesBypass() const noexcept { return false; }
    // 자동화 값(실시간). 블록마다 clearAuto 뒤 다시 넣는다. 넣지 않은 파라미터는 setParam 값을 쓴다.
    void clearAuto() noexcept { autoMask_ = 0; }
    virtual void setAuto(uint32_t paramHash, float value) noexcept = 0;
    virtual float takeReduction() noexcept { return 0.0f; } // 줄인 양의 최댓값(dB). 읽으면 0으로
    virtual bool setResource(const std::vector<float>&) { return false; } // 비실시간. 임펄스 응답 등

    void setEnabled(bool on) noexcept { enabled_.store(on, std::memory_order_release); }
    bool enabled() const noexcept { return enabled_.load(std::memory_order_acquire); }

protected:
    uint32_t autoMask_ = 0; // 이 이펙터를 처리하는 스레드 전용

private:
    std::atomic<bool> enabled_{true};
};

using EffectFactory = std::function<std::unique_ptr<EffectProcessor>()>;

struct EffectTypeEntry {
    EffectFactory factory;
    EffectCapabilities (*capsFn)();
    std::vector<ParamDecl> (*paramsFn)();
};

// 타입 레지스트리. 엔진 전역(프로세스 하나에 스레드 여럿이 읽기만 하므로 제어 스레드에서 한 번만 등록한다).
void registerEffectType(const std::string& typeId, EffectFactory factory, EffectCapabilities (*capsFn)(),
                        std::vector<ParamDecl> (*paramsFn)());
bool hasEffectType(const std::string& typeId);
std::unique_ptr<EffectProcessor> createEffect(const std::string& typeId); // 없으면 nullptr(엔진이 조용히 건너뜀)
EffectCapabilities effectCapabilities(const std::string& typeId);        // 없으면 typeId만 채워진 기본값
std::vector<ParamDecl> effectParamDecls(const std::string& typeId);
std::vector<std::string> knownEffectTypes();
void registerMixEffects();     // STEP 8(effects_dsp.cpp). registerBuiltinEffects가 부른다
void registerBuiltinEffects(); // Gain, SoftClip. 가짜 지연 타입은 등록하지 않는다(isRealtimeSafeCapability 참고)

struct EffectInstance {
    std::string typeId;
    std::string instanceId;
    // shared_ptr(unique_ptr 아님): 구조 변경으로 새 체인을 만들 때 같은 instance_id는 이 포인터를 "복사"해
    // 재사용한다(기존 체인 쪽 항목은 건드리지 않음). 기존 체인은 여전히 다른 스레드가 process() 중일 수 있어,
    // 그 항목의 proc를 move하면(이전에 썼던 방식) 그 스레드가 쓰고 있는 객체를 끊는 경쟁이 생긴다
    // (TSan으로 재현: EffectChain::process의 enabled() 읽기 vs 이 쪽의 소멸자 실행). shared_ptr 복사는
    // 원본을 전혀 건드리지 않는 const 연산이라 이 경쟁이 없다. 알 수 없는 type_id면 nullptr(조용히 바이패스)
    std::shared_ptr<EffectProcessor> proc;
    uint32_t idHash = 0;
};

// 체인 하나(트랙 하나 또는 마스터). 불변 스냅샷으로 다루고 세대로 교체한다(기존 TrackSet·Timeline과 같은 방식).
struct EffectChain {
    std::vector<EffectInstance> items; // 처리 순서
    uint64_t generation = 0;

    int latencySamples() const noexcept {
        int n = 0;
        for (const auto& it : items) n += it.proc ? it.proc->latencySamples() : 0;
        return n;
    }
    void process(ProcessBlock& blk) const noexcept {
        for (const auto& it : items) {
            if (!it.proc || (!it.proc->enabled() && !it.proc->handlesBypass())) continue;
            it.proc->process(blk);
        }
    }
};

// 명세 하나: (type_id, instance_id). 구조 편집 API가 받는 입력 형태.
struct EffectSpec {
    std::string typeId;
    std::string instanceId;
};

// spec으로 새 체인을 만든다. prev가 있으면 같은 instance_id의 EffectProcessor를 "복사"해 재사용한다
// (shared_ptr 복사: 파라미터·스무딩 상태를 가진 같은 객체를 새 체인도 가리키게 할 뿐, prev는 전혀 바꾸지
// 않는다 — prev는 다른 스레드가 여전히 process() 중일 수 있다). spec.size() > kMaxChainEffects면 예외.
// prev가 const인 이유: 이 함수는 prev를 읽기만 한다. 호출자가 prev를 바꿀 필요가 생기면 안전하지 않다는 뜻.
std::unique_ptr<EffectChain> buildEffectChain(const std::vector<EffectSpec>& spec, const EffectChain* prev,
                                              const ProcessSpec& ps);

} // namespace sonaria
