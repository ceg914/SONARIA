// 백엔드 구현: FluidSynth(SF2/SF3), sfizz(SFZ), liquidsfz(SFZ, Linux), testpulse(타이밍 시험),
// click(메트로놈·카운트인), audio(오디오 클립 트랙: 백엔드 출력은 무음, 엔진이 클립을 섞음).
#include "synth.hpp"
#include "backend.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <chrono>
#include <limits>
#include <stdexcept>
#include <thread>

#if SONARIA_WITH_FLUIDSYNTH
#include <fluidsynth.h>
#include <fstream>
#include "sf_subset.hpp"
#endif
#if SONARIA_WITH_SFIZZ
#include "backend_sfizz.hpp"
#endif
#if SONARIA_WITH_LIQUIDSFZ
#include <liquidsfz.hh>
#endif

namespace sonaria {


namespace {

// ---------------------------------------------------------------- testpulse
// note on마다 1샘플 임펄스(진폭 = velocity/127)를 쓴다. 음원 attack 없이 스케줄 오차만 본다.
// 지연 시뮬레이션: path에 "latency=480;per_key=2;per_vel=1"을 주면 임펄스가
// latency + per_key*(key-60) + per_vel*(127-velocity) 샘플 늦게 나온다(실제 악기의 발음 지연 흉내).
class TestPulseBackend final : public InstrumentBackend {
public:
    explicit TestPulseBackend(const std::string& spec) {
        size_t pos = 0;
        while (pos < spec.size()) {
            size_t end = spec.find(';', pos);
            if (end == std::string::npos) end = spec.size();
            const std::string kv = spec.substr(pos, end - pos);
            const size_t eq = kv.find('=');
            if (eq != std::string::npos) {
                const std::string k = kv.substr(0, eq);
                const int v = std::stoi(kv.substr(eq + 1));
                if (k == "latency") base_ = v;
                else if (k == "per_key") perKey_ = v;
                else if (k == "per_vel") perVel_ = v;
                // STEP 2 시험용 고장 주입: 처리 지연(마감 초과 정책), NaN 출력(렌더 검사)
                else if (k == "render_delay_us") delayUs_ = v;
                else if (k == "delay_every") delayEvery_ = std::max(1, v);
                else if (k == "delay_count") delayCount_ = v;
                else if (k == "delay_start") delayStart_ = v;
                else if (k == "nan_after") nanAfter_ = v;
                else throw std::invalid_argument("testpulse 설정 키를 알 수 없습니다: " + k);
            }
            pos = end + 1;
        }
        if (base_ < 0) throw std::invalid_argument("testpulse latency는 0 이상이어야 합니다");
        queue_.resize(4096);
    }
    void prepare(double, int) override {}
    BackendInfo info() const override {
        BackendInfo i;
        i.engine = "testpulse";
        i.engineVersion = "step0.5";
        i.sampleAccurateEvents = true;
        i.latencySamples = base_;
        i.features = {{"note_on", "yes"}, {"velocity", "yes"}, {"cc", "no"}, {"pitch_bend", "no"},
                      {"simulated_latency", std::to_string(base_) + "+" + std::to_string(perKey_) + "*(key-60)+" +
                                                std::to_string(perVel_) + "*(127-vel)"}};
        finalizeBackendInfo(i);
        return i;
    }
    int latencyOf(int key, int vel) const { return std::max(0, base_ + perKey_ * (key - 60) + perVel_ * (127 - vel)); }
    int activeVoices() const override { return held_; }
    void process(const BlockEvent* ev, int n, float* const* out, int frames) override {
        std::memset(out[0], 0, sizeof(float) * frames);
        std::memset(out[1], 0, sizeof(float) * frames);
        if (delayUs_ > 0) {
            const long long call = calls_++;
            if (call >= delayStart_ && (call - delayStart_) % delayEvery_ == 0 && delaysDone_ < delayCount_) {
                ++delaysDone_;
                std::this_thread::sleep_for(std::chrono::microseconds(delayUs_)); // 할당 없음
            }
        }
        if (nanAfter_ >= 0) {
            for (int i = 0; i < frames; ++i, ++rendered_)
                if (rendered_ >= nanAfter_) out[0][i] = out[1][i] = std::numeric_limits<float>::quiet_NaN();
        }
        // 이전 블록에서 넘어온 임펄스
        int w = 0;
        for (int i = 0; i < count_; ++i) {
            Pulse p = queue_[i];
            if (p.remaining < frames) {
                out[0][p.remaining] += p.amp;
                out[1][p.remaining] += p.amp;
            } else {
                p.remaining -= frames;
                queue_[w++] = p;
            }
        }
        count_ = w;
        for (int i = 0; i < n; ++i) {
            const auto& e = ev[i];
            if (e.type == EventType::NoteOn) {
                const float a = static_cast<float>(e.data2) / 127.0f;
                const int at = e.offset + latencyOf(e.data1, e.data2);
                if (at < frames) {
                    out[0][at] += a;
                    out[1][at] += a;
                } else if (count_ < static_cast<int>(queue_.size())) {
                    queue_[count_++] = Pulse{at - frames, a};
                }
                ++held_;
            } else if (e.type == EventType::NoteOff) {
                held_ = std::max(0, held_ - 1);
            }
        }
    }
    void allSoundOff() override {
        held_ = 0;
        count_ = 0;
    }

private:
    struct Pulse {
        int remaining;
        float amp;
    };
    int base_ = 0, perKey_ = 0, perVel_ = 0;
    int delayUs_ = 0, delayEvery_ = 1, delayCount_ = 0, delayStart_ = 0, delaysDone_ = 0;
    long long calls_ = 0;
    long long nanAfter_ = -1, rendered_ = 0;
    int held_ = 0;
    std::vector<Pulse> queue_;
    int count_ = 0;
};

// ---------------------------------------------------------------- click(메트로놈·카운트인)
// note on마다 짧은 감쇠 코사인(30 ms)을 낸다. 첫 샘플이 최대값이라 시작 위치를 샘플 단위로 확인할 수 있다.
// key 1 = 강박(1,760 Hz), 그 밖 = 약박(1,320 Hz). 진폭 = velocity/127 × 0.5.
class ClickBackend final : public InstrumentBackend {
public:
    void prepare(double sampleRate, int) override {
        sr_ = sampleRate;
        len_ = std::max(1, static_cast<int>(0.03 * sampleRate));
    }
    BackendInfo info() const override {
        BackendInfo i;
        i.engine = "click";
        i.engineVersion = "step2";
        i.sampleAccurateEvents = true;
        i.features = {{"note_on", "yes"}, {"accent_key", "1"}};
        finalizeBackendInfo(i);
        return i;
    }
    int activeVoices() const override { return pos_ < len_ ? 1 : 0; }
    void process(const BlockEvent* ev, int n, float* const* out, int frames) override {
        std::memset(out[0], 0, sizeof(float) * frames);
        std::memset(out[1], 0, sizeof(float) * frames);
        int cursor = 0;
        for (int i = 0; i <= n; ++i) {
            const int until = i < n ? std::min(frames, std::max(cursor, ev[i].offset)) : frames;
            render(out, cursor, until);
            cursor = until;
            if (i < n && ev[i].type == EventType::NoteOn) {
                pos_ = 0;
                amp_ = 0.5f * static_cast<float>(ev[i].data2) / 127.0f;
                w_ = 2.0 * 3.14159265358979323846 * (ev[i].data1 == 1 ? 1760.0 : 1320.0) / sr_;
            }
        }
    }
    void allSoundOff() override { pos_ = len_; }

private:
    void render(float* const* out, int from, int to) {
        for (int i = from; i < to && pos_ < len_; ++i, ++pos_) {
            const double env = 1.0 - static_cast<double>(pos_) / len_;
            const float v = static_cast<float>(amp_ * env * env * std::cos(w_ * pos_));
            out[0][i] += v;
            out[1][i] += v;
        }
    }
    double sr_ = 48000.0, w_ = 0.0;
    int len_ = 1440, pos_ = 1 << 30;
    float amp_ = 0.0f;
};

// ---------------------------------------------------------------- audio(오디오 클립 트랙)
class SilentBackend final : public InstrumentBackend {
public:
    void prepare(double, int) override {}
    BackendInfo info() const override {
        BackendInfo i;
        i.engine = "audio";
        i.engineVersion = "step2";
        i.sampleAccurateEvents = true;
        i.features = {{"audio_regions", "yes"}};
        finalizeBackendInfo(i);
        return i;
    }
    int activeVoices() const override { return 0; }
    void process(const BlockEvent*, int, float* const* out, int frames) override {
        std::memset(out[0], 0, sizeof(float) * frames);
        std::memset(out[1], 0, sizeof(float) * frames);
    }
    void allSoundOff() override {}
};

#if SONARIA_WITH_FLUIDSYNTH
// ---------------------------------------------------------------- FluidSynth
// 프리셋 하나만 남긴 가상 사운드폰트를 읽는 콜백. 여는 콜백은 파일명만 받으므로 읽는 동안만 스레드 변수로 넘긴다.
// 신스는 sfload 안에서만 파일을 연다(dynamic-sample-loading 0).
thread_local const SfSubset* tlSubset = nullptr;

struct SubsetFile {
    std::ifstream f;
    const SfSubset* s;
    int64_t pos = 0;
};

void* subsetOpen(const char*) {
    if (!tlSubset) return nullptr;
    auto h = std::make_unique<SubsetFile>();
    h->s = tlSubset;
    h->f.open(std::filesystem::u8path(tlSubset->path), std::ios::binary);
    return h->f ? h.release() : nullptr;
}

int subsetRead(void* buf, fluid_long_long_t count, void* handle) {
    auto& h = *static_cast<SubsetFile*>(handle);
    char* out = static_cast<char*>(buf);
    if (count < 0 || h.pos + count > h.s->size()) return FLUID_FAILED;
    const int64_t start = h.pos;
    const int64_t head = std::clamp<int64_t>(h.s->tailPos - start, 0, count);
    if (head > 0) {
        h.f.clear();
        h.f.seekg(start);
        if (!h.f.read(out, head)) return FLUID_FAILED;
        // RIFF 크기(4~7바이트)는 바뀐 길이에 맞춘다
        const uint32_t n = static_cast<uint32_t>(h.s->size() - 8);
        for (int64_t i = std::max<int64_t>(4, start); i < std::min<int64_t>(8, start + head); ++i)
            out[i - start] = static_cast<char>((n >> (8 * (i - 4))) & 0xff);
    }
    if (count > head) std::memcpy(out + head, h.s->tail.data() + (start + head - h.s->tailPos), static_cast<size_t>(count - head));
    h.pos += count;
    return FLUID_OK;
}

int subsetSeek(void* handle, fluid_long_long_t offset, int origin) {
    auto& h = *static_cast<SubsetFile*>(handle);
    const int64_t to = offset + (origin == SEEK_CUR ? h.pos : origin == SEEK_END ? h.s->size() : 0);
    if (to < 0 || to > h.s->size()) return FLUID_FAILED;
    h.pos = to;
    return FLUID_OK;
}

fluid_long_long_t subsetTell(void* handle) { return static_cast<SubsetFile*>(handle)->pos; }

int subsetClose(void* handle) {
    delete static_cast<SubsetFile*>(handle);
    return FLUID_OK;
}

class FluidSynthBackend final : public InstrumentBackend {
public:
    explicit FluidSynthBackend(const BackendConfig& cfg) : cfg_(cfg) {}
    ~FluidSynthBackend() override {
        if (synth_) delete_fluid_synth(synth_);
        if (settings_) delete_fluid_settings(settings_);
    }

    void prepare(double sampleRate, int /*maxBlock*/) override {
        requireFile(cfg_.path);
        settings_ = new_fluid_settings();
        if (!settings_) throw std::runtime_error("FluidSynth 설정 생성 실패");
        fluid_settings_setnum(settings_, "synth.sample-rate", sampleRate);
        fluid_settings_setint(settings_, "synth.polyphony", cfg_.polyphony);
        fluid_settings_setint(settings_, "synth.reverb.active", 0); // 공간계 FX는 엔진 버스에서 처리
        fluid_settings_setint(settings_, "synth.chorus.active", 0);
        fluid_settings_setint(settings_, "synth.threadsafe-api", 0); // 로드 후 오디오 스레드만 접근
        fluid_settings_setint(settings_, "synth.dynamic-sample-loading", 0);
        fluid_settings_setnum(settings_, "synth.gain", 0.5);
        synth_ = new_fluid_synth(settings_);
        if (!synth_) throw std::runtime_error("FluidSynth 신스 생성 실패");
        SfSubset subset = makeSfSubset(cfg_.path, cfg_.bank, cfg_.program);
        presets_ = std::move(subset.presets);
        if (subset.tail.empty() && subset.unsafe) throw std::runtime_error("손상된 SoundFont: " + cfg_.path);
        if (!subset.tail.empty()) {
            fluid_sfloader_t* loader = new_fluid_defsfloader(settings_);
            if (!loader || fluid_sfloader_set_callbacks(loader, subsetOpen, subsetRead, subsetSeek, subsetTell, subsetClose) != FLUID_OK)
                throw std::runtime_error("FluidSynth 로더 생성 실패");
            fluid_synth_add_sfloader(synth_, loader);
        }
        tlSubset = &subset;
        // 가상 파일을 읽지 못하면 기본 로더가 원본을 읽는다. 채널의 기본 프리셋은 가상 파일에 없으므로 고르지 않는다
        sfontId_ = fluid_synth_sfload(synth_, cfg_.path.c_str(), subset.tail.empty() ? 1 : 0);
        tlSubset = nullptr;
        if (sfontId_ == FLUID_FAILED) throw std::runtime_error("SoundFont 로드 실패: " + cfg_.path);
        // 트랙 하나는 악기 하나다. 어느 채널로 오든 같은 악기로 울린다
        for (int ch = 0; ch < fluid_synth_count_midi_channels(synth_); ++ch)
            if (fluid_synth_program_select(synth_, ch, sfontId_, cfg_.bank, cfg_.program) != FLUID_OK)
                throw std::invalid_argument("뱅크/프로그램이 SoundFont에 없습니다: bank=" + std::to_string(cfg_.bank) +
                                            " program=" + std::to_string(cfg_.program));
        // 피치 벤드 범위: 기본 2반음(데이터 모델 단위는 -8192..8191)
        fluid_synth_pitch_wheel_sens(synth_, 0, 2);
    }

    BackendInfo info() const override {
        BackendInfo i;
        i.engine = "fluidsynth";
        i.engineVersion = fluid_version_str();
        i.sourcePath = cfg_.path;
        i.sampleAccurateEvents = false; // 이벤트 위치에서 렌더를 분할한다. 내부 블록 정렬은 시험으로 확인
        i.features = {{"note_on_off", "yes"}, {"velocity", "yes"}, {"cc", "yes"},
                      {"pitch_bend", "yes(기본 ±2반음)"}, {"sustain_cc64", "yes"},
                      {"key_range", "unknown(공개 API에서 zone 조회 불가)"},
                      {"velocity_layers", "unknown"}};
        i.presets = presets_;
        finalizeBackendInfo(i);
        return i;
    }

    int activeVoices() const override { return synth_ ? fluid_synth_get_active_voice_count(synth_) : 0; }

    void process(const BlockEvent* ev, int n, float* const* out, int frames) override {
        int cursor = 0;
        for (int i = 0; i < n; ++i) {
            const auto& e = ev[i];
            if (e.offset > cursor) {
                fluid_synth_write_float(synth_, e.offset - cursor, out[0], cursor, 1, out[1], cursor, 1);
                cursor = e.offset;
            }
            apply(e);
        }
        if (frames > cursor) fluid_synth_write_float(synth_, frames - cursor, out[0], cursor, 1, out[1], cursor, 1);
    }

    void allSoundOff() override {
        fluid_synth_all_sounds_off(synth_, -1);
        fluid_synth_cc(synth_, 0, 64, 0);
    }

private:
    void apply(const BlockEvent& e) {
        switch (e.type) {
        case EventType::NoteOn: fluid_synth_noteon(synth_, e.channel, e.data1, e.data2); break;
        case EventType::NoteOff: fluid_synth_noteoff(synth_, e.channel, e.data1); break;
        case EventType::Controller: fluid_synth_cc(synth_, e.channel, e.data1, e.data2); break;
        case EventType::PitchBend: fluid_synth_pitch_bend(synth_, e.channel, e.bend + 8192); break;
        }
    }
    BackendConfig cfg_;
    fluid_settings_t* settings_ = nullptr;
    fluid_synth_t* synth_ = nullptr;
    int sfontId_ = -1;
    std::vector<std::pair<int, std::string>> presets_;
};
#endif


#if SONARIA_WITH_LIQUIDSFZ
// ---------------------------------------------------------------- liquidsfz
class LiquidSfzBackend final : public InstrumentBackend {
public:
    explicit LiquidSfzBackend(const BackendConfig& cfg) : cfg_(cfg) {}
    void prepare(double sampleRate, int) override {
        requireFile(cfg_.path);
        synth_.set_log_level(LiquidSFZ::Log::WARNING);
        // 로드 중 경고를 모은 뒤, 오디오 스레드에서 할당하지 않도록 빈 로그 함수로 바꾼다.
        synth_.set_log_function([this](LiquidSFZ::Log, const char* msg) { loadLog_.emplace_back(msg ? msg : ""); });
        synth_.set_sample_rate(static_cast<unsigned>(std::lround(sampleRate)));
        synth_.set_max_voices(static_cast<unsigned>(cfg_.polyphony));
        synth_.set_live_mode(!cfg_.offline);
        const bool ok = synth_.load(cfg_.path);
        synth_.set_log_function([](LiquidSFZ::Log, const char*) {});
        if (!ok) throw std::runtime_error("liquidsfz SFZ 로드 실패: " + cfg_.path);
        for (const auto& m : loadLog_) {
            const auto a = m.find("unsupported opcode '");
            if (a == std::string::npos) continue;
            const auto b = m.find('\'', a + 20);
            if (b != std::string::npos) {
                std::string op = m.substr(a + 20, b - a - 20);
                if (std::find(unknown_.begin(), unknown_.end(), op) == unknown_.end()) unknown_.push_back(op);
            }
        }
    }
    BackendInfo info() const override {
        BackendInfo i;
        i.engine = "liquidsfz";
        i.engineVersion = SONARIA_LIQUIDSFZ_VERSION;
        i.sourcePath = cfg_.path;
        i.sampleAccurateEvents = true;
        i.features = {{"note_on_off", "yes"}, {"velocity", "yes"}, {"cc", "yes"}, {"pitch_bend", "yes"},
                      {"load_warnings", std::to_string(loadLog_.size())}};
        i.unknownOpcodes = unknown_;
        for (const auto& k : synth_.list_keys())
            i.keyLabels.emplace_back(k.key(), (k.is_switch() ? "[switch] " : "") + k.label());
        finalizeBackendInfo(i);
        return i;
    }
    int activeVoices() const override { return static_cast<int>(synth_.active_voice_count()); }
    void process(const BlockEvent* ev, int n, float* const* out, int frames) override {
        for (int i = 0; i < n; ++i) {
            const auto& e = ev[i];
            const unsigned t = static_cast<unsigned>(e.offset);
            switch (e.type) {
            case EventType::NoteOn: synth_.add_event_note_on(t, e.channel, e.data1, e.data2); break;
            case EventType::NoteOff: synth_.add_event_note_off(t, e.channel, e.data1); break;
            case EventType::Controller: synth_.add_event_cc(t, e.channel, e.data1, e.data2); break;
            case EventType::PitchBend: synth_.add_event_pitch_bend(t, e.channel, e.bend + 8192); break;
            }
        }
        float* buffers[2] = {out[0], out[1]};
        synth_.process(buffers, static_cast<unsigned>(frames));
    }
    void allSoundOff() override {
        synth_.all_sound_off();
        synth_.add_event_cc(0, 0, 64, 0);
    }

private:
    BackendConfig cfg_;
    mutable LiquidSFZ::Synth synth_;
    std::vector<std::string> loadLog_;
    std::vector<std::string> unknown_;
};
#endif

} // namespace

std::vector<std::string> availableBackends() {
    std::vector<std::string> v{"testpulse", "click", "audio", "synth"};
#if SONARIA_WITH_FLUIDSYNTH
    v.push_back("fluidsynth");
#endif
#if SONARIA_WITH_SFIZZ
    v.push_back("sfizz");
#endif
#if SONARIA_WITH_LIQUIDSFZ
    v.push_back("liquidsfz");
#endif
    return v;
}

std::unique_ptr<InstrumentBackend> createBackend(const BackendConfig& cfg, double sampleRate, int maxBlock) {
    std::unique_ptr<InstrumentBackend> b;
    if (cfg.kind == "testpulse") b = std::make_unique<TestPulseBackend>(cfg.path);
    else if (cfg.kind == "click") b = std::make_unique<ClickBackend>();
    else if (cfg.kind == "synth") b = createSynthBackend(cfg);
    else if (cfg.kind == "audio" || cfg.kind == "bus") b = std::make_unique<SilentBackend>();
#if SONARIA_WITH_FLUIDSYNTH
    else if (cfg.kind == "fluidsynth") b = std::make_unique<FluidSynthBackend>(cfg);
#endif
#if SONARIA_WITH_SFIZZ
    else if (cfg.kind == "sfizz") b = createSfizzBackend(cfg);
#endif
#if SONARIA_WITH_LIQUIDSFZ
    else if (cfg.kind == "liquidsfz") b = std::make_unique<LiquidSfzBackend>(cfg);
#endif
    else throw std::invalid_argument("지원하지 않거나 빌드에 포함되지 않은 백엔드: " + cfg.kind);
    b->prepare(sampleRate, maxBlock);
    return b;
}

} // namespace sonaria
