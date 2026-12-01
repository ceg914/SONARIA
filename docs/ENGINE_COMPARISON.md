# 합성 엔진 비교: FluidSynth · sfizz · liquidsfz

- 단계: STEP 0.5
- 작성일: 2026-12-01
- Linux 측정: 클라우드 컨테이너(Ubuntu 24.04, GCC 13.3). Windows: GitHub Actions `windows-2022` 러너에서 빌드·비오디오 시험만 실행. **Windows 실기기와 실제 음원 재생은 검증하지 못했다.**
- 원자료: `artifacts/step0/results/SFZ_COMPAT.json`, `T08_R1.json`, `T05_*.json`, `artifacts/step0/latency/`, CI 실행 46560920148의 로그

## 1. 요약

| 항목 | FluidSynth | sfizz | liquidsfz |
|---|---|---|---|
| 형식 | SF2·SF3 | SFZ | SFZ |
| 버전(Linux / Windows CI) | 2.3.4 / 2.6.3(vcpkg) | 1.2.3 / 1.2.3(소스) | 0.4.2 / 빌드 실패 |
| 라이선스 | LGPL-2.1+ | BSD-2-Clause | MPL-2.0 |
| Windows MSVC 빌드 | 성공 | 성공(빌드 설정 우회 2건) | **실패**(MSVC, clang-cl 모두) |
| 이벤트 타이밍(T08-R1) | 최대 36샘플(허용 63) | 0~1샘플 | 0샘플 |
| 파서가 받아들인 opcode(475개 중) | — | 348 | 233 |
| 동작 시험(21개) | — | 20 통과 | 19 통과 |
| 오프라인/실시간 출력 | — | 다름(보간 품질 10 / 2) | 같음(비트 동일) |
| 저장소 상태 | 유지 | 2026-06-21 보관(archived) | 유지 |

**권고: Windows 기본 SFZ 엔진은 sfizz.** 이 비교에서 Windows MSVC로 빌드되는 SFZ 엔진은 sfizz뿐이고, 받아들이는 opcode도 더 많다. 위험은 원 저장소가 보관 상태라는 점이다. 확정은 Windows 실기기 재생 확인 뒤에 한다(8장).

## 2. Windows 빌드(GitHub Actions)

| 항목 | 내용 |
|---|---|
| 워크플로 | `.github/workflows/sonaria-windows-msvc.yml` |
| 러너·도구 | windows-2022, MSVC 19.44.35230(VS 2022 14.44), Ninja, Python 3.13 |
| vcpkg | fluidsynth 2.6.3, portaudio 19.7#9, libsndfile 1.2.2#2 (x64-windows) |
| 성공한 실행 | 46560920148(세 번째 시도) |

결과:

- 빌드 성공. 엔진(C++20), sfizz(C++17 격리), pybind11 모듈, `sonaria_bench.exe`까지 만들어졌다.
- CTest 4/4 통과: `tempo_map`, `engine_core`, `compensation`, `cxx_standard_isolation`. 마지막 시험은 `compile_commands.json`을 읽어 SONARIA 코드가 `/std:c++20`, sfizz와 sfizz 어댑터가 `/std:c++17`로 컴파일됐는지 확인한다.
- pytest 7개 통과: T02(바인딩), T13·T14(AI 명령), T15(저장), T17·T18(테마·UI, offscreen), T21-R1(보정 엔진). 러너에 음원이 없어 실제 음원을 쓰는 합성 시험(T03~T08, T19)은 돌리지 않았다.
- 출력 장치 목록 단계는 실행됐지만 러너에 오디오 장치가 없다.

sfizz를 MSVC로 빌드하면서 만난 문제 두 개는 sfizz 소스를 고치지 않고 `prototypes/step0/third_party/sfizz/CMakeLists.txt`에서 우회했다.

1. **`sfizz::cxxopts` ALIAS 중복.** vcpkg 툴체인이 `add_library`를 감싸면서 sfizz 1.2.3의 ALIAS 정의가 두 번 처리됐다. 실행 1에서 CMake 구성 단계가 실패했다. `SFIZZ_USE_SYSTEM_CXXOPTS=ON`과 sfizz에 들어 있는 cxxopts 헤더 경로를 지정해 ALIAS를 만들지 않게 했다.
2. **LNK2038 런타임 불일치.** sfizz는 MSVC에서 정적 런타임(/MT)을 강제하고, 엔진과 Python 모듈은 /MD다. 실행 2에서 링크가 실패했다. sfizz 쪽 대상 206개의 `MSVC_RUNTIME_LIBRARY`를 /MD로 맞췄다.

liquidsfz(0.4.2, 커밋 4cc901d)는 두 컴파일러 모두에서 실패했다. 이 단계는 `continue-on-error`라 워크플로 전체는 성공으로 표시되지만 결과는 FAIL이다.

| 컴파일러 | 오류 |
|---|---|
| MSVC 19.44 | `lib/utils.hh(18): fatal error C1189: #error: "unsupported compiler"` |
| clang-cl 19.1.5 | `lib/utils.hh(57,10): fatal error: 'sys/time.h' file not found` |

liquidsfz README는 Windows 지원을 "실험적"이라고 적고 있다(`docs/research/DEPENDENCIES.md`). MinGW-w64로 별도 DLL을 만들고 C 인터페이스로 감싸는 방법이 남아 있지만 시도하지 않았다. C++ 클래스를 MinGW와 MSVC 사이로 직접 넘길 수는 없다.

FluidSynth는 Linux 시험이 2.3.4, Windows 빌드가 2.6.3이다. 64샘플 이벤트 양자화가 2.6.3에서도 같은지는 확인하지 않았다.

## 3. 타이밍과 결정성(Linux)

### 3.1 T08-R1 이벤트 타이밍

블록 64·256·512·1000 × 위치 이동 14종 = 패치당 56회. 기준 위치 대비 onset 이동량과 의도한 이동량의 차이를 잰다.

| 패치 | 엔진 | 최대 오차(샘플) | 허용 | 판정 |
|---|---|---:|---:|---|
| 내부 스케줄러(testpulse) | — | 0 | 1 | PASS |
| FluidR3 피아노 SF2 | FluidSynth | 36 | 63 | PASS |
| MuseScore 피아노 SF3 | FluidSynth | 36 | 63 | PASS |
| VSCO 하프 | sfizz | 0 | 1 | PASS |
| VSCO 플루트 | sfizz | 1 | 1 | PASS |
| VSCO 하프 | liquidsfz | 0 | 1 | PASS |
| VSCO 플루트 | liquidsfz | 0 | 1 | PASS |

**T08-R1 PASS.** 허용치는 확정 결정 D2(FluidSynth 63샘플, 나머지 ±1샘플)를 따랐다. STEP 0의 T08 판정(원래 기준 ±1샘플, FluidSynth 36샘플로 FAIL)은 `T08_timing.json`에 그대로 FAIL로 남아 있다.

### 3.2 반복성과 출력 크기

- 같은 패치·음·velocity를 새 엔진으로 세 번 재면 두 SFZ 엔진 모두 지연 값이 소수점 셋째 자리까지 같았다.
- 같은 region을 같은 velocity로 울리면 liquidsfz가 sfizz보다 일정하게 4.4 dB 크다(동작 시험 13종에서 -20.3 대 -24.7 dBFS 등). 엔진을 바꾸면 트랙 음량이 달라진다는 뜻이다. 엔진별 보정 이득을 PatchCapabilities에 둘지는 STEP 3에서 정한다.

## 4. 발음 지연 비교와 측정 결함

STEP 0.5 첫 측정에서 같은 플루트 SFZ의 가장 낮은 옥타브(C4) t10 중앙값이 liquidsfz 69.7 ms, sfizz 20.7 ms로 갈렸다. 엔진 차이로 보였지만, 같은 키를 새 엔진으로 다시 재니 두 엔진이 같은 값을 냈다. 원인은 측정 도구였다. 키 0부터 차례로 치다가 키스위치 건반 36~39를 눌렀고, 39번 이후는 스타카토(무작위 라운드로빈)로 측정됐다. 무작위 선택이 엔진마다 달라 값이 갈린 것이다.

측정 도구를 고친 뒤(키스위치 건반은 재지 않고, 매 음 앞에서 키스위치를 다시 누름) 두 엔진의 키별 차이는 플루트 최대 1.1 ms, 하프 0.1 ms 이내다. 잘못된 측정 결과는 `artifacts/step0/latency/superseded_keyswitch_bug/`에 남겼다. 자세한 내용은 `INSTRUMENT_LATENCY_REPORT.md` 1·3장에 있다.

## 5. 실시간 모드와 오프라인 모드

엔진은 오프라인 렌더(내보내기)에서 SFZ 엔진을 "기다리는" 모드로 올린다. sfizz는 `enableFreeWheeling()`, liquidsfz는 `set_live_mode(false)`다. 실시간 모드에서는 샘플을 백그라운드에서 읽으므로, 실시간보다 빠르게 렌더하면 아직 읽지 못한 부분이 빈다.

하프 14초 악절(4음/박)을 두 모드로 렌더해 비교했다. 실시간 모드는 2,048프레임마다 10 ms 쉬어 로더가 따라오게 했다.

| 엔진 | 오프라인 렌더 | 실시간 모드 렌더 | 비용 비 | 출력 차이(신호 대비 RMS) |
|---|---:|---:|---:|---|
| sfizz | 3.76초 | 0.72초 | 5.2배 | -61.1 dB, 비트 다름 |
| liquidsfz | 0.56초 | 0.56초 | 1.0배 | 비트 동일 |

sfizz는 freewheeling 모드에서 보간 품질을 10, 실시간 모드에서 2로 쓴다(sfizz 1.2.3 `Defaults.cpp`). liquidsfz는 두 모드 모두 품질 3(2배 업샘플링 + 4점 다항식)이다.

뜻하는 바:

- sfizz로 들은 소리와 내보낸 파일이 비트 단위로 같지 않다. 차이는 -61 dB로 작지만, MASTER_SPEC 2장의 "실시간 재생과 오프라인 렌더는 같은 합성 코어" 원칙에 비추면 기록하고 정책을 정해야 한다. sfizz API(`setSampleQuality`)로 두 모드 품질을 맞출 수 있다. 맞추면 내보내기가 빨라지고 실시간과 같아지지만, 고품질 내보내기는 포기한다.
- 내보내기 시간은 sfizz 트랙이 지배한다(`BENCHMARK_REPORT.md` 1장).
- 빠른 렌더에서 실시간 모드를 쓰면 샘플이 빠진다(같은 시험을 쉬지 않고 돌리면 차이가 sfizz -8.7 dB, liquidsfz -17.1 dB). 오프라인 렌더는 반드시 기다리는 모드로 해야 한다. 지금 엔진이 그렇게 한다.

## 6. SFZ opcode와 연주 표현 호환성

`tools/sfz_compat.py`. 시험용 샘플(사인파 등)은 스크립트가 직접 만든다(`artifacts/step0/sfz_fixture`).

### 6.1 파서 수준

opcode 이름 475개(liquidsfz `OPCODES.md` + 두 엔진 소스에서 뽑은 목록)를 하나씩 `<region>`에 넣어 불러오고, 엔진이 "모르는 opcode"로 보고하는지 본다.

| 구분 | 개수 |
|---|---:|
| 두 엔진 모두 받아들임 | 228 |
| sfizz만 | 120 |
| liquidsfz만 | 5 |
| 둘 다 모름 | 122 |

- "받아들임"은 파서가 이름을 안다는 뜻이지 동작한다는 뜻이 아니다. 동작은 6.2에서 따로 쟀다.
- "둘 다 모름" 122개에는 `<control>`·`<effect>`·`<curve>` 전용 opcode(이 시험은 모두 `<region>`에 넣음)와 opcode가 아닌 값(`lpf_2p` 등)이 섞여 있다. 의미 있는 숫자가 아니다.
- sfizz만 받아들인 120개: 범용 EG·LFO(`eg1_*`, `lfo1_*`) 39개, 필터·EQ·EG 변조 20개, 연주 조건과 스위치 28개(`lobend`/`hibend`, `lochan`, `loprog`, `sw_up`/`sw_down`/`sw_previous`/`sw_vel`, `sustain_sw`, `sostenuto_*`, `loop_crossfade` 등), `oscillator*` 7개, 기타 26개(`polyphony`, `note_polyphony`, `note_selfmask`, `gain`, `amp_keytrack` 등).
- liquidsfz만: `delay_curvecc1`, `fileg_depthcc1`, `lfo1_freq_lfo1`, `lfo1_freq_lfo1_oncc1`, `phase`.
- 실제 악기 파일: VSCO 하프·플루트에서 liquidsfz는 `ampeg_dynamic`을 모른다. `group_label`은 두 엔진 모두 모르지만 이름표라 소리에 영향이 없다.

상용·공개 라이브러리에서 흔한 `note_polyphony`, `sw_previous`, `loop_crossfade`, `sustain_sw`를 liquidsfz 파서가 모른다는 점은 기본 엔진 선택에 영향을 준다.

### 6.2 동작 수준(21개)

각 시험은 작은 SFZ와 음표 몇 개를 렌더하고, 주파수·레벨·스펙트럼 중심으로 판정한다.

| 시험 | 확인 내용 | sfizz | liquidsfz |
|---|---|---|---|
| velocity_layers | velocity로 다른 샘플 선택 | 통과 | 통과 |
| keyswitch_sw_last | 키스위치 전환 | 통과 | 통과 |
| round_robin_seq | `seq_length` 순환 | 통과 | 통과 |
| loop_continuous | 반복 구간 재생 | 통과 | 통과 |
| ampeg_attack_release | 포락선 attack·release | 통과 | 통과 |
| amp_veltrack_0 | velocity와 무관한 크기 | 통과 | 통과 |
| cc20_amplitude | CC로 크기 조절(CC20) | 통과(22.1 dB 차) | 통과(22.1 dB 차) |
| cc_amplitude(첫 설계) | `amplitude=0`에서 CC7로 올리기 | 실패(무음) | 실패(무음) |
| bend_up_1200 | 피치 벤드 1옥타브 | 통과 | 통과 |
| trigger_release | 음을 뗄 때 울리는 region | 통과 | 통과 |
| group_off_by_choke | 그룹 끊기 | 통과 | 통과 |
| tune_100 | 100센트 조율 | 통과 | 통과 |
| transpose_12 | 옥타브 이조 | 통과 | 통과 |
| pitch_keytrack_0 | 키에 따른 음높이 고정 | 통과 | 통과 |
| offset_24000 | 샘플 시작 위치 | 통과 | 통과 |
| filter_lpf | 저역 통과 필터 | 통과 | 통과 |
| xfade_velocity | velocity 크로스페이드 | 통과 | 통과 |
| sustain_pedal_cc64 | 서스테인 페달 | 통과 | 통과 |
| trigger_legato | 레가토 region | 통과 | 통과 |
| define_include | `#define` 치환 | 통과 | 통과 |
| note_offset_control | `<control> note_offset=12` | 통과(region 키를 +12로 옮김) | 실패(opcode 모름, 효과 없음) |

시험 설계를 두 번 고쳤고, 고치기 전 결과도 남겼다.

- `cc_amplitude`: 처음에는 `amplitude=0 amplitude_oncc7=100`으로 CC7을 올리면 커지는지 봤다. 두 엔진 모두 완전 무음이었다. 두 엔진이 `amplitude_oncc`를 `amplitude`에 곱하는 것으로 보인다(소스는 확인하지 않음). 기본 CC7(볼륨) 처리와도 겹치므로, 기본값과 겹치지 않는 CC20을 쓰는 `cc20_amplitude`를 추가했다. 첫 시험은 판정에서 빼지 않고 실패로 남겼다.
- `note_offset_control`: 처음에는 키 69를 쳤을 때 81 region이 울리는지만 봤고 두 엔진 모두 무음이었다. 69·81·93을 모두 치도록 바꾸자 sfizz는 93에서 울렸다. sfizz는 `note_offset`을 "파일 안의 키 번호에 더하는" 방향으로 해석한다. SFZ 명세가 의도한 방향이 어느 쪽인지는 확인하지 않았다.

동작 시험에서 두 엔진의 차이는 `note_offset` 하나다. 파서 수준 차이(6.1)는 이번 시험에 들어가지 않은 기능이라, 실제 라이브러리에서 차이가 드러날 가능성은 남아 있다.

## 7. 라이선스와 유지보수

| 엔진 | 라이선스 | 상업 배포 시 의무(요약, 법률 검토 아님) | 유지보수 |
|---|---|---|---|
| FluidSynth | LGPL-2.1+ | 동적 링크 + 고지 + 교체 가능성 보장 | 활발 |
| sfizz | BSD-2-Clause(의존: abseil Apache-2.0 등) | 고지 | 원 저장소 2026-06-21 보관. 수정이 필요하면 직접 포크를 유지해야 함 |
| liquidsfz | MPL-2.0 | 수정한 MPL 파일의 소스 공개 | 활발. Windows는 실험적 |

## 8. 기본 SFZ 엔진 권고와 결정 요청

**권고: Windows 기본 SFZ 엔진을 sfizz로 하고, liquidsfz는 Linux 참조 엔진으로 유지한다.**

근거:

1. Windows MSVC 빌드가 되는 SFZ 엔진은 sfizz뿐이다(2장). D3에 따라 Windows 검증 결과로 정한다면 다른 선택지가 없다.
2. 타이밍(0~1샘플), 지연(키별 1.1 ms 이내), 동작 시험(20 대 19)에서 sfizz가 liquidsfz에 뒤지지 않는다.
3. 파서가 아는 opcode가 115개 더 많다. `note_polyphony`, `sw_previous`, `loop_crossfade` 같은 실사용 opcode가 들어 있다.

위험과 대응:

- 원 저장소가 보관 상태다. 버그를 고치려면 SONARIA가 포크를 유지해야 한다. 엔진 연결은 `InstrumentBackend` 뒤에 있으므로 나중에 바꿀 수 있다.
- C++17 격리와 MSVC 빌드 우회 2건을 계속 관리해야 한다(CTest `cxx_standard_isolation`이 감시).
- 실시간과 내보내기의 보간 품질이 다르다(5장). 정책이 필요하다.

결정 요청(사용자):

- (a) sfizz를 Windows 기본 SFZ 엔진으로 확정할지. 확정 조건으로 Windows 실기기에서 하프·플루트 재생, T08-R1, T07(10분 연속)을 제안한다. 스크립트는 `tools/windows/`에 있다.
- (b) sfizz 실시간·내보내기 보간 품질을 같게 할지(빠르고 일치), 내보내기만 고품질로 둘지.
- (c) liquidsfz의 Windows 이식(MinGW DLL + C 인터페이스)에 시간을 쓸지. 권고는 "지금은 하지 않음"이다.

## 9. 재현

```bash
python3 tools/sfz_compat.py
```

```bash
python3 -m pytest -q tests/step0/test_t08_r1_timing.py
```

```bash
python3 tools/measure_latency.py --patch vsco_flute_sus_sfizz --patch vsco_flute_sus_liquidsfz
```

Windows 빌드는 GitHub Actions의 `sonaria-windows-msvc` 워크플로를 수동 실행하거나, 사용자 PC에서 `tools/windows/verify_windows.ps1`을 실행한다(`prototypes/step0/README.md`).
