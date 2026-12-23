# sfizz 1.2.3 FilePool.cpp의 오프라인 대기 결함 수정(ARCHITECTURE_DECISIONS AD-41).
#
# waitForBackgroundLoading()은 이미 배정된 읽기 작업만 기다린다. 음이 시작되면 요청은 먼저 filesToLoad 대기열에 들어가고
# 배정은 dispatchThread가 한다. 그 스레드가 늦게 깨면 오프라인 렌더가 기다리지 않고 지나가 음이 미리 읽은 8192표본에서 끝난다.
# 대기열에 남은 요청을 여기서 배정한 뒤 기다리게 한다. 이 함수는 오프라인(freewheeling) 렌더와 로드·정리 때만 불린다.
#
# 원본 폴더는 고치지 않는다. 사본을 빌드 폴더에 만들어 sfizz_internal의 소스를 바꿔 끼운다.
function(sonaria_patch_sfizz_filepool)
  set(orig "${SONARIA_SFIZZ_SOURCE_DIR}/src/sfizz/FilePool.cpp")
  set(out "${CMAKE_BINARY_DIR}/sonaria_sfizz_patched/FilePool.cpp")
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${orig}")
  file(READ "${orig}" text)
  string(REPLACE "\r\n" "\n" text "${text}")
  set(find [==[void sfz::FilePool::waitForBackgroundLoading() noexcept
{
    std::lock_guard<std::mutex> guard { loadingJobsMutex };
]==])
  set(add [==[
    // SONARIA: 아직 배정되지 않은 요청도 기다린다. dispatchingJob()과 같은 잠금 아래에서 같은 방식으로 배정한다.
    QueuedFileData queuedData;
    while (filesToLoad->try_pop(queuedData)) {
        if (!queuedData.id.expired())
            loadingJobs.push_back(
                threadPool->enqueue([this](const QueuedFileData& data) { loadingJob(data); }, std::move(queuedData)));
    }
]==])
  string(FIND "${text}" "${find}" first)
  string(FIND "${text}" "${find}" last REVERSE)
  if(first EQUAL -1 OR NOT first EQUAL last)
    message(FATAL_ERROR "sfizz FilePool.cpp에서 고칠 자리를 정확히 한 번 찾지 못했습니다(${orig}). 고정 버전 1.2.3인지 확인하십시오")
  endif()
  string(REPLACE "${find}" "${find}${add}" text "${text}")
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
  target_include_directories(sfizz_internal PRIVATE "${SONARIA_SFIZZ_SOURCE_DIR}/src/sfizz")
  message(STATUS "SONARIA: sfizz FilePool.cpp 오프라인 대기 수정 적용")
endfunction()
