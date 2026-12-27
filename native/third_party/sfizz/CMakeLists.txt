# sfizz 1.2.3 격리 빌드. 이 디렉터리 범위에서만 C++17을 쓰고, SONARIA 엔진(C++20)에는 퍼지지 않는다.
# sfizz는 C++20에서 컴파일되지 않는다(Opcode.cpp의 u8 리터럴이 char8_t가 됨).
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# 버전 고정 검사는 최상위 CMakeLists.txt(의존성 찾기 전)에서 한다(cmake/SonariaSfizzPin.cmake).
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
# Windows의 std::filesystem은 좁은 문자열 경로를 ANSI 코드 페이지로 읽어 한글 경로의 SFZ와 샘플을 열지 못한다(Windows CI,
# STEP 3에서 확인). sfizz에 들어 있는 ghc::filesystem은 UTF-8로 읽는다. ghc/fs_std.hpp가 std 대신 ghc를 고르는 조건은 이
# 매크로뿐이고, sfizz의 모든 대상과 아래 대상이 같은 구현을 쓰도록 디렉터리 전체에 건다. 소스는 고치지 않는다.
if(WIN32)
  add_compile_definitions(__MAC_OS_X_VERSION_MIN_REQUIRED=101400)
endif()
add_subdirectory(${SONARIA_SFIZZ_SOURCE_DIR} ${CMAKE_BINARY_DIR}/sfizz EXCLUDE_FROM_ALL)
include(${CMAKE_CURRENT_SOURCE_DIR}/../../../cmake/SonariaSfizzPatch.cmake)
sonaria_patch_sfizz_filepool()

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
