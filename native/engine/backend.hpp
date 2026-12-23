// InstrumentBackend 계약 PoC (MASTER_SPEC 2장).
// 제어 스레드: create/load/unload/capabilities. 오디오 스레드: 이벤트 전달·render.
#pragma once

#include <cstdint>
#include <map>
#include <memory>
#include <string>
#include <vector>

namespace sonaria {

enum class EventType : uint8_t {
    NoteOff = 0,   // 같은 샘플에서는 NoteOff가 가장 먼저 처리된다
    Controller = 1,
    PitchBend = 2,
    NoteOn = 3,
};

struct BlockEvent {
    int offset = 0; // 블록 내부 샘플 오프셋
    EventType type = EventType::NoteOn;
    uint8_t channel = 0;
    uint8_t data1 = 0; // key 또는 CC 번호
    uint8_t data2 = 0; // velocity 또는 CC 값
    int32_t bend = 0;  // -8192..8191
};

// 백엔드가 실제로 확인한 기능. 확인하지 못한 값은 "unknown".
struct BackendInfo {
    std::string engine;       // fluidsynth / sfizz / liquidsfz / testpulse
    std::string engineVersion;
    std::string sourcePath;
    bool sampleAccurateEvents = false; // 블록 내부 오프셋을 백엔드가 직접 지원하는가
    int latencySamples = 0;
    std::map<std::string, std::string> features; // 키: 기능명, 값: "yes"/"no"/"unknown"/상세
    std::vector<std::string> unknownOpcodes;    // SFZ 계열만
    std::vector<std::pair<int, std::string>> presets; // SF2/SF3: (bank*128+program, 이름)
    std::vector<std::pair<int, std::string>> keyLabels;
};

// 샘플 파일을 읽지 못해 소리가 빠졌을 수 있는 횟수(AD-42). missing은 로드할 때, unread는 오프라인 렌더에서만 센다.
struct SampleFailures {
    int missing = 0; // 찾지 못했거나 온전히 읽지 못한 파일. 그 구역은 소리가 없거나 짧다
    int unread = 0;  // 음이 시작된 뒤 끝까지 읽지 못한 횟수
    std::string file; // 처음 실패한 파일
};

class InstrumentBackend {
public:
    virtual ~InstrumentBackend() = default;

    // 제어 스레드 전용
    virtual void prepare(double sampleRate, int maxBlock) = 0;
    virtual BackendInfo info() const = 0;
    virtual int activeVoices() const = 0;
    virtual SampleFailures sampleFailures() const { return {}; } // 실시간 재생 중에도 부를 수 있다(그때는 missing만)

    // 오디오 스레드 전용: 블록 하나 분량의 이벤트(오프셋 정렬 완료)를 전달하고 렌더한다.
    // out[0], out[1]은 frames 길이, 내용을 덮어쓴다.
    virtual void process(const BlockEvent* events, int numEvents, float* const* out, int frames) = 0;
    // 즉시 모든 소리 정지(패닉). 오디오 스레드에서 호출.
    virtual void allSoundOff() = 0;
};

struct BackendConfig {
    std::string kind;   // fluidsynth / sfizz / liquidsfz / testpulse
    std::string path;   // 음원 파일. testpulse는 "latency=480;per_key=2;per_vel=1" 형식의 지연 시뮬레이션 설정
    int bank = 0;
    int program = 0;
    int polyphony = 256;
    bool offline = false; // sfizz freewheeling, liquidsfz non-live 등
    // 오프라인(내보내기) 품질. false = 표준: 실시간과 같은 보간 품질(들은 소리와 같은 결과).
    // true = 고품질: 백엔드의 오프라인 기본 품질(sfizz 10). STEP 1 결정(내보내기 표준/고품질 분리)
    bool highQualityOffline = false;
};

std::unique_ptr<InstrumentBackend> createBackend(const BackendConfig& cfg, double sampleRate, int maxBlock);
void requireFile(const std::string& path); // 없으면 std::invalid_argument
std::vector<std::string> availableBackends();

// STEP 2 ADDENDUM: 드럼 키 매핑 계약은 새 구조를 만들지 않고 기존 keyLabels(SFZ label_key)를 그대로 쓴다.
// 각 백엔드의 info()가 keyLabels를 채운 뒤 호출한다. 실제로 확인한 사실만 적는다(비어 있으면 "no").
void finalizeBackendInfo(BackendInfo& i);

} // namespace sonaria
