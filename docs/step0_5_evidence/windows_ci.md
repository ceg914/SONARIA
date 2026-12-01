# Windows CI 실행 요약(GitHub Actions)

워크플로 `.github/workflows/sonaria-windows-msvc.yml`, 러너 `windows-2022`. 로그 원문은 GitHub Actions 실행 기록에 있다.

| 실행 | 결과 | 실패 지점 | 조치 |
|---|---|---|---|
| 1 | 실패 | CMake 구성: sfizz 1.2.3의 `sfizz::cxxopts` ALIAS 중복(vcpkg 툴체인의 `add_library` 래퍼) | `SFIZZ_USE_SYSTEM_CXXOPTS=ON` + sfizz 내장 cxxopts 헤더 경로 |
| 2 | 실패 | 링크 LNK2038: sfizz 정적 런타임(/MT)과 엔진·Python 모듈(/MD) 불일치 | sfizz 대상 206개의 `MSVC_RUNTIME_LIBRARY`를 /MD로 |
| 3 (46560920148) | **성공** | — | — |
| 4 (46565491138, 커밋 675f037) | **성공** | — | 최종 코드(작업 스레드 계측 hook, 벤치마크 대체 처리 포함)로 다시 확인. CTest 4/4, pytest `7 passed in 4.97s`, liquidsfz 두 컴파일러 모두 FAIL로 같음 |

실행 3 요약:

- 컴파일러: MSVC 19.44.35230.0(VS 2022 Enterprise 14.44.35207), Ninja, Python 3.13
- vcpkg: fluidsynth 2.6.3, portaudio 19.7#9, libsndfile 1.2.2#2 (x64-windows)
- 빌드: 엔진(C++20), sfizz 1.2.3(C++17), pybind11 모듈, `sonaria_bench.exe`
- CTest: `100% tests passed, 0 tests failed out of 4` (tempo_map, engine_core, compensation, cxx_standard_isolation)
- pytest: `7 passed in 4.78s` (test_t02_bindings, test_t13_t14_ai, test_t15_storage, test_t17_t18_theme_ui, test_t21_r1_compensation)
- 장치 목록: 실행됨. 러너에 오디오 장치 없음
- liquidsfz(실험 단계, continue-on-error로 워크플로는 통과 표시):
  - MSVC: `lib/utils.hh(18): fatal error C1189: #error: "unsupported compiler"` → FAIL
  - clang-cl 19.1.5: `lib/utils.hh(57,10): fatal error: 'sys/time.h' file not found` → FAIL
- 실행하지 않은 것: 실제 음원 합성 시험(러너에 음원 없음), 실제 장치 시험(T07·T09), 벤치마크
