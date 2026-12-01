# sfizz 1.2.3 격리 빌드. 이 디렉터리 범위에서만 C++17을 쓰고, SONARIA 엔진(C++20)에는 퍼지지 않는다.
# sfizz는 C++20에서 컴파일되지 않는다(Opcode.cpp의 u8 리터럴이 char8_t가 됨).
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# ---- 버전 고정(STEP 1 결정): sfizz 1.2.3, 커밋 4e70dc0. 다른 소스면 구성 단계에서 멈춘다.
set(SONARIA_SFIZZ_PINNED_VERSION "1.2.3")
set(SONARIA_SFIZZ_PINNED_COMMIT "4e70dc0bef53b41f2853ed46e26f5911114c92d0")
file(READ "${SONARIA_SFIZZ_SOURCE_DIR}/CMakeLists.txt" _sfizz_top)
string(REGEX REPLACE "[ \t\r\n]+" " " _sfizz_top "${_sfizz_top}")
string(REGEX MATCH "project\\(libsfizz [^)]*VERSION ([0-9]+[.][0-9]+[.][0-9]+)" _m "${_sfizz_top}")
set(_sfizz_ver "${CMAKE_MATCH_1}")
if(NOT _sfizz_ver STREQUAL SONARIA_SFIZZ_PINNED_VERSION)
  message(FATAL_ERROR "sfizz 버전이 고정 버전과 다릅니다: '${_sfizz_ver}' (필요: ${SONARIA_SFIZZ_PINNED_VERSION})")
endif()
set(_sfizz_commit "")
find_package(Git QUIET)
if(GIT_FOUND AND EXISTS "${SONARIA_SFIZZ_SOURCE_DIR}/.git")
  execute_process(COMMAND "${GIT_EXECUTABLE}" -C "${SONARIA_SFIZZ_SOURCE_DIR}" rev-parse HEAD
                  OUTPUT_VARIABLE _sfizz_commit OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
  if(NOT _sfizz_commit STREQUAL SONARIA_SFIZZ_PINNED_COMMIT)
    message(FATAL_ERROR "sfizz 커밋이 고정 커밋과 다릅니다: '${_sfizz_commit}' (필요: ${SONARIA_SFIZZ_PINNED_COMMIT})")
  endif()
  message(STATUS "SONARIA: sfizz ${_sfizz_ver} 커밋 ${_sfizz_commit} 확인(고정 버전 일치)")
else()
  message(STATUS "SONARIA: sfizz ${_sfizz_ver} 확인(.git이 없어 커밋은 확인하지 못함)")
endif()
set(SONARIA_SFIZZ_COMMIT "${_sfizz_commit}" CACHE INTERNAL "확인한 sfizz 커밋")
# sfizz의 SfizzConfig.cmake는 set(CMAKE_CXX_STANDARD 14 CACHE ...)를 호출한다. sfizz가 선언한 최소 버전(3.13)에서는
# CMP0126이 OLD라 이 캐시 설정이 위의 일반 변수를 지워 C++14로 빌드된다. 이 디렉터리 범위에서만 NEW로 두어 17을 유지한다.
set(CMAKE_POLICY_DEFAULT_CMP0126 NEW)
set(SFIZZ_JACK OFF CACHE BOOL "" FORCE)
set(SFIZZ_RENDER OFF CACHE BOOL "" FORCE)
set(SFIZZ_SHARED OFF CACHE BOOL "" FORCE)
set(SFIZZ_TESTS OFF CACHE BOOL "" FORCE)
set(SFIZZ_BENCHMARKS OFF CACHE BOOL "" FORCE)
set(SFIZZ_DEMOS OFF CACHE BOOL "" FORCE)
set(SFIZZ_DEVTOOLS OFF CACHE BOOL "" FORCE)
set(ENABLE_LTO OFF CACHE BOOL "" FORCE)
# sfizz 1.2.3 SfizzDeps.cmake는 SFIZZ_USE_SYSTEM_CXXOPTS=OFF일 때 sfizz::cxxopts ALIAS를 두 번 만든다.
# 옛 정책(CMP0107 OLD)에서는 조용히 넘어가지만 vcpkg 툴체인의 add_library 래퍼에서는 오류가 된다(Windows CI에서 확인).
# 소스를 고치지 않고, sfizz에 들어 있는 cxxopts를 "시스템 cxxopts"로 지정해 ALIAS가 한 번만 생기게 한다.
set(SFIZZ_USE_SYSTEM_CXXOPTS ON CACHE BOOL "" FORCE)
set(CXXOPTS_INCLUDE_DIR "${SONARIA_SFIZZ_SOURCE_DIR}/external/cxxopts" CACHE PATH "" FORCE)
add_subdirectory(${SONARIA_SFIZZ_SOURCE_DIR} ${CMAKE_BINARY_DIR}/sfizz EXCLUDE_FROM_ALL)

# SONARIA 쪽 sfizz 백엔드도 C++17로 빌드한다. 엔진과는 backend.hpp(C++17 호환)로만 연결된다.
add_library(sonaria_backend_sfizz STATIC ${SONARIA_ENGINE_DIR}/backend_sfizz.cpp)
target_include_directories(sonaria_backend_sfizz PUBLIC ${SONARIA_ENGINE_DIR} PRIVATE ${SONARIA_SFIZZ_SOURCE_DIR}/src)
target_link_libraries(sonaria_backend_sfizz PRIVATE sfizz::static PUBLIC sonaria_backend_common)
target_compile_definitions(sonaria_backend_sfizz PRIVATE SONARIA_SFIZZ_VERSION="1.2.3")
set_target_properties(sonaria_backend_sfizz PROPERTIES CXX_STANDARD 17 CXX_STANDARD_REQUIRED ON CXX_EXTENSIONS OFF)
if(MSVC)
  target_compile_options(sonaria_backend_sfizz PRIVATE /utf-8 /Zc:__cplusplus)
endif()

# sfizz 1.2.3 SfizzConfig.cmake는 MSVC에서 정적 C 런타임(/MT)을 강제한다. SONARIA와 vcpkg x64-windows 라이브러리는
# 동적 런타임(/MD)을 쓰므로 링크 시 RuntimeLibrary 불일치(LNK2038)가 난다(Windows CI에서 확인).
# sfizz 디렉터리 아래 모든 대상의 런타임만 동적으로 덮어쓴다(sfizz 소스는 고치지 않음).
function(sonaria_collect_targets dir out)
  get_property(tg DIRECTORY "${dir}" PROPERTY BUILDSYSTEM_TARGETS)
  get_property(subs DIRECTORY "${dir}" PROPERTY SUBDIRECTORIES)
  foreach(s IN LISTS subs)
    sonaria_collect_targets("${s}" st)
    list(APPEND tg ${st})
  endforeach()
  set(${out} ${tg} PARENT_SCOPE)
endfunction()
if(MSVC)
  sonaria_collect_targets("${SONARIA_SFIZZ_SOURCE_DIR}" sfizz_targets)
  foreach(tg IN LISTS sfizz_targets)
    get_target_property(tp ${tg} TYPE)
    if(NOT tp STREQUAL "INTERFACE_LIBRARY")
      set_property(TARGET ${tg} PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>DLL")
    endif()
  endforeach()
  list(LENGTH sfizz_targets n)
  message(STATUS "SONARIA: sfizz 대상 ${n}개의 MSVC 런타임을 /MD로 맞춤")
endif()
