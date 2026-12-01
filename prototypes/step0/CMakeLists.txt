# SONARIA STEP 0/0.5 네이티브 PoC 빌드. 제품 빌드 구성이 아니다.
# 사용 예(Linux 검증 환경):
#   cmake -S prototypes/step0 -B build/step0 -DCMAKE_BUILD_TYPE=Release \
#         -DSONARIA_SFIZZ_SOURCE_DIR=<sfizz-1.2.3> -DSONARIA_LIQUIDSFZ_SOURCE_DIR=<liquidsfz> \
#         -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
# Windows(MSVC) 절차는 prototypes/step0/README.md 참고(미검증).
cmake_minimum_required(VERSION 3.21)
project(sonaria_poc LANGUAGES C CXX)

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
  native/engine/engine.cpp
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
  add_subdirectory(third_party/sfizz)
  target_link_libraries(sonaria_engine PRIVATE sonaria_backend_sfizz)
  target_compile_definitions(sonaria_engine PUBLIC SONARIA_WITH_SFIZZ=1)
endif()

# ---- liquidsfz (lib/*.cc만 직접 컴파일, libsndfile 필요)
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

# ---- Python 모듈
if(SONARIA_BUILD_PYTHON)
  find_package(Python 3.10 COMPONENTS Interpreter Development.Module REQUIRED)
  find_package(pybind11 CONFIG REQUIRED)
  pybind11_add_module(sonaria_poc native/bindings/module.cpp)
  target_link_libraries(sonaria_poc PRIVATE sonaria_engine)
  set_target_properties(sonaria_poc PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD} CXX_STANDARD_REQUIRED ON)
  if(MSVC)
    target_compile_options(sonaria_poc PRIVATE /utf-8)
  endif()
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

  add_executable(test_compensation native/tests/test_compensation.cpp)
  target_link_libraries(test_compensation PRIVATE sonaria_engine)
  set_target_properties(test_compensation PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})
  add_test(NAME compensation COMMAND test_compensation)

  # C++ 표준 격리 확인(compile_commands.json 사용, Makefile/Ninja 생성기에서만)
  if(SONARIA_BUILD_PYTHON AND NOT CMAKE_CONFIGURATION_TYPES)
    add_test(NAME cxx_standard_isolation
             COMMAND ${Python_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/../../tools/check_cxx_standards.py
                     ${CMAKE_BINARY_DIR}/compile_commands.json)
  endif()
  set_target_properties(test_tempo_map test_engine_core PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})

  add_executable(sonaria_bench native/tests/sonaria_bench.cpp)
  target_link_libraries(sonaria_bench PRIVATE sonaria_engine)
  set_target_properties(sonaria_bench PROPERTIES CXX_STANDARD ${SONARIA_CXX_STANDARD})

  # 오디오 콜백 경로의 동적 할당 계측(malloc 가로채기, glibc 전용)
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
endif()
