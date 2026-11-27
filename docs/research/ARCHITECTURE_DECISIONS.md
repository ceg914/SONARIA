# 아키텍처 결정 기록 (STEP 0)

- 작성일: 2026-11-27
- 근거: `docs/STEP_0_REPORT.md`의 시험 결과(Linux 검증 환경). Windows 실환경 결과가 아니다.
- 상태 표기: **채택**(근거 충분), **잠정**(Linux 근거만 있음, Windows 확인 필요), **보류**(사용자 결정 또는 추가 시험 필요)

## AD-01 오디오 출력 계층 — 잠정: PortAudio, 장치 계층은 교체 가능하게 분리

- PortAudio 19.6.0(Ubuntu 패키지)으로 장치 목록, 열기/닫기, 샘플레이트·버퍼 협상, 콜백 구동을 시험했다. 대상은 PulseAudio null sink(가상 장치)다.
- 가상 장치는 클록이 실제 48 kHz보다 느리게 돌았다(초당 약 3.3만~3.9만 프레임). 그래서 안정성 측정은 벽시계로 구동하는 null 장치로 했다.
- WASAPI 공유 모드, 장치 분리, 버퍼 128~2048의 실제 허용값은 확인하지 못했다(Windows 필요).
- miniaudio는 이번에 빌드하지 않았다. `AudioOutput`이 `Engine::process(float*, float*, int)`만 부르므로 장치 계층을 바꿔도 엔진은 그대로다.
- 결정: STEP 2 전에 Windows에서 PortAudio(WASAPI)로 T07/T09를 실행하고, 결과가 나쁘면 miniaudio를 같은 인터페이스로 붙여 비교한다.

## AD-02 SF2/SF3 백엔드 — 잠정 채택: FluidSynth, 단 타이밍 제약을 명시

측정 결과(FluidSynth 2.3.4):
- SF2(FluidR3 GM)와 SF3(MuseScore General Lite) 모두 로드·합성·velocity·CC64·피치 벤드·패닉이 동작했다.
- 출력은 블록 크기와 무관하게 비트 단위로 같았고, 반복 렌더도 같았다(결정적).
- 오디오 처리 경로에서 malloc/free 0회(20초, 3,750블록, 양성 대조군 확인).
- **음 시작이 FluidSynth 내부 64샘플 블록 격자로 양자화된다.** 시험에서 최대 36샘플, 이론상 최대 63샘플(48 kHz에서 1.31 ms) 어긋났다. T08의 ±1샘플 목표를 만족하지 못한다. 직접 호출 API로는 고칠 수 없는 내부 상수(`FLUID_BUFSIZE`)다.

선택지(사용자 결정 필요):
1. SF2/SF3 경로는 ±1.33 ms 오차를 허용 사양으로 정한다. 미리 듣기와 범용 GM 대체 음색 용도로 쓴다.
2. SF2를 SFZ+WAV로 변환해 샘플 정확한 SFZ 엔진으로 재생한다. 모듈레이터 일부가 사라질 수 있어 변환 손실 검증이 필요하다.
3. STEP 3 WAV 샘플러를 SF2까지 확장한다. 작업량이 가장 크다.

권고: STEP 2까지는 1번으로 진행하고, 핵심 악기는 실제 녹음 SFZ(VSCO 2 CE, VCSL)를 우선 쓴다. 2번은 STEP 3에서 평가한다.

## AD-03 SFZ 백엔드 — 보류: sfizz와 liquidsfz를 둘 다 유지하며 Windows 빌드로 결정

| 기준 | sfizz 1.2.3 | liquidsfz 0.4.2 |
|---|---|---|
| 유지보수 | 원본 저장소가 2026-06-21 보관(archived), 읽기 전용 | 활성(마지막 커밋 2026-10-27) |
| 라이선스 | BSD-2-Clause | MPL-2.0 |
| 빌드 | Linux 통과. C++20에서 컴파일 실패(`u8` 리터럴) → C++17 고정 필요 | Linux 통과(lib/*.cc 직접 컴파일). Windows는 README상 "실험적", 플러그인은 0.4.0부터 미지원 |
| 이벤트 타이밍 | 오차 0샘플(블록 64~1000) | 오차 0샘플 |
| 블록 크기 의존성 | 있음(256 vs 1000에서 -62 dB 차이) | 없음(비트 동일) |
| 오프라인(freewheel) vs 라이브 | -50~-53 dB 차이 | -50~-58 dB 차이 |
| VSCO 하프/플루트 | 로드·합성·키스위치·velocity 레이어·CC64·벤드 동작. `group_label` 미지원 | 같음. `ampeg_dynamic`, `group_label` 미지원 경고 |
| 키스위치 정보 조회 | `getKeyLabels()` 비어 있음(라벨 opcode 없을 때) | `list_keys()`가 sw_label까지 반환 |
| 콜백 할당 | 0회 | 0회 |

판단 기준과 다음 시험:
- Windows(MSVC)에서 두 엔진을 빌드한다. liquidsfz가 빌드되지 않거나 패치가 크면 sfizz를 고정 버전으로 들여와(vendoring) 직접 유지한다.
- 실제 필요한 opcode 목록(STEP 3 악기 확정 후)을 두 엔진의 지원 표와 대조한다.
- 엔진은 `InstrumentBackend` 뒤에 두어 교체할 수 있게 한다. 이름이나 인기도로 정하지 않는다.

## AD-04 이벤트 스케줄링 — 채택(PoC 규칙), 세부는 STEP 2에서 확정

- 시간 기준: 정수 tick(960 PPQ). 템포 맵은 계단식 구간의 누적 시작 샘플을 배정밀도로 저장하고 `floor(x+0.5)`로 반올림한다. 120 BPM 1박 = 24,000샘플, 137 BPM 1시간 누적 오차 < 0.5샘플을 시험으로 확인했다. 선형 템포 램프는 미구현.
- 블록 내부 위치: 이벤트를 `(샘플, 타입 우선순위, 입력 순서)`로 정렬한다. 같은 샘플에서는 NoteOff → CC → PitchBend → NoteOn 순서다. 샘플 정확 이벤트를 지원하는 백엔드에는 오프셋을 넘기고, FluidSynth는 이벤트 위치에서 렌더를 나눈다.
- 같은 음 겹침: 재발음(앞 음 note off 후 새 note on). note off는 짝이 모두 끝날 때 한 번만 보낸다.
- 정지·탐색·루프 끝: 보유 음표 note off, CC64=0, 피치 벤드 중앙. 릴리스 꼬리는 자연 감쇠시킨다. 탐색 시 CC64만 chase하고 음표 chase는 하지 않는다. 루프 경계를 넘는 음은 잘린다.
- 루프 끝이 블록 끝과 정확히 겹치면 해제 이벤트가 1샘플 일찍 나간다(알려진 제약). STEP 2에서 다음 블록 0번 위치로 미루도록 고친다.

## AD-05 실시간 안전성 — 채택(설계), Windows 측정 필요

- 제어 스레드: 음원 로딩, 트랙 추가/삭제, 시퀀스 변환.
- 오디오 스레드: `TrackSet`과 `Timeline` 스냅샷 포인터를 원자적으로 교환해 받는다. 타입별 수락 세대(ack)를 따로 두고, 이전 스냅샷은 수락이 확인된 뒤 제어 스레드가 해제한다.
- 트랜스포트·미리 듣기 명령: 고정 용량 SPSC 큐.
- 게인·팬·mute: 원자 변수 + 블록 내 선형 램프.
- 측정: 6개 백엔드 구성에서 `Engine::process` 경로 malloc/free 0회(Linux).
- 남은 일: 오디오 스레드 우선순위(Windows MMCSS "Pro Audio"), denormal 처리(FTZ/DAZ), 잠금 대기 측정, 백엔드 내부 잠금 조사. 10분 측정에서 나온 급등 콜백의 원인은 보고서 T07 절에 따로 분석했다.

## AD-06 실시간 재생 = 오프라인 렌더 — 채택(조건부)

- 두 경로가 같은 `Engine::process`를 쓴다.
- 같은 블록 크기·같은 백엔드 모드에서는 null 장치 캡처와 오프라인 렌더가 비트 단위로 같았다(8트랙, 8초).
- 차이 조건: sfizz는 블록 크기에 따라, sfizz·liquidsfz는 라이브/오프라인 모드에 따라 출력이 달라진다(-50~-62 dB).
- 결정: "렌더 = 재생"을 보장하려면 오프라인 렌더도 장치와 같은 블록 크기와 같은 샘플 품질 설정을 써야 한다. 다르게 렌더할 때는 차이 허용치를 기록한다.

## AD-07 프로젝트 저장 — 채택(PoC), Windows 파일 시스템 확인 필요

- 세대별 리비전 디렉터리(`revisions/<id>/`의 composition/performance/mixer/ai.json + meta.json의 SHA-256)를 임시 이름으로 쓰고 rename한다. 그 뒤 `project.json`(manifest)을 임시 파일 + `os.replace`로 교체한다.
- 불러올 때 해시가 맞지 않으면 이전 세대로 내려가고, 손상 세대는 `recovery/`에 사본을 남긴다(원본 삭제 없음).
- 실패 주입 4지점 모두 직전 유효 세대로 열렸다.
- 잠금: 경로·호스트·PID·세션을 기록한다. 같은 경로의 살아 있는 다른 세션은 거부한다. 복사된 잠금 파일(경로 다름)은 무시하고, 죽은 PID는 인수한다.
- Windows 위험: 디렉터리 fsync 없음, 백신·인덱서가 파일을 잡고 있으면 `os.replace`가 PermissionError를 낼 수 있음 → 재시도 정책 필요. 미검증.
- manifest 교체 직전 실패 때 생긴 고아 리비전 디렉터리는 참조되지 않을 뿐 남는다. 정리 정책은 STEP 1에서 정한다.

## AD-08 AI 편집 인터페이스 — 채택(PoC), 실호출 미검증

- 공통 응답: `schema_version, base_revision, mode, scope, operations, reason, warnings`. 명령은 판별 유니언(`update_performance`, `add_note`, `delete_note`, `move_note`, `set_track_gain`)이고 추가 필드를 금지한다. 셸·코드·파일 명령은 스키마에 존재하지 않는다.
- 모드별 허용 명령: 교사(없음), 연주자(표현만), 편곡가·작곡가(음표 편집), 음악 감독(+트랙 게인).
- 로컬 검증: 리비전, ID, 범위, 보호, MIDI 값, NaN/Inf, 결과 위치·길이, 음원 지원 표현, 음역, 작업량 200개 상한. 19가지 잘못된 입력이 모두 거부됐고 원본 해시는 바뀌지 않았다.
- 적용: 깊은 사본에 적용 → 차이 표시 → 승인 시 재검증 후 커밋 → 남은 제안 폐기, 옛 리비전 제안은 거부.
- 공급자: Anthropic은 공식 문서(tool_use 블록, `output_config.format`)를 확인했다. OpenAI와 Gemini 공식 페이지는 이 환경에서 열리지 않아 검색 요약으로 형식을 잡았다. 실호출 전에 다시 확인해야 한다.
- 스트리밍 텍스트는 표시만 하고, 명령은 완성된 블록을 파싱한 뒤에만 다룬다.
- 키: 환경 변수(시험) → `keyring`(Windows 자격 증명 관리자). 로그는 키 패턴과 사용자 홈 경로를 가린다.

## AD-09 테마 — 채택(토큰 구조), 색 일부는 보류

- 테마 3종 토큰이 명세 표와 정확히 같다. 기본값은 Eclipse Cathedral. 재시작 없이 QSS를 바꿔 적용했고, 화면 픽셀 색이 토큰과 같았다.
- 잘못된 토큰은 기본 테마 값으로 대체하고 경고를 남긴다. 손상 파일이면 기본 테마를 쓴다.
- **대비 문제**: 명세의 경계/선택 색은 패널 대비 1.31~1.32:1이다. 주요 비텍스트 컨트롤 목표 3:1에 못 미친다.
- 제안(사용자 승인 필요): 장식용 경계는 명세 색을 유지한다. 선택·포커스 표시는 주 강조색 테두리처럼 3:1 이상인 별도 토큰(`focus_ring`, `selection_outline`)으로 나눈다.

## AD-10 음압 측정 — 잠정: libebur128

- libebur128 1.2.6, pyloudnorm 0.2.0, FFmpeg 6.1.1 ebur128 필터를 비교했다. EBU Tech 3341 정의로 자체 생성한 신호에서 LUFS-I 기대값과의 차이는 ±0.03 LU 이내였다(pyloudnorm은 약 -0.04).
- True Peak(fs/4, 45°, 해석적 정답 -6.02 dBTP): libebur128 +0.10 dB, FFmpeg +0.62 dB. FFmpeg는 True Peak 참조로 쓰기 어렵다.
- 표준 적합성은 공식 시험 파일이 없어 BLOCKED다.

## AD-11 분석 런타임 — 잠정: 별도 가상환경 + ONNX

- basic-pitch 0.4.0은 Python 3.11 이상(macOS 제외)에서 `tensorflow<2.15.1`을 요구한다. 이 TensorFlow는 Python 3.12 이상을 지원하지 않아 Python 3.13에 그대로 설치할 수 없다.
- `--no-deps` + onnxruntime으로 패키지에 들어 있는 ONNX 모델을 써서 CPU 실행했다.
- 결정: 앱(PySide6, Python 3.13)과 분석(별도 venv, 별도 프로세스)을 나눈다. Windows의 Python 3.10 이하에서는 basic-pitch가 onnxruntime을 기본 의존성으로 쓴다. 버전은 STEP 6에서 확정한다.

## 미확정 항목

- Windows 빌드 체인(vcpkg 포트 버전, DLL 배치), WASAPI 버퍼 기본값, 기준 PC 사양
- SFZ 엔진 최종 선택(AD-03), FluidSynth 타이밍 허용 여부(AD-02)
- 선택/포커스 색 토큰 추가(AD-09)
- SONATLAS 교환 스키마(자료 없음)
- AI 공급자 실호출, 모델 ID·가격(OpenAI·Gemini는 공식 페이지 미확인)
