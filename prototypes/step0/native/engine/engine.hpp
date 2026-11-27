// STEP 0 엔진 PoC: 트랙/스케줄러/트랜스포트/믹서. 실시간 출력과 오프라인 렌더가 같은 process()를 쓴다.
#pragma once

#include "backend.hpp"
#include "spsc_queue.hpp"
#include "tempo_map.hpp"

#include <array>
#include <atomic>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

namespace fc {

constexpr int kMaxTracks = 64;

// tick 기준 입력 이벤트(제어 스레드). 엔진이 템포 맵으로 샘플 위치로 변환한다.
struct TickEvent {
    int64_t tick = 0;
    int track = 0;
    EventType type = EventType::NoteOn;
    uint8_t channel = 0;
    uint8_t data1 = 0;
    uint8_t data2 = 0;
    int32_t bend = 0;
};

struct SeqEvent {
    int64_t sample;
    uint64_t order; // 같은 샘플·같은 타입일 때 입력 순서 유지
    int track;
    BlockEvent ev;  // offset은 사용하지 않음
};

struct Timeline {
    std::vector<SeqEvent> events; // (sample, type, order) 정렬
    int64_t lastSample = 0;
    uint64_t generation = 0;
};

struct EngineStats {
    uint64_t blocks = 0;
    uint64_t framesProcessed = 0;
    uint64_t droppedEvents = 0;     // 블록 이벤트 버퍼 초과 또는 없는 트랙
    uint64_t nonFiniteSamples = 0;  // NaN/Inf (0으로 치환)
    uint64_t clippedSamples = 0;    // |x| > 1.0 (치환하지 않음)
    uint64_t retriggers = 0;        // 같은 음높이 겹침 재발음
    uint64_t releasesSent = 0;      // 정지/탐색/루프에서 보낸 note off
    float masterPeak = 0.0f;
};

struct TrackState {
    int id = -1;
    std::string name;
    BackendInfo info;
    float gainDb = 0.0f;
    float pan = 0.0f;
    bool mute = false;
    float peak = 0.0f;
    int activeVoices = 0;
};

class Engine {
public:
    Engine(double sampleRate = 48000.0, int maxBlock = 4096, int ppq = 960);
    ~Engine();

    double sampleRate() const { return sampleRate_; }
    int maxBlock() const { return maxBlock_; }

    // ---- 제어 스레드 API
    int addTrack(const std::string& name, const BackendConfig& cfg);
    void removeTrack(int id);
    std::vector<TrackState> tracks() const;
    void setTrackGainDb(int id, float db);
    void setTrackPan(int id, float pan); // -1..1
    void setTrackMute(int id, bool mute);
    void setMasterGainDb(float db);

    void setTempoMap(const std::vector<TempoPoint>& points);
    const TempoMap& tempoMap() const { return tempo_; }
    void setEvents(const std::vector<TickEvent>& events); // 검증 실패 시 기존 타임라인 유지

    void play();
    void stop();
    void seekTick(int64_t tick);
    void seekSample(int64_t sample);
    void setLoopTicks(int64_t startTick, int64_t endTick, bool enabled);
    void liveNote(int track, int key, int velocity, bool on); // 미리 듣기
    void panic();

    int64_t positionSamples() const { return posPublished_.load(std::memory_order_acquire); }
    bool isPlaying() const { return playingPublished_.load(std::memory_order_acquire); }
    EngineStats stats() const;
    void resetStats();

    // 캡처: 실시간/오프라인 출력 비교용. 오디오 스레드는 미리 할당된 버퍼에 복사만 한다.
    void enableCapture(int64_t maxFrames);
    std::vector<float> takeCapture(); // interleaved stereo, 캡처 중지

    // ---- 오디오 스레드(또는 오프라인 렌더 스레드)
    // outL/outR은 frames 길이. frames > maxBlock이면 내부에서 나눈다.
    void process(float* outL, float* outR, int frames) noexcept;

    // 오프라인 렌더: 장치가 열려 있지 않을 때만. interleaved stereo 반환.
    std::vector<float> renderOffline(int64_t frames, int block);

    // 장치 계층이 스트림 시작 직전/정지 직후에 호출한다(제어 잠금 아래에서 상태 전환).
    void attachDevice();
    void detachDevice();
    bool deviceActive() const { return deviceActive_.load(); }

private:
    struct Track {
        int id = -1;
        std::string name;
        std::unique_ptr<InstrumentBackend> backend;
        BackendInfo info;
        std::atomic<float> gainLin{1.0f};
        std::atomic<float> pan{0.0f};
        std::atomic<bool> mute{false};
        std::atomic<float> peak{0.0f};
        float curL = 1.0f, curR = 1.0f; // 오디오 스레드 전용 램프 상태
        std::vector<float> bufL, bufR;
        std::vector<BlockEvent> blockEvents;
        int numBlockEvents = 0;
        uint8_t keyCount[16][128] = {};
        bool needRelease = false;
    };
    struct TrackSet {
        std::array<Track*, kMaxTracks> slots{};
        uint64_t generation = 0;
    };
    enum class CmdType : uint8_t { Play, Stop, Seek, Loop, LiveNote, Panic };
    struct Command {
        CmdType type = CmdType::Play;
        int64_t a = 0, b = 0;
        int track = 0;
        int key = 0, vel = 0;
        bool flag = false;
    };

    void processChunk(float* outL, float* outR, int frames) noexcept;
    void drainCommands(int frames) noexcept;
    void adoptPending() noexcept;
    void pushEvent(Track& t, const BlockEvent& e) noexcept;
    void scheduleNote(Track& t, BlockEvent e) noexcept;
    void releaseAll(int offset) noexcept;
    void relocate(int64_t sample) noexcept;
    void publishTrackSet();   // 제어 스레드: 새 TrackSet 게시 후 오디오 스레드 수락까지 대기
    void publishTimeline(std::unique_ptr<Timeline> tl);
    void waitForAudioAck(uint64_t generation, bool isSet);
    void collectGarbage();
    void sendCommand(const Command& c);
    void ensureAlive() const;

    double sampleRate_;
    int maxBlock_;
    TempoMap tempo_;
    std::vector<TickEvent> tickEvents_; // 템포 변경 시 재변환용

    mutable std::mutex controlMutex_; // 제어 스레드 간 보호용(오디오 스레드는 잡지 않음)
    std::vector<std::unique_ptr<Track>> owned_;
    std::vector<std::pair<uint64_t, std::unique_ptr<Track>>> graveyard_;
    std::vector<std::pair<uint64_t, std::unique_ptr<TrackSet>>> setGraveyard_;
    std::vector<std::pair<uint64_t, std::unique_ptr<Timeline>>> tlGraveyard_;
    std::unique_ptr<TrackSet> ownedSet_;
    std::unique_ptr<Timeline> ownedTimeline_;
    uint64_t nextGeneration_ = 1;

    std::atomic<TrackSet*> pendingSet_{nullptr};
    std::atomic<Timeline*> pendingTimeline_{nullptr};
    std::atomic<uint64_t> setAck_{0};      // 오디오 스레드가 수락한 TrackSet 세대
    std::atomic<uint64_t> timelineAck_{0}; // 오디오 스레드가 수락한 Timeline 세대
    std::atomic<bool> deviceActive_{false};
    std::atomic<bool> shutdown_{false};
    SpscQueue<Command> commands_{1024};

    // 오디오 스레드 상태
    TrackSet* activeSet_ = nullptr;
    Timeline* activeTimeline_ = nullptr;
    size_t evIndex_ = 0;
    int64_t pos_ = 0;
    bool playing_ = false;
    bool loopEnabled_ = false;
    int64_t loopStart_ = 0, loopEnd_ = 0;
    float masterCur_ = 1.0f;
    std::atomic<float> masterGain_{1.0f};

    std::atomic<int64_t> posPublished_{0};
    std::atomic<bool> playingPublished_{false};

    // 통계(오디오 스레드가 쓰고 제어 스레드가 읽음)
    std::atomic<uint64_t> stBlocks_{0}, stFrames_{0}, stDropped_{0}, stNonFinite_{0}, stClipped_{0},
        stRetrig_{0}, stReleases_{0};
    std::atomic<float> stMasterPeak_{0.0f};

    // 캡처
    std::vector<float> capture_;
    std::atomic<int64_t> captureFrames_{0};
    std::atomic<bool> captureOn_{false};
    int64_t captureMax_ = 0;
};

} // namespace fc
