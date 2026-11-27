// STEP 0 백엔드 구현: FluidSynth(SF2/SF3), sfizz(SFZ), liquidsfz(SFZ), testpulse(타이밍 시험).
#include "backend.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <stdexcept>

#if FC_WITH_FLUIDSYNTH
#include <fluidsynth.h>
#endif
#if FC_WITH_SFIZZ
#include <sfizz.hpp>
#endif
#if FC_WITH_LIQUIDSFZ
#include <liquidsfz.hh>
#endif

namespace fc {

namespace {

void requireFile(const std::string& path) {
    std::error_code ec;
    if (path.empty() || !std::filesystem::is_regular_file(std::filesystem::path(reinterpret_cast<const char8_t*>(path.c_str())), ec))
        throw std::invalid_argument("음원 파일을 찾을 수 없습니다: " + path);
}

// ---------------------------------------------------------------- testpulse
// note_on 위치에 1샘플 임펄스(진폭 = velocity/127)를 쓴다. 음원 attack 없이 스케줄 오차만 본다.
class TestPulseBackend final : public InstrumentBackend {
public:
    void prepare(double, int) override {}
    BackendInfo info() const override {
        BackendInfo i;
        i.engine = "testpulse";
        i.engineVersion = "step0";
        i.sampleAccurateEvents = true;
        i.features = {{"note_on", "yes"}, {"velocity", "yes"}, {"cc", "no"}, {"pitch_bend", "no"}};
        return i;
    }
    int activeVoices() const override { return held_; }
    void process(const BlockEvent* ev, int n, float* const* out, int frames) override {
        std::memset(out[0], 0, sizeof(float) * frames);
        std::memset(out[1], 0, sizeof(float) * frames);
        for (int i = 0; i < n; ++i) {
            const auto& e = ev[i];
            if (e.type == EventType::NoteOn) {
                const float a = static_cast<float>(e.data2) / 127.0f;
                out[0][e.offset] += a;
                out[1][e.offset] += a;
                ++held_;
            } else if (e.type == EventType::NoteOff) {
                held_ = std::max(0, held_ - 1);
            }
        }
    }
    void allSoundOff() override { held_ = 0; }

private:
    int held_ = 0;
};

#if FC_WITH_FLUIDSYNTH
// ---------------------------------------------------------------- FluidSynth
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
        sfontId_ = fluid_synth_sfload(synth_, cfg_.path.c_str(), 1);
        if (sfontId_ == FLUID_FAILED) throw std::runtime_error("SoundFont 로드 실패: " + cfg_.path);
        if (fluid_synth_program_select(synth_, 0, sfontId_, cfg_.bank, cfg_.program) != FLUID_OK)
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
        if (synth_) {
            fluid_sfont_t* sf = fluid_synth_get_sfont_by_id(synth_, sfontId_);
            if (sf) {
                fluid_sfont_iteration_start(sf);
                while (fluid_preset_t* p = fluid_sfont_iteration_next(sf)) {
                    i.presets.emplace_back(fluid_preset_get_banknum(p) * 128 + fluid_preset_get_num(p),
                                           fluid_preset_get_name(p));
                }
            }
        }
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
};
#endif

#if FC_WITH_SFIZZ
// ---------------------------------------------------------------- sfizz
class SfizzBackend final : public InstrumentBackend {
public:
    explicit SfizzBackend(const BackendConfig& cfg) : cfg_(cfg) {}
    void prepare(double sampleRate, int maxBlock) override {
        requireFile(cfg_.path);
        synth_.setSampleRate(static_cast<float>(sampleRate));
        synth_.setSamplesPerBlock(maxBlock);
        synth_.setNumVoices(cfg_.polyphony);
        if (cfg_.offline) synth_.enableFreeWheeling();
        if (!synth_.loadSfzFile(cfg_.path)) throw std::runtime_error("sfizz SFZ 로드 실패: " + cfg_.path);
        if (synth_.getNumRegions() == 0) throw std::runtime_error("sfizz: 재생 가능한 region이 없습니다: " + cfg_.path);
    }
    BackendInfo info() const override {
        BackendInfo i;
        i.engine = "sfizz";
        i.engineVersion = FC_SFIZZ_VERSION;
        i.sourcePath = cfg_.path;
        i.sampleAccurateEvents = true;
        i.features = {{"note_on_off", "yes"}, {"velocity", "yes"}, {"cc", "yes"}, {"pitch_bend", "yes"},
                      {"regions", std::to_string(synth_.getNumRegions())},
                      {"groups", std::to_string(synth_.getNumGroups())},
                      {"preloaded_samples", std::to_string(synth_.getNumPreloadedSamples())}};
        i.unknownOpcodes = synth_.getUnknownOpcodes();
        for (const auto& kl : synth_.getKeyLabels()) i.keyLabels.emplace_back(kl.first, kl.second);
        return i;
    }
    int activeVoices() const override { return synth_.getNumActiveVoices(); }
    void process(const BlockEvent* ev, int n, float* const* out, int frames) override {
        for (int i = 0; i < n; ++i) {
            const auto& e = ev[i];
            switch (e.type) {
            case EventType::NoteOn: synth_.noteOn(e.offset, e.data1, e.data2); break;
            case EventType::NoteOff: synth_.noteOff(e.offset, e.data1, 0); break;
            case EventType::Controller: synth_.cc(e.offset, e.data1, e.data2); break;
            case EventType::PitchBend: synth_.pitchWheel(e.offset, e.bend); break;
            }
        }
        float* buffers[2] = {out[0], out[1]};
        synth_.renderBlock(buffers, static_cast<size_t>(frames), 1);
    }
    void allSoundOff() override {
        synth_.allSoundOff();
        synth_.cc(0, 64, 0);
    }

private:
    BackendConfig cfg_;
    mutable sfz::Sfizz synth_;
};
#endif

#if FC_WITH_LIQUIDSFZ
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
        i.engineVersion = FC_LIQUIDSFZ_VERSION;
        i.sourcePath = cfg_.path;
        i.sampleAccurateEvents = true;
        i.features = {{"note_on_off", "yes"}, {"velocity", "yes"}, {"cc", "yes"}, {"pitch_bend", "yes"},
                      {"load_warnings", std::to_string(loadLog_.size())}};
        i.unknownOpcodes = unknown_;
        for (const auto& k : synth_.list_keys())
            i.keyLabels.emplace_back(k.key(), (k.is_switch() ? "[switch] " : "") + k.label());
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
    std::vector<std::string> v{"testpulse"};
#if FC_WITH_FLUIDSYNTH
    v.push_back("fluidsynth");
#endif
#if FC_WITH_SFIZZ
    v.push_back("sfizz");
#endif
#if FC_WITH_LIQUIDSFZ
    v.push_back("liquidsfz");
#endif
    return v;
}

std::unique_ptr<InstrumentBackend> createBackend(const BackendConfig& cfg, double sampleRate, int maxBlock) {
    std::unique_ptr<InstrumentBackend> b;
    if (cfg.kind == "testpulse") b = std::make_unique<TestPulseBackend>();
#if FC_WITH_FLUIDSYNTH
    else if (cfg.kind == "fluidsynth") b = std::make_unique<FluidSynthBackend>(cfg);
#endif
#if FC_WITH_SFIZZ
    else if (cfg.kind == "sfizz") b = std::make_unique<SfizzBackend>(cfg);
#endif
#if FC_WITH_LIQUIDSFZ
    else if (cfg.kind == "liquidsfz") b = std::make_unique<LiquidSfzBackend>(cfg);
#endif
    else throw std::invalid_argument("지원하지 않거나 빌드에 포함되지 않은 백엔드: " + cfg.kind);
    b->prepare(sampleRate, maxBlock);
    return b;
}

} // namespace fc
