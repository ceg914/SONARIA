# STEP 0 네이티브 PoC 빌드. 제품 빌드 구성이 아니다.
# 사용 예(Linux 검증 환경):
#   cmake -S prototypes/step0 -B build/step0 -DCMAKE_BUILD_TYPE=Release \
#         -DFC_SFIZZ_SOURCE_DIR=<sfizz-1.2.3> -DFC_LIQUIDSFZ_SOURCE_DIR=<liquidsfz> \
#         -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
# Windows(MSVC) 절차는 prototypes/step0/README.md 참고(미검증).
cmake_minimum_required(VERSION 3.21)
project(fc_step0 LANGUAGES C CXX)

# 우리 코드는 대상별로 C++20을 지정한다. 전역 CMAKE_CXX_STANDARD를 20으로 두면
# sfizz 1.2.3이 C++20에서 컴파일되지 않는다(u8 리터럴이 char8_t가 됨, Opcode.cpp).
set(FC_CXX_STANDARD 20)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

option(FC_WITH_FLUIDSYNTH "FluidSynth 백엔드" ON)
option(FC_WITH_PORTAUDIO "PortAudio 출력" ON)
set(FC_SFIZZ_SOURCE_DIR "" CACHE PATH "sfizz 소스 경로(서브모듈 포함). 비우면 sfizz 제외")
set(FC_LIQUIDSFZ_SOURCE_DIR "" CACHE PATH "liquidsfz 소스 경로. 비우면 liquidsfz 제외")
option(FC_BUILD_PYTHON "pybind11 모듈" ON)
option(FC_BUILD_TESTS "C++ 시험 실행 파일" ON)

find_package(PkgConfig QUIET)

add_library(fc_engine STATIC
  native/engine/tempo_map.cpp
  native/engine/backends.cpp
  native/engine/engine.cpp
  native/engine/device.cpp)
target_include_directories(fc_engine PUBLIC native/engine)
set_target_properties(fc_engine PROPERTIES CXX_STANDARD ${FC_CXX_STANDARD} CXX_STANDARD_REQUIRED ON)
if(MSVC)
  target_compile_options(fc_engine PRIVATE /W4 /utf-8 /permissive-)
else()
  target_compile_options(fc_engine PRIVATE -Wall -Wextra -Wno-unused-parameter)
endif()
find_package(Threads REQUIRED)
target_link_libraries(fc_engine PUBLIC Threads::Threads)

# ---- FluidSynth
if(FC_WITH_FLUIDSYNTH)
  find_package(FluidSynth CONFIG QUIET)
  if(TARGET FluidSynth::libfluidsynth)
    target_link_libraries(fc_engine PRIVATE FluidSynth::libfluidsynth)
  else()
    pkg_check_modules(FLUIDSYNTH REQUIRED IMPORTED_TARGET fluidsynth)
    target_link_libraries(fc_engine PRIVATE PkgConfig::FLUIDSYNTH)
  endif()
  target_compile_definitions(fc_engine PUBLIC FC_WITH_FLUIDSYNTH=1)
endif()

# ---- PortAudio
if(FC_WITH_PORTAUDIO)
  find_package(portaudio CONFIG QUIET)
  if(TARGET portaudio)
    target_link_libraries(fc_engine PRIVATE portaudio)
  elseif(TARGET portaudio_static)
    target_link_libraries(fc_engine PRIVATE portaudio_static)
  else()
    pkg_check_modules(PORTAUDIO REQUIRED IMPORTED_TARGET portaudio-2.0)
    target_link_libraries(fc_engine PRIVATE PkgConfig::PORTAUDIO)
  endif()
  target_compile_definitions(fc_engine PUBLIC FC_WITH_PORTAUDIO=1)
endif()

# ---- sfizz (원본 1.2.3 소스를 하위 프로젝트로 빌드, 정적 링크)
if(FC_SFIZZ_SOURCE_DIR)
  set(SFIZZ_JACK OFF CACHE BOOL "" FORCE)
  set(SFIZZ_RENDER OFF CACHE BOOL "" FORCE)
  set(SFIZZ_SHARED OFF CACHE BOOL "" FORCE)
  set(SFIZZ_TESTS OFF CACHE BOOL "" FORCE)
  set(SFIZZ_BENCHMARKS OFF CACHE BOOL "" FORCE)
  set(SFIZZ_DEMOS OFF CACHE BOOL "" FORCE)
  set(SFIZZ_DEVTOOLS OFF CACHE BOOL "" FORCE)
  set(ENABLE_LTO OFF CACHE BOOL "" FORCE)
  set(CMAKE_CXX_STANDARD 17 CACHE STRING "sfizz 하위 프로젝트용 C++ 표준" FORCE)
  add_subdirectory(${FC_SFIZZ_SOURCE_DIR} ${CMAKE_BINARY_DIR}/sfizz EXCLUDE_FROM_ALL)
  target_link_libraries(fc_engine PRIVATE sfizz::static)
  target_include_directories(fc_engine PRIVATE ${FC_SFIZZ_SOURCE_DIR}/src)
  target_compile_definitions(fc_engine PUBLIC FC_WITH_SFIZZ=1 PRIVATE FC_SFIZZ_VERSION="1.2.3")
endif()

# ---- liquidsfz (lib/*.cc만 직접 컴파일, libsndfile 필요)
if(FC_LIQUIDSFZ_SOURCE_DIR)
  file(GLOB LIQUIDSFZ_SOURCES ${FC_LIQUIDSFZ_SOURCE_DIR}/lib/*.cc)
  add_library(liquidsfz_static STATIC ${LIQUIDSFZ_SOURCES})
  set_target_properties(liquidsfz_static PROPERTIES CXX_STANDARD 17)
  target_include_directories(liquidsfz_static PUBLIC ${FC_LIQUIDSFZ_SOURCE_DIR}/lib)
  find_package(SndFile CONFIG QUIET)
  if(TARGET SndFile::sndfile)
    target_link_libraries(liquidsfz_static PUBLIC SndFile::sndfile)
  else()
    pkg_check_modules(SNDFILE REQUIRED IMPORTED_TARGET sndfile)
    target_link_libraries(liquidsfz_static PUBLIC PkgConfig::SNDFILE)
  endif()
  target_link_libraries(fc_engine PRIVATE liquidsfz_static)
  target_compile_definitions(fc_engine PUBLIC FC_WITH_LIQUIDSFZ=1 PRIVATE FC_LIQUIDSFZ_VERSION="0.4.2")
endif()

# ---- Python 모듈
if(FC_BUILD_PYTHON)
  find_package(Python 3.10 COMPONENTS Interpreter Development.Module REQUIRED)
  find_package(pybind11 CONFIG REQUIRED)
  pybind11_add_module(fc_step0 native/bindings/module.cpp)
  target_link_libraries(fc_step0 PRIVATE fc_engine)
  set_target_properties(fc_step0 PROPERTIES CXX_STANDARD ${FC_CXX_STANDARD} CXX_STANDARD_REQUIRED ON)
  if(MSVC)
    target_compile_options(fc_step0 PRIVATE /utf-8)
  endif()
endif()

# ---- C++ 시험
if(FC_BUILD_TESTS)
  enable_testing()
  add_executable(test_tempo_map native/tests/test_tempo_map.cpp)
  target_link_libraries(test_tempo_map PRIVATE fc_engine)
  add_test(NAME tempo_map COMMAND test_tempo_map)

  add_executable(test_engine_core native/tests/test_engine_core.cpp)
  target_link_libraries(test_engine_core PRIVATE fc_engine)
  add_test(NAME engine_core COMMAND test_engine_core)
  set_target_properties(test_tempo_map test_engine_core PROPERTIES CXX_STANDARD ${FC_CXX_STANDARD})

  # 오디오 콜백 경로의 동적 할당 계측(malloc 가로채기, glibc 전용)
  if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    add_executable(rt_alloc_probe native/tests/rt_alloc_probe.cpp)
    set_target_properties(rt_alloc_probe PROPERTIES CXX_STANDARD ${FC_CXX_STANDARD})
    target_link_libraries(rt_alloc_probe PRIVATE fc_engine)
    if(TARGET FluidSynth::libfluidsynth)
      target_link_libraries(rt_alloc_probe PRIVATE FluidSynth::libfluidsynth)
    elseif(TARGET PkgConfig::FLUIDSYNTH)
      target_link_libraries(rt_alloc_probe PRIVATE PkgConfig::FLUIDSYNTH)
    endif()
  endif()
endif()
