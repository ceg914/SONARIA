// SONARIA 엔진 PoC(STEP 0/0.5): 트랙, 스케줄러, 트랜스포트, 믹서, 발음 지연 보정(ILC), 선택적 트랙 병렬 처리.
// 실시간 출력과 오프라인 렌더가 같은 process()를 쓴다. 제품 코드가 아니다.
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
#include <thread>
#include <vector>

namespace sonaria {

constexpr int kMaxTracks = 64;
constexpr int kVelBands = 8; // velocity 1-16, 17-32, ..., 113-127
inline int velBand(int velocity) { return velocity <= 0 ? 0 : (velocity - 1) / 16; }

// tick 기준 입력 이벤트(원본). 엔진은 이 값을 바꾸지 않는다.
struct TickEvent {
    int64_t tick = 0;
    int track = 0;
    EventType type = EventType::NoteOn;
    uint8_t channel = 0;
    uint8_t data1 = 0;
    uint8_t data2 = 0;
    int32_t bend = 0;
};

// 트랙별 발음 지연 보정 표(샘플 단위, 0 이상). 음표 이벤트는 (음높이, velocity 대역)으로 찾고,
// CC·피치 벤드는 controllerShift를 쓴다. 표는 제어 스레드에서만 읽는다(타임라인 컴파일 시).
struct CompensationTable {
    bool enabled = false;
    std::array<int32_t, 128 * kVelBands> noteShift{};
    int32_t controllerShift = 0;
    int32_t shift(int key, int velocity) const { return noteShift[key * kVelBands + velBand(velocity)]; }
};

struct SeqEvent {
    int64_t sample;  // 원래(명목) 위치
    uint64_t order;  // 입력 순서
    int track;
    int32_t shift;   // 보정량(샘플). 디스패치 위치 = sample - shift
    BlockEvent ev;   // offset은 사용하지 않음
};

struct Timeline {
    std::vector<SeqEvent> events; // (명목 sample, 타입, order) 정렬
    int64_t lastSample = 0;
    int32_t maxShift = 0;         // lookahead 길이 = pre-roll 길이
    uint64_t generation = 0;
};

struct EngineStats {
    uint64_t blocks = 0;
    uint64_t framesProcessed = 0;
    uint64_t droppedEvents = 0;
    uint64_t nonFiniteSamples = 0;
    uint64_t clippedSamples = 0;
    uint64_t retriggers = 0;
    uint64_t releasesSent = 0;
    uint64_t lateDispatches = 0;   // 디스패치 시각이 이미 지난 이벤트(블록 0번 위치로 보냄)
    uint64_t pendingOverflow = 0;  // lookahead 버퍼 초과로 버린 이벤트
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
    bool compensationEnabled = false;
    int32_t compensationMax = 0;
    int32_t controllerShift = 0;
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
    void setTrackPan(int id, float pan);
    void setTrackMute(int id, bool mute);
    void setMasterGainDb(float db);
    // 보정 표 설정 후 현재 원본 이벤트로 타임라인을 다시 컴파일한다. controllerShift < 0이면 표의 중앙값.
    void setTrackCompensation(int id, const std::vector<int32_t>& noteShift, bool enabled, int32_t controllerShift);

    void setTempoMap(const std::vector<TempoPoint>& points);
    const TempoMap& tempoMap() const { return tempo_; }
    void setEvents(const std::vector<TickEvent>& events); // 검증 실패 시 기존 타임라인 유지
    std::vector<TickEvent> events() const;                // 원본 그대로
    int32_t prerollSamples() const;                        // 현재 타임라인의 최대 보정량

    void play();
    void stop();
    void seekTick(int64_t tick);
    void seekSample(int64_t sample);
    void setLoopTicks(int64_t startTick, int64_t endTick, bool enabled);
    void liveNote(int track, int key, int velocity, bool on); // 실시간 연주: 보정하지 않음
    void panic();

    // 트랙 병렬 처리. n = 전체 처리 스레드 수(오디오 스레드 포함). 1이면 단일 스레드.
    void setWorkerThreads(int n);
    int workerThreads() const { return static_cast<int>(workers_.size()) + 1; }
    // 계측 전용: 작업 스레드가 시작할 때 hook(true), 끝나기 직전 hook(false)을 부른다(rt_alloc_probe가 사용).
    // 함수 포인터라 할당이 없다. setWorkerThreads 전에 설정한다.
    static void setWorkerThreadHook(void (*hook)(bool started)) noexcept;

    int64_t positionSamples() const { return posPublished_.load(std::memory_order_acquire); }
    bool isPlaying() const { return playingPublished_.load(std::memory_order_acquire); }
    EngineStats stats() const;
    void resetStats();

    void enableCapture(int64_t maxFrames);
    std::vector<float> takeCapture();

    // ---- 오디오 스레드(또는 오프라인 렌더 스레드)
    void process(float* outL, float* outR, int frames) noexcept;

    std::vector<float> renderOffline(int64_t frames, int block);
    // startSample부터 재생해 pre-roll을 렌더한 뒤 잘라내고, 곡 위치 startSample부터 frames만큼 돌려준다.
    std::vector<float> renderFrom(int64_t startSample, int64_t frames, int block);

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
        float curL = 1.0f, curR = 1.0f;
        std::vector<float> bufL, bufR;
        std::vector<BlockEvent> blockEvents;
        int numBlockEvents = 0;
        uint8_t keyCount[16][128] = {};    // 디스패치 기준 보유 음표
        uint8_t laOpen[16][128] = {};      // lookahead 기준(명목) 열린 음표
        int32_t laShift[16][128] = {};     // 열린 음표의 보정량
        uint16_t usedChannels = 1;
    };
    struct TrackSet {
        std::array<Track*, kMaxTracks> slots{};
        uint64_t generation = 0;
    };
    struct PendingEvent {
        int64_t d;      // 디스패치 위치(출력 u 좌표)
        uint64_t seq;
        int track;
        BlockEvent ev;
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
    void drainCommands() noexcept;
    void adoptPending() noexcept;
    void pushEvent(Track& t, const BlockEvent& e) noexcept;
    void scheduleNote(Track& t, BlockEvent e) noexcept;
    void releaseAll(int offset) noexcept;
    void startTransport(int64_t songPos) noexcept;
    void resetLookahead(int64_t songPos, int64_t uAtSong) noexcept;
    void advanceLookahead(int64_t target) noexcept;
    void pushPending(int64_t d, int track, const BlockEvent& ev) noexcept;
    void dispatchPending(int64_t blockStart, int frames) noexcept;
    void cutOpenNotes(int64_t uWrap) noexcept;
    void chaseControllers() noexcept;
    void renderTrack(Track& t, int frames) noexcept;
    void runTasks() noexcept;
    void workerLoop();
    void stopWorkers();

    void publishTrackSet();
    void publishTimeline(std::unique_ptr<Timeline> tl);
    std::unique_ptr<Timeline> compile(const std::vector<TickEvent>& events) const;
    void waitForAudioAck(uint64_t generation, bool isSet);
    void collectGarbage();
    void sendCommand(const Command& c);
    void ensureAlive() const;

    double sampleRate_;
    int maxBlock_;
    TempoMap tempo_;
    std::vector<TickEvent> tickEvents_;
    std::array<std::shared_ptr<const CompensationTable>, kMaxTracks> comp_{};

    mutable std::mutex controlMutex_;
    std::vector<std::unique_ptr<Track>> owned_;
    std::vector<std::pair<uint64_t, std::unique_ptr<Track>>> graveyard_;
    std::vector<std::pair<uint64_t, std::unique_ptr<TrackSet>>> setGraveyard_;
    std::vector<std::pair<uint64_t, std::unique_ptr<Timeline>>> tlGraveyard_;
    std::unique_ptr<TrackSet> ownedSet_;
    std::unique_ptr<Timeline> ownedTimeline_;
    uint64_t nextGeneration_ = 1;

    std::atomic<TrackSet*> pendingSet_{nullptr};
    std::atomic<Timeline*> pendingTimeline_{nullptr};
    std::atomic<uint64_t> setAck_{0};
    std::atomic<uint64_t> timelineAck_{0};
    std::atomic<bool> deviceActive_{false};
    std::atomic<bool> shutdown_{false};
    SpscQueue<Command> commands_{1024};

    // ---- 오디오 스레드 상태
    TrackSet* activeSet_ = nullptr;
    Timeline* activeTimeline_ = nullptr;
    bool playing_ = false;
    int64_t transportSong_ = 0; // 정지 상태에서 재생을 시작할 곡 위치
    int64_t outPos_ = 0;        // 다음 블록 시작의 출력 위치(u 좌표: 루프를 펼친 곡 시간)
    int64_t laSong_ = 0;        // lookahead가 마지막으로 꺼낸 이벤트(또는 시작/되감기) 곡 위치.
                                // 루프 되감기 여부는 이 값 < loopEnd로 판단한다(출력 지평선과 무관)
    int64_t laOffset_ = 0;      // u = 곡 위치 + laOffset_
    size_t evIndex_ = 0;
    int64_t playOffset_ = 0;    // 표시용: 출력 u → 곡 위치
    std::array<std::pair<int64_t, int64_t>, 16> wraps_{};
    int wrapHead_ = 0, wrapCount_ = 0;
    bool loopEnabled_ = false;
    int64_t loopStart_ = 0, loopEnd_ = 0;
    float masterCur_ = 1.0f;
    std::atomic<float> masterGain_{1.0f};
    std::vector<PendingEvent> pending_; // 미리 할당한 힙(크기 고정)
    size_t pendingSize_ = 0;
    uint64_t pendingSeq_ = 0;

    std::atomic<int64_t> posPublished_{0};
    std::atomic<bool> playingPublished_{false};

    std::atomic<uint64_t> stBlocks_{0}, stFrames_{0}, stDropped_{0}, stNonFinite_{0}, stClipped_{0},
        stRetrig_{0}, stReleases_{0}, stLate_{0}, stOverflow_{0};
    std::atomic<float> stMasterPeak_{0.0f};

    std::vector<float> capture_;
    std::atomic<int64_t> captureFrames_{0};
    std::atomic<bool> captureOn_{false};
    int64_t captureMax_ = 0;

    // ---- 병렬 처리
    std::vector<std::thread> workers_;
    std::atomic<uint32_t> workGen_{0};
    std::atomic<bool> workerStop_{false};
    std::array<Track*, kMaxTracks> tasks_{};
    std::atomic<int> numTasks_{0};
    std::atomic<int> nextTask_{0};
    std::atomic<int> doneCount_{0};
    std::atomic<int> taskFrames_{0};
};

} // namespace sonaria
