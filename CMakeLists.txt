# SONARIA 네이티브 오디오 엔진(STEP 2 정식 통합).
# STEP 0/0.5 PoC(prototypes/step0/native)를 native/로 옮겼다. 같은 엔진 소스로 두 Python 모듈을 만든다.
#   sonaria_native : 앱이 쓰는 제품 모듈
#   sonaria_poc    : STEP 0/0.5 회귀 시험용 호환 모듈(같은 소스, 이름만 다름)
# 사용 예(Linux):
#   cmake -S . -B build/native -G Ninja -DCMAKE_BUILD_TYPE=Release \
#         -DSONARIA_SFIZZ_SOURCE_DIR=<sfizz-1.2.3> -DSONARIA_LIQUIDSFZ_SOURCE_DIR=<liquidsfz> \
#         -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
# Windows(MSVC + vcpkg) 절차는 docs/AUDIO_ENGINE.md와 .github/workflows/sonaria-windows-msvc.yml 참고.
cmake_minimum_required(VERSION 3.21)
project(sonaria_native LANGUAGES C CXX)

# 우리 코드는 대상별로 C++20을 지정한다. 전역 CMAKE_CXX_STANDARD를 20으로 두면
# sfizz 1.2.3이 C++20에서 컴파일되지 않는다(u8 리터럴이 char8_t가 됨, Opcode.cpp).
set(SONARIA_CXX_STANDARD 20)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
set(SONARIA_ENGINE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/native/engine)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

option(SONARIA_WITH_FLUIDSYNTH "FluidSynth 백엔드" ON)
option(SONARIA_WITH_PORTAUDIO "PortAudio 출력" ON)
set(SONARIA_SFIZZ_SOURCE_DIR "" CACHE PATH "sfizz 소스 경로(서브모듈 포함). 비우면 sfizz 제외")
set(SONARIA_LIQUIDSFZ_SOURCE_DIR "" CACHE PATH "liquidsfz 소스 경로. 비우면 liquidsfz 제외")
option(SONARIA_BUILD_PYTHON "pybind11 모듈" ON)
option(SONARIA_BUILD_TESTS "C++ 시험 실행 파일" ON)

if(SONARIA_SFIZZ_SOURCE_DIR)
  include(${CMAKE_CURRENT_SOURCE_DIR}/cmake/SonariaSfizzPin.cmake)
endif()

find_package(PkgConfig QUIET)

# 엔진·바인딩 소스 해시: 두 Python 모듈이 같은 소스로 빌드됐는지 build_info()로 확인한다(S2-04a).
file(GLOB SONARIA_HASHED_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/native/engine/*.cpp ${CMAKE_CURRENT_SOURCE_DIR}/native/engine/*.hpp
     ${CMAKE_CURRENT_SOURCE_DIR}/native/bindings/*.cpp)
list(SORT SONARIA_HASHED_SOURCES)
set(_sonaria_cat "")
foreach(f IN LISTS SONARIA_HASHED_SOURCES)
  file(SHA256 ${f} _h)
  string(APPEND _sonaria_cat "${_h}")
endforeach()
string(SHA256 SONARIA_SOURCE_HASH "${_sonaria_cat}")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${SONARIA_HASHED_SOURCES})

# 백엔드 공용 코드(C++17): C++20 엔진과 C++17 sfizz 백엔드가 함께 쓴다
add_library(sonaria_backend_common STATIC native/engine/backend_common.cpp)
target_include_directories(sonaria_backend_common PUBLIC native/engine)
set_target_properties(sonaria_backend_common PROPERTIES CXX_STANDARD 17 CXX_STANDARD_REQUIRED ON CXX_EXTENSIONS OFF)
if(MSVC)
  target_compile_options(sonaria_backend_common PRIVATE /utf-8)
endif()

add_library(sonaria_engine STATIC
  native/engine/tempo_map.cpp
  native/engine/backends.cpp
  native/engine/sf_subset.cpp
  native/engine/synth.cpp
  native/engine/engine.cpp
  native/engine/engine_mix.cpp
  native/engine/effects.cpp
  native/engine/effects_dsp.cpp
  native/engine/device.cpp)
target_include_directories(sonaria_engine PUBLIC native/engine)
set_target_properties(sonaria_engine PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD} CXX_STANDARD_REQUIRED ON)
if(MSVC)
  target_compile_options(sonaria_engine PRIVATE /W4 /utf-8 /permissive- /Zc:__cplusplus)
else()
  target_compile_options(sonaria_engine PRIVATE -Wall -Wextra -Wno-unused-parameter)
endif()
find_package(Threads REQUIRED)
target_link_libraries(sonaria_engine PUBLIC Threads::Threads sonaria_backend_common)

# ---- FluidSynth
if(SONARIA_WITH_FLUIDSYNTH)
  # Linux는 pkg-config를 먼저 쓴다. Ubuntu 24.04의 FluidSynth CMake 설정은 fluidsynth 실행 파일이 없으면
  # (libfluidsynth-dev만 설치한 경우) 구성 오류를 낸다. Windows(vcpkg)는 CMake 설정을 쓴다.
  if(NOT WIN32 AND PkgConfig_FOUND)
    pkg_check_modules(FLUIDSYNTH IMPORTED_TARGET fluidsynth)
  endif()
  if(TARGET PkgConfig::FLUIDSYNTH)
    target_link_libraries(sonaria_engine PRIVATE PkgConfig::FLUIDSYNTH)
  else()
    find_package(FluidSynth CONFIG REQUIRED)
    target_link_libraries(sonaria_engine PRIVATE FluidSynth::libfluidsynth)
  endif()
  target_compile_definitions(sonaria_engine PUBLIC SONARIA_WITH_FLUIDSYNTH=1)
endif()

# ---- PortAudio
if(SONARIA_WITH_PORTAUDIO)
  find_package(portaudio CONFIG QUIET)
  if(TARGET portaudio)
    target_link_libraries(sonaria_engine PRIVATE portaudio)
  elseif(TARGET portaudio_static)
    target_link_libraries(sonaria_engine PRIVATE portaudio_static)
  else()
    pkg_check_modules(PORTAUDIO REQUIRED IMPORTED_TARGET portaudio-2.0)
    target_link_libraries(sonaria_engine PRIVATE PkgConfig::PORTAUDIO)
  endif()
  target_compile_definitions(sonaria_engine PUBLIC SONARIA_WITH_PORTAUDIO=1)
endif()

# ---- sfizz (원본 1.2.3 소스를 C++17로 격리한 하위 디렉터리에서 빌드, 정적 링크)
if(SONARIA_SFIZZ_SOURCE_DIR)
  add_subdirectory(native/third_party/sfizz)
  target_link_libraries(sonaria_engine PRIVATE sonaria_backend_sfizz)
  target_compile_definitions(sonaria_engine PUBLIC SONARIA_WITH_SFIZZ=1)
endif()

# ---- liquidsfz (lib/*.cc만 직접 컴파일, libsndfile 필요). Windows는 이식하지 않는다(STEP 2 결정).
if(SONARIA_LIQUIDSFZ_SOURCE_DIR)
  file(GLOB LIQUIDSFZ_SOURCES ${SONARIA_LIQUIDSFZ_SOURCE_DIR}/lib/*.cc)
  add_library(liquidsfz_static STATIC ${LIQUIDSFZ_SOURCES})
  set_target_properties(liquidsfz_static PROPERTIES CXX_STANDARD 17)
  target_include_directories(liquidsfz_static PUBLIC ${SONARIA_LIQUIDSFZ_SOURCE_DIR}/lib)
  find_package(SndFile CONFIG QUIET)
  if(TARGET SndFile::sndfile)
    target_link_libraries(liquidsfz_static PUBLIC SndFile::sndfile)
  else()
    pkg_check_modules(SNDFILE REQUIRED IMPORTED_TARGET sndfile)
    target_link_libraries(liquidsfz_static PUBLIC PkgConfig::SNDFILE)
  endif()
  target_link_libraries(sonaria_engine PRIVATE liquidsfz_static)
  target_compile_definitions(sonaria_engine PUBLIC SONARIA_WITH_LIQUIDSFZ=1 PRIVATE SONARIA_LIQUIDSFZ_VERSION="0.4.2")
endif()

# ---- Python 모듈: 제품(sonaria_native)과 STEP 0 호환(sonaria_poc). 바인딩 소스와 엔진 라이브러리를 공유한다.
if(SONARIA_BUILD_PYTHON)
  find_package(Python 3.10 COMPONENTS Interpreter Development.Module REQUIRED)
  find_package(pybind11 CONFIG REQUIRED)
  foreach(mod sonaria_native sonaria_poc)
    pybind11_add_module(${mod} native/bindings/module.cpp)
    target_link_libraries(${mod} PRIVATE sonaria_engine)
    target_compile_definitions(${mod} PRIVATE SONARIA_MODULE_NAME=${mod} SONARIA_SOURCE_HASH="${SONARIA_SOURCE_HASH}")
    set_target_properties(${mod} PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD} CXX_STANDARD_REQUIRED ON)
    if(MSVC)
      target_compile_options(${mod} PRIVATE /utf-8)
    endif()
  endforeach()
endif()

# ---- C++ 시험
if(SONARIA_BUILD_TESTS)
  enable_testing()
  add_executable(test_tempo_map native/tests/test_tempo_map.cpp)
  target_link_libraries(test_tempo_map PRIVATE sonaria_engine)
  add_test(NAME tempo_map COMMAND test_tempo_map)

  add_executable(test_engine_core native/tests/test_engine_core.cpp)
  target_link_libraries(test_engine_core PRIVATE sonaria_engine)
  add_test(NAME engine_core COMMAND test_engine_core)

  # STEP 5: 자동화와 자체 신시사이저가 블록 크기·스레드 수와 상관없이 같은 결과를 내는지
  add_executable(test_automation_synth native/tests/test_automation_synth.cpp)
  target_link_libraries(test_automation_synth PRIVATE sonaria_engine)
  set_target_properties(test_automation_synth PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})
  add_test(NAME automation_synth COMMAND test_automation_synth)

  add_executable(test_compensation native/tests/test_compensation.cpp)
  target_link_libraries(test_compensation PRIVATE sonaria_engine)
  add_test(NAME compensation COMMAND test_compensation)

  # STEP 2: 음 소유 해제, 재생 중 편집, 메트로놈·카운트인, 미터, 오디오 클립, 마감 초과 정책
  add_executable(test_step2_engine native/tests/test_step2_engine.cpp)
  target_link_libraries(test_step2_engine PRIVATE sonaria_engine)
  add_test(NAME step2_engine COMMAND test_step2_engine)
  # 벽시계로 콜백 시간을 재는 시험이라 다른 시험과 겹치지 않게 돌린다(TD-82). 기준은 그대로다.
  set_tests_properties(step2_engine PROPERTIES RUN_SERIAL TRUE)

  # STEP 2 ADDENDUM: 인서트 이펙터 체인(DSP 정확성, 바이패스, 독립성, 용량·지연 거부, 구조 변경 스트레스)
  add_executable(test_effects native/tests/test_effects.cpp)
  target_link_libraries(test_effects PRIVATE sonaria_engine)
  add_test(NAME effects COMMAND test_effects)

  # STEP 8: 버스·센드, 지연 보정, 믹싱 이펙터, 음량 측정
  add_executable(test_mix native/tests/test_mix.cpp)
  target_link_libraries(test_mix PRIVATE sonaria_engine)
  add_test(NAME mix COMMAND test_mix)

  # ENGINE-S1(TD-71): 작업 스레드 진입·정지·해제의 순서
  add_executable(test_engine_shutdown native/tests/test_engine_shutdown.cpp)
  target_link_libraries(test_engine_shutdown PRIVATE sonaria_engine ${CMAKE_DL_LIBS})
  add_test(NAME engine_shutdown COMMAND test_engine_shutdown)
  set_tests_properties(engine_shutdown PROPERTIES TIMEOUT 120)

  # ENGINE-S1.1(TD-81): 진행 중인 호출과 종료의 순서
  add_executable(test_engine_concurrency native/tests/test_engine_concurrency.cpp)
  target_link_libraries(test_engine_concurrency PRIVATE sonaria_engine)
  add_test(NAME engine_concurrency COMMAND test_engine_concurrency)
  set_tests_properties(engine_concurrency PROPERTIES TIMEOUT 120)

  set_target_properties(test_tempo_map test_engine_core test_compensation test_step2_engine test_effects test_mix
                        test_engine_shutdown test_engine_concurrency PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})

  # ASan 스트레스(S2A-10): 같은 체인 교체 시나리오를 AddressSanitizer로 빌드해 UAF·이중 해제를 잡는다.
  # Linux + GCC/Clang 전용(MSVC ASan은 CI 환경이 달라 범위 밖). 느릴 수 있어 다른 타깃과 분리한다.
  #
  # sonaria_engine 자체가 아니라 sonaria_engine_asan(아래)에 링크한다: test_effects.cpp 하나만
  # -fsanitize=address로 컴파일해 계측 안 된 sonaria_engine.a(effects.cpp·engine.cpp 등, 실제 경쟁이
  # 일어나는 곳)에 링크하면 ASan이 그 안의 메모리 접근을 전혀 검사하지 못한다(검토 중 찾음: 이 상태로는
  # "ASan 클린"이 이름이 말하는 것을 확인하지 못한다). test_effects.cpp는 testpulse 백엔드만 쓰므로
  # FluidSynth·sfizz·liquidsfz 없이 엔진 소스만 다시 컴파일해도 된다(PortAudio는 null 장치 경로에 필요).
  if(CMAKE_SYSTEM_NAME STREQUAL "Linux" AND NOT MSVC)
    add_library(sonaria_engine_asan STATIC
      native/engine/tempo_map.cpp
      native/engine/backends.cpp
      native/engine/sf_subset.cpp
      native/engine/synth.cpp
      native/engine/engine.cpp
      native/engine/engine_mix.cpp
      native/engine/effects.cpp
      native/engine/effects_dsp.cpp
      native/engine/device.cpp)
    target_include_directories(sonaria_engine_asan PUBLIC native/engine)
    set_target_properties(sonaria_engine_asan PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD} CXX_STANDARD_REQUIRED ON)
    target_compile_options(sonaria_engine_asan PRIVATE -Wall -Wextra -Wno-unused-parameter
                           -fsanitize=address -fno-omit-frame-pointer -g -O1)
    target_link_options(sonaria_engine_asan PUBLIC -fsanitize=address)
    target_link_libraries(sonaria_engine_asan PUBLIC Threads::Threads sonaria_backend_common)
    if(SONARIA_WITH_PORTAUDIO)
      if(TARGET portaudio)
        target_link_libraries(sonaria_engine_asan PRIVATE portaudio)
      elseif(TARGET portaudio_static)
        target_link_libraries(sonaria_engine_asan PRIVATE portaudio_static)
      elseif(TARGET PkgConfig::PORTAUDIO)
        target_link_libraries(sonaria_engine_asan PRIVATE PkgConfig::PORTAUDIO)
      endif()
      target_compile_definitions(sonaria_engine_asan PUBLIC SONARIA_WITH_PORTAUDIO=1)
    endif()

    add_executable(test_effects_asan native/tests/test_effects.cpp)
    target_link_libraries(test_effects_asan PRIVATE sonaria_engine_asan)
    target_compile_options(test_effects_asan PRIVATE -fsanitize=address -fno-omit-frame-pointer -g -O1)
    target_link_options(test_effects_asan PRIVATE -fsanitize=address)
    set_target_properties(test_effects_asan PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})
    add_test(NAME effects_asan COMMAND test_effects_asan)
    set_tests_properties(effects_asan PROPERTIES ENVIRONMENT "ASAN_OPTIONS=detect_leaks=1:halt_on_error=1")

    # ENGINE-S1(TD-71): 같은 종료 시험의 ASan판
    add_executable(test_engine_shutdown_asan native/tests/test_engine_shutdown.cpp)
    target_link_libraries(test_engine_shutdown_asan PRIVATE sonaria_engine_asan)
    target_compile_options(test_engine_shutdown_asan PRIVATE -fsanitize=address -fno-omit-frame-pointer -g -O1)
    target_link_options(test_engine_shutdown_asan PRIVATE -fsanitize=address)
    set_target_properties(test_engine_shutdown_asan PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})
    add_test(NAME engine_shutdown_asan COMMAND test_engine_shutdown_asan)
    set_tests_properties(engine_shutdown_asan PROPERTIES TIMEOUT 300
                         ENVIRONMENT "ASAN_OPTIONS=detect_leaks=1:halt_on_error=1")

    # ENGINE-S1.1(TD-81): 같은 동시성 시험의 ASan판
    add_executable(test_engine_concurrency_asan native/tests/test_engine_concurrency.cpp)
    target_link_libraries(test_engine_concurrency_asan PRIVATE sonaria_engine_asan)
    target_compile_options(test_engine_concurrency_asan PRIVATE -fsanitize=address -fno-omit-frame-pointer -g -O1)
    target_link_options(test_engine_concurrency_asan PRIVATE -fsanitize=address)
    set_target_properties(test_engine_concurrency_asan PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})
    add_test(NAME engine_concurrency_asan COMMAND test_engine_concurrency_asan)
    set_tests_properties(engine_concurrency_asan PROPERTIES TIMEOUT 300
                         ENVIRONMENT "ASAN_OPTIONS=detect_leaks=1:halt_on_error=1")
  endif()

  # C++ 표준 격리 확인(compile_commands.json 사용, Makefile/Ninja 생성기에서만)
  if(SONARIA_BUILD_PYTHON AND NOT CMAKE_CONFIGURATION_TYPES)
    add_test(NAME cxx_standard_isolation
             COMMAND ${Python_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tools/check_cxx_standards.py
                     ${CMAKE_BINARY_DIR}/compile_commands.json)
  endif()

  add_executable(sonaria_bench native/tests/sonaria_bench.cpp)
  target_link_libraries(sonaria_bench PRIVATE sonaria_engine)
  set_target_properties(sonaria_bench PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})

  # 오디오 콜백 경로의 동적 할당 계측
  # rt_alloc_probe: malloc 가로채기(glibc 전용, STEP 0.5). rt_alloc_probe_cxx: 전역 operator new/delete 교체(Windows·Linux)
  if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    add_executable(rt_alloc_probe native/tests/rt_alloc_probe.cpp)
    set_target_properties(rt_alloc_probe PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})
    target_link_libraries(rt_alloc_probe PRIVATE sonaria_engine)
    if(TARGET FluidSynth::libfluidsynth)
      target_link_libraries(rt_alloc_probe PRIVATE FluidSynth::libfluidsynth)
    elseif(TARGET PkgConfig::FLUIDSYNTH)
      target_link_libraries(rt_alloc_probe PRIVATE PkgConfig::FLUIDSYNTH)
    endif()
  endif()
  add_executable(rt_alloc_probe_cxx native/tests/rt_alloc_probe_cxx.cpp)
  set_target_properties(rt_alloc_probe_cxx PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})
  target_link_libraries(rt_alloc_probe_cxx PRIVATE sonaria_engine)
  if(MSVC)
    target_compile_options(rt_alloc_probe_cxx PRIVATE /utf-8)
    target_compile_options(test_step2_engine PRIVATE /utf-8)
    target_compile_options(test_engine_shutdown PRIVATE /utf-8)
  endif()
endif()
