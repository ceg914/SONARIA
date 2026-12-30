#include "device.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <stdexcept>

#if SONARIA_WITH_PORTAUDIO
#include <portaudio.h>
#if defined(_WIN32) && __has_include(<pa_win_wasapi.h>)
#include <pa_win_wasapi.h>
#define SONARIA_HAS_WASAPI_EXT 1
#endif
#endif
#include <thread>
#if defined(__linux__)
#include <pthread.h>
#include <sched.h>
#include <time.h>
#endif

namespace sonaria {

namespace {
constexpr size_t kDurationCapacity = size_t(1) << 21; // 약 200만 콜백(128샘플 기준 1.5시간)
}

namespace {
inline double threadCpuUs() {
#if defined(__linux__)
    timespec ts{};
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts);
    return ts.tv_sec * 1e6 + ts.tv_nsec / 1e3;
#else
    return 0.0;
#endif
}
} // namespace

AudioOutput::AudioOutput(Engine& engine) : engine_(engine) {
    durationsUs_.assign(kDurationCapacity, 0.0f);
    cpuUs_.assign(kDurationCapacity, 0.0f);
}

AudioOutput::~AudioOutput() {
    try {
        close();
    } catch (...) {
    }
}

std::string AudioOutput::portAudioVersion() {
#if SONARIA_WITH_PORTAUDIO
    return Pa_GetVersionText();
#else
    return "미포함";
#endif
}

std::vector<DeviceInfo> AudioOutput::listDevices() {
    std::vector<DeviceInfo> v;
#if SONARIA_WITH_PORTAUDIO
    if (Pa_Initialize() != paNoError) return v;
    const int n = Pa_GetDeviceCount();
    const PaDeviceIndex def = Pa_GetDefaultOutputDevice();
    for (int i = 0; i < n; ++i) {
        const PaDeviceInfo* di = Pa_GetDeviceInfo(i);
        if (!di || di->maxOutputChannels <= 0) continue;
        DeviceInfo d;
        d.index = i;
        d.name = di->name ? di->name : "";
        const PaHostApiInfo* hi = Pa_GetHostApiInfo(di->hostApi);
        d.hostApi = hi && hi->name ? hi->name : "";
        d.maxOutputChannels = di->maxOutputChannels;
        d.defaultSampleRate = di->defaultSampleRate;
        d.defaultLowLatency = di->defaultLowOutputLatency;
        d.defaultHighLatency = di->defaultHighOutputLatency;
        d.isDefaultOutput = (i == def);
        d.hostApiIndex = di->hostApi;
        d.hostApiType = hi ? static_cast<int>(hi->type) : -1;
        d.isHostApiDefaultOutput = hi && hi->defaultOutputDevice == i;
        v.push_back(d);
    }
    Pa_Terminate();
#endif
    return v;
}

std::vector<HostApiInfo> AudioOutput::hostApis() {
    std::vector<HostApiInfo> v;
#if SONARIA_WITH_PORTAUDIO
    if (Pa_Initialize() != paNoError) return v;
    const int n = Pa_GetHostApiCount();
    for (int i = 0; i < n; ++i) {
        const PaHostApiInfo* hi = Pa_GetHostApiInfo(i);
        if (!hi) continue;
        HostApiInfo h;
        h.index = i;
        h.type = static_cast<int>(hi->type);
        h.name = hi->name ? hi->name : "";
        h.defaultOutputDevice = hi->defaultOutputDevice >= 0 ? hi->defaultOutputDevice : -1;
        h.deviceCount = hi->deviceCount;
        v.push_back(h);
    }
    Pa_Terminate();
#endif
    return v;
}

std::vector<FormatSupport> AudioOutput::probeFormats(int deviceIndex, const std::vector<double>& rates, int framesPerBuffer) {
    std::vector<FormatSupport> v;
#if SONARIA_WITH_PORTAUDIO
    if (Pa_Initialize() != paNoError) return v;
    const PaDeviceIndex dev = deviceIndex >= 0 ? deviceIndex : Pa_GetDefaultOutputDevice();
    const PaDeviceInfo* di = (dev >= 0 && dev < Pa_GetDeviceCount()) ? Pa_GetDeviceInfo(dev) : nullptr;
    for (double r : rates) {
        FormatSupport f;
        f.sampleRate = r;
        if (!di || di->maxOutputChannels < 2) {
            f.error = "스테레오 출력 장치가 아닙니다";
        } else {
            PaStreamParameters op{};
            op.device = dev;
            op.channelCount = 2;
            op.sampleFormat = paFloat32;
            op.suggestedLatency = framesPerBuffer > 0 ? framesPerBuffer / r : di->defaultLowOutputLatency;
            op.hostApiSpecificStreamInfo = nullptr;
            const PaError err = Pa_IsFormatSupported(nullptr, &op, r);
            f.supported = err == paFormatIsSupported;
            if (!f.supported) f.error = Pa_GetErrorText(err);
        }
        v.push_back(f);
    }
    Pa_Terminate();
#else
    (void)deviceIndex;
    (void)framesPerBuffer;
    for (double r : rates) v.push_back(FormatSupport{r, false, "PortAudio 없이 빌드되었습니다"});
#endif
    return v;
}

void AudioOutput::open(const StreamConfig& cfg) {
    if (open_) throw std::runtime_error("장치가 이미 열려 있습니다. 먼저 닫아야 합니다");
    if (cfg.framesPerBuffer < 16 || cfg.framesPerBuffer > 8192)
        throw std::invalid_argument("버퍼 크기는 16~8192 샘플이어야 합니다");
    if (std::fabs(cfg.sampleRate - engine_.sampleRate()) > 0.5)
        throw std::invalid_argument("STEP 0 PoC는 엔진 샘플레이트와 장치 샘플레이트가 같아야 합니다(변환 미구현)");
    cfg_ = cfg;
    const int tmp = std::max(cfg.framesPerBuffer, 8192);
    tmpL_.assign(tmp, 0.0f);
    tmpR_.assign(tmp, 0.0f);
    callbacks_ = 0;
    underflows_ = 0;
    misses_ = 0;
    minFrames_ = 1 << 30;
    maxFrames_ = 0;
    lastError_.clear();
    finished_ = false;
    stopping_ = false;
    lastCallbackNs_ = 0;
    faultStall_ = 0;
    faultSlowUs_ = 0;
    faultSlowCount_ = 0;
    faultError_ = false;
    if (cfg.null) {
        deviceName_ = "null(벽시계 구동)";
        hostApi_ = "none";
        actualSampleRate_ = cfg.sampleRate;
        outputLatency_ = 0.0;
        open_ = true;
        return;
    }
#if SONARIA_WITH_PORTAUDIO
    PaError err = Pa_Initialize();
    if (err != paNoError) throw std::runtime_error(std::string("PortAudio 초기화 실패: ") + Pa_GetErrorText(err));
    paInitialized_ = true;
    PaDeviceIndex dev = cfg.deviceIndex >= 0 ? cfg.deviceIndex : Pa_GetDefaultOutputDevice();
    const PaDeviceInfo* di = (dev >= 0 && dev < Pa_GetDeviceCount()) ? Pa_GetDeviceInfo(dev) : nullptr;
    if (!di || di->maxOutputChannels < 2) {
        Pa_Terminate();
        paInitialized_ = false;
        throw std::runtime_error("사용 가능한 스테레오 출력 장치가 없습니다");
    }
    PaStreamParameters op{};
    op.device = dev;
    op.channelCount = 2;
    op.sampleFormat = paFloat32;
    op.suggestedLatency = cfg.suggestedLatency > 0 ? cfg.suggestedLatency : di->defaultLowOutputLatency;
    op.hostApiSpecificStreamInfo = nullptr;
#if SONARIA_HAS_WASAPI_EXT
    PaWasapiStreamInfo wasapi{};
    const PaHostApiInfo* hostInfo = Pa_GetHostApiInfo(di->hostApi);
    if (cfg.wasapiAutoConvert && hostInfo && hostInfo->type == paWASAPI) {
        // 공유 모드에서 장치 믹스 형식과 다른 샘플레이트·형식을 Windows가 변환하게 한다
        wasapi.size = sizeof(PaWasapiStreamInfo);
        wasapi.hostApiType = paWASAPI;
        wasapi.version = 1;
        wasapi.flags = paWinWasapiAutoConvert;
        op.hostApiSpecificStreamInfo = &wasapi;
    }
#endif
    err = Pa_IsFormatSupported(nullptr, &op, cfg.sampleRate);
    if (err != paFormatIsSupported) {
        Pa_Terminate();
        paInitialized_ = false;
        throw std::runtime_error(std::string("장치가 요청 형식을 지원하지 않습니다: ") + Pa_GetErrorText(err));
    }
    PaStream* s = nullptr;
    err = Pa_OpenStream(&s, nullptr, &op, cfg.sampleRate, static_cast<unsigned long>(cfg.framesPerBuffer), paNoFlag,
                        reinterpret_cast<PaStreamCallback*>(&AudioOutput::paCallback), this);
    if (err != paNoError) {
        Pa_Terminate();
        paInitialized_ = false;
        throw std::runtime_error(std::string("스트림 열기 실패: ") + Pa_GetErrorText(err));
    }
    stream_ = s;
    Pa_SetStreamFinishedCallback(s, &AudioOutput::paFinished);
    const PaStreamInfo* si = Pa_GetStreamInfo(s);
    actualSampleRate_ = si ? si->sampleRate : cfg.sampleRate;
    outputLatency_ = si ? si->outputLatency : 0.0;
    deviceName_ = di->name ? di->name : "";
    const PaHostApiInfo* hi = Pa_GetHostApiInfo(di->hostApi);
    hostApi_ = hi && hi->name ? hi->name : "";
    open_ = true;
#else
    throw std::runtime_error("PortAudio 없이 빌드되었습니다");
#endif
}

void AudioOutput::start() {
    if (!open_) throw std::runtime_error("장치가 열려 있지 않습니다");
    if (cfg_.null) {
        if (nullRun_.load()) return; // 중복 시작 허용
        finished_ = false;
        stopping_ = false;
        engine_.attachDevice();
        nullRun_.store(true);
        nullThread_ = std::thread([this] { nullLoop(); });
        return;
    }
#if SONARIA_WITH_PORTAUDIO
    auto* s = static_cast<PaStream*>(stream_);
    if (Pa_IsStreamActive(s) == 1) return; // 중복 시작 허용
    if (Pa_IsStreamStopped(s) == 0) Pa_AbortStream(s); // 스스로 끝난(finished) 스트림은 먼저 멈춘 상태로 만든다
    finished_ = false;
    stopping_ = false;
    engine_.attachDevice();
    PaError err = Pa_StartStream(s);
    if (err != paNoError) {
        engine_.detachDevice();
        lastError_ = Pa_GetErrorText(err);
        throw std::runtime_error("스트림 시작 실패: " + lastError_);
    }
#endif
}

void AudioOutput::stop() {
    if (!open_) return;
    stopping_ = true;
    if (cfg_.null) {
        nullRun_.store(false);
        if (nullThread_.joinable()) nullThread_.join();
        engine_.detachDevice();
        return;
    }
#if SONARIA_WITH_PORTAUDIO
    auto* s = static_cast<PaStream*>(stream_);
    if (s && Pa_IsStreamStopped(s) == 0) {
        PaError err = Pa_StopStream(s);
        if (err != paNoError) {
            lastError_ = Pa_GetErrorText(err);
            Pa_AbortStream(s);
        }
    }
#endif
    engine_.detachDevice();
}

void AudioOutput::close() {
    if (!open_) return;
    stop();
#if SONARIA_WITH_PORTAUDIO
    if (stream_) {
        Pa_CloseStream(static_cast<PaStream*>(stream_));
        stream_ = nullptr;
    }
    if (paInitialized_) {
        Pa_Terminate();
        paInitialized_ = false;
    }
#endif
    open_ = false;
}

void AudioOutput::paFinished(void* user) {
    auto* self = static_cast<AudioOutput*>(user);
    if (!self->stopping_.load()) self->finished_.store(true); // 정상 정지가 아닌 종료 = 장치 분리·오류
}

int AudioOutput::paCallback(const void*, void* out, unsigned long frames, const void*, unsigned long statusFlags,
                            void* user) {
    auto* self = static_cast<AudioOutput*>(user);
    self->render(static_cast<float*>(out), static_cast<int>(frames), statusFlags);
#if SONARIA_WITH_PORTAUDIO
    return paContinue;
#else
    return 0;
#endif
}

void AudioOutput::render(float* interleaved, int frames, unsigned long statusFlags) noexcept {
    using clock = std::chrono::steady_clock;
    const auto t0 = clock::now();
    const double c0 = threadCpuUs();
#if SONARIA_WITH_PORTAUDIO
    if (statusFlags & paOutputUnderflow) underflows_.fetch_add(1, std::memory_order_relaxed);
#else
    (void)statusFlags;
#endif
    if (faultSlowCount_.load(std::memory_order_relaxed) > 0) { // 시험용: 처리 지연 주입
        faultSlowCount_.fetch_sub(1, std::memory_order_relaxed);
        std::this_thread::sleep_for(std::chrono::microseconds(faultSlowUs_.load(std::memory_order_relaxed)));
    }
    int done = 0;
    const int cap = static_cast<int>(tmpL_.size());
    while (done < frames) {
        const int n = std::min(cap, frames - done);
        engine_.process(tmpL_.data(), tmpR_.data(), n);
        for (int i = 0; i < n; ++i) {
            interleaved[(done + i) * 2] = tmpL_[i];
            interleaved[(done + i) * 2 + 1] = tmpR_[i];
        }
        done += n;
    }
    const double us = std::chrono::duration<double, std::micro>(clock::now() - t0).count();
    const uint64_t k = callbacks_.fetch_add(1, std::memory_order_relaxed);
    if (k < durationsUs_.size()) {
        durationsUs_[k] = static_cast<float>(us);
        cpuUs_[k] = static_cast<float>(threadCpuUs() - c0);
    }
    if (us > 1e6 * frames / cfg_.sampleRate) misses_.fetch_add(1, std::memory_order_relaxed);
    lastCallbackNs_.store(std::chrono::duration_cast<std::chrono::nanoseconds>(clock::now().time_since_epoch()).count(),
                          std::memory_order_relaxed);
    if (frames < minFrames_.load(std::memory_order_relaxed)) minFrames_.store(frames, std::memory_order_relaxed);
    if (frames > maxFrames_.load(std::memory_order_relaxed)) maxFrames_.store(frames, std::memory_order_relaxed);
}

void AudioOutput::nullLoop() {
    using clock = std::chrono::steady_clock;
#if defined(__linux__)
    if (cfg_.realtimePriority) {
        sched_param sp{};
        sp.sched_priority = 80;
        rtApplied_.store(pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp) == 0);
    }
#endif
    const auto period = std::chrono::duration<double>(cfg_.framesPerBuffer / cfg_.sampleRate);
    std::vector<float> out(static_cast<size_t>(cfg_.framesPerBuffer) * 2);
    auto next = clock::now();
    while (nullRun_.load(std::memory_order_acquire)) {
        if (faultError_.load(std::memory_order_acquire)) { // 시험용: 장치 오류로 스트림이 끝남
            finished_.store(true);
            break;
        }
        if (faultStall_.load(std::memory_order_acquire)) { // 시험용: 콜백이 멈춤(스레드는 살아 있음)
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
            next = clock::now();
            continue;
        }
        render(out.data(), cfg_.framesPerBuffer, 0);
        next += std::chrono::duration_cast<clock::duration>(period);
        const auto now = clock::now();
        if (now > next) {
            // 가상 장치 기준 시각을 넘김 = 실제 장치였다면 underrun
            underflows_.fetch_add(1, std::memory_order_relaxed);
            next = now;
        } else {
            std::this_thread::sleep_until(next);
        }
    }
}

DeviceStats AudioOutput::stats(bool percentiles) const {
    DeviceStats s;
    s.backend = cfg_.null ? "null" : "portaudio";
    s.deviceName = deviceName_;
    s.hostApi = hostApi_;
    s.requestedSampleRate = cfg_.sampleRate;
    s.actualSampleRate = actualSampleRate_;
    s.requestedFrames = cfg_.framesPerBuffer;
    s.minCallbackFrames = minFrames_.load() == (1 << 30) ? 0 : minFrames_.load();
    s.maxCallbackFrames = maxFrames_.load();
    s.reportedOutputLatency = outputLatency_;
    s.callbacks = callbacks_.load();
    s.underflowFlags = underflows_.load();
    s.deadlineMisses = misses_.load();
    s.budgetUs = 1e6 * cfg_.framesPerBuffer / cfg_.sampleRate;
    s.lastError = lastError_;
    s.realtimePriorityApplied = rtApplied_.load();
    const size_t n = std::min<size_t>(s.callbacks, durationsUs_.size());
    if (n > 0 && percentiles) {
        std::vector<float> d(durationsUs_.begin(), durationsUs_.begin() + n);
        double sum = 0;
        for (float x : d) sum += x;
        s.meanCallbackUs = sum / n;
        std::sort(d.begin(), d.end());
        s.maxCallbackUs = d.back();
        s.p50CallbackUs = d[static_cast<size_t>(0.50 * (n - 1))];
        s.p95CallbackUs = d[static_cast<size_t>(0.95 * (n - 1))];
        s.p99CallbackUs = d[static_cast<size_t>(0.99 * (n - 1))];
    }
    s.running = cfg_.null ? (nullRun_.load() && !finished_.load()) : false;
    s.finished = finished_.load();
    if (s.finished && s.lastError.empty())
        s.lastError = cfg_.null ? "모의 장치 오류(시험 주입)" : "장치 스트림이 스스로 끝났습니다(장치 분리 또는 오류)";
    s.faultsInjected = faults_.load();
    if (const int64_t ns = lastCallbackNs_.load(); ns > 0) {
        const int64_t now = std::chrono::duration_cast<std::chrono::nanoseconds>(
                                std::chrono::steady_clock::now().time_since_epoch()).count();
        s.lastCallbackAgeMs = (now - ns) / 1e6;
    }
#if SONARIA_WITH_PORTAUDIO
    if (!cfg_.null && stream_) {
        auto* st = static_cast<PaStream*>(stream_);
        s.streamActive = Pa_IsStreamActive(st) == 1;
        s.running = s.streamActive;
        s.cpuLoad = Pa_GetStreamCpuLoad(st);
    }
#endif
    if (cfg_.null) s.streamActive = s.running;
    return s;
}

void AudioOutput::injectFault(const std::string& kind, int us, int count) {
    if (!open_ || !cfg_.null) throw std::runtime_error("고장 주입은 열린 null 장치에서만 쓸 수 있습니다");
    if (kind == "stall") faultStall_.store(1);
    else if (kind == "error") faultError_.store(true);
    else if (kind == "slow") {
        if (us <= 0 || count <= 0) throw std::invalid_argument("slow 주입에는 양수 us와 count가 필요합니다");
        faultSlowUs_.store(us);
        faultSlowCount_.store(count);
    } else if (kind == "clear") {
        faultStall_.store(0);
        faultSlowCount_.store(0);
        faultError_.store(false);
        return;
    } else throw std::invalid_argument("알 수 없는 고장 종류: " + kind);
    faults_.fetch_add(1);
}

std::vector<float> AudioOutput::cpuDurations() const {
    const size_t n = std::min<size_t>(callbacks_.load(), cpuUs_.size());
    return std::vector<float>(cpuUs_.begin(), cpuUs_.begin() + n);
}

std::vector<float> AudioOutput::durations() const {
    const size_t n = std::min<size_t>(callbacks_.load(), durationsUs_.size());
    return std::vector<float>(durationsUs_.begin(), durationsUs_.begin() + n);
}

// ------------------------------------------------------------------ WAV
namespace {
void put16(std::ofstream& f, uint16_t v) { f.write(reinterpret_cast<const char*>(&v), 2); }
void put32(std::ofstream& f, uint32_t v) { f.write(reinterpret_cast<const char*>(&v), 4); }
} // namespace

void writeWav(const std::string& path, const std::vector<float>& x, int channels, int sampleRate, const std::string& format) {
    int bits = 0;
    uint16_t tag = 1;
    if (format == "float32") { bits = 32; tag = 3; }
    else if (format == "pcm16") bits = 16;
    else if (format == "pcm24") bits = 24;
    else throw std::invalid_argument("지원하지 않는 WAV 형식: " + format + " (float32/pcm16/pcm24)");
    if (channels < 1 || x.size() % channels) throw std::invalid_argument("채널 수와 샘플 수가 맞지 않습니다");
    const uint64_t frames = x.size() / channels;
    const uint64_t dataBytes = frames * channels * (bits / 8);
    if (dataBytes > 0xFFFFFFF0ull) throw std::invalid_argument("RIFF 4GB 한도 초과(RF64는 후속 단계)");
    std::ofstream f(std::filesystem::path(reinterpret_cast<const char8_t*>(path.c_str())), std::ios::binary | std::ios::trunc);
    if (!f) throw std::runtime_error("WAV 파일을 열 수 없습니다: " + path);
    const uint32_t fmtSize = (tag == 3) ? 18 : 16;
    const uint32_t factSize = (tag == 3) ? 12 : 0;
    f.write("RIFF", 4);
    put32(f, static_cast<uint32_t>(4 + (8 + fmtSize) + factSize + 8 + dataBytes));
    f.write("WAVE", 4);
    f.write("fmt ", 4);
    put32(f, fmtSize);
    put16(f, tag);
    put16(f, static_cast<uint16_t>(channels));
    put32(f, static_cast<uint32_t>(sampleRate));
    put32(f, static_cast<uint32_t>(sampleRate * channels * (bits / 8)));
    put16(f, static_cast<uint16_t>(channels * (bits / 8)));
    put16(f, static_cast<uint16_t>(bits));
    if (tag == 3) {
        put16(f, 0);
        f.write("fact", 4);
        put32(f, 4);
        put32(f, static_cast<uint32_t>(frames));
    }
    f.write("data", 4);
    put32(f, static_cast<uint32_t>(dataBytes));
    if (tag == 3) {
        f.write(reinterpret_cast<const char*>(x.data()), static_cast<std::streamsize>(x.size() * 4));
    } else {
        // 디더 없음(STEP 0). 범위 밖은 포화.
        std::vector<char> buf(static_cast<size_t>(dataBytes));
        const double scale = (bits == 16) ? 32767.0 : 8388607.0;
        size_t o = 0;
        for (float v : x) {
            double c = std::max(-1.0, std::min(1.0, static_cast<double>(std::isfinite(v) ? v : 0.0f)));
            int32_t q = static_cast<int32_t>(std::lround(c * scale));
            buf[o++] = static_cast<char>(q & 0xFF);
            buf[o++] = static_cast<char>((q >> 8) & 0xFF);
            if (bits == 24) buf[o++] = static_cast<char>((q >> 16) & 0xFF);
        }
        f.write(buf.data(), static_cast<std::streamsize>(buf.size()));
    }
    if (!f) throw std::runtime_error("WAV 쓰기 실패: " + path);
}

} // namespace sonaria
