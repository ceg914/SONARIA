// 실시간 출력 PoC: PortAudio 장치와 null(벽시계 구동) 장치. 둘 다 Engine::process()를 호출한다.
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
};

struct StreamConfig {
    int deviceIndex = -1;        // -1: 기본 출력 장치
    double sampleRate = 48000.0;
    int framesPerBuffer = 256;
    double suggestedLatency = 0.0; // 0: 장치 기본 저지연 값
    bool null = false;           // true: 실제 장치 없이 벽시계로 콜백 구동
    bool realtimePriority = false; // null 장치 스레드를 SCHED_FIFO로(Linux, 권한 필요)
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
    double p95CallbackUs = 0.0;
    double p99CallbackUs = 0.0;
    double meanCallbackUs = 0.0;
    double budgetUs = 0.0;        // 버퍼 길이(us)
    double cpuLoad = -1.0;        // Pa_GetStreamCpuLoad, null은 -1
    bool running = false;
    bool streamActive = false;
    bool realtimePriorityApplied = false;
    std::string lastError;
};

class AudioOutput {
public:
    explicit AudioOutput(Engine& engine);
    ~AudioOutput();

    static std::vector<DeviceInfo> listDevices(); // PortAudio 초기화 실패 시 빈 목록 + 예외 대신 로그
    static std::string portAudioVersion();

    void open(const StreamConfig& cfg);
    void start();
    void stop();   // 정상 정지(중복 호출 허용)
    void close();  // 중복 호출 허용
    bool isOpen() const { return open_; }
    DeviceStats stats() const;
    std::vector<float> durations() const; // 콜백별 처리 시간(us, 벽시계), 분석용
    std::vector<float> cpuDurations() const; // 콜백별 스레드 CPU 시간(us, Linux만)

private:
    static int paCallback(const void* in, void* out, unsigned long frames, const void* timeInfo,
                          unsigned long statusFlags, void* user);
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
};

// WAV 파일 쓰기(float32 / PCM16 / PCM24). interleaved stereo.
void writeWav(const std::string& path, const std::vector<float>& interleaved, int channels, int sampleRate,
              const std::string& format);

} // namespace sonaria
