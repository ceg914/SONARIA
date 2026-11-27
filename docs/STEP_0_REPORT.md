# STEP 0 사전 기술 검증 보고서

- 작성일: 2026-11-27
- 범위: `STEP_0_SPEC.md`만 수행했다. STEP 1 구현은 시작하지 않았다.
- **결론: STEP 0은 완료되지 않았다.** Windows 실환경 게이트(MSVC 빌드, WASAPI 장치 안정성·복구)를 실행하지 못했다. Linux에서 확인할 수 있는 항목은 대부분 실제로 실행했고, 결과와 남은 위험을 아래에 나눠 적었다.

## 1. 실행 환경

| 항목 | 값 |
|---|---|
| 환경 | Anthropic 클라우드 컨테이너(일회용). 사용자 Windows PC가 아니다 |
| OS | Ubuntu 24.04.5 LTS, 커널 6.18.44, x86_64 |
| CPU / RAM | Intel Xeon Processor @ 2.10 GHz 4코어(가상), RAM 15 GiB |
| GPU | 없음 |
| 오디오 장치 | 없음(`/dev/snd` 없음). PortAudio 시험은 PulseAudio null sink(가상 장치)로, 안정성 측정은 벽시계 구동 null 장치로 했다 |
| 저장 공간 | 252 GB 볼륨 중 여유 약 61 GB(시작 시점) |
| 도구 | GCC 13.3.0, CMake 3.28.3, Python 3.13.18, FFmpeg 6.1.1, Git 2.43.0, Node 22(글꼴 패키지 받기용) |
| Windows 도구 | MSVC, Windows SDK, WASAPI: **없음** |

설치한 것: apt로 FluidSynth·PortAudio·libebur128·libsndfile 개발 패키지와 사운드폰트 3종, pip로 PySide6 등, 분석용 별도 가상환경. 일회용 컨테이너라 사용자 PC는 바뀌지 않았다. 네트워크는 사용자 승인을 받아 이 저장소 환경에 GitHub 호스트 4개(github.com, codeload.github.com, raw.githubusercontent.com, api.github.com)를 허용했다. 버전과 라이선스는 `docs/research/DEPENDENCIES.md`에 있다.

## 2. 결과 요약

- 엔진 PoC(C++20, CMake, pybind11)를 빌드했다. FluidSynth(SF2·SF3), sfizz와 liquidsfz(SFZ) 세 엔진을 한 오디오 스트림에서 섞고, 같은 코어로 실시간·오프라인 출력을 냈다.
- 실제 음원으로 합성했다. FluidR3 GM(SF2), MuseScore General Lite(SF3), VSCO 2 CE 하프·키스위치 플루트(SFZ, CC0 실녹음)다.
- 8트랙 혼합에서 트랙별 단독 렌더의 합이 전체 믹스와 정확히 같았다(오차 0). mute와 -6 dB 게인도 수치로 맞았다.
- 이벤트 타이밍은 testpulse·sfizz·liquidsfz가 모든 블록 크기에서 오차 0샘플이었다. **FluidSynth는 내부 64샘플 블록에 맞춰져 최대 36샘플(이론상 63샘플, 1.31 ms) 어긋났다.**
- 오디오 처리 경로의 동적 할당은 6개 백엔드 구성 모두 0회였다(양성 대조군으로 계측 도구 검증).
- 10분 연속 재생(null 장치, 256샘플)에서 콜백 112,352회 중 244회가 마감을 넘겼다. 분석해 보니 대부분 이 VM에서 스레드가 선점된 탓이었다(3장 T07). 실제 Windows 장치 결과는 아니다.
- 저장(세대별 스냅샷·원자적 manifest 교체·실패 주입 복구·사본 잠금), AI 명령 로컬 검증(잘못된 입력 19종 차단, 원본 보존), 테마 3종·한국어 화면이 동작했다.
- **sfizz 원본 저장소가 2026-06-21 보관(archived) 처리됐다.** SFZ 엔진 선택에 영향이 크다.

## 3. 시험별 결과

상태는 PASS/FAIL/BLOCKED/SKIPPED 중 하나다. 괄호 안은 그 판정이 어느 환경 기준인지 적은 것이다. Linux 결과를 Windows 통과로 보지 않는다.

| ID | 상태 | 실행 조건/명령 | 실제 결과 | 증거 파일 | 비고 |
|---|---|---|---|---|---|
| T01 | **BLOCKED**(Windows) · PASS(Linux 대체) | `tools/build_step0_linux.sh` (빈 빌드 디렉터리에서 다시 실행) | GCC 13.3/CMake 3.28로 엔진·sfizz 1.2.3·liquidsfz 0.4.2·pybind11 모듈 빌드, CTest 2/2 통과 | `artifacts/step0/build_linux.log`, `ctest_final.log` | MSVC 없음. 실행할 절차는 `prototypes/step0/README.md`. sfizz는 C++20에서 컴파일 실패 → C++17 고정 |
| T02 | PASS(Linux) | `pytest tests/step0/test_t02_bindings.py` | import·생성·렌더·종료 2회·종료 뒤 호출 오류. 잘못된 입력 15종이 ValueError/IndexError/RuntimeError로 전달됨. 손상 SF2·SFZ·빈 SFZ를 별도 프로세스에서 넣어도 종료 코드 0 | `results/T02.json` | 시험 중 `start_device()` 중복 호출 결함을 찾아 고침 |
| T03 | PASS(Linux) | `pytest … -k t03` | FluidR3 피아노·오르골·오르간: 신호, velocity 5단계 RMS 단조 증가, note off 후 활성 발음 0, CC64 효과 +30~+61 dB, 피치 벤드 +2반음 오차 -1.7~-5.4 cents, 패닉 후 무음. float32/PCM24/PCM16 WAV 왕복 | `results/T03.json`, `artifacts/step0/wav/` | 청취 미검증 |
| T04 | PASS(Linux) | `pytest … -k t04` | MuseScore General Lite SF3 피아노·오르골 로드·합성. 피아노 velocity에 따라 스펙트럼 중심 453→1213 Hz | `results/T04.json` | SF3 오르골은 CC64 효과 거의 없음(-2.2 dB) |
| T05 | PASS(Linux, sfizz·liquidsfz 각각) | `pytest … -k t05` | VSCO 하프·플루트 로드·합성. 키스위치(지속 vs 스타카토 -57/-59 dB), velocity 레이어 전환, CC64, 벤드 오차 0.1 cents(플루트). 미지원 opcode: sfizz `group_label`, liquidsfz `ampeg_dynamic`·`group_label` | `results/T05_sfizz.json`, `T05_liquidsfz.json` | 플루트 지속 샘플에 루프가 없어 약 10초 뒤 무음. 역슬래시 `default_path`를 두 엔진 모두 처리 |
| T06 | PASS(Linux) | `pytest tests/step0/test_t06_multitrack.py` | 8트랙(FluidSynth 4, sfizz 2, liquidsfz 2). 단독 렌더 합 = 전체 믹스(최대 오차 0.0), mute 오차 6e-8, -6.0206 dB → 피크 비 0.5000, 반복 렌더 비트 동일 | `results/T06.json` | 8트랙은 초기 조건. 32트랙/256발음 목표 달성을 뜻하지 않음 |
| T07 | **BLOCKED**(실장치) · **FAIL**(null 장치) | `python tools/run_realtime_step0.py t07 --minutes 10 --block 256` 외 | 10분: 콜백 112,352회, 마감 초과 244회, 늦은 깨어남 366회, 최대 101.5 ms, p99 3.35 ms(예산 5.33 ms) | `results/T07_null*.json`, `artifacts/step0/T07_*_callback_us.npy` | 원인 분석은 아래 3.1 |
| T08 | PASS(WAV) · **FAIL**(FluidSynth 타이밍) | `pytest tests/step0/test_t08_timing.py` | testpulse·sfizz·liquidsfz: 오프셋 14종 × 블록 4종 모두 오차 0샘플. FluidSynth: 최대 36샘플. WAV 헤더·길이·NaN·피크·tail 규칙 확인 | `results/T08_timing.json`, `T08_wav.json` | 64샘플 양자화는 FluidSynth 내부 상수. 결정 필요(5장) |
| T09 | **BLOCKED**(실장치) · PASS(가상) | `python tools/run_realtime_step0.py t09` | 재생 중 PulseAudio 강제 종료 → 프로세스 생존, 스트림 비활성 감지, 장치 닫기 0초 → null 장치로 전환 후 정지 반영, 13.5초 뒤 활성 발음 0, 재개·정지 후에도 0 | `results/T09_virtual.json` | USB 분리·WASAPI 장치 변경은 미검증 |
| T10 | PASS(Linux) | `pytest tests/step0/test_t10_library.py` | 등록(SHA-256), 중복 5그룹, 누락 5개 탐지, 이동 후 재연결 5/5, 손상 1개 탐지, 원본 27개 크기·시각·해시 불변. 프로필과 PatchCapabilities 분리, AI 컨텍스트에 `legato` 미포함 | `results/T10.json` | SF2/SF3 zone 분석기를 직접 작성(sf2utils는 Python 3.13에서 실패, GPLv3) |
| T11 | **BLOCKED** | — | SONATLAS 소스·출력 없음 | `docs/research/SONATLAS_COMPATIBILITY.md` | 받아야 할 자료 목록 정리 |
| T12 | PASS(실행·비교 기록) | `<analysis-venv>/bin/python tools/run_analysis_step0.py` | Basic Pitch(ONNX, CPU) 실시간 배수 0.018~0.04. onset F1(±50 ms): 사인 1.0, FluidR3 피아노 1.0, FluidR3 플루트 0.93, VSCO 하프 0.88, VSCO 플루트 0.44, 피아노 화음 0.73/0.85 | `results/T12.json`, `artifacts/step0/analysis/*.mid` | 실제 연주 녹음 BLOCKED, GPU SKIPPED. 정확도 임계값은 정하지 않음 |
| T13 | PASS(fixture) · BLOCKED(실호출) | `pytest … -k t13` | 3사 응답 형식 6종 → 같은 공통 명령, 거부 응답 3종 처리, 형식 오류 4종 차단, 스트리밍은 블록 종료 전 명령 없음 | `results/T13.json`, `tests/step0/fixtures/ai/` | 키 없음. OpenAI·Gemini 공식 문서를 직접 열지 못함 |
| T14 | PASS | `pytest … -k t14` | 잘못된 입력 19종 전부 거부(원본 해시 불변). 정상 제안은 사본에만 반영 → 승인 시 커밋 → 남은 제안 폐기 → 옛 리비전 제안 거부 | `results/T14.json` | |
| T15 | PASS(Linux FS) | `pytest tests/step0/test_t15_storage.py` | round-trip 동일, 실패 주입 4지점 모두 직전 세대로 열림, 절반 잘린 세대 → 이전 세대 복구 + 격리 사본, 사본 열기 허용·같은 경로 다른 세션 거부·죽은 PID 인수, v0→v1 마이그레이션 | `results/T15.json` | NTFS 미검증 |
| T16 | **BLOCKED**(표준 적합성) · PASS(sanity) | `pytest tests/step0/test_t16_loudness.py` | EBU 3341 정의로 만든 신호에서 libebur128 LUFS-I 오차 ≤0.03 LU, pyloudnorm·FFmpeg와 0.05 LU 이내. True Peak(해석 정답 -6.02 dBTP): libebur128 +0.10 dB, FFmpeg +0.62 dB | `results/T16.json`, `T16_sanity.json` | 공식 시험 파일 미확보 |
| T17 | PASS | `pytest tests/step0/test_t17_t18_theme_ui.py` | 3종 토큰이 명세와 정확히 일치, 재시작 없이 전환(픽셀 색 = 토큰), 잘못된 토큰 대체·손상 파일 기본 테마·내보내기/가져오기 동일 | `results/T17.json`, `docs/step0_evidence/ui/` | 경계/선택 색 대비 1.31~1.32:1(목표 3:1 미달) |
| T18 | PASS | 같은 파일 | 문자열 28개 모두 한글, 로캘 폴더 `ko`만 있음, Pretendard 한글 글리프 확인, 사용자 입력 왕복 | `results/T18.json`, `ui/korean_ui.png` | offscreen 렌더. Windows DPI 배율과 사람의 가독성 확인은 미검증 |
| T19 | PASS(이벤트) · **FAIL**(오디오 기준) | `python tools/render_step0_fixtures.py` | 같은 MIDI를 VSCO 하프(sfizz)와 플루트(liquidsfz)로 렌더. 이벤트 22개 위치 일치, 표현 보정판에서도 원래 음표 불변. 시험 전에 정한 onset F1≥0.9 기준은 하프 0.50, 플루트 0.35로 미달 | `results/T19.json`, `artifacts/step0/analysis/melody_*.wav` | 원인은 3.2. 기준은 사후에 바꾸지 않음 |
| T20 | PASS | `pytest tests/step0/test_t20_scheduling.py` | testpulse·FluidSynth·sfizz·liquidsfz에서 페달 밟은 채 정지, 루프 경계, 음표 중간 탐색, 같은 음 겹침(재발음 1회), 템포 변화 → 4초 뒤 활성 발음 0, 피크 -90 dBFS 미만 | `results/T20.json` | C++ CTest 결과 포함 |
| T21 | PASS(null 장치 캡처) | `python tools/run_realtime_step0.py t21` | 같은 설정이면 실시간 캡처 = 오프라인 렌더(8트랙 8초, 비트 동일). 라이브 스트리밍 모드 -92 dB, 블록 256↔1000 -80 dB 차이 | `results/T21.json` | 실제 장치 출력(루프백) 캡처는 BLOCKED |
| 추가 | PASS | 같은 분석 스크립트 | FFmpeg로 WAV·FLAC·MP3·OGG·M4A 인코딩→디코딩 모두 성공. M4A만 끝에 608프레임 추가. libsndfile은 M4A 직접 읽기 불가 | `results/T_ffmpeg_decode.json` | 자체 렌더를 인코딩한 파일. 외부 실제 파일 아님 |

`artifacts/`는 Git에서 제외된다. 결과 JSON과 스크린샷 사본은 `docs/step0_evidence/`에 있다.

### 3.1 T07 분석: 무엇이 마감을 넘겼나

| 측정 | 버퍼 | 시간 | 콜백 | 마감 초과 | 그중 CPU 시간도 초과 | 콜백 CPU p99 | 최대(벽시계) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1차(다른 시험 동시 실행) | 256 | 10분 | 112,345 | 189 | 미측정 | 미측정 | 105.8 ms |
| 2차(단독) | 256 | 10분 | 112,352 | 244 | 미측정 | 미측정 | 101.5 ms |
| 일반 우선순위 | 256 | 3분 | 33,536 | 105 | 4 | 2.31 ms | 525 ms |
| SCHED_FIFO | 256 | 3분 | 33,634 | 74 | 2 | 2.32 ms | 33.3 ms |
| SCHED_FIFO | 128 | 1분 | 22,372 | 171 | 3 | 1.48 ms | 33.2 ms |
| SCHED_FIFO | 512 | 1분 | 5,627 | 5 | 0 | 4.54 ms | 17.6 ms |
| SCHED_FIFO | 1024 | 1분 | 2,815 | 1 | 0 | 8.88 ms | 21.9 ms |
| SCHED_FIFO | 2048 | 1분 | 1,408 | 0 | 0 | 16.89 ms | 26.6 ms |

- 마감 초과 콜백 대부분은 스레드 CPU 시간이 예산 안이었다. 처리량이 아니라 선점으로 늦어졌다는 뜻이다. 실시간 우선순위를 줘도 남았고, 시점은 음악 내용과 상관없이 고르게 퍼져 있었다. 가상 CPU 스케줄링(steal)이 원인일 가능성이 높지만, 이 컨테이너에서는 증명할 수 없다.
- CPU 시간까지 예산을 넘긴 콜백은 3분에 2~4회(6.5~12.8 ms) 있었다. 원인은 아직 모른다. 샘플 메모리 첫 접근(페이지 폴트) 가능성을 STEP 2에서 확인해야 한다.
- 처리량: 8트랙, 활성 발음 최대 271개, 평균 249개에서 엔진은 CPU 한 코어의 약 30%를 썼다(256샘플 콜백 평균 1.6 ms). 같은 VM 기준으로 단순 계산하면 32트랙은 한 코어 예산을 넘는다. **트랙 병렬 처리(작업 스레드)가 STEP 2 설계에 필요할 가능성이 크다.** 기준 PC에서 다시 재야 한다.
- 메모리: 최대 RSS 약 630 MB(FluidR3 148 MB를 트랙마다 로드한 것 포함). 같은 SoundFont를 트랙끼리 공유하는 구조가 필요하다.

성능 보고 필수 항목: CPU Xeon 2.1 GHz 4 vCPU / RAM 15 GiB / Ubuntu 24.04, 48 kHz, 요청 버퍼 = 실제 버퍼(null 장치는 요청값 그대로), 장치 null(벽시계)·호스트 API 없음, 8트랙·최대 271발음, 음원 FluidR3 148 MB + MuseScore Lite 40 MB + VSCO 156 MB, underrun 판정은 콜백 완료가 다음 버퍼 마감을 넘긴 경우(늦은 깨어남)와 처리 시간이 버퍼 길이를 넘긴 경우를 따로 셌다.

### 3.2 T19 분석: 오디오 기준이 왜 실패했나

- 하프: 검출 개수는 22/22로 맞았다. 시작점이 기준보다 +37~63 ms로 일정하게 늦게 잡혔다. VSCO 하프 샘플은 1% 크기까지 중앙값 18.7 ms(최대 58.4 ms), 50%까지 35.6 ms가 걸린다. 스케줄 오차가 아니라 음원 attack이다(첫 비영 샘플 위치는 예정 샘플과 0~2샘플 차이, T05).
- 플루트: 지속 샘플이 약 1.6초에 걸쳐 커지고 비브라토가 있어, librosa 기본 onset 검출기가 가짜 시작점을 47~57개 잡았다.
- 제품 쪽 의미: 실녹음 패치마다 체감 시작 지연을 측정해 PatchCapabilities에 기록하고, 트랙 단위 지연 보정(음수 오프셋)을 STEP 5에서 검토해야 한다.

## 4. 실제 실행한 명령

```bash
tools/build_step0_linux.sh
```

```bash
build/step0/rt_alloc_probe <fluidsynth|sfizz|liquidsfz|testpulse> <음원 경로> <프로그램> 20 256
```

```bash
QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests/step0
```

```bash
python3 tools/run_realtime_step0.py t21
```

```bash
python3 tools/run_realtime_step0.py t09
```

```bash
python3 tools/run_realtime_step0.py t07 --minutes 10 --block 256
```

```bash
python3 tools/run_realtime_step0.py t07 --minutes 3 --block 256 --rt
```

```bash
python3 tools/run_realtime_step0.py t07sweep --seconds 60 --rt
```

```bash
python3 tools/render_step0_fixtures.py
```

```bash
~/venv-analysis/bin/python tools/run_analysis_step0.py
```

```bash
python3 tools/gen_instrument_table.py <VSCO 파일 목록> <VCSL 파일 목록>
```

마지막 전체 실행: pytest 16개 통과(91초), CTest 2개 통과. 사운드폰트·음원 경로는 환경 변수(`FC_SF2_FLUIDR3`, `FC_SFZ_HARP` 등)로 바꿀 수 있다. Linux 설치·재현 절차는 `prototypes/step0/README.md`에 있다.

## 5. 결정 사항과 사용자 결정이 필요한 항목

결정 근거와 대안은 `docs/research/ARCHITECTURE_DECISIONS.md`(AD-01~AD-11)에 있다.

정한 것(잠정 포함):
- 엔진 구조: 제어 스레드 로딩, 스냅샷 포인터 교환, SPSC 명령 큐, 블록 내부 샘플 위치 스케줄링. 같은 `Engine::process`를 실시간과 오프라인이 함께 쓴다.
- 저장: 세대별 리비전 + 해시 + 원자적 manifest 교체 + 이전 세대 복구.
- AI: 공통 스키마 + 모드별 권한 + 로컬 검증 + 사본 적용 후 승인 커밋.
- 분석: 앱과 분리한 가상환경·프로세스, Basic Pitch는 ONNX 런타임.

사용자 결정이 필요한 것:
1. **FluidSynth 타이밍**: SF2/SF3 경로에서 최대 1.31 ms(63샘플) 오차를 허용할지, SF2→SFZ 변환이나 자체 샘플러로 갈지(AD-02).
2. **SFZ 엔진**: sfizz(보관됨, 기능 넓음, 블록 크기 의존) vs liquidsfz(활성, 블록 크기 무관, Windows 빌드 실험적). Windows 빌드 결과를 보고 정하자는 것이 제 권고다(AD-03).
3. **테마 대비**: 명세의 경계/선택 색(#30333F 계열)은 패널 대비 1.3:1이다. 선택·포커스용 토큰을 따로 두어 3:1 이상을 맞출지(AD-09).
4. **T19 오디오 판정 기준**: 패치 attack 지연을 보정한 뒤 비교하는 방식으로 바꿀지.

## 6. 미검증 항목과 남은 위험

- Windows: MSVC 빌드, Python 확장의 DLL 탐색(`os.add_dll_directory`), WASAPI 공유 모드, 버퍼 128~2048 실제 허용값, 장치 분리·변경 복구, MMCSS 우선순위, NTFS에서의 원자적 교체와 백신 잠금, 자격 증명 관리자(keyring), DPI 배율.
- 실제 오디오 하드웨어에서 10분 underrun 측정(T07)과 장치 출력 루프백 캡처(T21).
- 청취: 어떤 악기도 사람이 듣지 않았다. 모든 판정은 수치다.
- SONATLAS 연동(T11) 전부.
- AI 실호출 3사, 공급자의 스키마 강제 동작, OpenAI·Gemini 공식 문서 대조, 모델·가격.
- 음압 표준 적합성(공식 시험 파일), LRA 비교.
- 실제 연주 녹음으로 한 채보 정확도, GPU 가속.
- CPU 시간까지 예산을 넘긴 드문 콜백(3분에 2~4회)의 원인.
- 38종 중 실녹음으로 렌더한 악기는 2종(하프, 플루트)이다. GM 대체만 가능한 악기 9종, 후보가 없는 악기 4종(류트·리라·만돌린·드론).

## 7. STEP 1 착수 게이트 판정

| 최소 핵심 게이트 | 판정 | 근거 |
|---|---|---|
| 실제 Windows 네이티브 빌드 및 바인딩 | BLOCKED | Windows 없음. Linux 빌드·바인딩은 PASS |
| SF2/SFZ 실합성 및 혼합 | PASS(Linux) | T03, T05, T06 |
| 동일 코어 오프라인 WAV | PASS(Linux) | T08_wav, T21 |
| 실제 장치 안정성/복구 | BLOCKED | 하드웨어 없음. null 장치 측정은 VM 선점으로 FAIL, 가상 장치 복구는 PASS |
| 스케줄링 | PASS(엔진) / FAIL(FluidSynth ±1샘플) | T20, T08 |
| 저장 복구 | PASS(Linux) | T15 |
| AI 로컬 검증 | PASS | T14 |
| 테마/한국어 | PASS(대비 문제 기록) | T17, T18 |

Windows 게이트가 BLOCKED이고 FluidSynth 타이밍과 SFZ 엔진 결정이 남아 있으므로, 명세 12장에 따라 STEP 0을 완료로 보고하지 않는다. 사용자 승인 전에는 STEP 1을 시작하지 않는다.

진행 가능한 범위: STEP 1 중 플랫폼과 무관한 부분(시간 모델, 명령/undo, 저장 스키마, 문자열·테마 리소스)은 이번 PoC 근거로 설계를 시작할 수 있다. 오디오 장치에 의존하는 설계(STEP 2)는 Windows 측정 뒤로 미루는 편이 안전하다.

## 8. 다음 단계 권고

1. Windows PC에서 T01→T02→T07→T09 순서로 실행한다. 명령은 `prototypes/step0/README.md`의 Windows 절에 있다. 결과는 같은 `artifacts/step0/results/` 형식으로 남는다.
2. 그 결과로 SFZ 엔진(AD-03)과 장치 계층(AD-01)을 확정한다.
3. SONATLAS 저장소 위치와 출력 예시 1건을 받으면 T11을 진행한다.
4. AI 실호출을 하려면 공급자별 키와 비용 승인이 필요하다. 호출당 입력 약 2천 토큰 규모의 최소 시험을 제안한다.
5. EBU 공식 음압 시험 세트를 받을 수 있게 tech.ebu.ch 접근을 허용하면 T16 표준 적합성을 실행할 수 있다.

## 9. 명세 변경 제안(승인 필요)

- STEP_0_SPEC T08: "tick→sample ±1샘플"을 백엔드별로 나누어 적는다(샘플 정확 엔진 ±1, FluidSynth는 ≤64샘플 허용 또는 경로 제외).
- MASTER_SPEC 10장: 선택·포커스 표시 전용 토큰을 추가하거나 경계/선택 색을 조정한다.
- MASTER_SPEC 4.3: PatchCapabilities에 "체감 시작 지연(ms)"과 "샘플 루프 유무(최대 지속 길이)" 필드를 추가한다(VSCO 플루트는 루프가 없어 약 10초가 한계).
- MASTER_SPEC 2장: 엔진에 트랙 병렬 처리 요구를 명시한다(32트랙 목표 대비 단일 스레드 처리량 근거).
- MASTER_SPEC 2장: 같은 음원 파일을 여러 트랙이 공유해 메모리를 줄인다는 요구를 추가한다.
- STEP_0_SPEC T19: 오디오 수준 판정을 패치 attack 보정 후 비교로 바꾼다.

## 10. 생성물 위치

| 경로 | 내용 | Git |
|---|---|---|
| `prototypes/step0/` | C++ 엔진·바인딩·시험, Python PoC | 포함 |
| `tests/step0/` | pytest 시험, 자체 작성 MIDI·AI fixture | 포함 |
| `tools/` | 빌드·실시간·분석·음원 받기 스크립트 | 포함 |
| `resources/themes/`, `resources/strings/ko/`, `resources/instrument_profiles/` | 테마 토큰 3종, 한국어 문자열, 예시 프로필 2종 | 포함 |
| `docs/research/` | 의존성, 악기 출처, SONATLAS, 아키텍처 결정 | 포함 |
| `docs/step0_evidence/` | 결과 JSON 사본, UI 스크린샷, 할당 계측, 해시 목록 | 포함(작은 텍스트·PNG만) |
| `artifacts/step0/` | WAV, 분석 MIDI, 콜백 시간 배열, 로그 | 제외 |
| `~/step0-samples`, `~/step0-fonts` | 음원·글꼴 원본 | 저장소 밖 |
