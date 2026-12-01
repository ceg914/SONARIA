# 아키텍처 결정 기록(STEP 0 + STEP 0.5)

- 작성일: 2026-12-01(STEP 0판 2026-11-27을 갱신)
- STEP 0판 원문은 `docs/research/ARCHITECTURE_DECISIONS.md`에 그대로 두었다. 이 문서는 그 내용에 STEP 0.5의 확정 결정(D1~D5)과 시험 결과를 반영한 현재판이다.
- 근거는 Linux 컨테이너 시험과 Windows CI 빌드다. **Windows 실기기 결과는 없다.**
- 상태: **채택**(근거 충분), **잠정**(Windows 실기기 확인 필요), **권고**(사용자 확정 대기), **보류**

| 번호 | 주제 | STEP 0 | 현재 |
|---|---|---|---|
| AD-01 | 오디오 출력 계층 | 잠정 PortAudio | 잠정(변화 없음) |
| AD-02 | SF2/SF3 백엔드 | 잠정 FluidSynth, 타이밍 결정 필요 | **채택**(D2: 63샘플 허용, T08-R1 PASS) |
| AD-03 | SFZ 백엔드 | 보류 | **권고: Windows 기본 sfizz**(사용자 확정 대기) |
| AD-04 | 이벤트 스케줄링 | 채택(PoC) | 채택 + 보정 디스패치(AD-12) |
| AD-05 | 실시간 안전성 | 채택(설계) | 채택. 보정·병렬 경로 포함 무할당 확인 |
| AD-06 | 실시간 = 오프라인 | 채택(조건부) | 채택(조건부). sfizz 품질 차이 원인 확인 |
| AD-07 | 프로젝트 저장 | 채택(PoC) | 변화 없음 |
| AD-08 | AI 편집 인터페이스 | 채택(PoC), 문서 일부 미확인 | 채택(PoC). 세 공급자 공식 문서 대조 완료, 실호출 미검증 |
| AD-09 | 테마 | 채택, 대비 보류 | **채택**(D4: 상호작용 토큰 4개, T17-R1 PASS) |
| AD-10 | 음압 측정 | 잠정 libebur128 | 변화 없음(T16 BLOCKED) |
| AD-11 | 분석 런타임 | 잠정 | 변화 없음 |
| AD-12 | 발음 지연 보정(ILC) | — | **채택**(신규) |
| AD-13 | 트랙 병렬 처리 | — | **채택**, 기본 스레드 수는 잠정(신규) |
| AD-14 | C++ 표준 격리 | — | **채택**(D3, 신규) |
| AD-15 | 이름 | — | **채택**(D1: SONARIA, 신규) |
| AD-16 | 샘플 메모리 공유 | — | STEP 2 설계 항목(신규) |

## AD-01 오디오 출력 계층 — 잠정: PortAudio, 장치 계층은 교체 가능하게 분리

STEP 0판과 같다. Windows CI에서 vcpkg PortAudio 19.7로 빌드됐고 장치 목록 단계도 실행됐지만, 러너에 오디오 장치가 없다. WASAPI 공유 모드, 장치 분리, 버퍼 허용값은 사용자 PC 스크립트(`tools/windows/run_device_tests.py`)로 확인해야 한다. 결과가 나쁘면 miniaudio를 같은 `AudioOutput` 인터페이스로 붙여 비교한다.

## AD-02 SF2/SF3 백엔드 — 채택: FluidSynth, 이벤트 오차 최대 63샘플 허용

- STEP 0 측정: 음 시작이 FluidSynth 내부 64샘플 격자로 양자화되어 최대 36샘플 어긋났다(이론 최대 63샘플, 48 kHz에서 1.31 ms).
- 확정 결정 D2: FluidSynth는 유지하고 최대 63샘플을 허용한다. 내부 스케줄러와 SFZ 엔진은 ±1샘플 목표를 유지한다.
- T08-R1 PASS: FluidSynth SF2·SF3 36샘플, testpulse 0, sfizz 0~1, liquidsfz 0샘플. STEP 0의 T08 FAIL 기록은 그대로 둔다.
- 남은 확인: Windows CI의 FluidSynth는 2.6.3이다(Linux 시험은 2.3.4). 2.6.3의 양자화 단위는 Windows 실기기에서 T08-R1로 확인한다.

## AD-03 SFZ 백엔드 — 권고: Windows 기본 sfizz, liquidsfz는 Linux 참조로 유지

근거는 `docs/ENGINE_COMPARISON.md`.

- Windows MSVC: sfizz는 빌드 설정 우회 2건(cxxopts ALIAS, /MD 런타임)으로 빌드·CTest·pytest를 통과했다. liquidsfz는 MSVC(`#error "unsupported compiler"`)와 clang-cl(`sys/time.h` 없음) 모두 컴파일되지 않았다.
- 타이밍·지연·동작 시험에서 두 엔진은 거의 같다(지연 키별 1.1 ms 이내, 동작 시험 20 대 19). sfizz 파서가 아는 opcode가 115개 더 많다.
- 위험: sfizz 원 저장소가 2026-06-21 보관됐다. 수정이 필요하면 포크를 유지한다. 엔진은 `InstrumentBackend` 뒤에 있어 바꿀 수 있다.
- liquidsfz 출력이 sfizz보다 4.4 dB 크다. 엔진을 바꾸면 음량이 달라진다.
- 확정 조건(제안): Windows 실기기에서 하프·플루트 재생, T08-R1, T07 10분.

## AD-04 이벤트 스케줄링 — 채택(PoC 규칙)

STEP 0판 규칙(정수 tick 960 PPQ, 블록 내부 샘플 위치, 같은 샘플에서 NoteOff → CC → PitchBend → NoteOn, 같은 음 겹침은 재발음, 정지·탐색·루프 끝에서 보유 음 해제)을 유지한다. 바뀐 점:

- 디스패치 위치는 "명목 위치 - 보정량"이다(AD-12). 보정이 꺼져 있으면 STEP 0과 출력이 같다(T06·T08·T20 결과 동일).
- 루프 끝이 블록 끝과 정확히 겹칠 때 루프가 넘어가지 않던 결함을 고쳤다(lookahead 커서 갱신 오류, CTest `compensation` 루프 사례).
- 같은 블록에서 note off 뒤에 패닉이 오면 note off가 패닉 뒤에 적용되어 FluidSynth 발음이 남던 결함을 고쳤다. 패닉이 그 블록의 대기 이벤트를 버린다(`test_panic_order.py`).

## AD-05 실시간 안전성 — 채택

- 스레드 구성은 STEP 0과 같다(제어 스레드, 오디오 스레드, 스냅샷 교환과 타입별 ack, SPSC 명령 큐, 원자 게인·팬).
- denormal: 오디오 스레드는 블록마다 MXCSR FTZ/DAZ를 켰다가 되돌리고, 작업 스레드는 시작할 때 켠다.
- 무할당(RT_ALLOC_R1): 백엔드 7종 × (기본 / 보정 + 루프 + 재생 중 탐색 / 여기에 4트랙·4스레드) 21회 모두 오디오·작업 스레드 할당 0회. 작업 스레드 계측은 hook으로 잡았고 양성 대조군으로 확인했다(`docs/BENCHMARK_REPORT.md` 5장).
- 보정 디스패치는 미리 할당한 힙(16,384개)을 쓴다. 넘치면 이벤트를 버리고 `pendingOverflow`로 센다(시험에서 0).
- 남은 일: Windows MMCSS("Pro Audio") 등록, 백엔드 내부 잠금 조사, Windows 할당 계측 도구(glibc 가로채기는 Linux 전용).

## AD-06 실시간 재생 = 오프라인 렌더 — 채택(조건부)

- 같은 블록 크기·같은 백엔드 모드에서는 실시간 캡처와 오프라인 렌더가 비트 단위로 같다(T21 재실행 PASS, 보정 켠 상태 `T_ILC_engine` PASS).
- sfizz는 freewheeling(오프라인)에서 보간 품질 10, 실시간에서 2를 쓴다(sfizz 기본값). 하프 악절에서 오프라인 렌더가 5.2배 느렸고 출력 차이는 -61 dB였다.
- liquidsfz는 로더가 따라올 시간을 주면 두 모드 출력이 비트 단위로 같았다. STEP 0에 기록한 liquidsfz의 -50~-58 dB 차이는 이번 측정에서 재현되지 않았다. STEP 0 측정에서 실시간 모드 로더가 렌더 속도를 따라가지 못해 생긴 차이로 보이지만 확인하지 않았다.
- 오프라인 렌더는 반드시 "기다리는" 모드로 한다. 실시간 모드로 빠르게 렌더하면 샘플이 빠진다.
- 결정 요청: sfizz 내보내기 품질을 실시간과 맞출지(`setSampleQuality`), 고품질로 둘지.

## AD-07 프로젝트 저장 — 채택(PoC)

STEP 0판과 같다. T15 재실행 PASS, Windows CI에서도 T15 통과. Windows에서 백신·인덱서가 파일을 잡을 때의 재시도 정책은 미검증이다.

## AD-08 AI 편집 인터페이스 — 채택(PoC), 실호출 미검증

- 명령 스키마·모드별 허용·로컬 검증·적용 절차는 STEP 0판과 같다.
- STEP 0.5에서 세 공급자의 공식 문서를 이 환경에서 직접 받아 대조했다(T13-R1 PASS, 문서 SHA-256은 `docs/step0_5_evidence/api_docs/`).
  - OpenAI: strict 함수 호출과 Structured Outputs. 모든 속성을 `required`에 넣고 선택 필드는 `null` 허용으로 표현, `oneOf` 대신 `anyOf`, 문자열 길이 제약 없음.
  - Anthropic: strict tool use. 숫자·길이·배열 개수 제약을 빼고, 선택 필드는 그대로 두며, 선택 매개변수 24개 이하.
  - Gemini: 기본 API가 Interactions API로 바뀌었고 `generateContent`는 기존 방식이다. 응답의 `steps`와 `function_call.arguments`, `status`를 공통 형식으로 바꾸는 어댑터를 추가했다. 길이 제약과 배타적 범위를 뺀다.
- 공급자별 스키마는 공통 스키마에서 변환해 만들고(`strict_schema(provider)`), 변환 결과가 각 공급자 규칙을 지키는지 시험한다. 공급자가 받지 못하는 제약은 로컬 검증이 대신 지킨다.
- 실호출: BLOCKED(API 키 없음, 비용 승인 없음). 모델 ID와 가격 페이지는 받아 두었지만 고르지 않았다. STEP 7에서 실호출 전에 다시 확인한다.

## AD-09 테마 — 채택: 기존 색 유지 + 상호작용 토큰 4개

- 확정 결정 D4에 따라 `selection_bg`, `selection_border`, `focus_ring`, `interactive_border`를 추가했다(schema_version 2). 기존 토큰 색은 바꾸지 않았다.
- 대비(T17-R1 PASS): 기본 테마 3종에서 `interactive_border` 대 패널 3.31~3.38:1, `selection_border` 7.94~8.59:1, `focus_ring` 8.31~14.21:1, 선택 배경 위 본문 글자 8.55~9.01:1. 화면 픽셀에서도 토큰 색이 나오는 것을 확인했다.
- 사용자 정의 테마는 대비가 모자라도 색을 바꾸지 않고 경고만 남긴다.

## AD-10 음압 측정 — 잠정: libebur128

STEP 0판과 같다. 공식 시험 세트가 없어 T16은 BLOCKED다(T16_sanity PASS).

## AD-11 분석 런타임 — 잠정: 별도 가상환경 + ONNX

STEP 0판과 같다.

## AD-12 발음 지연 보정(Instrument Latency Compensation) — 채택

근거: `docs/INSTRUMENT_LATENCY_REPORT.md`.

- 데이터: 트랙마다 128(음높이) × 8(velocity 대역) 표, 샘플 단위. 상한 250 ms. 측정 도구는 `tools/measure_latency.py`, 지표는 최대값 대비 -20 dB 도달 시각(t10)이다. t10은 T19-R1 전에 정했다.
- 원본 음표는 바꾸지 않는다. 타임라인을 컴파일할 때 이벤트마다 보정량만 따로 둔다.
- 미리 재생해 둔 음(악보)만 보정한다. 실시간 연주(키보드 입력)는 보정하지 않는다.
- note off는 짝 note on과 같은 보정량을 쓴다. 같은 음이 이어질 때 앞 음의 off가 다음 on보다 늦지 않게 맞춘다. CC·피치 벤드는 표의 중앙값만큼 앞당긴다.
- 곡 시작·탐색에서는 최대 보정량만큼 pre-roll하고, 루프에서는 다음 바퀴 음을 미리 시작한다. 정지하면 아직 보내지 않은 이벤트를 버린다.
- 결과: 하프 T19-R1 F1 0.50 → 1.00. 플루트는 0.35 → 0.58로 올랐지만 기준(0.9)에 못 미쳐 T19-R1 FAIL이다. 남은 원인은 검출기의 이중 검출이다.
- 한계: 무작위 라운드로빈 패치는 선택된 샘플마다 지연이 달라 표 하나로 맞출 수 없다. 표 저장 형식(PatchCapabilities, 라이브러리 인덱스)은 STEP 3에서 정한다.

## AD-13 트랙 병렬 처리 — 채택(기본 스레드 수는 잠정)

근거: `docs/BENCHMARK_REPORT.md` 8장.

- 트랙을 작업 스레드에 나눠 렌더하고(C++20 `atomic::wait/notify`), 믹스는 고정 순서로 직렬 합산한다. 출력이 단일 스레드와 비트 단위로 같다.
- 효과: offline 평균 16트랙 2.2배, 32트랙 2.8배, 64트랙 3.3배 빨라졌다. 실시간 null 장치의 늦은 콜백은 32트랙 60 → 10회, 64트랙 1,799 → 24회(30초).
- 8트랙 이하에서는 이득이 작거나 없다. 트랙 수가 적으면 단일 스레드로 처리한다.
- 기본 스레드 수와 Windows 스레드 우선순위는 Windows 실측 뒤에 정한다.

## AD-14 C++ 표준 격리 — 채택

- 확정 결정 D3: SONARIA 엔진은 C++20, sfizz는 C++17로 따로 빌드한다.
- sfizz와 sfizz 어댑터(`backend_sfizz.cpp`), 두 쪽이 함께 쓰는 `backend_common.cpp`는 C++17 정적 라이브러리다. 엔진과는 C++17 호환 헤더(`backend.hpp`)로만 연결한다.
- CTest `cxx_standard_isolation`이 `compile_commands.json`을 읽어 파일별 표준을 확인한다(Linux GCC, Windows MSVC 모두 통과).
- sfizz 1.2.3은 자체 CMake 설정에서 C++ 표준 변수를 지워 C++14로 빌드되는 문제가 있었다. 정책 CMP0126을 NEW로 두어 고쳤다.

## AD-15 이름 — 채택

확정 결정 D1: 프로젝트 이름은 SONARIA(소나리아)다. 코드(모듈 `sonaria_poc`, 네임스페이스 `sonaria`, 환경 변수 `SONARIA_*`), 문서, 빌드 설정에 반영했다. SONATLAS는 별개 이름으로 그대로 둔다.

## AD-16 샘플 메모리 공유 — STEP 2 설계 항목

벤치마크에서 같은 음원 파일을 쓰는 트랙이 늘 때마다 RSS가 트랙당 약 16 MB씩 늘었다(8트랙 598 MB → 64트랙 1,489 MB). 백엔드 인스턴스끼리 샘플을 공유하지 않는다. MASTER_SPEC 2장 규칙에 따라 STEP 2에서 공유 구조를 설계한다.

## 미확정 항목

- Windows 실기기: WASAPI 장치 시험(T07·T09), 실제 음원 재생, FluidSynth 2.6.3 타이밍, 기본 스레드 수
- SFZ 기본 엔진 확정(AD-03), sfizz 내보내기 품질 정책(AD-06)
- T19 지속음 악기 판정 방법 개정안(사용자 승인 필요, `INSTRUMENT_LATENCY_REPORT.md` 6장)
- 보정 지표 t10 확정(사용자 청취 의견 "나쁘지 않다", 확정 답은 아직 없음)
- SONATLAS 교환 스키마(자료 없음)
- AI 공급자 실호출, 모델 선택
