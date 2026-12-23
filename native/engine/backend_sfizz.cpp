// sfizz(SFZ) 백엔드. sfizz 1.2.3은 C++20에서 컴파일되지 않으므로 이 파일만 별도 C++17 대상으로 빌드한다.
#include "backend_sfizz.hpp"

#include <sfizz.hpp>

#include <stdexcept>
#include <string>

static_assert(
#if defined(_MSVC_LANG)
    _MSVC_LANG == 201703L,
#else
    __cplusplus == 201703L,
#endif
    "sfizz 백엔드는 C++17로 격리해 빌드해야 합니다");

namespace sonaria {

namespace {
// ---------------------------------------------------------------- sfizz
class SfizzBackend final : public InstrumentBackend {
public:
    explicit SfizzBackend(const BackendConfig& cfg) : cfg_(cfg) {}
    void prepare(double sampleRate, int maxBlock) override {
        requireFile(cfg_.path);
        synth_.setSampleRate(static_cast<float>(sampleRate));
        synth_.setSamplesPerBlock(maxBlock);
        synth_.setNumVoices(cfg_.polyphony);
        if (cfg_.offline) {
            synth_.enableFreeWheeling();
            if (!cfg_.highQualityOffline) { // 표준 모드: 오프라인도 실시간과 같은 품질
                synth_.setSampleQuality(sfz::Sfizz::ProcessFreewheeling, synth_.getSampleQuality(sfz::Sfizz::ProcessLive));
                synth_.setOscillatorQuality(sfz::Sfizz::ProcessFreewheeling,
                                            synth_.getOscillatorQuality(sfz::Sfizz::ProcessLive));
            }
        }
        takeSfizzFailures(); // 이 스레드가 앞서 로드하며 남긴 것을 비운다
        const bool loaded = synth_.loadSfzFile(cfg_.path);
        failures_ = takeSfizzFailures();
        if (!loaded) throw std::runtime_error("sfizz SFZ 로드 실패: " + cfg_.path);
        if (synth_.getNumRegions() == 0) throw std::runtime_error("sfizz: 재생 가능한 region이 없습니다: " + cfg_.path);
    }
    BackendInfo info() const override {
        BackendInfo i;
        i.engine = "sfizz";
        i.engineVersion = SONARIA_SFIZZ_VERSION;
        i.sourcePath = cfg_.path;
        i.sampleAccurateEvents = true;
        i.features = {{"note_on_off", "yes"}, {"velocity", "yes"}, {"cc", "yes"}, {"pitch_bend", "yes"},
                      {"regions", std::to_string(synth_.getNumRegions())},
                      {"groups", std::to_string(synth_.getNumGroups())},
                      {"preloaded_samples", std::to_string(synth_.getNumPreloadedSamples())},
                      {"offline_quality", cfg_.offline ? (cfg_.highQualityOffline ? "high" : "standard") : "live"},
                      {"sample_quality", std::to_string(const_cast<sfz::Sfizz&>(synth_).getSampleQuality(
                                             cfg_.offline ? sfz::Sfizz::ProcessFreewheeling : sfz::Sfizz::ProcessLive))}};
        i.unknownOpcodes = synth_.getUnknownOpcodes();
        for (const auto& kl : synth_.getKeyLabels()) i.keyLabels.emplace_back(kl.first, kl.second);
        finalizeBackendInfo(i);
        return i;
    }
    int activeVoices() const override { return synth_.getNumActiveVoices(); }
    SampleFailures sampleFailures() const override { return failures_; }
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
        if (cfg_.offline) { // 실시간 경로는 건드리지 않는다
            const SampleFailures f = takeSfizzFailures();
            failures_.unread += f.unread;
            if (f.unread > 0 && failures_.unread == f.unread) failures_.file = f.file; // 처음 못 읽은 파일
        }
    }
    void allSoundOff() override {
        synth_.allSoundOff();
        synth_.cc(0, 64, 0);
    }

private:
    BackendConfig cfg_;
    SampleFailures failures_;
    mutable sfz::Sfizz synth_;
};
} // namespace

std::unique_ptr<InstrumentBackend> createSfizzBackend(const BackendConfig& cfg) { return std::make_unique<SfizzBackend>(cfg); }

} // namespace sonaria
