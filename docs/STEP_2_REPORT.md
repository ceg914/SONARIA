# STEP 2 구현 보고서(네이티브 오디오 엔진)

- 작성일: 2026-12-02
- 범위: "SONARIA STEP 2: Native Audio Engine" 지시서의 항목. **STEP 3은 시작하지 않았다.**
- 결론: 지시서 2~8장의 구현 범위를 만들었다. 실행 전에 커밋한 시험 기준(`docs/STEP_2_TEST_PLAN.md`, 커밋 `87c2bc7`)으로 시험 72개(로컬 Linux 71개, CI 판정 S2-03 1개)를 돌렸다. PASS 64, 측정 4, **FAIL 3**(S2-09a 같은 음원 트랙의 메모리, S2-05i 10분 재생 뒤 남은 보이스, S2-03 CI에서 STEP 2 시험 일부 실패), **BLOCKED 1**(S2-05h Windows 실기기)이다. STEP 0·1 회귀에서 새로 생긴 FAIL은 없다. Windows 실기기 결과는 없다. 청취 품질은 사용자가 듣기 전이라 판정하지 않았다.

## 1. 실행 환경

| 환경 | 내용 | 한 일 |
|---|---|---|
| Linux 컨테이너 | Ubuntu 24.04, Xeon 2.1 GHz vCPU 4개, Python 3.13.18, PySide6 6.12.0, GCC 13.3, FluidSynth(apt), sfizz 1.2.3(고정 커밋), liquidsfz, PortAudio(ALSA·OSS, 출력 장치 없음) | 구현, 전체 시험, 청취 WAV, 화면 캡처(offscreen) |
| Linux CI | GitHub Actions ubuntu-24.04, apt FluidR3·MuseScore 사운드폰트 | 빌드, CTest, STEP 0·1·2 pytest(성능 측정 제외), 실행 진입점(3.4절) |
| Windows CI | GitHub Actions windows-2022, MSVC, vcpkg FluidSynth·PortAudio·libsndfile, 합성 사인 악기 | 빌드, CTest, STEP 0 일부·STEP 1·2 pytest(성능 측정 제외), 실행 진입점(3.4절) |
| Windows 실기기 | — | 실행하지 않음. 사용자 PC용 도구만 만듦(`tools/windows/step2_device_test.py`) |

실제 음원: FluidR3_GM.sf2(148 MB), MuseScore_General_Lite.sf3(40 MB), VSCO 2 CE 하프·플루트(SFZ). 이 컨테이너에는 소리를 내는 장치가 없어 실시간 시험은 모두 가상(null) 장치(벽시계로 콜백을 부르는 스레드)로 했다.

## 2. 구현 내용

### 2.1 네이티브 엔진 정식 통합

| 항목 | 구현 | 문서 |
|---|---|---|
| 위치 | PoC(`prototypes/step0/native`)를 최상위 `native/`로, 빌드 진입점은 루트 `CMakeLists.txt` | AD-27 |
| 모듈 | 같은 바인딩 소스로 `sonaria_native`(앱)·`sonaria_poc`(STEP 0/0.5 회귀), `build_info()` 소스 해시 | `AUDIO_ENGINE.md` 1장 |
| 스레드 | GUI / 서비스 제어("sonaria-audio") / 오디오 / 작업 스레드 / 장치 감시 | `AUDIO_ENGINE.md` 2장, AD-31 |
| 명령 큐 | 제어 잠금과 분리. 10만 음표 컴파일 중에도 명령 p99 0.008 ms 이하 | AD-29 |
| 이벤트 전달 | numpy 열 배열(GIL을 놓고 읽음), 클립·음표 단위 캐시 | AD-32 |

### 2.2 오디오 장치

- PortAudio, Windows 기본은 WASAPI → DirectSound → MME 순서(WDM-KS 제외)다.
- 허용 값은 44.1/48/96 kHz, 버퍼 64~2048, 기본 48 kHz/256이다. 범위 밖 값이나 장치가 지원하지 않는 값은 가까운 값과 함께 한국어로 거부하고, 열려 있던 장치는 그대로 둔다.
- 장치 감시(0.1초)로 멈춤(500 ms 콜백 없음)·오류(스트림이 스스로 끝남)를 찾는다. 같은 설정 → 기본 장치 → 가상 장치 순서로 다시 열고 위치를 잇는다.
- 설정은 (호스트 API 이름, 장치 이름)으로 저장·복원한다. 장치가 없으면 기본 장치로 열고 알린다.

자세한 내용은 `docs/AUDIO_DEVICE_SYSTEM.md`.

### 2.3 트랜스포트·스케줄러

재생·일시정지·정지·탐색·반복·메트로놈·카운트인(1·2마디)·템포·박자 변화·재생 헤드·미리 듣기·가상 건반(마우스·컴퓨터 키보드)·재생 중 편집·패닉·ILC(t10 기본). 울린 note on마다 짝 note off를 예약해, 재생 중 편집해도 남은 음과 중복 음이 생기지 않게 했다(AD-28). 자세한 규칙은 `docs/TRANSPORT_SCHEDULER.md`.

### 2.4 멀티트랙·믹서

- 트랙마다 볼륨·팬·뮤트·솔로를 두고, 트랙·마스터 피크 미터를 단다.
- 오디오 클립 기반: 자산 원본을 디코드해 곡 위치에 맞춰 섞고, 반복 경계에서도 샘플 단위로 맞춘다. 클립을 만드는 편집 UI는 STEP 4다.
- 작업 스레드 마감 정책(AD-30): 늦은 트랙만 빠지고 콜백은 기다리지 않는다. 오프라인 렌더는 결정적이다.
- 실시간 경로는 동적 할당 0이다. 계측기 두 종류로 확인했다(S2-08a·b).

고급 믹싱(이펙트·버스·자동화·마스터링)은 "개발 예정(STEP 8)"으로 표시했다.

### 2.5 메모리

같은 음원 공유 분석, 비활성 트랙 내리기(유휴 30초), 편집 이력 메모리, GC·GIL 전역 설정의 부작용을 쟀다. 시험 중 찾은 메모리 문제 두 건(닫은 프로젝트 결과 참조, 빈 dict의 큰 테이블)을 고쳤다. `docs/MEMORY_ANALYSIS.md`.

### 2.6 렌더

- 형식: WAV 16/24/32f, FLAC 16/24, MP3·OGG(FFmpeg).
- 범위·꼬리: 전체·선택·반복 구간 범위, 트랙별 stem, 꼬리(-90 dBFS 아래 0.5초, 최대 10초).
- 진행·검사: 진행률·취소, 클리핑·NaN/Inf 검사.
- 안전한 쓰기: 임시 파일 + fsync + `os.replace`. 실패·취소에는 최종 파일을 만들지 않고 같은 이름의 기존 파일도 건드리지 않는다.
- 표준 품질은 실시간 출력과 비트 동일하다.

`docs/RENDERING_SYSTEM.md`.

### 2.7 UI

- 트랜스포트: 처음으로·재생/일시정지·정지·반복·메트로놈·카운트인, 위치(마디:박:tick·시간).
- 화면 요소: 타임라인·피아노 롤 재생 헤드, 눈금자 클릭 탐색.
- 패널·대화 상자: 믹서 패널, 가상 건반 패널, 오디오 환경 설정 대화 상자(장치·샘플레이트·버퍼, 실제 값, 지원 형식 표), 오디오 내보내기 대화 상자(진행률·취소·결과).
- 상태 표시줄: 장치·실제 샘플레이트·버퍼, 부하·끊김·마감 초과·빠진 트랙 블록.

새 문자열은 모두 `resources/strings/ko/app.json`에 있다(전체 키 503개, STEP 1 보고 때 약 390개).

## 3. 시험 결과

기준: `docs/STEP_2_TEST_PLAN.md`(실행 전 커밋). 결과 원본: `docs/step2_evidence/results/`(목록 `results_index.md`). 첫 실행 FAIL과 중간 실행 기록: `docs/step2_evidence/first_runs/`.

### 3.1 로컬 Linux(최종 회귀 실행)

최종 회귀(2026-12-01 23:58 ~ 12-02 00:14 UTC): CTest 5/5, STEP 0 pytest 24개, STEP 1 pytest 39개(성능 포함), STEP 2 pytest 57개(성능 측정 6개 제외) 중 56개 통과·1개 실패(S2-09a). 성능 측정(S2-07g·h·i, S2-09e, S2-10k, S2-11h)과 10분 재생(S2-05i·S2-09h)은 다른 시험과 겹치지 않게 따로 돌렸다. 각 결과 파일에 기록 시각이 있다.

| 묶음 | PASS | 그 밖 |
|---|---|---|
| S2-01·02 회귀 | 2 | |
| S2-04 엔진 통합 | a~g 7 | |
| S2-05 장치 | a~g 7 | **h BLOCKED**, **i FAIL** |
| S2-06 트랜스포트·스케줄러 | a~m 13 | |
| S2-07 멀티트랙·마감 정책·성능 | a~h 8 | i 측정 |
| S2-08 실시간 경로 할당 | a·b 2 | |
| S2-09 메모리 | b·c·d·g·h·i 6 | **a FAIL**, e·f 측정 |
| S2-10 렌더 | a~j 10 | k 측정 |
| S2-11 UI | a~i 9 | |
| 합계(로컬) | 64 | FAIL 2, BLOCKED 1, 측정 4 |
| S2-03 CI | | **FAIL**(3.4절) |

주요 수치:

| 시험 | 결과 |
|---|---|
| S2-04a | 두 모듈 소스 해시 같음 |
| S2-04b | 엔진 100회 생성·해제 뒤 스레드 수 1 → 1, RSS +9.4 MB |
| S2-04f | 10만 음표 컴파일 중 명령 p99: 재생 0.008, 정지 0.001, 실시간 음표 0.003 ms |
| S2-05b | 22,050 Hz·88,200 Hz·버퍼 100·4,096·장치 미지원 96 kHz 모두 거부, 가까운 값 제시 |
| S2-05e | 멈춤 3회 0.52~0.56초, 오류 3회 0.05초 안에 복구, 위치 차 0.005초 이하, 재생 계속 |
| S2-05f | 버퍼 512로 바꿈: 위치 차 0.010초, 샘플레이트 44.1 kHz로 바꿈: 재생 유지, 위치 차 0.011초 |
| S2-06a | 일시정지 뒤 이어서 재생한 출력 = 끊지 않은 출력(차 0샘플) |
| S2-06b | 탐색 50회 testpulse 오차 0, FluidSynth 1~52샘플(허용 63) |
| S2-06c | 반복 20회, 위치 ±0, 경계 해제 20회, 끝 보유 0 |
| S2-06e | 카운트인 1·2마디, 첫 음 = 96,000·192,000샘플(±0) |
| S2-06g | 재생 헤드와 엔진 위치 차 최대 38.0 ms(기준 50 ms) |
| S2-06j | 재생 중 같은 타임라인 교체(보정 끔·켬) note on 24 = 기대 24, 무작위 편집 200회 뒤 남은 음 0, 대기열 넘침 0 |
| S2-06k | 패닉 뒤 testpulse 다음 블록 보유 0, FluidSynth·sfizz 100 ms 안 보이스 0 |
| S2-07e | 32트랙(실제 음원) 스레드 1·2·4 출력 비트 동일 |
| S2-07f | 느린 트랙 주입 50 ms × 20: 늦은 블록 콜백 최대 4.0 ms(예산 5.33, 앞선 실행 4.29 ms). 작업 스레드가 3초 멈춰도 종료 호출은 0.5초에 반환(엔진은 일부러 해제하지 않고 남김) |
| S2-08a·b | 오디오·작업 스레드 할당 0(glibc 가로채기, operator new 교체 각각) |
| S2-09g | 10만 음표 열기·닫기 10회: 혼자 실행 +1.6 MB, 전체 회귀 안에서 -373.2 MB(앞 시험이 남긴 메모리가 첫 닫기 뒤 풀림). 첫 실행 +64.6 MB FAIL |
| S2-09h | 10분 재생 1분 이후 RSS +3.8 MB, 파이썬 객체 수 변화 없음 |
| S2-10a | 표준 렌더 = 실시간 출력(testpulse·FluidSynth·sfizz 모두 비트 동일) |
| S2-10g | 무작위 시점 취소 10회 모두 0.03초 안에 반환, 남은 파일 0 |
| S2-11h | 실제 음원 32트랙 재생 중 편집 p95 23.1·렌더 15.3·열기 14.9 ms(최종 실행, 기준 30 ms) |

### 3.2 FAIL·BLOCKED

| 시험 | 결과 | 내용 |
|---|---|---|
| S2-09a 같은 음원 여러 트랙 메모리 | **FAIL** | FluidSynth 트랙을 더할 때마다 12~13 MB 증가. FluidR3(148 MB)는 기준(10% = 14.8 MB) 안이지만 MuseScore SF3(파일 40 MB → 기준 4 MB)는 12.23 MB로 넘음. 보충 측정(판정 아님): 0.09 MB 사인 SF2도 트랙당 3.11 MB라 샘플은 공유되고, 증가분은 신스 인스턴스와 프리셋 구조 비용으로 본다(`MEMORY_ANALYSIS.md` 2장, TD-25) |
| S2-05i 10분 연속 재생 | **FAIL** | 늦은 콜백 26/112,493(0.023%, 기준 0.2%), RSS 증가 3.8 MB(기준 10 MB), 멈춘 뒤 보유 음 0은 기준 안. 도구가 실행 전에 정한 "멈추고 4초 뒤 활성 보이스 0"에서 29가 남아 FAIL. 보충 측정(별도 40초 실행, 판정 아님): 4초 뒤 남은 보이스 26개는 모두 VSCO 하프였고 15초 안에 0이 됨(`S2-05i_analysis.json`). 재시험 규칙 제안은 7장 |
| S2-03 CI | **FAIL** | 두 CI 모두 빌드·CTest 통과. STEP 2 비장치 시험에서 S2-09a(두 CI)와 S2-09d(Windows 가상 장치 타이머, S2-08a 미실행)가 실패(3.4절) |
| S2-05h Windows 실기기 | BLOCKED | 이 환경에 Windows 오디오 장치가 없다. 사용자 PC 도구를 만들었다(9장) |

S2-05i는 시험 뒤 도구의 판정 규칙을 "보유 음 0, 30초 안에 보이스 0"으로 바꿔 다시 돌리려 했다. 실패 결과를 보고 기준을 바꾸는 일이라 하지 않았고, 규칙 변경은 사용자 승인 항목으로 남긴다(TD-28).

### 3.3 기존 단계 회귀(S2-01·S2-02)

| 시험 | 결과 | 내용 |
|---|---|---|
| S2-01 | PASS | STEP 0·0.5 결과 18개: 16 PASS, T08_timing FAIL, T16 BLOCKED로 기준 기록과 같음. STEP 1 결과 49개 모두 PASS. 새로 생긴 FAIL 0, 오래된 결과 0 |
| S2-02 | PASS(로컬) | T17-R2: 테마 3종 × 토큰 4개 픽셀이 토큰 색과 완전 일치. T17-R1 시험과 기록은 그대로 둠. CI 결과는 3.4절 |
| S1-08(STEP 1 응답성) | PASS | 저장 p95 13.6 ms·최대 19.6 ms, 열기 p95 17.3 ms·최대 36.7 ms |
| S2-09i(= S1-07) | PASS | 10만 음표 생성 0.89초, 저장 0.25초, 열기 0.55초, 전체 이동 0.72초, RSS 증가 433.7 MB |

### 3.4 CI(GitHub Actions)

기록: `docs/step2_evidence/ci_runs.md`. 산출물 zip은 이 환경에서 받을 수 없어 작업 로그로 확인했다.

| 실행 | 결과 |
|---|---|
| Linux CI 46781190109(2차, 커밋 6c7d81f) | 빌드·CTest 5/5. STEP 1 39개 통과. STEP 0 회귀 17 통과·6 건너뜀(VSCO 없음)·T17-R1 실패(STEP 1부터 알려진 CI 실패). STEP 2 55 통과·S2-06l BLOCKED·**S2-09a FAIL**. S2-01·S2-02 PASS |
| Windows CI 46781190136(커밋 6c7d81f) | 빌드·CTest 5/5. STEP 0 일부 9개(T17-R1·T17-R2 PASS), STEP 1 39개 통과. STEP 2 53 통과·S2-05h·S2-06l BLOCKED·**S2-09a FAIL**(합성 악기라 판정 의미 없음)·**S2-09d FAIL** |

- **S2-02(T17-R2)**: 로컬·Linux CI·Windows CI 모두 PASS. TD-19를 닫았다.
- **S2-03: FAIL.** 빌드와 CTest는 두 CI에서 통과했지만, STEP 2 비장치 시험 중 S2-09a(두 CI)와 S2-09d(Windows)가 실패했다.
- S2-09d(Windows CI): 판정식은 "S2-08a 할당 0"과 "로딩 중 늦은 콜백 비율 ≤ 로딩 없는 구간"을 함께 요구한다. Windows에서는 S2-08a를 돌리지 않는다. 가상 장치는 로딩 없이도 콜백의 49.2%가 늦어(타이머 해상도, TD-31) 로딩 구간 50.0%와 비교가 되지 않는다. 규칙대로 FAIL로 둔다. 로컬 Linux는 PASS다.
- CI에서 처음 드러난 결함 7건(프로그램 4, 시험 코드 3)을 고쳤다(5장, `ci_runs.md`). 첫 두 실행의 실패 기록은 그대로 남겼다.

### 3.5 측정 항목 요약

| 시험 | 결과 |
|---|---|
| S2-07g 트랙 수(30초, 블록 256) | 스레드 4: 8·16·32·64트랙 늦은 콜백 0.02·0.04·0.11·0.14%. 스레드 1: 64트랙 23% |
| S2-07h 동시 발음 | 512음(보이스 1,000) 블록 처리 중앙값 1.57 ms(예산 5.33 ms) |
| S2-07i 버퍼 크기(16트랙, 스레드 4) | 64~2048 모두 늦은 콜백 0.15% 이하 |
| S2-09e 64트랙 최대 RSS | 1,087.5 MB(STEP 0.5 1,489 MB) |
| S2-09f 편집 이력 | 음표 1개 편집 약 2.85 KB, 10만 음표 전체 이동 97 MB |
| S2-10k 렌더 속도(16트랙, 34초 곡) | 표준 4스레드 2.52초(0.074배), 고품질 4스레드 9.47초(0.279배) |

자세한 표는 `docs/BENCHMARK_REPORT.md` 10장.

## 4. 확정 결정 반영(지시서 1장)

| 결정 | 반영 |
|---|---|
| sfizz 1.2.3(고정 커밋) Windows 기본 SFZ 유지 | `cmake/SonariaSfizzPin.cmake`(루트), S2-10a·b sfizz 경로 |
| liquidsfz Windows 이식 안 함 | Windows는 sfizz만. TD-22 |
| FluidSynth 63샘플 허용, 내부 스케줄러·SFZ ±1샘플 | S2-06b(FluidSynth 오차 1~52샘플, testpulse 0), S2-06c·d·e(±0) |
| ILC 기본 t10 | 서비스가 측정 표를 찾아 적용, S2-06l(T21-R1 유지) |
| 테마 3종 | 새 패널·대화 상자도 같은 토큰. 재생 화면 3종(S2-11i) |
| T17-R2 승인(글자 없는 위치, 기준 그대로), T17-R1 실패 기록 보존 | `tests/step0/test_t17_r2_theme_contrast.py`. 결과는 3.3절 |
| 한국어 UI만 | 새 문자열 모두 리소스, UI 코드 한글 리터럴 0(S1-10b 회귀) |

## 5. 시험 중 찾은 결함

### 5.1 프로그램 결함(고침)

| 결함 | 찾은 곳 | 원인과 조치 |
|---|---|---|
| STEP 1 응답성 시험 S1-08 재실패(저장 p95 44~52 ms) | STEP 1 회귀 | 바인딩이 파이썬 이벤트를 하나씩 읽으며 GIL 점유, 편집마다 전체 재컴파일, 백그라운드 파이썬이 GUI의 Qt 호출을 굶김 → numpy 열 배열, 클립 캐시, 양보(AD-32). 5회 연속 PASS로 복귀 |
| 클립 필드 추가로 저장 바이트가 STEP 1과 달라짐 | STEP 1 회귀 | 기본값 필드는 쓰지 않음. 음표 클립만 있으면 STEP 1과 바이트 동일 |
| 슬라이더 초점 표시 없음, UI 로그 한글 리터럴, 뮤트·솔로가 toggled에 반응 | S1-09d, S1-10b, S1-14 | QSS 초점 규칙, 문자열 키, clicked로 |
| FluidSynth OpenMP 스레드 3개가 남음 | S2-04b 첫 실행 FAIL(스레드 1 → 7) | `OMP_NUM_THREADS=1`을 모듈 로드 전에(AD-34) |
| 10만 음표 프로젝트를 열고 닫을 때마다 약 3.85 MB 남음 | S2-09g 첫 실행 FAIL(10회 +64.6 MB) | 작업 핸들이 결과(문서)를 계속 참조, `pop`한 dict의 테이블이 남음 → 결과 참조 해제·작업 기록 50개 제한·`clear()`·`malloc_trim`(AD-35). 다시 실행 +1.6 MB |
| 상태 표시줄 툴팁은 호스트 API를 `none`, 설정 대화 상자는 `-`로 표시 | S2-05c 첫 실행 FAIL | 같은 함수(`devices.host_label`)로 표시 |
| 재생 중 GUI 응답성 | S2-11h 첫 실행 FAIL(렌더 중 p95 30.7 ms, 최대 116.8 ms) | 엔진 해제를 GIL 밖으로, 그리기 영역 밖 Qt 호출 생략, 배열 잇기 양보, 음표별 캐시, 무관한 편집에 피아노 롤 다시 그리지 않음(AD-32). 중간 실행 FAIL 2회 포함 기록 보존, 최종 3회 PASS |
| 도크 탭 줄이 가상 건반 안내 문구 위에 겹쳐 보임 | S2-11i 화면 검토 | Qt가 남긴 탭 줄을 숨김(TD-29) |
| `tools/build_step0_linux.sh`가 옮기기 전 경로를 가리킴 | 문서 작성 중 | 루트 CMake와 `build/native`로 |
| 탭 줄 정리가 30 ms 타이머로만 돌아, 창을 띄운 직후 초점 순회 시험이 숨기기 전 탭 줄을 셈 | Linux CI S1-09d | 창이 보이는 순간 바로 정리 |
| 두 모듈을 한 프로세스에서 불러오면 pybind11 타입 등록 충돌(MSVC) | Windows CI S2-04a | `py::module_local()` |
| 샘플레이트를 바꾼 직후 위치·재생 여부를 첫 콜백 전 값(0, 정지)으로 읽음 | Windows CI S2-05f | 장치를 연 뒤 첫 콜백까지(최대 0.5초) 기다림 |
| Windows CI 워크플로 YAML 오류(단계 이름의 콜론) | Windows CI | 이름을 따옴표로 |

### 5.2 시험 코드 결함(고침, 기준은 그대로)

| 결함 | 내용 |
|---|---|
| S2-08b 계측기의 전역 카운터 경쟁 | 첫 실행 FAIL 기록 보존. 스레드별 카운터로, 계측기가 장치 시작을 기다리도록(`attachDevice`)·실제 블록 길이마다 처리하도록 고침 |
| S2-07f 측정 대상 | 계획의 기준(마감 초과가 생긴 블록의 콜백 시간) 대신 전체 블록 최대를 보던 것을 고치고, 오디오 스레드를 실시간 우선순위로 돌림. **이전에 한 번 FAIL이 났던 실행의 JSON은 다시 실행하며 덮어써 남아 있지 않다.** 고친 뒤에도 10회 중 1회는 예산을 넘었다(TD-20) |
| S2-09g, S2-11h가 모달 대화 상자에서 멈춤 | 오프스크린에서 "없는 프로젝트" 오류·"저장하지 않은 변경" 확인 대화 상자가 이벤트 루프를 막음(결과 기록 전). 대화 상자를 기록만 하도록, S2-11h는 다시 열기 전에 저장 표시 |
| 그 밖 | 도우미 이름이 pytest 시험으로 수집됨, S2-06d 끝부분 클릭, S2-06l이 T21 결과를 읽는 경로, 명령 인자 이름, S2-04d가 보호 음표가 있는 클립을 지우려 함, S2-11f 순서 |
| 계획에 있던 시험 누락 | S2-04e(GUI 스레드 분리)·S2-05c(실제 설정 표시)를 만들지 않은 채 돌리다 결과 대조 중 찾아 작성·실행 |
| CI 환경을 고려하지 않음 | S2-06l: 음원이 없어 BLOCKED로 기록하고도 pytest는 실패로 끝남 → 건너뜀으로. S2-09d: 합성 사인 SF2에 없는 프로그램 8 → 실제 음원이 없으면 0. S2-01: Windows CI가 돌리지 않는 STEP 0 시험을 "결과 없음"으로 셈 → "이 환경에서 실행 안 함"으로 따로 기록(계획의 S2-01 기준은 로컬·Linux CI만 정함) |

### 5.3 고치지 않은 것

- S2-09a FAIL: FluidSynth 인스턴스 비용을 줄이려면 트랙과 신스의 대응을 바꿔야 한다(TD-25).
- S2-05i FAIL: 판정 규칙 변경에 승인이 필요하다(TD-28).
- 보이는 클립 안 음표를 고칠 때 피아노 롤 전체 다시 그리기(약 5 ms, TD-30).

## 6. 청취 자료

자체 작곡 선율(D 도리안, 96 BPM)을 제품 렌더 경로로 만들었다(`tools/make_step2_listening.py`). WAV는 커밋하지 않았다(`artifacts/step2/listening/`, 약 96 MB).

| ID | 내용 | 음원 | 길이 | 피크 | 자동 검사 |
|---|---|---|---|---|---|
| L-01 | 피아노 독주 | FluidR3 #0 | 20.7초 | -23.5 dBFS | PASS |
| L-02 | 하프 독주 | VSCO 하프(sfizz) | 23.4초 | -27.7 dBFS | PASS |
| L-03 | 플루트 독주 | VSCO 플루트(sfizz) | 21.0초 | -31.5 dBFS | PASS |
| L-04 | 오르골 독주 | FluidR3 #10 | 20.5초 | -24.4 dBFS | PASS |
| L-05 | 합주 + stem 5개 | 피아노·현악·오르골·하프·플루트 | 23.0초 | -27.1 dBFS | PASS(stem 합 차 4.8e-7) |
| L-06 | 반복 구간(5~6마디) 3회 | — | 18.0초 | -23.8 dBFS | PASS(회차 시작 상관 0.997) |
| L-07 | ILC 끄기/켜기 | VSCO 플루트 | 21.0초 ×2 | -31.5 dBFS | PASS(아래 설명) |
| L-08 | sfizz 표준/고품질 | VSCO 하프 | 23.4초 ×2 | -27.7 dBFS | PASS(차 RMS -104.6, 최대 -77.0 dBFS) |

- 자동 검사는 렌더 성공·유한값·클리핑 0·소리 나는 길이를 본다. **음질은 판정하지 않았다**(`status: 미판정(청취 전)`).
- 음압 정규화가 없어(STEP 8) 피크가 -23~-32 dBFS로 작다. 들을 때 볼륨을 올려야 한다.
- L-07의 음별 t10 측정은 레가토 선율에서 앞 음 소리가 남아 대부분 창 시작값(-30 ms)에 걸렸다. 보정 효과를 보여 주지 못하는 측정이다. 앞 음이 없는 첫 음만 끄기 46.2 ms → 켜기 0.0 ms였다.

## 7. 사용자 결정이 필요한 항목

1. **S2-05i-R2 승인 여부**: 남은 음을 "보유 음 0이고 30초 안에 활성 보이스 0"으로 다시 재는 재시험(4초 시점 값도 기록). S2-05i 첫 기록과 규칙은 그대로 둔다(TD-28).
2. **S2-09a 대응 방향**: 같은 사운드폰트 트랙을 신스 하나로 묶을지(메모리 감소, 트랙별 신스 상태 분리와 리버브 공유 문제), 측정 기록만 두고 갈지(TD-25).
3. **장치 분리 때 동작**: 지금은 기본 장치로 이어서 재생한다(시험 계획대로). "분리 시 일시정지" 선택을 둘지(TD-23).
4. **청취 판정**: L-01~L-08을 듣고 의견을 주면 정식 청취 양식이 생길 때까지 의견으로만 기록한다(STEP 1 규칙).

## 8. 미검증 항목

- Windows 실기기 전체(S2-05h): WASAPI 출력, 실제 장치 분리·복구, 10분 끊김, MMCSS 효과, WASAPI 자동 샘플레이트 변환, 실제 장치의 보고 지연 표시(S2-05c는 가상 장치로만 확인).
- Windows에서 FluidSynth OpenMP 여부(TD-21), 닫은 프로젝트 메모리 반환(TD-27).
- 실제 장치에서 들리는 끊김. 이 문서의 늦은 콜백 수는 가상 장치 기준이다.
- 청취 품질(6장).
- 10분보다 긴 재생, 수십만 음표 규모.
- S2-10k(렌더 속도)·S2-07g/h/i·S2-09e는 마지막 코드 변경(음표별 캐시·그리기 최적화·엔진 해제) 전에 쟀다. 바뀐 코드는 실시간 처리 경로가 아니지만 다시 재지는 않았다.

## 9. 재현 절차

Linux:

```bash
cmake -S . -B build/native -G Ninja -DCMAKE_BUILD_TYPE=Release -DSONARIA_SFIZZ_SOURCE_DIR=<sfizz-1.2.3> -DSONARIA_LIQUIDSFZ_SOURCE_DIR=<liquidsfz> -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
```

```bash
cmake --build build/native --parallel && ctest --test-dir build/native --output-on-failure
```

```bash
QT_QPA_PLATFORM=offscreen SONARIA_AUDIO_DEVICE=null OMP_NUM_THREADS=1 python -m pytest -q tests/step2
```

```bash
python tools/run_long_playback.py --minutes 10
```

```bash
python tools/make_step2_listening.py
```

```bash
QT_QPA_PLATFORM=offscreen python tools/collect_step2_screens.py docs/step2_evidence/ui
```

Windows 실기기(사용자 PC):

```bash
powershell -ExecutionPolicy Bypass -File tools\windows\verify_windows.ps1
```

```bash
python tools/windows/step2_device_test.py --minutes 10
```

두 번째 도구는 장치 목록·지원 형식, 실제 음원 8트랙 WASAPI 10분 재생, 멈춘 뒤 남은 음, 재생 중 장치 분리·복구(안내에 따라 직접 뽑고 꽂음), 할당 계측을 하고 `artifacts/step2/windows_device/result.json`을 남긴다. 이 파일이 생기면 S2-05h가 그 판정을 기록한다.

## 10. 산출물

| 종류 | 위치 |
|---|---|
| 보고서·계획 | `docs/STEP_2_REPORT.md`, `docs/STEP_2_TEST_PLAN.md` |
| 설계 문서 | `docs/AUDIO_ENGINE.md`, `TRANSPORT_SCHEDULER.md`, `AUDIO_DEVICE_SYSTEM.md`, `RENDERING_SYSTEM.md`, `MEMORY_ANALYSIS.md` |
| 갱신 | `docs/BENCHMARK_REPORT.md` 10장, `TECHNICAL_DEBT.md`(TD-20~30, 기존 항목 상태), `ARCHITECTURE_DECISIONS.md`(AD-27~35), `MASTER_SPEC.md` 17장, `PROJECT_SCHEMA.md`(Clip 오디오 필드), `README.md`, `prototypes/step0/README.md` |
| 시험 | `tests/step2/`(S2-04~S2-11), `tests/step0/test_t17_r2_theme_contrast.py`, `native/tests/test_step2_engine.cpp`, 할당 계측기 2종 |
| 도구 | `tools/make_test_instruments.py`, `make_step2_listening.py`, `run_long_playback.py`, `collect_step2_screens.py`, `collect_step2_evidence.py`, `measure_instrument_memory.py`, `tools/windows/step2_device_test.py` |
| 증거 | `docs/step2_evidence/`(results, first_runs, ui, listening_index.json, ci_runs.md) |

## 11. 다음 단계

STEP 3(악기 라이브러리)은 지시가 있을 때 시작한다. 그 전에 7장 결정과 Windows 실기기 시험(9장)이 있으면 STEP 2 판정을 보완할 수 있다.

## 12. STEP 2 ADDENDUM — 트랙·마스터 인서트 이펙터 체인(2026-12-02)

`STEP_2_ADDENDUM.md`(사용자 업로드)의 요구를 구현했다. 기존 1~11장의 구현·시험·수치는 하나도 바꾸지 않았다. 기준: `docs/STEP_2_TEST_PLAN.md` 12장. 근거 커밋: `c1cbcc3`(계획·기준선) ~ `f0c88eb`(S2A 시험), 결과 커밋 `5bf4d42`.

### 12.1 구현 내용

| 구성 | 내용 |
|---|---|
| DSP 모듈 | Gain/Trim(`gain_db`, −24~+24dB), Soft Clip(`drive_db`, 0~+24dB, 다항식 1.5x−0.5x³, tanh 등 초월함수 금지) — `native/engine/effects.hpp/cpp` |
| 체인 위치 | 트랙: `mixRegions` 뒤·게인·팬 램프 앞(프리페이더). 마스터: 트랙 합산 뒤·마스터 게인 램프 앞 |
| 인스턴스 재사용 | 구조 변경 시 같은 instance_id는 shared_ptr 복사로 재사용(파라미터·스무딩 상태 유지), 기존 세대+graveyard 패턴 |
| 엔진 API | `set/get_track_effect_chain·param·enabled`, 마스터 대응, `known_effect_types`·`effect_capabilities`·`effect_param_decls` — `native/bindings/module.cpp` |
| 모델 | `EffectInstance`, `ChannelStrip`/`Master.insert_effects`(최대 8개, 비어 있으면 저장 생략) — `src/sonaria/model/entities.py` |
| 레지스트리 | `src/sonaria/model/effects_registry.py`(C++과 값까지 대조 확인), `audio/effects.py`는 재내보내기 |
| 명령 | `AddEffect`/`RemoveEffect`/`ReorderEffect`/`SetEffectParam`/`SetEffectEnabled`(트랙·마스터 공용) |
| 서비스 | `_apply_mix`가 체인 구조 변경이 있을 때만 `set_*_effect_chain`을 부름(diff), 렌더(`render.py`)에도 체인 적용 |
| UI | 도구 메뉴 "이펙터 체인(검증용)" 대화상자. Soft Clip은 "구조 검증용"으로 표시, 레지스트리에 없는 효과는 화면에 나타나지 않음 |

### 12.2 S2A 시험 결과

전부 공식 길이로 실행, 결과 원본 `docs/step2_evidence/results/S2A-*.json`.

| 시험 | 결과 | 주요 수치 |
|---|---|---|
| S2A-01 빈 체인 회귀 | PASS | 기준선(`bfd3d35`) 오프라인·실시간 해시 재현 |
| S2A-02 Gain DSP | PASS | 0/−6/+6/+24dB, 독립 계산 대비 최대 오차 1e-5 이하(실측 수준 1e-7) |
| S2A-03 Soft Clip DSP | PASS | 0/12/24dB, 오차 ~1e-7, `|y|≤1`, 유한값. 3차/2차 고조파 비율 468→2161→2322(drive와 함께 증가) |
| S2A-04 체인 순서 | PASS | Gain→Clip, Clip→Gain 각각 독립 계산과 일치하면서 서로 다름 |
| S2A-05 바이패스 | PASS | 안정된 바이패스 = 체인 없음, 비트 동일 |
| S2A-06 트랙·마스터 독립성 | PASS | 트랙 체인은 그 트랙만, 마스터 체인은 모든 stem을 그대로 두고 마스터만 변경 |
| S2A-07 파라미터·능력 검증 | PASS | 엔진 NaN/Inf 거부(원본 유지), 명령 계층 범위 밖 거부, 용량·가짜 지연 거부(C++ 단위 시험) |
| S2A-08 저장·복구 | PASS | 왕복 동일, 빈 체인 바이트 동일, 모르는 type_id 보존·바이패스, 실행 취소/다시 실행 |
| S2A-09 실시간 안전 | PASS | 재생 중 체인 추가·제거·순서바꿈·파라미터·바이패스 섞은 새 시나리오(`step2_chain`/`ilc=3`)에서 오디오·작업 스레드 할당 0, 양성 대조군 검출 |
| S2A-10 체인 교체·수명 | PASS | 구조 편집 3,000회(C++ `test_structural_edit_stress_realtime`), ASan 클린(제대로 계측된 `sonaria_engine_asan`) |
| S2A-11 결정성 | PASS | 체인이 있을 때도 testpulse·FluidSynth·sfizz **전부** 오프라인=실시간 비트 동일(sfizz 요구 허용치는 −80dBFS인데 완전히 일치) |
| S2A-12 샘플레이트/블록 | PASS | 44.1/48/96kHz × 블록 64·256·512·1024·2048·333 전부 오류 없음 |
| S2A-13 성능 | PASS | 8·16·32·64트랙 × 빈 체인/Gain/Gain+SoftClip, 늦은 콜백 최대 0.16%(기준 0.5%), 콜백 p99 110~256us |
| S2A-14 UI/명령 | PASS | 실제 qapp로 대화상자 조작(추가·파라미터·바이패스) → 명령 → 엔진까지 반영, 실행 취소도 엔진까지 반영 확인 |
| S2A-15 확장 계약 | PASS | testpulse 이벤트 계약, SFZ `label_key<n>`(`<control>` 헤더 opcode) 있음/없음에 따른 `features.drum_key_labels`, FluidSynth GM 타악기 뱅크(128) 조회 |
| S2A-16 내보내기 | PASS | 마스터 체인 있으면 stem 합 ≠ 마스터(차이 존재), 비어 있으면 기존 S2-10e(stem 합 = 마스터) 유지 |

### 12.3 기존 게이트 재확인(12.4, 새 시험 아님)

체인 코드를 넣은 뒤 다시 돌렸다. 전부 PASS, 수치는 11장 이전 결과와 같은 범위다.

| 시험 | 결과 | 비교 |
|---|---|---|
| S2-07e 결정적 합산 | PASS | 스레드 1·2·4 출력 비트 동일(변화 없음) |
| S2-07g 성능(스레드 4) | PASS | 8·16·32트랙 늦은 콜백 0.036~0.071%(기존 범위 안, 기준 0.5%) |
| S2-10a 표준=실시간 | PASS | testpulse·FluidSynth·sfizz 전부 비트 동일(변화 없음) |
| S2-10d/e/f | PASS | stem 합 = 마스터(마스터 체인 비움, 변화 없음) |
| S2-06a~m 트랜스포트 전체 | PASS(13개) | S2-06g 재생 헤드 차 최대 38.0 ms — 11장에 기록된 값과 정확히 같음 |

### 12.4 이 작업 중 찾아 고친 결함(ADDENDUM이 아니라 기존 코드)

| 결함 | 내용 | 조치 |
|---|---|---|
| `buildEffectChain` UAF | 구조 변경 시 move 기반 재사용이 다른 스레드가 쓰는 이전 체인을 직접 고침. ASan 간헐적 재현, TSan으로 결정적 재현(로그 보존) | `shared_ptr` 복사로 변경(AD-36) |
| `tasks_[]` 데이터 경쟁 | `runTasks()`의 CAS 전 추측 읽기가 평범한 포인터라 UB. 처음엔 거짓 경보로 오판했다가 CAS 실패 경로를 다시 봐서 바로잡음 | `std::array<std::atomic<Track*>>`로 변경(AD-37) |
| 새 이펙터 인스턴스 첫 블록 비결정성 | 생성 뒤 첫 처리의 1.0→목표값 램프가 "조용한 콜백이 먼저 있었는지"에 따라 달라짐(S2A-11 실패 위험, 실측으로 재현) | `primed_` 플래그로 생성 뒤 첫 처리는 램프 없이 스냅(AD-38) |
| `Engine::clearAll()`이 마스터 체인을 안 비움 | 트랙·이벤트는 비우지만 마스터 인서트 체인은 그대로 남아, 다음 프로젝트에 옛 체인이 남을 수 있음 | 빈 체인으로 교체하도록 추가(AD-39) |
| ASan 타깃이 엔진 코드를 계측 안 함 | `test_effects_asan`이 테스트 파일만 계측하고 계측 안 된 `sonaria_engine`에 링크 | 전용 `sonaria_engine_asan` 라이브러리 분리(AD-40) |

자세한 내용과 증거: `docs/ARCHITECTURE_DECISIONS.md` AD-36~AD-40, `docs/TECHNICAL_DEBT.md` TD-32.

### 12.5 후속 단계 계획(반영)

이 ADDENDUM이 구축한 인터페이스(`InstrumentBackend`/`BackendInfo`, 이펙터 레지스트리·체인)를 바탕으로 한 후속 계획은 `MASTER_SPEC.md` 18장, `docs/EFFECT_CHAIN_ARCHITECTURE.md`, `docs/INSTRUMENT_EXTENSION_ARCHITECTURE.md`에 반영했다(STEP 3 신규 악기·드럼 키트, STEP 4 피아노 롤에서 이펙터 접근, STEP 5 추가 DSP 모듈, STEP 7 AI 제안의 이펙터 조작, STEP 8 폭넓은 믹싱 UI·고급 이펙터, STEP 13 게임 오디오 믹스).

### 12.6 산출물(추가)

| 종류 | 위치 |
|---|---|
| 근거 문서 | `STEP_2_ADDENDUM.md`, `docs/STEP_2_TEST_PLAN.md` 12장 |
| 구현 | `native/engine/effects.hpp/cpp`, `native/engine/dsp_util.hpp`, `src/sonaria/model/effects_registry.py`, `src/sonaria/commands/edits.py`(효과 명령), `src/sonaria/audio/service.py`(`_apply_mix` diff), `src/sonaria/ui/dialogs/effects.py` |
| 시험 | `tests/step2/test_s2a_effects.py`, `tests/step2/test_s2_alloc.py`(S2A-09), `native/tests/test_effects.cpp` |
| 증거 | `docs/step2_evidence/results/S2A-*.json`, `docs/step2_evidence/first_runs/ADDENDUM_buildEffectChain_uaf_tsan_repro.log` |

STEP 3으로 넘어가지 않는다(추가 지시가 있을 때).

## 13. 완료 뒤 고친 결함: 부하 상태의 내보내기(2026-12-23)

STEP 2 완료 판정 뒤에 찾은 결함이다. CPU가 바쁠 때 sfizz(SFZ) 트랙을 내보내면 `done`으로 끝나면서 누르고 있는 음 일부가 약 0.2초 뒤부터 무음이 된 파일이 저장됐다. S2-10a는 부하를 주지 않아 잡지 못했다. 따라서 이 결함이 고쳐지기 전에 바쁜 컴퓨터에서 내보낸 SFZ 트랙은 소리가 빠졌을 수 있다. 원인과 고친 내용은 AD-41.

### 13.1 S2-10l 결과

| 엔진 | 판정 | 28번 중 다른 파일 | 잘린 음(224개 중) | 하프·플루트(부하 12번씩) |
|---|---|---|---|---|
| 수정 전 | FAIL | 22 | 61 | 8 / 9 |
| 수정 전 + 배정 스레드 20 ms 지연(원인 확인용) | FAIL | 7 | 217 | 1 / 1 |
| 수정 후 | PASS | 0 | 0 | 0 / 0 |

수정 전 횟수는 실행마다 달라진다. 커밋한 첫 실행 기록(`first_runs/S2-10l_first_run_FAIL_sfizz_queue.json`)은 14개·39음이다. 지연을 넣은 엔진은 거의 모든 음이 똑같이 잘려서 파일끼리는 오히려 비슷하다. 비트 비교만으로는 이런 고장을 놓치므로 음의 크기도 함께 본다.

**시험 코드를 한 번 고쳤다.** 처음 쓴 코드에는 시험 계획에 없는 조건(트랙 게인을 포함한 절대 크기가 -12 dB보다 클 것)이 잘못 들어가, 고친 엔진도 다른 항목이 모두 0인데 FAIL이 났다. 이 조건을 빼고, 계획에 적은 "기대값과 0.5 dB 이내"를 음 앞부분의 크기와 건반별 원본 진폭으로 비교하게 바꿨다. 계획의 기준은 그대로다. 고친 시험이 수정 전 엔진과 지연을 넣은 엔진을 여전히 FAIL로 판정하는지 확인했다.

### 13.2 회귀

Linux 컨테이너에서 다시 돌린 결과다(`docs/step2_evidence/ad41_regression.json`). STEP 2 완료 때의 결과 파일은 그대로 둔다.

| 대상 | 결과 |
|---|---|
| CTest | 7/7 통과 |
| 엔진·트랜스포트(S2-04a~d·f·g, S2-06a~f·j~m, S2-07a~f) | 통과 |
| 렌더 S2-10a~k | 통과(S2-10k는 측정 항목) |
| 이펙터 체인 S2A-01~16(S2A-09 제외) | 통과 |
| S2-07g 실시간 트랙 성능(단독 실행) | 통과. 스레드 4의 늦은 콜백: 8트랙 0.04%, 16트랙 0%, 32트랙 0.23%(기준 0.5% 이하) |
| 부하가 없을 때의 출력 | 하프·플루트, 표준·고품질 모두 수정 전과 비트 동일 |

GUI, 장치, 메모리, 할당 계측(S2A-09 포함) 시험은 이 컨테이너에서 다시 돌리지 않았다. 이 가운데 성능 측정이 아닌 것은 CI에서 돈다.

S2-07g에서 판정 대상이 아닌 스레드 1·64트랙의 늦은 콜백이 86%로, STEP 2 때의 9%보다 컸다. 수정 전·후 엔진을 5초씩 세 번 번갈아 재니 수정 전 7.4~23.5%, 수정 후 7.5~28.0%로 겹쳤다. 수정의 영향이 아니라 실행마다 크게 달라지는 값으로 본다.

### 13.3 확인하지 않은 것

- Windows 실기기. Linux·Windows CI에서는 S2-10l이 합성 음원으로 PASS했다. CI 전체는 두 플랫폼 모두 실패 상태인데, 실패한 시험은 수정 전과 같다(`docs/step2_evidence/ci_runs.md`).
- 실시간 재생. 재생 중에는 읽기를 기다릴 수 없어 같은 원리로 음이 끊길 가능성이 남아 있다. 재지 않았다(TD-33).


## 14. 완료 뒤 고친 결함: 실패한 내보내기가 성공으로 끝남(2026-12-23)

샘플을 못 읽은 내보내기가 `done`으로 끝나고, 한 블록에 시작하는 음이 256개를 넘으면 프로세스가 죽을 수 있었다. 원인과 고친 내용은 AD-42. 시험 기준은 [IKE_P051_TEST_PLAN.md](ike/IKE_P051_TEST_PLAN.md) 3장과 STEP_2_TEST_PLAN의 S2-10n이며 둘 다 고치기 전에 커밋했다.

### 14.1 결과

| 시험 | 수정 전 | 수정 후 |
|---|---|---|
| S2-10m 실패 감지 | FAIL(없는·잘린·지워진 샘플이 있어도 `done`) | PASS |
| S2-10n 대기열 초과(24번) | FAIL. 오프라인 렌더는 12번 만에 프로세스가 죽음 | PASS. 오프라인·실시간 모두 24번 정상 |
| 내보내기 행렬(플루트·하프, 8개 조건, 272번) | 169번이 정답과 다름(AD-41 이전 엔진) | 0번 |

플루트는 기본 키스위치(C2)만 쟀다. 행렬의 원자료는 `docs/ike/p051_export_matrix.json`이다.

### 14.2 회귀

| 시험 | 결과 |
|---|---|
| CTest | 7/7 통과 |
| STEP 0 pytest | 24개 통과, 실패 0 |
| STEP 1·2 기록 137개 | PASS 130, 측정 4, BLOCKED 1(S2-05h, Windows 실기기), FAIL 2(S2-05i, S2-09a) |
| S2-07g(재생 성능 게이트, 단독) | PASS. 처리 스레드 4에서 늦은 콜백 8트랙 0%, 16트랙 0.018%, 32트랙 0.089%(기준 0.5%) |
| 10분 연속 재생 | S2-09h PASS(1분 뒤 메모리 증가 3.7 MB, 기준 10 MB). S2-05i는 **FAIL 그대로**: 정지 뒤에도 발음 30개가 남음(완료 때 29개). 늦은 콜백은 0.004%(완료 때 0.023%, 기준 0.2%). 앞부분에 가벼운 다른 명령이 함께 돌았음 |
| 재생 비용(이전 엔진과 번갈아 3번) | FluidSynth +1.0%, 섞은 16트랙 -8.2%, sfizz만 16트랙 +4.5% |
| CI(커밋 `4e5d323`) | Linux·Windows 모두 S2-10l·m·n PASS. 두 CI 모두 전체 상태는 "실패"이며, 실패한 시험은 이전 커밋과 같다 |

기록 137개의 판정은 STEP 2 완료 때와 모두 같다. 원자료는 `step2_evidence/ad42_regression.json`.

**재생 비용.** 판정은 같지만 콜백 평균 시간은 STEP 2 기록(12월 1~2일)보다 늘었다. S2-07g 13~26%, S2-07h 11~18%, S2-07i는 -1~47%다. 이번 수정 탓인지 보려고, 5% 이내면 수정 탓이 아니라고 먼저 정하고 이전 엔진과 지금 엔진을 번갈아 쟀다(`step2_evidence/ad42_cost_ab.json`). 5% 넘게 늘어난 것은 없었다(섞은 16트랙은 8.2% 줄어, 줄어든 쪽으로 기준 폭을 벗어났다). 이전 엔진도 오늘은 885 µs로, 지금 엔진(894 µs)과 비슷하고 12월 기록(800 µs)보다 느리다. 이번 수정보다는 그 사이의 다른 변경이나 가상 머신 상태 탓으로 보이지만 어느 쪽인지는 확인하지 않았다. 같은 엔진도 실행마다 10~20% 흔들리므로, sfizz에서 몇 %쯤 느려졌을 가능성은 남는다.

### 14.3 확인하지 않은 것

- Windows 실기기. CI(Linux·Windows)에서는 S2-10l·m·n이 합성 음원으로 PASS했다.
- 실제 오디오 장치에서의 재생. 가상 장치로 잰 결과는 소리 빠짐 0이다(플루트·하프 각 18번, 이 가운데 CPU 부하 12번씩, `docs/ike/p051_realtime_dropout.json`). TD-33은 닫지 않는다.
