# STEP 1 구현 보고서(기반)

- 작성일: 2026-12-01
- 범위: "SONARIA STEP 1 개발 지시서"의 항목. **STEP 2는 시작하지 않았다.**
- 결론: 지시서 2장의 구현 범위를 모두 만들었고, 실행 전에 고정한 시험 기준(`docs/STEP_1_TEST_PLAN.md`, 커밋 `ccd8ba8`)으로 로컬 Linux에서 STEP 1 시험 49개가 모두 PASS다. Linux·Windows CI에서도 빌드·CTest·STEP 1 시험(39개)이 통과했고, 음원이 없는 S1-15a·b만 BLOCKED다. Linux CI의 STEP 0 회귀에서 T17-R1 1건이 환경 탓으로 실패한다(TD-19). Windows 실기기 결과는 없다.

## 1. 실행 환경

| 환경 | 내용 | 한 일 |
|---|---|---|
| Linux 컨테이너 | Ubuntu 24.04, Xeon 2.1 GHz vCPU 4개, RAM 15.7 GB, Python 3.13.18, PySide6 6.12.0, pydantic 2.13.5, GCC 13.3 | 구현, 전체 시험, 화면 캡처(offscreen) |
| Linux CI | GitHub Actions ubuntu-24.04 | 빌드, CTest, STEP 0·1 pytest, 실행 진입점(4.2절) |
| Windows CI | GitHub Actions windows-2022, MSVC 19.44 | 빌드, CTest, STEP 1 pytest, 실행 진입점(4.2절) |
| Windows 실기기 | — | 실행하지 않음 |

## 2. 구현 내용

### 2.1 애플리케이션 기반

| 항목 | 구현 | 위치 |
|---|---|---|
| 정식 앱 구조 | `src/sonaria/` 패키지(core·model·commands·storage·themes·engine·ui), `pyproject.toml`. 코어는 Qt 없이 동작 | AD-17 |
| PoC 엔진·바인딩 보존 | `prototypes/step0/` 그대로 두고 앱이 찾아 연결. 내보내기 품질 모드만 추가 | `engine/native.py` |
| 실행 진입점 | `python -m sonaria`, GUI 스크립트 `sonaria`, `--version`, `--dev`, `--data-dir`, `--project`, `--smoke-test`, `--screenshots` | `__main__.py` |
| 한국어 전용 UI | 문자열 리소스 한 곳(`resources/strings/ko/app.json`, 키 약 390개), Qt 표준 문구 한국어 번역 | AD-23 |
| 의존성·환경 설정 | `requirements/app.txt`·`dev.txt` 고정 버전, 글꼴 lock 파일과 받기 도구 | AD-25 |
| 개발·일반 모드 | 데이터 위치·로그 수준 구분 | AD-26 |

### 2.2 프로젝트 데이터 모델

Workspace, Project(정보), Arrangement(트랙·클립·마커·반복), Track, Clip, Note, Performance(음표별 표현), Instrument(발음 지연 설정 포함), Automation, Mix(채널), Master(내보내기 설정 포함)와 확장 규격 Branch·Analysis·Game Metadata. 960 PPQ 정수 tick, 템포·박자·조성 맵, tick·초·샘플·마디:박:tick 변환, UUID4 ID, 스키마 버전 v1. 원본 작곡과 연주 표현은 다른 파일이다. 상세는 `docs/PROJECT_SCHEMA.md`.

### 2.3 편집 명령 시스템

음표 추가·삭제·이동·길이, 연주 표현, 클립 추가·삭제, 트랙 추가·삭제·순서·이름, 시간 맵 변경. 복합 명령은 원자 적용(하나라도 실패하면 전체 되돌림). 실행 취소·다시 실행(기본 1,000단계), 변경 내역, 잘못된 명령 시 원본 보존. AI(STEP 7)와 같이 쓸 선언형 요청·검증 계층. 상세는 `docs/COMMAND_SYSTEM.md`.

### 2.4 저장·복구

만들기·열기·저장·다른 이름으로 저장, 세대별 원자 저장(파일 조각 11개 + SHA-256 + manifest 교체)과 보관 세대(기본 10), 자동 저장(본 세대와 분리, 기본 60초), 비정상 종료 감지와 복구, 잠금(중복 실행 거부·죽은 PID 인수·복사본 허용), 누락 리소스 검사, 스키마 마이그레이션(STEP 0 PoC 형식 → v1, 새 스키마 거부), 사본의 ID·잠금 처리. 상세는 `docs/PROJECT_SCHEMA.md` 5·6장.

### 2.5 디자인 시스템

기본 Eclipse Cathedral, 추가 Lunar Cathedral·Obsidian Crown. 색은 MASTER_SPEC 표 그대로, 상호작용 토큰 4개 유지. Pretendard·JetBrains Mono·Cinzel(고정 버전, 해시 확인). 사용자 테마 만들기·편집·저장·가져오기·내보내기·삭제, 재시작 없는 전환, 대비 경고(색은 바꾸지 않음), 키보드 포커스 링. 상세는 `docs/THEME_SYSTEM.md`.

### 2.6 메인 창

| 영역 | 구현 | 개발 예정 표시 |
|---|---|---|
| 메뉴바 | 파일·편집·트랙·재생·보기·도구·도움말 | MIDI 가져오기(STEP 4), 오디오 내보내기(STEP 2), 악보(STEP 11), 라이브러리 관리자(STEP 3), AI 스튜디오(STEP 7) |
| 재생 컨트롤 영역 | 위치(마디:박:tick, 시간), 템포·박자·조성 편집(명령, 실행 취소 가능) | 재생·정지·반복(STEP 2) |
| 악기 라이브러리 패널 | 프로젝트 악기 목록(엔진, 보정 지표) | 라이브러리 관리(STEP 3) |
| 타임라인 | 트랙 머리·클립 표시, 선택, 키보드 이동 | 클립 편집(STEP 4) |
| 피아노 롤 | 음표 표시, 선택, 끌어 이동·길이 변경, 두 번 눌러 추가, Delete 삭제, 화살표 이동(모두 명령) | 퀀타이즈·벨로시티 레인 등(STEP 4) |
| 인스펙터 | 트랙·클립·음표 값 표시 | 직접 편집(STEP 4) |
| AI 패널 | 모드 5종 자리 | 전부 비활성(STEP 7) |
| 상태 표시줄 | 엔진 상태, 작업 수, 저장·자동 저장 상태 | 출력 장치·버퍼(STEP 2) |
| 배치 | 도크 이동·숨김·분리, 창·분할 크기 저장·복원, 배치 초기화 | |
| 시작 화면 | 새 프로젝트, 열기, 예제 프로젝트, 최근 프로젝트(없어진 경로 표시·목록에서 빼기) | |

미구현 동작은 모두 비활성이고 메뉴 문구에 "(STEP n 예정)", 툴팁에 "개발 예정(STEP n)"이 있다. 활성인데 처리기가 없는 동작은 0개다(S1-14).

### 2.7 공통 관리

설정 관리자(손상 시 백업 후 기본값), 단축키 관리자(충돌 거부, 사용자 지정 저장), 작업 관리자(진행·취소·실패 알림, 대화 상자), 로그(민감 정보 가림, 순환)·처리되지 않은 예외 보고서·진단 정보, 리소스 경로 관리, 네이티브 엔진 연결 상태(엔진 점검 렌더, 시간 변환 일치 확인), 스레드 분리(AD-21).

## 3. 기술 결정 반영(지시서 1장)

| 결정 | 반영 | 확인 |
|---|---|---|
| Windows 기본 SFZ 엔진 sfizz | MASTER_SPEC 2장, AD-03 | 실기기 시험은 최종 검증 조건(TD-01) |
| FluidSynth 63샘플 허용 유지 | 변화 없음 | T08-R1 PASS 유지 |
| liquidsfz Windows 이식 보류 | Linux 백엔드 유지 | Windows CI에서 여전히 컴파일 불가(기록용 단계 유지) |
| sfizz 버전 고정 | 구성 첫머리 검사(1.2.3, 커밋 4e70dc0) | S1-15c PASS |
| 내보내기 표준·고품질 | 엔진 `highQualityOffline`, 프로젝트 `Master.export_quality`, 설정 기본값 | S1-15a·b PASS |
| 보정 기본 지표 t10, 패치별·연주법별 | `Instrument.latency` | 모델 시험(S1-04) 범위. 적용 경로는 STEP 3·5 |
| T19-R1 기록 보존, T19-R2 분리 설계 | `docs/TECHNICAL_DEBT.md` 3장 | 실행은 STEP 6 |
| AI 실호출 STEP 7로 연기 | AI 패널 비활성 | 유료 API 호출 0회 |
| 미검증 유지 항목 | 7장 | |

## 4. 시험 결과

기준은 실행 전에 커밋한 `docs/STEP_1_TEST_PLAN.md` 그대로다. 결과 파일 사본은 `docs/step1_evidence/results/`.

### 4.1 Linux 컨테이너(최종 회귀 실행, 2026-12-01)

| ID | 상태 | 결과 |
|---|---|---|
| S1-01 회귀 | **PASS** | CTest 4/4, pytest `tests/step0` + `tests/step1` 62개 통과(229.6초). STEP 0 결과 파일 판정이 STEP 0.5 최종과 같음(T08_timing FAIL, T16 BLOCKED, 나머지 PASS) |
| S1-02 CI | **PASS** | 4.2절. 두 CI 모두 빌드·CTest·STEP 1 시험 통과. Linux CI의 STEP 0 회귀에 T17-R1 실패 1건(환경 의존, TD-19) |
| S1-03a | **PASS** | 무작위 템포 맵 200개 × 48·44.1 kHz, 404,147개 지점에서 파이썬 = 네이티브 엔진(불일치 0) |
| S1-03b~g | **PASS** | 정확값 대비 최대 0.5000000001샘플, 샘플·초 왕복 실패 0, 박자 맵 50개 왕복 실패 0, 템포 지점 추가·삭제 시 앞쪽 위치 변화 0, 잘못된 맵 8종 거부 |
| S1-04a~c | **PASS** | JSON 왕복 바이트 동일, 잘못된 입력 20종 거부, 표현 변경 시 작곡 데이터 불변 |
| S1-05a~f | **PASS** | 명령 13종 취소·다시 실행, 무작위 1,000개 왕복, 위반 12종 거부, 복합 명령 6위치 실패 되돌림, 변경 내역, 요청 계층 |
| S1-06a~k | **PASS** | 저장·열기, 실패 주입 6지점, 손상 세대·manifest 복구, **강제 종료 30회 모두 저장했던 상태로 열림**, 자동 저장 복구, 잠금 4가지, 사본, 마이그레이션, 누락 리소스 5종, 쓰기 오류 2종 |
| S1-07a | **PASS** | 10만 음표 생성·검증 0.77초(기준 5초). S1-07은 RSS 측정 수정 뒤 다시 잰 값(3회 중앙값) |
| S1-07b | **PASS** | 저장 0.31초(5초) |
| S1-07c | **PASS** | 열기 0.67초(5초) |
| S1-07d | **PASS** | 전체 이동 적용 0.91초, 취소 0.17초, 다시 실행 0.82초(각 2초) |
| S1-07e | **PASS** | 1개 편집 1,000회 0.011초, 취소 1,000회 0.005초, 처음 상태로 복귀 |
| S1-07f | **PASS** | 스냅샷 6.8 ms(50 ms) |
| S1-07g | **PASS** | 메모리 증가 449.4 MB(500 MB). 여유가 51 MB뿐이다 |
| S1-08 | **PASS** | 10 ms 타이머 간격: 저장 5회 p95 12.1 ms·최대 15.4 ms, 열기 3회 p95 16.1 ms·최대 17.8 ms, 엔진 렌더 3회 p95 10.5 ms(기준 p95 30·최대 250 ms) |
| S1-09a~d | **PASS** | 기본 3종 대비 충족, 전환 뒤 픽셀 일치·50회 전환 누수 없음, 사용자 테마 왕복·잘못된 파일 6종, Tab으로 활성 컨트롤 7개 모두 도달·포커스 링 확인 |
| S1-10a | **PASS** | 보이는 글자 845개(메인 창·시작 화면·대화 상자 7종·Qt 표준 버튼)에서 영어 노출 0 |
| S1-10b | **PASS** | UI 코드 한글 리터럴 0, 참조 키 348개 모두 리소스에 있음 |
| S1-11a | **PASS** | 엔진 있음: "연결됨(testpulse, fluidsynth, sfizz, liquidsfz)", 엔진 동작 활성. 엔진 없음(경로 지정): 앱 시작, "엔진: 없음", 엔진 동작 비활성 |
| S1-11b | **PASS** | 엔진 호출 3회 모두 브리지 스레드(GUI 스레드 0회), 결과는 GUI 스레드에서 받음 |
| S1-12 | **PASS** | `--version`, `--smoke-test`(예제 저장·다시 열기 상태 동일) 0.7초 |
| S1-13 | **PASS** | 손상 설정 백업·기본값, 단축키 충돌 거부(관리자·대화 상자), 도킹·창 크기 복원 |
| S1-14 | **PASS** | 개발 예정 동작 8개 모두 비활성·표시, 개발 예정 버튼 6개 비활성, 처리기 없는 활성 동작 0 |
| S1-15a | **PASS** | sfizz 표준 모드 오프라인 = 실시간 모드(비트 동일) |
| S1-15b | **PASS** | sfizz 고품질은 표준과 다름(-61.1 dB). FluidSynth·liquidsfz는 두 모드 같음 |
| S1-15c | **PASS** | 고정 커밋 확인, 1.2.2 소스는 구성 첫머리에서 거부 |

### 4.2 CI(GitHub Actions)

자세한 실행 기록은 `docs/step1_evidence/ci_runs.md`. 마지막 실행 기준:

| 항목 | Linux(ubuntu-24.04, `fecee8b`) | Windows(windows-2022, `21676a5`) |
|---|---|---|
| 구성·빌드(sfizz 1.2.3 고정 확인) | 통과 | 통과 |
| CTest | 4/4 | 4/4 |
| STEP 1 pytest | **39개 통과**(S1-15a·b는 음원이 없어 BLOCKED) | **39개 통과**(같음) |
| S1-07 10만 음표 | 생성 0.68, 저장 0.36, 열기 0.48초, 메모리 448.7 MB | 생성 0.79, 저장 0.36, 열기 0.56초, 메모리 471.1 MB |
| S1-08 응답성 | 저장 p95 10.3·최대 11.6 ms, 열기 p95 15.0·최대 21.1 ms | 저장 p95 12.9·최대 134.4 ms, 열기 p95 13.0·최대 23.2 ms |
| 실행 진입점(`--smoke-test`) | 통과, 엔진 연결 | 통과, 엔진 연결 |
| STEP 0·0.5 회귀 | 16개 통과, 6개 건너뜀(VSCO 음원 없음), **T17-R1 1개 실패** | 바인딩·AI·저장·테마 UI·보정 7개 통과 |
| liquidsfz | Linux 백엔드로 빌드 | MSVC·clang-cl 모두 여전히 컴파일 실패(기록용 단계) |

T17-R1(STEP 0.5 테마 대비) Linux CI 실패: 선택 배경 색을 목록 글자 근처에서 표본으로 뜨는데, CI 렌더링에서는 글자가 그 위치에 걸려 파랑 채널이 달라진다(기대 #3A3F4B, CI #3A3F52). 같은 실행에서 다른 토큰 픽셀은 모두 맞았고, 로컬에서는 PASS다. 기존 시험과 기록은 바꾸지 않았고, 글자가 없는 위치에서 재는 T17-R2를 제안했다(TD-19, 사용자 승인 필요).

Windows의 S1-07g는 첫 두 실행에서 0.0 MB로 나왔다. 메모리 조회(`GetProcessMemoryInfo`) 호출이 실패해 0을 돌려준 것이었다. `K32GetProcessMemoryInfo`로 고치고 0이 나오면 측정 실패(FAIL)로 처리하도록 시험을 강화한 뒤 471.1 MB를 얻었다.

### 4.3 기록 방식

모든 결과는 `artifacts/step1/results/<ID>.json`에 상태·환경·세부 값으로 남기고, 사본을 `docs/step1_evidence/results/`에 두었다(경로 익명화).

## 5. 시험 중 찾은 결함

### 5.1 프로그램 결함(고침)

| 결함 | 찾은 곳 | 조치 |
|---|---|---|
| 큰 프로젝트를 백그라운드로 열 때 GUI 멈춤(간격 p95 33~48 ms, 최대 329 ms) | S1-08 반복 측정 | 열기 중 순환 GC 정지 + `gc.freeze()`, 닫을 때 문서를 작업 스레드에서 덩어리로 해제, 목록 덩어리 1,000개, 파일 전체 `split` 제거, GIL 전환 간격 1 ms(AD-22) |
| 메인 창이 자기가 요청하지 않은 엔진 결과에도 모달 대화 상자를 띄워 GUI가 막힘 | S1-11b(시험이 멈춤) | 창이 요청한 작업의 결과만 표시 |
| Qt 기본 영어 문구 노출("Press shortcut", 표준 버튼 Save·Cancel 등), 엔진 경로만 있는 툴팁 | S1-10a | Qt 한국어 번역(`qtbase_ko`) 불러오기, 안내문 교체, 툴팁을 한국어 문장으로 |
| UI 코드의 한글 로그 문구 5개 | S1-10b 준비 중 | 문자열 리소스로 이동 |
| 조성·박자 상자가 프로젝트 값을 못 찾음(D 도리안인데 C 장조 표시) | 화면 캡처 확인 | 상자 데이터를 문자열로(PySide 튜플 비교 문제) |
| 프로젝트가 없을 때 재생 컨트롤에 무의미한 기본값(템포 20.00, 2/4) | 화면 캡처 확인 | 빈칸(—) 표시 |
| sfizz 버전 검사가 의존성 찾기 뒤라 의존성이 없으면 다른 오류로 먼저 멈춤 | S1-15c 준비 중 | 구성 첫머리로 옮김 |
| Windows 벤치마크 메모리 조회 실패(0.0 MB를 통과로 기록) | Windows CI 결과 | `K32GetProcessMemoryInfo` 사용, 측정값이 0이면 FAIL로 처리 |
| Ubuntu 24.04에서 `libfluidsynth-dev`만 있고 `fluidsynth` 실행 파일이 없으면 CMake 구성 실패(배포판 CMake 설정이 실행 파일을 요구) | Linux CI 첫 실행 | Linux는 pkg-config를 먼저 쓰도록 빌드 수정, CI에 `fluidsynth`도 설치 |
| CI 단계가 `| tee`로 출력을 넘겨 실패 종료 코드가 사라짐. Linux CI 첫 실행은 구성·빌드가 실패했는데도 "성공"으로 표시됐다 | Linux CI 로그 확인 | bash 단계에 pipefail 적용, FAIL 결과 내용을 로그에 출력하는 단계 추가 |

### 5.2 시험 코드 결함(고침, 기준은 그대로)

첫 실행이 FAIL로 기록됐지만 원인이 시험 코드였던 경우다. 고친 내용과 이유를 남긴다.

| 시험 | 첫 결과 | 원인 | 조치 |
|---|---|---|---|
| S1-05f | FAIL | 비교용 문서를 따로 만들어 생성 시각이 달랐음 | 같은 시작 문서를 복사해 비교 |
| S1-09b | FAIL | "초점 없는 버튼"이 실제로 초점을 가지고 있었음(프로그램은 맞게 포커스 링을 그림) | 초점을 옮긴 뒤 표본 |
| S1-09d | FAIL | 스핀 상자 안의 편집 칸을 별도 컨트롤로 셈 | 초점 대리(focus proxy) 위젯 제외 |
| S1-10b | FAIL | 키 검색 정규식이 `set_attr(`의 `tr(`를 잡음 | 단어 경계 추가 |
| S1-13 | FAIL | 창 크기(1234×777)가 offscreen 가상 화면(800×800)보다 커서 Qt가 화면 안으로 줄여 복원(올바른 동작) | 화면 안에 들어가는 760×620으로 시험. **기준 문구는 그대로지만 시험 매개변수를 바꿨으므로 여기에 남긴다** |
| S1-08 | FAIL | 엔진 렌더(testpulse 10초)가 10 ms 만에 끝나 타이머 표본 0개 | 측정 창 최소 300 ms. 또 처음 1회 측정에서 표본이 적어 저장 5회·열기 3회·렌더 3회 반복으로 바꿈(이 반복 측정이 5.1의 실제 결함을 드러냄) |
| 전체 | 수집 오류 | STEP 0과 STEP 1의 `conftest.py` 모듈 이름 충돌 | STEP 1 시험을 패키지로, 공용 도구는 `s1util.py` |
| S1-07g | PASS(값 0.0 MB, 무효) | 전체 회귀에서 벤치마크 자식 프로세스가 `ru_maxrss`로 pytest 부모의 최대 메모리(약 1 GB)를 시작값으로 물려받음(Linux는 exec 뒤에도 이어짐) | `/proc/self/status`의 VmRSS·VmHWM으로 측정. 다시 잰 값 449.4 MB(기준 500 MB) |

## 6. STEP 0.5 보고서 정정

지시에 따라 청취 관련 상충 문장을 고쳤다. "이번에는 아무도 듣지 않았다"와 "사용자 청취함"이 함께 있던 6장을, **정식 품질 판정(하지 않음)** 과 **사용자 청취 의견(비공식, "나쁘지 않다")** 으로 나눈 표로 바꿨다. 같은 구분을 `INSTRUMENT_LATENCY_REPORT.md`에도 적용했다. 시험 결과(T19-R1 FAIL 등)는 바꾸지 않았고, STEP 1 지시서의 결정은 보고서 끝 부록으로 덧붙였다.

## 7. 미검증 항목

| 항목 | 상태 | 비고 |
|---|---|---|
| Windows 실기기(화면, 오디오 장치, 파일 시스템 강제 종료) | 미검증 | TD-01, TD-11 |
| Windows 실시간 메모리 할당 | 미검증 | TD-02 |
| 음압 표준 적합성 | 미검증(T16 BLOCKED) | TD-08 |
| AI 실호출 | 미검증 | TD-07 |
| 정식 청취 판정 | 하지 않음 | T19-R2d(STEP 6) |
| 오디오 재생·내보내기 | 미구현(STEP 2) | 엔진 품질 모드만 |
| 대형 데이터 응답성의 수십만 음표 규모 | 미검증 | TD-16(10만 음표는 Windows CI에서도 기준 안) |
| T17-R1의 CI 재현 | Linux CI FAIL(환경 의존) | TD-19, T17-R2 제안 |
| VSCO 실녹음이 필요한 S1-15a·b의 CI 실행 | CI는 BLOCKED(음원 없음), 로컬 PASS | 음원은 저장소·CI에 넣지 않음 |

## 8. 재현 절차

`README.md` "실행"·"시험" 절. 시험 결과 사본 갱신:

```bash
python tools/collect_step1_evidence.py
```

화면 캡처(기본 테마 3종 + 시작 화면, `docs/step1_evidence/ui/`):

```bash
python -m sonaria --screenshots docs/step1_evidence/ui
```

## 9. 다음 단계

후속 과제는 `docs/TECHNICAL_DEBT.md`(TD-01~TD-18)에 있다. 지시에 따라 STEP 2(오디오)는 시작하지 않았다.

## 10. 산출물

| 경로 | 내용 |
|---|---|
| `docs/STEP_1_REPORT.md` | 이 보고서 |
| `docs/STEP_1_TEST_PLAN.md` | 시험과 합격 기준(실행 전 커밋) |
| `docs/PROJECT_SCHEMA.md`, `docs/COMMAND_SYSTEM.md`, `docs/THEME_SYSTEM.md`, `docs/TECHNICAL_DEBT.md` | 설계 문서 |
| `docs/ARCHITECTURE_DECISIONS.md` | AD-17~AD-26 추가, AD-03·06·12 갱신 |
| `MASTER_SPEC.md` | 0.3.0, 16장 |
| `src/sonaria/`, `resources/`, `pyproject.toml`, `requirements/` | 애플리케이션 |
| `tests/step1/` | STEP 1 시험 |
| `tools/bench_step1.py`, `tools/fetch_fonts.py`, `tools/collect_step1_evidence.py` | 도구 |
| `.github/workflows/sonaria-linux.yml`, `sonaria-windows-msvc.yml` | CI |
| `docs/step1_evidence/` | 결과 JSON 사본, 실행 화면 |
