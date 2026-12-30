// SONARIA 오디오 엔진(STEP 2 정식 통합): 트랙, 스케줄러, 트랜스포트, 믹서, 발음 지연 보정(ILC),
// 트랙 병렬 처리와 마감 초과 정책, 메트로놈·카운트인, 오디오 클립, 레벨 미터.
// 실시간 출력과 오프라인 렌더가 같은 process()를 쓴다.
//
// 스레드 규칙
//  - 제어 스레드: 트랙 추가·제거, 이벤트·템포·오디오 클립 설정(컴파일 후 스냅샷 게시). controlMutex_ 사용.
//  - 명령(재생·정지·탐색·반복·실시간 음표·패닉·믹서 값·메트로놈): commandMutex_만 잡고 SPSC 큐에 넣는다.
//    컴파일·악기 로딩이 controlMutex_를 오래 잡아도 GUI의 명령 호출은 기다리지 않는다(S2-04f).
//  - 오디오 스레드: process(). 할당·잠금·파일 입출력·무한 대기 없음.
//  - 읽기 전용 상태(위치, 재생 여부, 미터, 통계)는 원자 변수로 읽는다.
#pragma once

#include "backend.hpp"
#include "effects.hpp"
#include "spsc_queue.hpp"
#include "tempo_map.hpp"

#include <array>
#include <atomic>
#include <cstdint>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace sonaria {

constexpr int kMaxTracks = 64;
constexpr int kVelBands = 8; // velocity 1-16, 17-32, ..., 113-127
constexpr int64_t kNoOff = std::numeric_limits<int64_t>::max();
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
    int64_t sample;   // 원래(명목) 위치
    uint64_t order;   // 입력 순서
    int track;
    int32_t shift;    // 보정량(샘플). 디스패치 위치 = sample - shift
    BlockEvent ev;    // offset은 사용하지 않음
    // STEP 2 음 소유 해제: note on은 짝 note off의 명목 위치·보정량을 갖고, 짝이 있는 note off는 스트림에서 보내지 않는다.
    // 발음한 note on마다 해제가 정확히 하나 예약되므로 재생 중 타임라인이 바뀌어도 남은 음·중복 해제가 생기지 않는다.
    int64_t offSample = kNoOff; // note on 전용. 짝이 없으면 kNoOff(정지·반복 경계·패닉에서 해제)
    int32_t offShift = 0;
    bool paired = false;        // note off 전용: note on과 짝지어졌는가
};

// 오디오 클립 원본(제어 스레드에서 만들고 타임라인이 공유 포인터로 붙잡는다). interleaved float.
struct AudioBuffer {
    std::vector<float> data;
    int channels = 2;
    int64_t frames = 0;
};

struct AudioRegion {
    int track = 0;
    int64_t startSample = 0;   // 곡 위치(템포 맵으로 tick에서 바꾼 값)
    int64_t startTick = 0;
    int64_t length = 0;        // 샘플
    int64_t sourceOffset = 0;  // 원본 안 시작 프레임
    float gain = 1.0f;
    int bufferId = 0;
    const AudioBuffer* buf = nullptr;
};

struct Timeline {
    std::vector<SeqEvent> events; // (명목 sample, 타입, order) 정렬
    // 타임라인에 나오는 컨트롤러(채널 0). 위치를 옮길 때 그 자리의 값을 보낸다(STEP 5). 목록은 제어 스레드가 만들고
    // last·atLoop는 오디오 스레드만 쓴다(할당 없음)
    struct Ctrl {
        int track = 0;
        int key = 0;          // 0~127 CC, 128 피치 벤드
        int32_t def = 0;      // 앞에 값이 없을 때
        int32_t last = 0;
        int32_t atLoop = 0;   // 루프 시작 위치에서의 값
    };
    std::vector<Ctrl> ctrl;
    std::vector<std::pair<uint32_t, uint32_t>> ctrlEvents; // (events 번호, ctrl 번호). 시간순
    void collectControllers();
    void controllersAt(size_t eventIndex) noexcept;        // eventIndex 앞까지의 값을 last에 채운다
    std::vector<AudioRegion> regions; // (track, startSample) 정렬
    // 음량·팬 자동화(STEP 5). 곡 위치 기준이고 값은 dB와 -1~1. 만든 뒤에는 바꾸지 않는다
    struct AutoPoint {
        int64_t sample = 0;
        float value = 0.0f;
    };
    struct AutoLane {
        bool linear = true;
        std::vector<AutoPoint> points; // 시간순. 비어 있으면 자동화 없음
        float at(int64_t song) const noexcept;
    };
    std::array<AutoLane, kMaxTracks> autoGain, autoPan;
    struct SendLane { int track = 0, target = 0; AutoLane lane; }; // 센드 양 자동화(dB)
    std::vector<SendLane> sends;
    AutoLane autoMaster;
    // 이펙터 파라미터 자동화(STEP 8). 64샘플마다 값을 넣는다. track -1은 마스터
    struct FxLane {
        int track = 0;
        uint32_t inst = 0, param = 0;
        AutoLane lane;
    };
    std::vector<FxLane> fx; // track 순
    std::array<std::pair<uint32_t, uint32_t>, kMaxTracks + 1> fxRange{}; // [track + 1] = [begin, end)
    std::array<std::pair<uint32_t, uint32_t>, kMaxTracks> regionRange{}; // 트랙별 [begin, end)
    std::vector<std::shared_ptr<const AudioBuffer>> keepAlive;
    TempoMap tempo;               // 이 타임라인을 컴파일한 템포 맵(오디오 스레드가 위치를 옮길 때 사용)
    int64_t lastSample = 0;
    int32_t maxShift = 0;         // lookahead 길이 = pre-roll 길이
    uint64_t generation = 0;
    Timeline(int ppq, double sr) : tempo(ppq, sr) {}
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
    uint64_t pendingOverflow = 0;  // lookahead·해제 예약 버퍼 초과로 버린 이벤트
    uint64_t noteOnsSent = 0;      // 백엔드에 보낸 note on 수(재발음 포함)
    uint64_t noteOffsSent = 0;     // 백엔드에 보낸 note off 수
    uint64_t skippedPastEvents = 0; // 재생 중 타임라인 교체 뒤 이미 지난 위치라 보내지 않은 이벤트
    uint64_t timelineSwapsPlaying = 0;
    uint64_t workerDeadlineMisses = 0; // 작업 스레드가 마감까지 끝내지 못한 트랙 블록 수
    uint64_t trackBlocksDropped = 0;   // 마감 초과로 믹스에서 빠진 트랙 블록 수(늦은 블록 + 따라잡는 동안 건너뛴 블록)
    uint64_t workerTimeouts = 0;       // 오프라인 감시 시간(기본 10초)을 넘겨 포기한 트랙 블록 수
    uint64_t heldNotes = 0;            // 현재 보유 음(모든 트랙, 오디오 스레드 기준)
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
    SampleFailures sampleFailures;
    bool compensationEnabled = false;
    int32_t compensationMax = 0;
    int32_t controllerShift = 0;
};

// 레벨 미터(읽으면 0으로 돌아가는 피크). 오디오 스레드가 원자 변수에 쓰고 GUI가 잠금 없이 읽는다.
struct MeterReading {
    std::array<float, kMaxTracks> trackRms{}; // 마지막으로 읽은 뒤의 RMS(두 채널 평균)
    float masterRms = 0.0f;
    float masterTruePeak = 0.0f;              // 4배 보간 최댓값
    std::vector<float> loudness;              // K 가중 평균 제곱, 100 ms마다 하나(두 채널 합)
    std::array<float, kMaxTracks * 2> trackPeak{}; // [id*2 + 0/1] = 왼쪽/오른쪽
    std::array<bool, kMaxTracks> present{};
    float masterL = 0.0f, masterR = 0.0f;
};

class Engine {
public:
    Engine(double sampleRate = 48000.0, int maxBlock = 4096, int ppq = 960);
    ~Engine();

    double sampleRate() const { return sampleRate_; }
    int maxBlock() const { return maxBlock_; }
    int ppq() const { return ppq_; }

    // ---- 제어 스레드 API
    int addTrack(const std::string& name, const BackendConfig& cfg);
    void removeTrack(int id);
    void clearAll(); // 프로젝트 전환: 정지·패닉 → 모든 트랙·이벤트·클립 제거, 템포 기본값
    std::vector<TrackState> tracks() const;
    void setTrackGainDb(int id, float db);
    void setTrackPan(int id, float pan);
    void setTrackMute(int id, bool mute);
    void setMasterGainDb(float db);
    // 보정 표 설정 후 현재 원본 이벤트로 타임라인을 다시 컴파일한다. controllerShift < 0이면 표의 중앙값.
    void setTrackCompensation(int id, const std::vector<int32_t>& noteShift, bool enabled, int32_t controllerShift);

    // ---- 버스·센드(STEP 8). 종류가 "bus"인 트랙이 그룹과 리턴이다. 소리는 output 버스(없으면 마스터)로 가고
    // 센드는 따로 더해진다. 경로마다 지연을 맞춘다(지연이 있는 이펙터를 거친 길과 거치지 않은 길이 같이 도착한다).
    struct SendSpec {
        int target = -1;
        float levelDb = 0.0f;
        bool pre = false; // 참이면 페이더 앞(인서트 뒤)
    };
    struct RouteSpec {
        int track = -1;
        int output = -1; // -1이면 마스터
        std::vector<SendSpec> sends;
    };
    // 전체를 바꾼다. 여기 없는 트랙은 마스터로 바로 간다. 없는 트랙, 버스가 아닌 대상, 되돌아오는 경로는 예외(이전 상태 유지)
    void setRouting(const std::vector<RouteSpec>& routes);
    bool setSendLevel(int track, int target, float db); // 구조를 바꾸지 않는다. 그런 센드가 없으면 거짓
    int outputLatency() const;                          // 가장 긴 경로와 마스터 체인의 지연(샘플)
    int trackLatency(int id) const;                     // renderChunk의 stem이 늦은 샘플 수
    float takeReduction(int id, const std::string& instanceId); // id -1이면 마스터. 컴프레서·리미터가 줄인 최댓값(dB)
    bool setEffectResource(int id, const std::string& instanceId, const std::vector<float>& interleaved); // 캐비닛 응답

    // ---- 인서트 이펙터 체인(STEP 2 ADDENDUM). 구조 변경(추가·삭제·순서바꿈)은 이 메서드로.
    // 파라미터·바이패스만 바꿀 때는 setTrackEffectParam/setTrackEffectEnabled를 써서 체인을 다시 만들지 않는다
    // (재생성하면 스무딩 상태가 끊긴다). 알 수 없는 type_id는 예외를 던지지 않고 조용히 바이패스된다.
    // kMaxChainEffects(8)를 넘거나 지연 있는 이펙터를 넣으려 하면 std::invalid_argument.
    void setTrackEffectChain(int id, const std::vector<EffectSpec>& spec);
    void setMasterEffectChain(const std::vector<EffectSpec>& spec);
    // 반환: 그런 instance_id/파라미터 이름이 없으면 거짓(체인이 없어도 거짓)
    bool setTrackEffectParam(int id, const std::string& instanceId, const std::string& param, float value);
    bool setMasterEffectParam(const std::string& instanceId, const std::string& param, float value);
    bool setTrackEffectEnabled(int id, const std::string& instanceId, bool on);
    bool setMasterEffectEnabled(const std::string& instanceId, bool on);
    // 읽기(제어 스레드에서 언제나 안전: ownedChain은 제어 스레드만 바꾼다)
    std::vector<EffectSpec> trackEffectChain(int id) const;
    std::vector<EffectSpec> masterEffectChain() const;
    float trackEffectParam(int id, const std::string& instanceId, const std::string& param) const;
    float masterEffectParam(const std::string& instanceId, const std::string& param) const;
    bool trackEffectEnabled(int id, const std::string& instanceId) const;
    bool masterEffectEnabled(const std::string& instanceId) const;

    void setTempoMap(const std::vector<TempoPoint>& points);
    const TempoMap& tempoMap() const { return tempo_; }
    void setEvents(const std::vector<TickEvent>& events); // 검증 실패 시 기존 타임라인 유지
    std::vector<TickEvent> events() const;                // 원본 그대로
    int32_t prerollSamples() const;                        // 현재 타임라인의 최대 보정량

    // 오디오 클립: 원본 버퍼를 등록하고(제어 스레드에서 복사) 클립 배치를 정한다.
    void loadAudioBuffer(int id, std::vector<float> interleaved, int channels);
    void unloadAudioBuffer(int id);
    struct RegionSpec {
        int track = 0;
        int64_t startTick = 0;
        int64_t length = 0;
        int64_t sourceOffset = 0;
        float gainDb = 0.0f;
        int bufferId = 0;
    };
    void setAudioRegions(const std::vector<RegionSpec>& regions);
    // 트랙 음량·팬 자동화. 레인이 있는 값은 재생 중 믹서 값 대신 쓴다. 목록 전체를 바꾼다.
    struct AutomationSpec {
        int track = 0;
        bool pan = false;    // 거짓이면 음량(dB)
        bool linear = true;  // 거짓이면 다음 지점까지 그대로
        std::vector<std::pair<int64_t, float>> points; // (tick, 값)
        int sendTo = -1;     // 0 이상이면 그 버스로 보내는 양(dB)
        std::string inst, param; // 이펙터 자동화: 비어 있지 않으면 이펙터 파라미터. track -1은 마스터(음량이나 이펙터)
    };
    void setAutomation(const std::vector<AutomationSpec>& lanes);

    // ---- 명령(잠금 대기 없음, 오디오 스레드가 다음 블록 시작에 적용)
    struct CountIn {
        int beats = 0;           // 0이면 카운트인 없음
        double beatSamples = 0;  // 박 길이(샘플, 실수)
        int beatsPerBar = 4;     // 강박 간격
        int clickTrack = -1;
    };
    void play();
    void play(const CountIn& countIn);
    void stop();   // 일시정지: 위치 유지, 보유 음 해제
    void seekTick(int64_t tick);
    void seekSample(int64_t sample);
    void setLoopTicks(int64_t startTick, int64_t endTick, bool enabled);
    void liveNote(int track, int key, int velocity, bool on, int64_t durationSamples = 0); // 보정하지 않음
    void panic();
    void setMetronome(int clickTrack, bool on);

    // 트랙 병렬 처리. n = 전체 처리 스레드 수(오디오 스레드 포함). 1이면 단일 스레드.
    void setWorkerThreads(int n);
    int workerThreads() const { return static_cast<int>(workers_.size()) + 1; }
    // 작업 스레드 실시간 우선순위(Linux SCHED_FIFO / Windows MMCSS "Pro Audio") 요청. setWorkerThreads 전에 설정.
    void setWorkerRealtime(bool on) { workerRealtime_.store(on); }
    int workerRealtimeApplied() const { return workerRtApplied_.load(); }
    // 마감 정책: 장치가 동작 중이면 항상 켜진다. forceDeadline은 장치 없이 시험할 때 쓴다.
    // fraction = 블록 예산 중 작업 스레드를 기다리는 비율(기본 0.75).
    void setDeadlinePolicy(bool forceDeadline, double fraction);
    // 오디오 스레드도 트랙 렌더를 나눠 맡는가(기본 참: STEP 0.5 측정 기준 처리량). 거짓이면 작업 스레드만 렌더하고
    // 오디오 스레드는 기다렸다가 합산한다. 느린 트랙이 오디오 스레드에 걸려 콜백 전체가 늦는 일을 막지만 처리량은 준다.
    void setAudioThreadRenders(bool on) { audioHelps_.store(on); }
    // 계측 전용: 작업 스레드가 시작할 때 hook(true), 끝나기 직전 hook(false)을 부른다(rt_alloc_probe가 사용).
    // 함수 포인터라 할당이 없다. setWorkerThreads 전에 설정한다.
    static void setWorkerThreadHook(void (*hook)(bool started)) noexcept;
    // 종료: 작업 스레드를 timeoutMs 안에 멈추지 못하면 false(응답 없는 백엔드). 그 경우 엔진 객체를 해제하면 안 된다.
    // 다시 불러도 안전하다. 스레드가 돌아온 뒤 다시 불러 true를 받으면 해제할 수 있다.
    // 다른 스레드의 호출(렌더 포함)이 진행 중일 때 부르면 안 된다. 그 순서는 EngineHandle이 지킨다.
    bool shutdown(int timeoutMs = 1000);
    // 종료 요청만 한다(기다리지 않음, 어느 스레드에서나). 이후 새 호출은 예외, 진행 중인 오프라인 렌더는 다음 블록 앞에서 예외.
    void requestStop() noexcept { shutdown_.store(true); }

    int64_t positionSamples() const { return posPublished_.load(std::memory_order_acquire); }
    bool isPlaying() const { return playingPublished_.load(std::memory_order_acquire); }
    EngineStats stats() const;
    void resetStats();
    MeterReading meters(); // 잠금 없이 읽고 0으로 되돌린다

    void enableCapture(int64_t maxFrames);
    std::vector<float> takeCapture();

    // ---- 오디오 스레드(또는 오프라인 렌더 스레드)
    void process(float* outL, float* outR, int frames) noexcept;

    std::vector<float> renderOffline(int64_t frames, int block);
    // startSample부터 재생해 pre-roll을 렌더한 뒤 잘라내고, 곡 위치 startSample부터 frames만큼 돌려준다.
    std::vector<float> renderFrom(int64_t startSample, int64_t frames, int block);
    // 오프라인 덩어리 렌더(진행률·취소용). stems가 비어 있지 않으면 트랙별 게인·팬 뒤 신호도 돌려준다.
    // stems[i]는 trackIds[i] 트랙의 interleaved 출력. 지정한 트랙이 없으면 0으로 채운다.
    void renderChunk(float* master, int64_t frames, int block, const std::vector<int>& trackIds,
                     std::vector<std::vector<float>>* stems);

    void attachDevice();
    void detachDevice();
    bool deviceActive() const { return deviceActive_.load(); }

private:
    struct Track {
        int id = -1;
        std::string name;
        std::unique_ptr<InstrumentBackend> backend;
        BackendInfo info;
        bool isAudio = false;
        bool isBus = false;
        bool wantPre = false;            // 이번 블록에 페이더 앞 신호를 남기는가(오디오 스레드가 정한다)
        std::vector<float> preL, preR;
        std::atomic<float> gainLin{1.0f};
        std::atomic<float> pan{0.0f};
        std::atomic<bool> mute{false};
        std::atomic<float> peak{0.0f};
        float curL = 1.0f, curR = 1.0f;
        bool fresh = true;      // 이 트랙을 맡은 스레드 전용. 처음 그리는 블록은 1에서 옮겨 가지 않고 믹서 값으로 시작한다(TD-93)
        // 체인·경로를 바꿀 때 소리를 잠깐 줄인다. duck은 제어 스레드가, 나머지는 이 트랙을 렌더하는 스레드가 쓴다
        std::atomic<bool> duck{false}, ducked{false};
        float duckCur = 1.0f;
        bool automated = false; // 이번 블록에 자동화를 쓰는가. 오디오 스레드가 작업을 나누기 전에 정한다
        bool autoSnap = false;  // 오디오 스레드 전용. 재생을 시작한 첫 블록: 자동화 값으로 바로 맞춘다
        std::vector<float> bufL, bufR;
        std::vector<BlockEvent> blockEvents;
        int numBlockEvents = 0;
        std::vector<BlockEvent> deferred; // 마감 초과로 작업 중인 동안 쌓인 이벤트(다시 합류할 때 블록 0번 위치로)
        int numDeferred = 0;
        uint8_t keyCount[16][128] = {};    // 디스패치 기준 보유 음표
        uint16_t usedChannels = 1;
        // 마감 정책(오디오 스레드 소유 + 작업 스레드와 원자 변수로 동기)
        std::atomic<uint32_t> doneGen{0};  // 마지막으로 끝낸 블록 세대
        std::atomic<bool> late{false};     // 마감을 넘겨 작업 스레드가 아직 처리 중
        std::atomic<uint32_t> lateGen{0};
        bool abandonedThisBlock = false;
        bool pendingPanic = false;

        // 인서트 이펙터 체인(STEP 2 ADDENDUM). 이 트랙을 렌더하는 스레드(오디오 스레드 또는 이 트랙을
        // claim한 작업 스레드)만 activeChain을 갱신·사용한다. 구조 변경은 제어 스레드가 pendingChain에
        // 올리고, 기존 그래비야드와 같은 규칙(이 트랙이 late가 아닐 때만)으로 옛 체인을 해제한다.
        std::atomic<EffectChain*> pendingChain{nullptr};
        std::atomic<uint64_t> chainAck{0};
        EffectChain* activeChain = nullptr;
        std::unique_ptr<EffectChain> ownedChain;   // 제어 스레드 전용(현재 게시한 체인의 유일한 소유자)
        std::vector<std::pair<uint64_t, std::unique_ptr<EffectChain>>> chainGraveyard; // 제어 스레드 전용
    };
    struct TrackSet {
        std::array<Track*, kMaxTracks> slots{};
        uint64_t generation = 0;
    };
    // 한 경로(트랙 → 버스/마스터). 지연선과 이득 상태를 갖고, 경로표를 다시 만들 때 같은 경로면 이어 쓴다
    struct Edge {
        int src = 0, dst = -1;
        bool send = false, pre = false;
        std::atomic<float> lin{1.0f};
        int delay = 0;
        float cur = 0.0f;                // 아래는 오디오 스레드 전용
        std::vector<float> dl, dr;
        int w = 0;
        void run(const float* l, const float* r, float* ol, float* orr, int frames) noexcept; // ol/orr에 더한다. l이 없으면 무음
        bool snap = false;               // 재생·탐색 뒤 첫 자동화 값으로 바로 간다
        void shift(float* l, float* r, int frames) noexcept;                                  // 제자리 지연
    };
    struct Routing {
        std::vector<std::shared_ptr<Edge>> edges;   // 소스 순. 소스마다 센드가 먼저, 출력이 마지막
        std::array<std::pair<uint32_t, uint32_t>, kMaxTracks> range{};
        std::array<bool, kMaxTracks> pre{};
        std::vector<int> order;                     // 버스를 처리할 순서
        std::array<int, kMaxTracks> arrive{};       // 출력 경로의 지연까지 거친 뒤의 지연(샘플)
        std::array<int, kMaxTracks> own{};          // 페이더 위치에서의 지연
        int latency = 0;                            // 마스터 체인 앞까지
        uint64_t generation = 0;
    };
    struct PendingEvent {
        int64_t d;      // 디스패치 위치(출력 u 좌표)
        uint64_t seq;
        int track;
        BlockEvent ev;
        int64_t offD;   // note on: 예약할 해제 위치(u). kNoOff면 예약 없음
    };
    enum class CmdType : uint8_t { Play, Stop, Seek, Loop, LiveNote, Panic, Gain, Pan, Mute, MasterGain, Metronome };
    struct Command {
        CmdType type = CmdType::Play;
        int64_t a = 0, b = 0;
        double x = 0.0;
        int track = 0;
        int key = 0, vel = 0, c = 0;
        float f = 0.0f;
        bool flag = false;
    };
    struct LiveRelease {
        int track;
        int key;
        int64_t at; // liveClock_ 기준
    };

    void processChunk(float* outL, float* outR, int frames) noexcept;
    void drainCommands() noexcept;
    void adoptPending() noexcept;
    void pushEvent(Track& t, const BlockEvent& e) noexcept;
    void scheduleNote(Track& t, BlockEvent e) noexcept;
    void releaseAll(int offset) noexcept;
    void startTransport(int64_t songPos, const Command* countIn) noexcept;
    void resetLookahead(int64_t songPos, int64_t uAtSong) noexcept;
    void rescheduleAfterSwap(const Timeline* old) noexcept;
    void advanceLookahead(int64_t target) noexcept;
    void pushHeap(std::vector<PendingEvent>& heap, size_t& size, const PendingEvent& pe) noexcept;
    void pushPending(int64_t d, int track, const BlockEvent& ev, int64_t offD = kNoOff) noexcept;
    void pushRelease(int64_t d, int track, uint8_t ch, uint8_t key) noexcept;
    void dispatchPending(int64_t blockStart, int frames) noexcept;
    void dispatchLive(int frames) noexcept;
    void chaseControllers() noexcept;
    bool chaseAfterSwap_ = false; // 오디오 스레드 전용
    void pushController(Track& t, int key, int32_t value) noexcept;
    void applyLoopSamples() noexcept;
    void renderTrack(Track& t, int frames, uint32_t gen) noexcept;
    void mixRegions(Track& t, int frames) noexcept;
    void applyAutomation(Track& t, int frames) noexcept;
    void applyFx(Track* t, EffectChain& c, float* l, float* r, int frames) noexcept; // t가 없으면 마스터
    void sumRouted(float* outL, float* outR, int frames) noexcept;
    void addRms(int id, const float* l, const float* r, int frames) noexcept;
    void applyMasterAutomation(float* l, float* r, int frames) noexcept;
    void measureMaster(const float* l, const float* r, int frames) noexcept;
    void runTasks() noexcept;
    void workerLoop(int index, uint32_t seen); // seen: 스레드를 만들기 전의 workGen_
    bool stopWorkers(int timeoutMs);
    void computeSegments(int64_t blockStart, int frames) noexcept;

    void publishTrackSet();
    void publishTimeline(std::unique_ptr<Timeline> tl);
    std::unique_ptr<Timeline> compile(const std::vector<TickEvent>& events) const;
    void recompileLocked(std::vector<TickEvent>* copyOut);
    void waitForAudioAck(uint64_t generation, bool isSet);
    void collectGarbage();
    void sendCommand(const Command& c);
    void ensureAlive() const;
    void checkRenderStop() const;
    void requireTrack(int id) const;
    Track& trackRef(int id); // requireTrack 통과 뒤 owned_에서 찾는다. 없으면 논리 오류(호출자가 미리 확인)
    const Track& trackRef(int id) const;

    // ---- 인서트 이펙터 체인(제어 스레드 전용 헬퍼)
    void waitForTrackChainAck(Track& t, uint64_t gen);
    void collectTrackChainGarbage(Track& t);
    std::unique_ptr<Routing> buildRouting(const std::vector<RouteSpec>& routes) const; // 필요 없으면 nullptr
    void publishRouting(std::unique_ptr<Routing> r);
    void adoptRouting() noexcept;       // 오디오 스레드
    void runSendAuto(Edge& e, const Timeline::AutoLane& lane, const float* l, const float* r, float* ol, float* orr, int frames, int lag) noexcept;
    static void applyDuck(bool on, float& cur, float step, float* l, float* r, int frames) noexcept;
    // 재생 중 구조를 바꾸는 동안 소리를 줄여 둔다(5 ms). 지연선이 비도록 extra 샘플을 더 기다린다. 장치가 없으면 아무 일도 하지 않는다
    struct Duck {
        Engine& e;
        Duck(Engine& eng, const std::vector<Track*>& ts, bool master, int extra);
        void settle(int frames); // 바꾼 뒤: 새 지연선에 소리가 찰 때까지 기다렸다가 연다
        ~Duck();
        bool on = false;
    };
    std::vector<Track*> ownedTracks() const;
    std::atomic<bool> masterDuck_{false}, masterDucked_{false};
    float masterDuckCur_ = 1.0f;
    std::atomic<uint64_t> framesTotal_{0};
    void initMeters();
    void refreshRouting();              // 트랙·체인이 바뀌어 지연이나 경로가 달라졌으면 다시 만든다
    EffectProcessor* findEffect(int id, const std::string& instanceId) const;
    void waitForMasterChainAck(uint64_t gen);
    void collectMasterChainGarbage();
    static std::vector<EffectSpec> chainToSpec(const EffectChain* c);

    double sampleRate_;
    int maxBlock_;
    int ppq_;
    TempoMap tempo_;
    std::vector<TickEvent> tickEvents_;
    std::vector<RegionSpec> regionSpecs_;
    std::vector<AutomationSpec> automationSpecs_;
    std::map<int, std::shared_ptr<const AudioBuffer>> audioBuffers_;
    std::array<std::shared_ptr<const CompensationTable>, kMaxTracks> comp_{};

    mutable std::mutex controlMutex_;
    std::mutex commandMutex_;
    std::vector<std::unique_ptr<Track>> owned_;
    std::vector<std::pair<uint64_t, std::unique_ptr<Track>>> graveyard_;
    std::vector<std::pair<uint64_t, std::unique_ptr<TrackSet>>> setGraveyard_;
    std::vector<std::pair<uint64_t, std::unique_ptr<Timeline>>> tlGraveyard_;
    std::unique_ptr<TrackSet> ownedSet_;
    std::unique_ptr<Timeline> ownedTimeline_;
    uint64_t nextGeneration_ = 1;
    std::atomic<uint64_t> trackMask_{0}; // 존재하는 트랙 ID(명령 검증용, 잠금 없이 읽음)
    struct CtlValues {
        std::atomic<float> gainDb{0.0f};
        std::atomic<float> pan{0.0f};
        std::atomic<bool> mute{false};
    };
    std::array<CtlValues, kMaxTracks> ctl_{};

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
    int64_t skipBefore_ = std::numeric_limits<int64_t>::min(); // 재생 중 교체 뒤: 디스패치 위치가 이보다 앞이면 보내지 않음
    int64_t playOffset_ = 0;    // 표시용: 출력 u → 곡 위치
    int64_t playStartSong_ = 0, playStartU_ = 0; // 마지막 재생 시작(탐색) 위치: pre-roll·카운트인 중 정지 판단
    std::array<std::pair<int64_t, int64_t>, 16> wraps_{};
    int wrapHead_ = 0, wrapCount_ = 0;
    bool loopEnabled_ = false;
    int64_t loopStartTick_ = 0, loopEndTick_ = 0;
    int64_t loopStart_ = 0, loopEnd_ = 0;
    float masterCur_ = 1.0f;

    // 경로표(STEP 8). 버스도 지연도 없으면 nullptr이고 예전처럼 바로 더한다
    std::vector<RouteSpec> routeSpecs_;                // 제어 스레드 전용
    std::unique_ptr<Routing> ownedRouting_;            // 제어 스레드 전용
    std::vector<std::pair<uint64_t, std::unique_ptr<Routing>>> routingGraveyard_;
    std::atomic<Routing*> pendingRouting_{nullptr};
    std::atomic<bool> routingChanged_{false};
    std::atomic<uint64_t> routingGen_{0}, routingAck_{0};
    bool masterSnap_ = false;                          // 오디오 스레드 전용
    Routing* activeRouting_ = nullptr;                 // 오디오 스레드 전용

    // 마스터 음량 측정(오디오 스레드 전용 상태 + 넘겨주는 큐)
    struct KState { double z[4][2] = {}; } kState_{};
    double kCoef_[10] = {};
    double kSum_ = 0;
    int kFrames_ = 0, kBlock_ = 4800;
    std::array<std::array<float, 32>, 2> tpHist_{};
    int tpPos_ = 0;
    SpscQueue<float> loudQ_{1024};
    std::atomic<float> meterTruePeak_{0.0f}, masterSumSq_{0.0f};
    std::atomic<uint32_t> masterSumN_{0};
    std::atomic<float> masterGain_{1.0f};

    // 마스터 인서트 체인(STEP 2 ADDENDUM). 트랙 합산 뒤·마스터 게인 램프 앞에서 적용한다(processChunk).
    // 항상 오디오 스레드만 읽고 쓴다(마스터 합산은 작업 스레드에 나누지 않는다) — late 걱정이 없다.
    std::atomic<EffectChain*> pendingMasterChain_{nullptr};
    std::atomic<uint64_t> masterChainAck_{0};
    EffectChain* activeMasterChain_ = nullptr;
    std::unique_ptr<EffectChain> ownedMasterChain_;   // 제어 스레드 전용
    std::vector<std::pair<uint64_t, std::unique_ptr<EffectChain>>> masterChainGraveyard_; // 제어 스레드 전용
    std::vector<PendingEvent> pending_;  // 미리 할당한 힙(타임라인 이벤트, 교체 시 비움)
    size_t pendingSize_ = 0;
    std::vector<PendingEvent> releases_; // 미리 할당한 힙(발음한 음의 해제 예약, 교체해도 유지)
    size_t releasesSize_ = 0;
    uint64_t pendingSeq_ = 0;
    std::array<LiveRelease, 256> liveReleases_{};
    int numLiveReleases_ = 0;
    int64_t liveClock_ = 0;      // 재생 여부와 관계없이 처리한 프레임 수
    int metronomeTrack_ = -1;
    bool metronomeOn_ = false;
    // 블록의 출력 구간 → 곡 위치 구간(반복 경계에서 나뉨). 오디오 클립 렌더에 쓴다.
    struct Segment {
        int offset;
        int length;
        int64_t song;
    };
    std::array<Segment, 4> segs_{};
    int numSegs_ = 0;

    std::atomic<int64_t> posPublished_{0};
    std::atomic<bool> playingPublished_{false};

    std::atomic<uint64_t> stBlocks_{0}, stFrames_{0}, stDropped_{0}, stNonFinite_{0}, stClipped_{0},
        stRetrig_{0}, stReleases_{0}, stLate_{0}, stOverflow_{0}, stNoteOns_{0}, stNoteOffs_{0}, stSkippedPast_{0},
        stSwaps_{0}, stDeadline_{0}, stDropBlocks_{0}, stTimeouts_{0}, stHeld_{0};
    std::atomic<float> stMasterPeak_{0.0f};
    std::array<std::atomic<float>, kMaxTracks * 2> meterTrack_{};
    std::array<std::atomic<float>, kMaxTracks> rmsSq_{}; // RMS 미터: 제곱합과 프레임 수
    std::array<std::atomic<uint32_t>, kMaxTracks> rmsN_{};
    std::atomic<float> meterMasterL_{0.0f}, meterMasterR_{0.0f};

    std::vector<float> capture_;
    std::atomic<int64_t> captureFrames_{0};
    std::atomic<bool> captureOn_{false};
    int64_t captureMax_ = 0;

    // ---- 병렬 처리. 작업 배분은 64비트 청구 값 하나로 한다:
    // 세대(28비트) | 프레임(15비트) | 작업 수(7비트) | 다음 인덱스(7비트). 늦게 끝난 작업 스레드가
    // 다음 블록의 작업을 잘못 가져가지 않도록 CAS로 세대를 함께 확인한다.
    std::vector<std::thread> workers_;
    std::vector<std::unique_ptr<std::atomic<bool>>> workerExited_;
    std::atomic<uint32_t> workGen_{0};
    std::atomic<bool> workerStop_{false};
    std::atomic<bool> workerRealtime_{false};
    std::atomic<int> workerRtApplied_{0};
    // atomic<Track*>: runTasks()는 CAS로 청구를 확정하기 전에 tasks_[i]를 추측해서 먼저 읽는다(아래 참고).
    // CAS가 실패하면 그 읽기는 버려지는데, 버려지더라도 같은 자리를 다른 스레드가 다음 세대로 동시에 덮어쓸 수
    // 있어 평범한 포인터로는 데이터 경쟁(UB)이다. relaxed atomic으로 읽고 쓰면 그 경쟁이 사라지고(대부분의
    // ABI에서 평범한 포인터 적재·저장과 같은 기계어), 실제 올바름은 그 뒤에 성공하는 claim_의 획득·해제 CAS가
    // 보장한다(성공한 CAS는 그 사이 아무도 claim_을 바꾸지 않았다는 뜻이고, tasks_[]는 claim_을 바꾸기 전에
    // 세대마다 한 번만 쓰이므로 성공했을 때 읽은 값은 항상 그 세대의 값이다).
    std::array<std::atomic<Track*>, kMaxTracks> tasks_{};
    std::atomic<uint64_t> claim_{0};
    uint32_t blockGen_ = 0;
    std::atomic<bool> forceDeadline_{false};
    std::atomic<bool> audioHelps_{true};
    std::atomic<double> deadlineFraction_{0.75};
};

} // namespace sonaria
