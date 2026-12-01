# STEP 0.5 기술 재검증 보고서

- 작성일: 2026-12-01
- 범위: "SONARIA STEP 0.5 구현 및 기술 재검증 지시서"의 항목만 수행했다. **STEP 1은 시작하지 않았다.**
- 결론: 지시서의 구현·측정 항목은 Linux와 Windows CI에서 할 수 있는 만큼 모두 실행했다. 남은 것은 세 가지다.
  1. Windows 실기기 시험(오디오 장치, 실제 음원 재생): BLOCKED
  2. T19-R1: **FAIL**(하프 PASS, 플루트 FAIL)
  3. AI 공급자 실호출: BLOCKED(키·비용 승인 없음)

## 1. 실행 환경

| 환경 | 내용 | 한 일 |
|---|---|---|
| Linux 컨테이너 | Ubuntu 24.04.5, Xeon 2.1 GHz vCPU 4개, RAM 15.7 GB, GCC 13.3, CMake 3.28, Python 3.13.18. 오디오 장치 없음 | 구현, 측정, 전체 시험 |
| Windows CI | GitHub Actions `windows-2022`, MSVC 19.44, vcpkg(FluidSynth 2.6.3, PortAudio 19.7, libsndfile 1.2.2). 오디오 장치·음원 없음 | MSVC 빌드, CTest, 비오디오 pytest |
| 사용자 Windows PC | — | 실행하지 못함. 스크립트 제공(7장) |

Linux 결과를 Windows 실기기 결과로 적지 않았다. 네트워크는 사용자 승인으로 GitHub 호스트와 공급자 문서 호스트 3개(developers.openai.com, ai.google.dev, aistudio.google.com)를 허용했다.

## 2. 확정 결정 반영

| 결정 | 반영 | 확인 |
|---|---|---|
| D1 이름 SONARIA | 코드(`sonaria` 네임스페이스, `sonaria_poc` 모듈, `SONARIA_*` 환경 변수), 빌드 설정, 문서, 한국어 UI 제목. SONATLAS는 그대로 | 전체 빌드·시험 통과 |
| D2 FluidSynth 63샘플 허용 | MASTER_SPEC 2장, T08-R1 신설 | T08-R1 PASS. T08 원 판정 FAIL 보존 |
| D3 SFZ 엔진 둘 다 유지, C++17 격리 | sfizz와 어댑터를 C++17 정적 라이브러리로 분리, 표준 검사 CTest | Linux·Windows 모두 PASS. 기본 엔진 권고는 sfizz(8장) |
| D4 상호작용 토큰 4개 | `selection_bg`, `selection_border`, `focus_ring`, `interactive_border`. 기존 색 유지 | T17-R1 PASS |
| D5 T19 기준 유지, ILC 구현 | 보정 엔진·측정 도구·T19-R1 | ILC 동작 PASS, T19-R1 FAIL |

## 3. 시험별 결과

상태는 PASS / FAIL / BLOCKED / SKIPPED다. "측정"은 합격 판정이 없는 기록이다.

| ID | 상태 | 내용 | 결과 | 근거 |
|---|---|---|---|---|
| W-BUILD | **PASS(Windows CI)** | MSVC로 엔진·sfizz·바인딩 빌드 | 세 번째 시도에서 성공, 최종 커밋으로 다시 실행해도 성공. CTest 4/4, pytest 7개 통과 | `docs/step0_5_evidence/windows_ci.md` |
| W-DEVICE | **BLOCKED** | WASAPI 실제 장치 T07·T09 | 러너에 장치 없음. 사용자 PC 스크립트 제공 | `tools/windows/` |
| W-LIQUIDSFZ | **FAIL(Windows CI)** | liquidsfz MSVC·clang-cl 빌드 | 두 컴파일러 모두 컴파일 오류 | `ENGINE_COMPARISON.md` 2장 |
| CXX_ISOLATION | PASS(Linux·Windows) | 파일별 C++ 표준 | 엔진 C++20, sfizz·어댑터 C++17 | CTest `cxx_standard_isolation` |
| LATENCY | 측정 | 10개 패치 × 128키 × velocity 8대역 | 하프 27.3 ms, 플루트 지속음 38.9 ms(velocity 62 이하 86 ms), FluidR3 피아노 2.9 ms 등(t10 중앙값) | `INSTRUMENT_LATENCY_REPORT.md` 3장 |
| ILC(CTest) | PASS(Linux·Windows) | 곡 시작·루프·탐색·정지·실시간 연주·같은 음 연속·병렬 | 블록 64/256/333/1024에서 명목 위치와 0샘플 차이 등 7개 사례 | CTest `compensation` |
| T_ILC_engine | PASS(Linux·Windows) | Python 경로, 실시간 캡처 = 오프라인 | 비트 동일, 늦은 디스패치 0 | `T_ILC_engine.json` |
| T19-R1 | **FAIL** | 보정 후 onset F1 ≥ 0.9(기준 변경 없음) | 하프 0.50 → **1.00**, 플루트 0.35 → **0.58** | `T19_R1.json`, 4장 |
| T08-R1 | PASS(Linux) | 백엔드별 타이밍(D2) | FluidSynth 36샘플(허용 63), sfizz 0~1, liquidsfz 0, 내부 0 | `T08_R1.json` |
| T17-R1 | PASS(Linux) | 테마 3종 + 사용자 테마 대비, 화면 픽셀 | 경계 3.31~3.38:1, 선택 경계 7.94~8.59:1, 포커스 8.31~14.21:1 | `T17_R1.json`, `ui/t17r1_*.png` |
| T13-R1 | PASS(문서 대조) | OpenAI·Anthropic·Gemini 공식 문서와 스키마·응답 형식 대조 | 공급자별 strict 변환 위반 0, 응답 fixture 4종 공통 형식 일치 | `T13_R1.json`, `api_docs/` |
| API 실호출 | **BLOCKED** | 세 공급자 실제 호출 | API 키 없음, 비용 승인 없음 | — |
| SFZ_COMPAT | 측정 | opcode 475개 파서 시험, 동작 시험 21개 | 파서 sfizz 348·liquidsfz 233, 동작 sfizz 20·liquidsfz 19 통과 | `SFZ_COMPAT.json`, `ENGINE_COMPARISON.md` 6장 |
| BENCH | 측정 | 8·16·32·64트랙, 버퍼 64~2048, 발음 수, 스레드 1·2·4 | 4스레드 가속 64트랙 3.3배. 병렬 처리 도입 | `BENCH.json`, `BENCHMARK_REPORT.md` |
| RT_ALLOC_R1 | PASS(Linux) | 보정·루프·탐색·병렬 상태의 오디오 경로 할당 | 21회 모두 0회, 양성 대조군 검출 | `RT_ALLOC_R1.json` |
| 청취용 WAV | 생성 / 정식 품질 판정 없음(사용자 의견은 6장에 따로) | 독주 5, 합주 보정 전후, T19-R1 전후 | 합주 피크 -6.8 dBFS, 클리핑 0, NaN 0. 사용자 의견 "나쁘지 않다" | 6장 |

기존 시험 재실행:

| 대상 | 결과 |
|---|---|
| CTest(Linux) | 4/4 통과 |
| pytest `tests/step0` 전체(Linux) | 23개 통과(144.6초) |
| 결과 파일 판정 | T08_timing **FAIL**(원래 ±1샘플 기준, FluidSynth 36샘플. 기록 보존), T16 **BLOCKED**(공식 음압 시험 세트 없음), 나머지 PASS |
| T21(실시간 = 오프라인), T09(가상 장치 복구) | 다시 실행해 PASS |
| 보정을 끈 엔진 출력 | STEP 0과 같음(T06 피크·velocity RMS·onset, T08 최대 오차, T20) |
| 다시 실행하지 않은 것 | T07(10분 null 장치, STEP 0 FAIL 기록 유지), T12·T19(분석·STEP 0 원판정, 기록 보존) |

pytest의 "통과"는 시험 코드의 assert 기준이다. T08_timing처럼 판정을 결과 파일에 FAIL로 남기고 assert하지 않는 시험이 있어, 판정은 결과 파일 기준으로 적었다.

## 4. T19-R1 실패 분석

| 악기 | 조건 | F1 | 정밀도 | 재현율 | 검출-기준 중앙 오차 |
|---|---|---:|---:|---:|---|
| 하프(sfizz) | 보정 전 → 후 | 0.50 → **1.00** | 0.50 → 1.00 | 0.50 → 1.00 | +49.4 → +25.2 ms |
| 플루트(liquidsfz) | 보정 전 → 후 | 0.35 → **0.58** | 0.26 → 0.43 | 0.55 → 0.86 | +46.8 → +15.0 ms |

- **하프**: 실패 원인은 샘플의 느린 상승(-20 dB까지 27.3 ms)이었다. 보정으로 22음이 모두 맞았다.
- **플루트**: 지연은 보정으로 줄었다(재현율 0.55 → 0.86). 남은 실패는 검출기의 이중 검출이다. 음 중간 오탐 18개 중 13개가 음 시작 51~98 ms 뒤에 있다. 숨소리로 시작해 음이 늦게 커지는 두 단계를 검출기가 따로 잡는다. 보정은 음 전체를 같은 양만큼 옮기므로 이 오탐을 없애지 못한다.
- 첫 T19-R1 실행(플루트 0.49)은 플루트 지연 표가 잘못 측정된 상태였다(5장). 표를 고쳐 다시 실행했고, 첫 결과는 따로 보존했다.
- 기준은 바꾸지 않았다. 개정안은 8장 결정 요청에 있다.

## 5. 이번 단계에서 찾아 고친 결함

| 결함 | 영향 | 조치 |
|---|---|---|
| 루프 끝이 블록 끝과 정확히 겹치면 다음 바퀴로 넘어가지 않음 | 보정 루프 재생 | lookahead 커서 갱신 수정, CTest 사례 |
| 같은 블록에서 note off 뒤 패닉 → note off가 패닉 뒤에 적용 | FluidSynth 발음 잔류(-21.8 dBFS) | 패닉이 블록 대기 이벤트를 버림, `test_panic_order.py`. 영향받은 첫 지연 측정은 폐기 |
| sfizz가 C++14로 컴파일됨 | D3 위반 | 정책 CMP0126 NEW |
| 정적 라이브러리 순환 참조 | 빌드 | 공용 함수를 `backend_common`으로 분리 |
| **지연 측정 도구가 키스위치 건반을 누름** | 플루트 지연 표가 스타카토로 측정됨, 첫 T19-R1 | 키스위치 건반 제외 + 매 음 앞 키스위치 재선택. 플루트 재측정, T19-R1 재실행. 잘못된 결과 보존 |
| 할당 계측기의 작업 스레드 대조군이 스레드 사이에 섞임 | 계측 숫자(제품 코드 아님) | 스레드별 카운터 |
| SFZ 동작 시험 설계 오류 2건 | 두 엔진 모두 실패로 나옴 | 시험 추가·수정, 첫 설계 결과도 실패로 남김(`ENGINE_COMPARISON.md` 6.2) |
| attack50 지표가 울림이 뒤에서 커지는 악기를 과대 추정(오르골 54.7 ms) | 과보정 위험 | T19-R1 전에 지표를 t10으로 정함 |
| Windows: sfizz cxxopts ALIAS 중복, /MT 강제 | MSVC 빌드 실패 | sfizz 소스 수정 없이 CMake에서 우회 |

새로 알게 된 사실(결함은 아님):

- sfizz는 오프라인 렌더에서 보간 품질을 10으로 올린다. 실시간(2)보다 5.2배 느리고 출력이 -61 dB 다르다. liquidsfz는 두 모드가 같다.
- 같은 음원을 쓰는 트랙끼리 샘플 메모리를 공유하지 않는다(트랙당 약 16 MB). STEP 2 설계 항목이다.
- liquidsfz 출력이 sfizz보다 4.4 dB 크다.

## 6. 청취 검증

청취에 관한 기록은 두 가지로 나눈다.

| 구분 | 내용 |
|---|---|
| 정식 품질 판정 | **하지 않았다(미판정).** 파일별 기준과 판정 양식을 정한 청취 시험이 없다. STEP 6의 T19-R2 사용자 청취 시험에서 설계한다(`docs/TECHNICAL_DEBT.md`) |
| 사용자 청취 의견(비공식) | 보고서를 쓴 뒤 사용자가 파일을 듣고 "청취했고 나쁘지 않아"라고 했다(2026-12-01). 어느 파일을 들었는지, 보정 전후 차이를 느꼈는지는 받지 않았다 |

사용자 의견은 어떤 시험의 PASS로도 바꾸지 않았고, T19-R1 판정(FAIL)도 그대로다. 파일은 대화에 첨부했고, `artifacts/step0/listening/`(Git 제외)에 있다. 모두 48 kHz PCM24 스테레오다.

| 파일 | 들을 점 |
|---|---|
| `ensemble_before_ilc_with_click.wav` / `ensemble_after_ilc_with_click.wav` | 자체 작곡 16마디(D 도리안, 96 BPM). 하프·플루트가 박(클릭)보다 늦게 들리는지, 보정 후 피아노·오르골과 같은 박에 붙는지 |
| `ensemble_before_ilc.wav` / `ensemble_after_ilc.wav` | 클릭 없이. 보정 후 어색하게 앞서는 음이 있는지 |
| `solo_flute_ilc.wav`, `solo_harp_ilc.wav`, `solo_piano_ilc.wav`, `solo_organ_ilc.wav`, `solo_musicbox_ilc.wav` | 실제 음원 악기별 음색, 숨소리 잘림이나 이른 시작 |
| `T19R1_harp_before_ilc_with_click.wav` / `T19R1_harp_after_ilc_t10_with_click.wav` | T19 선율(22음), 하프 |
| `T19R1_flute_before_ilc_with_click.wav` / `T19R1_flute_after_ilc_t10_with_click.wav` | T19 선율, 플루트. 검출기는 실패했지만 귀로는 맞게 들리는지 |

청취용 파일은 엔진 출력이 작아 모든 파일에 같은 +12 dB를 곱했다(합주·독주만, T19-R1 파일은 원래 크기). 보정 전후 비교에는 영향이 없다.

## 7. 미검증 항목과 사용자 환경 검증 방법

| 항목 | 상태 | 방법 |
|---|---|---|
| Windows 빌드(사용자 PC) | 미실행 | "x64 Native Tools Command Prompt for VS 2022"에서 아래 1번 명령 |
| WASAPI 장치 10분 연속(T07) | BLOCKED | 아래 2번 |
| 장치 분리·복구(T09) | BLOCKED | 아래 3번 |
| Windows 실제 음원 합성·타이밍(T03~T08-R1) | BLOCKED | 음원 경로 환경 변수를 정한 뒤 1번 스크립트가 pytest 전체를 실행 |
| Windows 벤치마크 | BLOCKED | 아래 4번(liquidsfz 트랙은 sfizz로 대체) |
| Windows 할당 계측 | 도구 없음 | glibc 전용 도구라 Windows판이 필요 |
| AI 실호출 | BLOCKED | 공급자별 키와 비용 승인 필요. 키는 환경 변수 또는 Windows 자격 증명 관리자에 두고 저장소·로그에 남기지 않는다 |
| 음압 표준 적합성(T16) | BLOCKED | EBU 시험 세트(tech.ebu.ch) 접근 필요 |
| 청취 품질 | 정식 판정 없음. 사용자 비공식 의견 "나쁘지 않다"는 판정이 아니다 | 6장 |

```bash
powershell -ExecutionPolicy Bypass -File tools\windows\verify_windows.ps1
```

```bash
python tools\windows\run_device_tests.py t07 --device <WASAPI 장치 번호> --minutes 10 --block 256
```

```bash
python tools\windows\run_device_tests.py t09 --device <WASAPI 장치 번호> --fallback <다른 장치 번호>
```

```bash
python tools\run_benchmarks.py
```

음원 경로는 환경 변수 `SONARIA_SF2_FLUIDR3`, `SONARIA_SF3_MUSESCORE`, `SONARIA_SAMPLES`로 알려 준다. 결과는 `artifacts\step0\results\*.json`에 같은 형식으로 남는다.

## 8. 결정 요청

1. **기본 SFZ 엔진**: Windows 기본을 sfizz로 확정할지. 권고는 sfizz다(MSVC 빌드 가능, opcode 범위 넓음). 위험은 원 저장소 보관 상태다. 확정 조건으로 Windows 실기기 재생 확인을 제안한다.
2. **sfizz 내보내기 품질**: 실시간과 같은 품질(빠르고 들은 소리와 일치)로 할지, 내보내기만 고품질(5배 느림, -61 dB 차이)로 둘지.
3. **T19 지속음 판정 개정**: (a) 정답 음 위치마다 에너지 상승 검사, (b) 음 단위 채보(Basic Pitch) onset F1. 승인 전에는 T19-R1을 FAIL로 둔다.
4. **보정 지표 t10**: 사용자가 청취했고 "나쁘지 않다"고 했다. t10을 기본 지표로 확정할지는 아직 답을 받지 않았다. 패치별로 다른 지표를 고를 수 있게 할지도 남아 있다.
5. **liquidsfz Windows 이식**: MinGW DLL + C 인터페이스 작업을 할지. 권고는 "지금은 하지 않음"이다.
6. **AI 실호출**: 진행하려면 공급자별 키와 비용 승인이 필요하다.

## 9. STEP 1 착수 게이트

| 게이트 | 판정 | 근거 |
|---|---|---|
| Windows 네이티브 빌드·바인딩 | PASS(CI) | W-BUILD, CTest 4/4, pytest 7개 |
| Windows 실제 장치 안정성·복구 | BLOCKED | 장치 없음 |
| 이벤트 타이밍(D2 기준) | PASS(Linux) | T08-R1 |
| 발음 지연 보정 | PASS(동작) / FAIL(T19-R1 플루트) | 4장 |
| 실시간 안전성(무할당) | PASS(Linux) | RT_ALLOC_R1 |
| 병렬 처리 판단 | 도입 결정 | `BENCHMARK_REPORT.md` 8장 |
| 테마 대비 | PASS | T17-R1 |
| AI 공급자 명세 | PASS(문서) / BLOCKED(실호출) | T13-R1 |
| SFZ 기본 엔진 | 권고, 사용자 확정 대기 | 8장 1번 |

지시에 따라 STEP 1은 시작하지 않았다. 다음 단계는 사용자 지시를 기다린다.

## 10. 산출물

| 경로 | 내용 | Git |
|---|---|---|
| `docs/STEP_0_5_REPORT.md` | 이 보고서 | 포함 |
| `docs/ENGINE_COMPARISON.md` | 합성 엔진 비교, Windows 빌드, SFZ 호환성, 기본 엔진 권고 | 포함 |
| `docs/INSTRUMENT_LATENCY_REPORT.md` | 발음 지연 측정, ILC 구현·검증, T19-R1 | 포함 |
| `docs/BENCHMARK_REPORT.md` | 성능, 무할당, 병렬 처리 판단 | 포함 |
| `docs/ARCHITECTURE_DECISIONS.md` | 아키텍처 결정 현재판(STEP 0판은 `docs/research/`에 보존) | 포함 |
| `MASTER_SPEC.md` | 0.2.0, 15장 확정 결정과 새 요구 | 포함 |
| `docs/step0_5_evidence/` | 결과 JSON 사본(경로 익명화), 지연 표, T17-R1 화면, Windows CI 요약, 공급자 문서 해시 | 포함 |
| `prototypes/step0/`, `tests/step0/`, `tools/` | 엔진·시험·측정 도구. 절차는 `prototypes/step0/README.md` | 포함 |
| `.github/workflows/sonaria-windows-msvc.yml` | Windows MSVC 빌드 | 포함 |
| `artifacts/step0/` | WAV, 지연 원자료, 로그 | 제외(대용량) |

## 11. 금지 사항 확인

| 금지 사항 | 지킨 방법 |
|---|---|
| 실행하지 않은 시험을 통과로 기록 | 실행하지 못한 항목은 BLOCKED로 적었다. 청취는 정식 판정 없음으로 두고, 사용자 의견은 비공식 의견으로 따로 적었다. pytest 통과와 결과 파일 판정을 구분했다 |
| Linux 결과를 Windows 실기기 결과로 간주 | Windows는 CI 빌드·비오디오 시험만 PASS(Windows CI)로 적고, 장치·음원 시험은 BLOCKED |
| 청취 없이 음질 합격 판정 | 음질 판정을 하지 않았다. 사용자 의견은 판정으로 쓰지 않았다 |
| 실패를 숨기려 허용 오차 변경 | T19 기준·검출기 그대로. T08 원판정 FAIL 보존, T08-R1은 사용자 결정(D2)에 따른 별도 시험. 첫 T19-R1과 잘못된 지연 표도 보존 |
| 기존 요구 삭제 | MASTER_SPEC은 추가·명확화만 했다. STEP 0판 아키텍처 결정 문서는 원문 보존 |
| API 키를 소스·로그에 저장 | 키를 쓰지 않았다(실호출 BLOCKED). 로그 마스킹 시험(T14) 통과 |

## 부록. STEP 1 지시서의 결정(2026-12-01)

STEP 1 지시서로 STEP 0.5는 조건부 완료 처리됐다. 위 본문의 시험 결과는 바꾸지 않았다. 지시서가 정한 내용은 다음과 같다.

- Windows 기본 SFZ 엔진: sfizz 채택. Windows 실기기 시험은 최종 검증 조건으로 남긴다.
- FluidSynth 최대 63샘플 허용 유지. liquidsfz Windows 이식 보류(Linux 백엔드 유지).
- 내보내기: 실시간과 같은 표준 모드와 고품질 모드로 나눈다.
- 발음 지연 보정 기본 지표: t10 채택. 패치별 사용자 정의와 연주법별 보정 설정을 고려한다.
- T19-R1 실패 기록 보존. T19-R2는 실제 발음 위치, 음표 단위 채보 정확도, 지속음 중복 검출, 사용자 청취 시험으로 나눠 설계하고 개선은 STEP 6에서 한다.
- AI 실호출은 STEP 7로 연기. Windows 실기기 검증, 음압 표준 적합성, AI 실호출은 미검증으로 유지한다.
