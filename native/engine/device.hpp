// 실시간 출력: PortAudio 장치와 null(벽시계 구동) 장치. 둘 다 Engine::process()를 호출한다.
// STEP 2: 호스트 API 목록, 형식 지원 확인, 장치 정지·오류 감지 정보, null 장치 고장 주입(시험용).
#pragma once

#include "engine.hpp"

#include <atomic>
#include <cstdint>
#include <string>
#include <thread>
#include <vector>

namespace sonaria {

struct DeviceInfo {
    int index = -1;
    std::string name;
    std::string hostApi;
    int maxOutputChannels = 0;
    double defaultSampleRate = 0.0;
    double defaultLowLatency = 0.0;
    double defaultHighLatency = 0.0;
    bool isDefaultOutput = false;
    int hostApiIndex = -1;
    int hostApiType = -1;          // PaHostApiTypeId(예: 13 = WASAPI, 2 = MME, 1 = DirectSound, 8 = ALSA)
    bool isHostApiDefaultOutput = false;
};

struct HostApiInfo {
    int index = -1;
    int type = -1;
    std::string name;
    int defaultOutputDevice = -1;  // 전역 장치 번호, 없으면 -1
    int deviceCount = 0;
};

struct FormatSupport {
    double sampleRate = 0.0;
    bool supported = false;
    std::string error;             // 지원하지 않으면 PortAudio 오류 문구
};

struct StreamConfig {
    int deviceIndex = -1;        // -1: 기본 출력 장치
    double sampleRate = 48000.0;
    int framesPerBuffer = 256;
    double suggestedLatency = 0.0; // 0: 장치 기본 저지연 값
    bool null = false;           // true: 실제 장치 없이 벽시계로 콜백 구동
    bool realtimePriority = false; // null 장치 스레드를 SCHED_FIFO로(Linux, 권한 필요)
    bool wasapiAutoConvert = true; // Windows WASAPI 공유 모드: 장치 믹스 형식과 다른 샘플레이트를 OS가 변환(paWinWasapiAutoConvert)
};

struct DeviceStats {
    std::string backend;        // portaudio / null
    std::string deviceName;
    std::string hostApi;
    double requestedSampleRate = 0.0;
    double actualSampleRate = 0.0;
    int requestedFrames = 0;
    int minCallbackFrames = 0;
    int maxCallbackFrames = 0;
    double reportedOutputLatency = 0.0;
    uint64_t callbacks = 0;
    uint64_t underflowFlags = 0;  // PortAudio paOutputUnderflow 플래그 횟수
    uint64_t deadlineMisses = 0;  // 처리 시간 > 버퍼 길이
    double maxCallbackUs = 0.0;
    double p50CallbackUs = 0.0;
    double p95CallbackUs = 0.0;
    double p99CallbackUs = 0.0;
    double meanCallbackUs = 0.0;
    double budgetUs = 0.0;        // 버퍼 길이(us)
    double cpuLoad = -1.0;        // Pa_GetStreamCpuLoad, null은 -1
    bool running = false;
    bool streamActive = false;
    bool realtimePriorityApplied = false;
    bool finished = false;        // 스트림이 스스로 끝남(장치 분리·오류). 정상 stop()은 false
    double lastCallbackAgeMs = -1.0; // 마지막 콜백 이후 경과 시간(장치 멈춤 감지용), 콜백이 없었으면 -1
    uint64_t faultsInjected = 0;
    std::string lastError;
};

class AudioOutput {
public:
    explicit AudioOutput(Engine& engine);
    ~AudioOutput();

    static std::vector<DeviceInfo> listDevices(); // PortAudio 초기화 실패 시 빈 목록 + 예외 대신 로그
    static std::vector<HostApiInfo> hostApis();
    // 장치가 스테레오 float32 출력으로 각 샘플레이트를 지원하는지 Pa_IsFormatSupported로 확인한다.
    static std::vector<FormatSupport> probeFormats(int deviceIndex, const std::vector<double>& rates, int framesPerBuffer);
    static std::string portAudioVersion();

    void open(const StreamConfig& cfg);
    void start();
    void stop();   // 정상 정지(중복 호출 허용)
    void close();  // 중복 호출 허용
    bool isOpen() const { return open_; }
    DeviceStats stats(bool percentiles = true) const; // percentiles=false: 정렬 없이 가볍게(GUI 주기 갱신용)
    std::vector<float> durations() const; // 콜백별 처리 시간(us, 벽시계), 분석용
    std::vector<float> cpuDurations() const; // 콜백별 스레드 CPU 시간(us, Linux만)
    // 시험용 고장 주입(null 장치만): "stall" = 콜백을 멈춤(스레드는 살아 있음), "error" = 오류로 스트림 종료,
    // "slow" = 다음 count번 콜백마다 us만큼 지연, "clear" = 해제
    void injectFault(const std::string& kind, int us, int count);

private:
    static int paCallback(const void* in, void* out, unsigned long frames, const void* timeInfo,
                          unsigned long statusFlags, void* user);
    static void paFinished(void* user);
    void render(float* interleaved, int frames, unsigned long statusFlags) noexcept;
    void nullLoop();

    Engine& engine_;
    StreamConfig cfg_;
    bool open_ = false;
    void* stream_ = nullptr; // PaStream*
    bool paInitialized_ = false;
    std::thread nullThread_;
    std::atomic<bool> nullRun_{false};

    std::vector<float> tmpL_, tmpR_;
    std::vector<float> durationsUs_;
    std::vector<float> cpuUs_;
    std::atomic<uint64_t> callbacks_{0}, underflows_{0}, misses_{0};
    std::atomic<int> minFrames_{1 << 30}, maxFrames_{0};
    std::string deviceName_, hostApi_, lastError_;
    double actualSampleRate_ = 0.0, outputLatency_ = 0.0;
    std::atomic<bool> rtApplied_{false};
    std::atomic<bool> finished_{false}, stopping_{false};
    std::atomic<int64_t> lastCallbackNs_{0};
    std::atomic<int> faultStall_{0}, faultSlowUs_{0}, faultSlowCount_{0};
    std::atomic<bool> faultError_{false};
    std::atomic<uint64_t> faults_{0};
};

// WAV 파일 쓰기(float32 / PCM16 / PCM24). interleaved stereo.
void writeWav(const std::string& path, const std::vector<float>& interleaved, int channels, int sampleRate,
              const std::string& format);

} // namespace sonaria
