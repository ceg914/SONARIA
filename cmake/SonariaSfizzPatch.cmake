# sfizz 1.2.3 FilePool.cpp의 오프라인 대기 결함 수정(ARCHITECTURE_DECISIONS AD-41).
#
# waitForBackgroundLoading()은 이미 배정된 읽기 작업만 기다린다. 음이 시작되면 요청은 먼저 filesToLoad 대기열에 들어가고
# 배정은 dispatchThread가 한다. 그 스레드가 늦게 깨면 오프라인 렌더가 기다리지 않고 지나가 음이 미리 읽은 8192표본에서 끝난다.
# 대기열에 남은 요청을 여기서 배정한 뒤 기다리게 한다. 이 함수는 오프라인(freewheeling) 렌더와 로드·정리 때만 불린다.
#
# 두 번째 수정(AD-42): 샘플을 못 읽어도 sfizz는 아무 말 없이 넘어간다. 못 읽은 횟수를 세어 SONARIA 백엔드가 알 수 있게 한다.
# FilePool에 멤버를 더하면 이 헤더를 쓰는 다른 파일과 구조가 어긋나므로 세는 곳은 이 파일 안의 변수로 둔다.
# - 로드와 음 시작은 백엔드를 부른 스레드에서 일어나므로 스레드별 변수에 바로 센다.
# - 나머지 읽기는 sfizz의 작업 스레드가 하므로 파일 풀별로 모았다가, 렌더 스레드가 waitForBackgroundLoading()에서 옮긴다.
#
# 세 번째 수정(AD-42): 읽기 대기열(256칸)이 가득 차면 sfizz는 음을 거절하는데, 초기화하다 만 음을 그대로 렌더해 단정문에 걸리고
# 프로세스가 죽는다(sfizz는 배포 빌드에서도 단정문을 켜 둔다). 거절하지 않고 넘친 요청을 따로 담아 배정할 때 함께 꺼낸다.
#
# 원본 폴더는 고치지 않는다. 사본을 빌드 폴더에 만들어 sfizz_internal의 소스를 바꿔 끼운다.
function(_sonaria_replace_once find with)
  string(FIND "${text}" "${find}" first)
  string(FIND "${text}" "${find}" last REVERSE)
  if(first EQUAL -1 OR NOT first EQUAL last)
    message(FATAL_ERROR "sfizz FilePool.cpp에서 고칠 자리를 정확히 한 번 찾지 못했습니다(${orig}). 고정 버전 1.2.3인지 확인하십시오: ${find}")
  endif()
  string(REPLACE "${find}" "${with}" text "${text}")
  set(text "${text}" PARENT_SCOPE)
endfunction()

function(sonaria_patch_sfizz_filepool)
  set(orig "${SONARIA_SFIZZ_SOURCE_DIR}/src/sfizz/FilePool.cpp")
  set(out "${CMAKE_BINARY_DIR}/sonaria_sfizz_patched/FilePool.cpp")
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${orig}")
  file(READ "${orig}" text)
  string(REPLACE "\r\n" "\n" text "${text}")

  # 1. 오프라인 대기(AD-41)와, 기다린 뒤 이 풀의 실패를 렌더 스레드로 옮기기(AD-42)
  set(a [==[void sfz::FilePool::waitForBackgroundLoading() noexcept
{
    std::lock_guard<std::mutex> guard { loadingJobsMutex };

    for (auto& job : loadingJobs)
        job.wait();

    loadingJobs.clear();
}]==])
  set(b [==[void sfz::FilePool::waitForBackgroundLoading() noexcept
{
    std::lock_guard<std::mutex> guard { loadingJobsMutex };
    // SONARIA: 아직 배정되지 않은 요청도 기다린다. dispatchingJob()과 같은 잠금 아래에서 같은 방식으로 배정한다.
    QueuedFileData queuedData;
    while (filesToLoad->try_pop(queuedData)) {
        if (!queuedData.id.expired())
            loadingJobs.push_back(
                threadPool->enqueue([this](const QueuedFileData& data) { loadingJob(data); }, std::move(queuedData)));
    }
    for (auto& request : sonariaTakeOverflow(this))
        loadingJobs.push_back(threadPool->enqueue([this](const QueuedFileData& data) { loadingJob(data); },
            QueuedFileData { request.first, request.second }));

    for (auto& job : loadingJobs)
        job.wait();

    loadingJobs.clear();
    sonariaCollectUnread(this);
}]==])
  _sonaria_replace_once("${a}" "${b}")

  # 2. 세는 곳
  set(a [==[using namespace std::placeholders;
]==])
  set(b [==[using namespace std::placeholders;

// ---- SONARIA: 못 읽은 샘플 세기(AD-42)
#include "backend_sfizz.hpp"
#include <atomic>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <utility>
#include <vector>
namespace {
struct SonariaCounts {
    std::set<std::string> missing;
    int unread = 0;
    std::string file;
    std::string loading; // 지금 로드 중인 파일
};
thread_local SonariaCounts sonariaCounts;
thread_local bool sonariaAny = false; // 실패가 없으면 위 변수에 손대지 않는다

std::mutex sonariaUnreadMutex;
std::atomic<int> sonariaUnreadPools { 0 };
std::map<const void*, std::pair<int, std::string>> sonariaUnread; // 파일 풀별: 횟수, 처음 실패한 파일

void sonariaMissing(const std::string& file)
{
    sonariaCounts.missing.insert(file);
    if (sonariaCounts.file.empty())
        sonariaCounts.file = file;
    sonariaAny = true;
}

void sonariaAddUnread(const void* pool, const std::string& file)
{
    std::lock_guard<std::mutex> guard { sonariaUnreadMutex };
    auto& entry = sonariaUnread[pool];
    if (entry.first++ == 0)
        entry.second = file;
    sonariaUnreadPools = static_cast<int>(sonariaUnread.size());
}

void sonariaCollectUnread(const void* pool)
{
    if (sonariaUnreadPools == 0)
        return;
    std::lock_guard<std::mutex> guard { sonariaUnreadMutex };
    const auto it = sonariaUnread.find(pool);
    if (it == sonariaUnread.end())
        return;
    sonariaCounts.unread += it->second.first;
    if (sonariaCounts.file.empty())
        sonariaCounts.file = it->second.second;
    sonariaAny = true;
    sonariaUnread.erase(it);
    sonariaUnreadPools = static_cast<int>(sonariaUnread.size());
}

// 대기열이 넘쳤을 때만 쓴다
using SonariaRequest = std::pair<std::weak_ptr<sfz::FileId>, sfz::FileData*>;
std::mutex sonariaOverflowMutex;
std::atomic<int> sonariaOverflowPools { 0 };
std::map<const void*, std::vector<SonariaRequest>> sonariaOverflow; // 파일 풀별

void sonariaAddOverflow(const void* pool, const std::shared_ptr<sfz::FileId>& id, sfz::FileData* data)
{
    std::lock_guard<std::mutex> guard { sonariaOverflowMutex };
    sonariaOverflow[pool].emplace_back(id, data);
    sonariaOverflowPools = static_cast<int>(sonariaOverflow.size());
}

std::vector<SonariaRequest> sonariaTakeOverflow(const void* pool)
{
    std::vector<SonariaRequest> taken;
    if (sonariaOverflowPools == 0)
        return taken;
    std::lock_guard<std::mutex> guard { sonariaOverflowMutex };
    const auto it = sonariaOverflow.find(pool);
    if (it != sonariaOverflow.end()) {
        taken = std::move(it->second);
        sonariaOverflow.erase(it);
        sonariaOverflowPools = static_cast<int>(sonariaOverflow.size());
    }
    return taken;
}
}

sonaria::SampleFailures sonaria::takeSfizzFailures()
{
    SampleFailures f;
    if (!sonariaAny)
        return f;
    f.missing = static_cast<int>(sonariaCounts.missing.size());
    f.unread = sonariaCounts.unread;
    f.file = sonariaCounts.file;
    sonariaCounts = SonariaCounts {};
    sonariaAny = false;
    return f;
}
// ---- SONARIA 끝
]==])
  _sonaria_replace_once("${a}" "${b}")

  # 3. 로드: 앞부분이 머리말의 길이보다 짧은 파일
  set(a [==[        reader.readNextBlock(output.channelWriter(0), numFrames);
]==])
  set(b [==[        if (reader.readNextBlock(output.channelWriter(0), numFrames) < numFrames)
            sonariaMissing(sonariaCounts.loading);
]==])
  _sonaria_replace_once("${a}" "${b}")
  set(a [==[        reader.readNextBlock(tempReadBuffer.data(), numFrames);
]==])
  set(b [==[        if (reader.readNextBlock(tempReadBuffer.data(), numFrames) < numFrames)
            sonariaMissing(sonariaCounts.loading);
]==])
  _sonaria_replace_once("${a}" "${b}")

  # 4. 로드: 없는 파일, 쓸 수 없는 파일(sfizz는 그 region을 지우고 넘어간다)
  set(a [==[        fileId = FileId(std::move(filename), fileId.isReverse());
    return result;
]==])
  set(b [==[        fileId = FileId(std::move(filename), fileId.isReverse());
    else
        sonariaMissing(fileId.filename());
    return result;
]==])
  _sonaria_replace_once("${a}" "${b}")
  set(a [==[    AudioReaderPtr reader = createAudioReader(file, fileId.isReverse());
    return getReaderInformation(reader.get());
]==])
  set(b [==[    sonariaCounts.loading = fileId.filename();
    AudioReaderPtr reader = createAudioReader(file, fileId.isReverse());
    auto information = getReaderInformation(reader.get());
    if (!information || reader->frames() < 1 || reader->sampleRate() < 1) // AIFF는 샘플레이트가 0으로 읽혀 소리가 나지 않는다
        sonariaMissing(fileId.filename());
    return information;
]==])
  _sonaria_replace_once("${a}" "${b}")

  # 5. 음 시작: 대기열이 가득 차면 거절하지 않고 담아 둔다. 배정 스레드와 waitForBackgroundLoading()이 꺼낸다
  set(a [==[            DBG("[sfizz] Could not enqueue the file to load for " << fileId << " (queue capacity " << filesToLoad->capacity() << ")");
            return {};
]==])
  set(b [==[            sonariaAddOverflow(this, fileId, &preloaded->second);
]==])
  _sonaria_replace_once("${a}" "${b}")
  set(a [==[        // Clear finished jobs
]==])
  set(b [==[        for (auto& request : sonariaTakeOverflow(this))
            loadingJobs.push_back(threadPool->enqueue([this](const QueuedFileData& data) { loadingJob(data); },
                QueuedFileData { request.first, request.second }));

        // Clear finished jobs
]==])
  _sonaria_replace_once("${a}" "${b}")

  # 6. 나머지 읽기. 이미 다 읽어 둔 파일이면 다시 읽지 못해도 소리는 온전하다
  set(a [==[ with code " << readError << ": " << readError.message());
        return;
]==])
  set(b [==[ with code " << readError << ": " << readError.message());
        const auto status = data.data->status.load();
        if (status == FileData::Status::Preloaded || status == FileData::Status::Invalid)
            sonariaAddUnread(this, id->filename());
        return;
]==])
  _sonaria_replace_once("${a}" "${b}")
  set(a [==[ is stuck on Invalid? Leaving the load");
            return;
]==])
  set(b [==[ is stuck on Invalid? Leaving the load");
            sonariaAddUnread(this, id->filename());
            return;
]==])
  _sonaria_replace_once("${a}" "${b}")
  set(a [==[    streamFromFile(*reader, data.data->fileData, &data.data->availableFrames);
]==])
  set(b [==[    streamFromFile(*reader, data.data->fileData, &data.data->availableFrames);
    if (static_cast<int64_t>(data.data->availableFrames.load()) <= data.data->information.end)
        sonariaAddUnread(this, id->filename());
]==])
  _sonaria_replace_once("${a}" "${b}")

  # 7. 풀이 사라지면 남은 기록도 지운다(다음 풀이 같은 주소를 쓸 수 있다)
  set(a [==[    for (auto& job : loadingJobs)
        job.wait();
}

bool sfz::FilePool::checkSample(]==])
  set(b [==[    for (auto& job : loadingJobs)
        job.wait();
    sonariaTakeOverflow(this);
    std::lock_guard<std::mutex> guard { sonariaUnreadMutex };
    sonariaUnread.erase(this);
    sonariaUnreadPools = static_cast<int>(sonariaUnread.size());
}

bool sfz::FilePool::checkSample(]==])
  _sonaria_replace_once("${a}" "${b}")

  set(old "")
  if(EXISTS "${out}")
    file(READ "${out}" old)
  endif()
  if(NOT old STREQUAL text)
    file(WRITE "${out}" "${text}")
  endif()

  get_target_property(sources sfizz_internal SOURCES)
  set(kept ${sources})
  list(FILTER kept EXCLUDE REGEX "(^|/)FilePool\\.cpp$")
  list(LENGTH sources n_all)
  list(LENGTH kept n_kept)
  math(EXPR removed "${n_all} - ${n_kept}")
  if(NOT removed EQUAL 1)
    message(FATAL_ERROR "sfizz_internal의 소스에서 FilePool.cpp를 정확히 하나 찾지 못했습니다(${removed}개)")
  endif()
  set_property(TARGET sfizz_internal PROPERTY SOURCES ${kept} "${out}")
  target_include_directories(sfizz_internal PRIVATE "${SONARIA_SFIZZ_SOURCE_DIR}/src/sfizz" "${SONARIA_ENGINE_DIR}")
  message(STATUS "SONARIA: sfizz FilePool.cpp 수정 적용(오프라인 대기, 못 읽은 샘플 세기, 대기열 초과)")
endfunction()
