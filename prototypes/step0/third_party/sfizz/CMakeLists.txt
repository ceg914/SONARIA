# sfizz 1.2.3 격리 빌드. 이 디렉터리 범위에서만 C++17을 쓰고, SONARIA 엔진(C++20)에는 퍼지지 않는다.
# sfizz는 C++20에서 컴파일되지 않는다(Opcode.cpp의 u8 리터럴이 char8_t가 됨).
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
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
