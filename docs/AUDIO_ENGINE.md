# 오디오 엔진

- 단계: STEP 2(네이티브 엔진 정식 통합)
- 작성일: 2026-12-01
- 관련: [TRANSPORT_SCHEDULER.md](TRANSPORT_SCHEDULER.md), [AUDIO_DEVICE_SYSTEM.md](AUDIO_DEVICE_SYSTEM.md), [RENDERING_SYSTEM.md](RENDERING_SYSTEM.md), [MEMORY_ANALYSIS.md](MEMORY_ANALYSIS.md)

## 1. 위치와 빌드

STEP 0/0.5 PoC(`prototypes/step0/native`)를 저장소 최상위 `native/`로 옮겼다. 빌드 진입점은 루트 `CMakeLists.txt` 하나다.

| 경로 | 내용 |
|---|---|
| `native/engine/` | 엔진(C++20), 백엔드, 장치, 템포 맵, SPSC 큐 |
| `native/bindings/module.cpp` | pybind11 바인딩 |
| `native/third_party/sfizz/` | sfizz 1.2.3 격리 빌드(C++17) |
| `native/tests/` | CTest 시험, 벤치마크, 할당 계측기 2종 |
| `cmake/SonariaSfizzPin.cmake` | sfizz 1.2.3·커밋 고정 검사(의존성 찾기 전에 실행) |

같은 바인딩 소스로 Python 모듈 두 개를 만든다. 중복 코드는 없다.

| 모듈 | 쓰는 곳 |
|---|---|
| `sonaria_native` | 앱(`src/sonaria/engine/native.py`가 찾음) |
| `sonaria_poc` | STEP 0/0.5 회귀 시험(이름만 다름) |

`build_info()`가 두 모듈의 소스 해시를 보고하므로 같은 소스인지 확인할 수 있다(S2-04a). 기본 빌드 경로는 Linux `build/native`, Windows `build/win`이다.

```bash
cmake -S . -B build/native -G Ninja -DCMAKE_BUILD_TYPE=Release -DSONARIA_SFIZZ_SOURCE_DIR=<sfizz-1.2.3> -DSONARIA_LIQUIDSFZ_SOURCE_DIR=<liquidsfz> -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
```

```bash
cmake --build build/native --parallel
```

```bash
ctest --test-dir build/native --output-on-failure
```

## 2. 스레드와 데이터 흐름

```
GUI 스레드 ──(문서 스냅샷·변경 범위)──▶ 서비스 제어 스레드 ──(컴파일·게시)──▶ 엔진 스냅샷(원자 포인터)
GUI 스레드 ──(재생·정지·탐색·실시간 음표·믹서 값)──▶ 명령 큐(SPSC, commandMutex_만) ──▶ 오디오 스레드
오디오 스레드 ──(위치·재생 여부·미터·통계: 원자 변수)──▶ GUI 30 Hz 타이머
장치 감시 스레드 ──(멈춤·오류 감지)──▶ 서비스 제어 스레드(다시 열기)
```

| 스레드 | 하는 일 | 하지 않는 일 |
|---|---|---|
| GUI | 편집 명령, 스냅샷 만들기(10만 음표 약 5 ms), 트랜스포트 명령, 화면 갱신 | 악기 로딩, 이벤트 컴파일, 장치 열기 |
| 서비스 제어("sonaria-audio") | 악기 로딩·해제, 이벤트 컴파일, 템포 맵, 오디오 클립 디코드, 장치 열기·닫기·복구, 엔진 재구성 | 오디오 처리 |
| 오디오(장치 콜백·null 스레드) | `Engine::process()` | 파이썬 호출, 파일·네트워크, 동적 할당, 잠금 대기, 끝없는 대기 |
| 작업 스레드(처리 스레드 수 − 1) | 트랙 렌더 | 위와 같음 |
| 장치 감시("sonaria-audio-watch") | 0.1초마다 장치 통계 읽기, 유휴 악기 내리기 요청 | 엔진 상태 변경 |

명령 큐는 STEP 2에서 제어 잠금(`controlMutex_`)과 분리했다. 10만 음표 컴파일이 제어 잠금을 수십 ms 잡아도 재생·정지·실시간 음표·믹서 호출은 기다리지 않는다(S2-04f: 컴파일 중 p99 0.05 ms 이하).

## 3. 엔진 구성 요소

| 구성 | 설명 |
|---|---|
| 트랙 | 트랙 하나 = 백엔드 인스턴스 하나(트랙별 신스 상태 분리, S2-07a). 최대 64개 |
| 백엔드 | `fluidsynth`(SF2·SF3), `sfizz`(SFZ, Windows 기본), `liquidsfz`(Linux 전용), `testpulse`(시험), `click`(메트로놈·카운트인), `audio`(오디오 클립 트랙) |
| 타임라인 | tick 이벤트를 템포 맵으로 샘플 위치로 바꾸고 (위치, 종류, 입력 순서)로 정렬. note on마다 짝 note off의 위치를 함께 둔다 |
| 스냅샷 게시 | 트랙 집합·타임라인을 새로 만들어 원자 포인터로 넘기고, 오디오 스레드가 다음 블록 시작에 바꾼다. 이전 것은 오디오 스레드가 받았다는 확인 뒤 제어 스레드에서 해제 |
| 믹서 | 트랙 게인·팬(블록 램프), 뮤트, 마스터 게인. 솔로는 파이썬이 뮤트로 바꿔 보낸다 |
| 미터 | 트랙별 좌우 피크·마스터 피크를 원자 변수에 쓰고 GUI가 읽으며 0으로 돌린다(S2-07c) |
| 오디오 클립 | 등록한 float 버퍼를 곡 위치에 맞춰 섞는다. 반복 경계에서 위치가 나뉘는 블록도 샘플 단위로 맞다(S2-07d) |
| 비유한값 검사 | 마스터 출력의 NaN/Inf를 0으로 바꾸고 센다(렌더는 이 수가 0이 아니면 실패) |

## 4. 작업 스레드 마감 정책(TD-04)

트랙 렌더를 작업 스레드에 나누고, 결과는 슬롯 순서로 직렬 합산한다. 스레드 수와 관계없이 출력이 같다(S2-07e: 32트랙 1·2·4스레드 비트 동일).

작업 배분은 64비트 청구 값 하나로 한다: 세대(28비트) | 프레임(15) | 작업 수(7) | 다음 인덱스(7). 늦게 끝난 작업 스레드가 다음 블록의 작업을 잘못 가져가지 않도록 CAS로 세대까지 확인한다.

| 상황 | 처리 |
|---|---|
| 장치 동작 중(또는 시험용 강제) | 오디오 스레드는 블록 예산의 75%(설정 가능)까지만 기다린다 |
| 마감까지 아무도 가져가지 않은 작업 | 청구를 닫고 이번 블록에서 뺀다. 이벤트는 다음 블록 0번 위치로 넘긴다 |
| 작업 스레드가 가져갔지만 못 끝낸 트랙 | 그 트랙만 믹스에서 빠지고(무음), 끝날 때까지 다음 블록도 건너뛴다. 그동안 온 이벤트(특히 note off)는 따로 모았다가 합류할 때 보낸다. 패닉은 합류할 때 적용 |
| 오프라인 렌더 | 마감 없이 끝까지 기다린다(결정적 출력). 단 10초 감시 시간을 넘기면 포기하고 통계에 남긴다(렌더는 실패 처리) |
| 응답 없는 작업 스레드가 있을 때 종료 | `shutdown(timeout)`이 제한 시간 안에 반환한다. 멈추지 못하면 False이고 엔진을 해제하지 않는다. 다시 불러 끝낼 수 있고, 끝내 멈추지 않으면 남긴다(충돌 대신 누수, 바인딩이 계수) |
| 해제 대기 중인 트랙 | 작업 스레드가 아직 쓰고 있으면 트랙 객체를 해제하지 않는다 |

종료 규칙(AD-43, TD-71):

- 정지 요청은 작업 스레드가 아직 진입하지 않았어도 남는다. 스레드는 만들어지기 전의 `workGen_`을 받아 그 값에서 기다리기 시작한다.
- `shutdown`은 여러 번 불러도 된다. false를 받은 뒤 스레드가 돌아오면 다시 불러 true를 받고 해제할 수 있다.
- 작업 스레드가 살아 있는 엔진은 해제하지 않는다. 소멸자는 10초를 기다리고, 그래도 멈추지 않으면 이유를 stderr에 적고 프로세스를 끝낸다. 제품은 `EngineHandle`이 먼저 `shutdown`을 확인하므로 이 자리에 오지 않는다.
- 다른 스레드의 호출이 진행 중이면 `EngineHandle`이 그 호출이 끝난 뒤에 해제한다(AD-44, TD-81). 조합별 규칙은 [ENGINE_CONCURRENCY_CONTRACT.md](ENGINE_CONCURRENCY_CONTRACT.md)에 있다.

`setAudioThreadRenders(false)`로 오디오 스레드가 트랙 렌더를 맡지 않게 할 수 있다. 느린 트랙이 오디오 스레드에 걸려 콜백 전체가 늦는 것은 막지만 처리량은 준다. 기본값은 STEP 0.5 측정대로 오디오 스레드도 렌더를 나눠 맡는다.

작업 스레드는 시작할 때 실시간 우선순위를 요청한다(Windows MMCSS "Pro Audio", Linux SCHED_FIFO). 실패하면 일반 우선순위로 동작하고 적용된 스레드 수를 통계로 보고한다. Windows 실기기에서의 효과는 아직 재지 않았다.

## 5. 실시간 경로 규칙

`process()`와 작업 스레드 렌더는 다음을 하지 않는다: 파이썬 호출, 파일 입출력, 네트워크, 동적 할당, 잠금 대기, 끝없는 대기. 확인 방법:

| 시험 | 도구 | 결과 |
|---|---|---|
| S2-08a | glibc malloc 가로채기(`rt_alloc_probe`, Linux) | STEP 0.5의 21개 조건 + STEP 2 시나리오 7개 백엔드, 할당 0 |
| S2-08b | 전역 operator new/delete 교체(`rt_alloc_probe_cxx`, Windows·Linux) | STEP_2_REPORT 참고. FluidSynth DLL 안의 malloc은 셀 수 없다 |

STEP 2 시나리오는 보정·반복 + 메트로놈·카운트인, 오디오 클립, 재생 중 타임라인 교체, 믹서 명령, 실시간 음표, 패닉, 마감 정책, 미터 읽기, 재생 중 트랙 추가·제거를 실제 블록 길이마다 섞는다.

## 6. 백엔드 메모

| 백엔드 | 메모 |
|---|---|
| FluidSynth | 블록 안 위치에서 렌더를 나눠 이벤트를 적용한다. 내부 64샘플 블록 때문에 최대 63샘플 지연 허용(STEP 1 결정). 같은 파일을 쓰는 인스턴스끼리 샘플 데이터를 공유한다([MEMORY_ANALYSIS.md](MEMORY_ANALYSIS.md)). Ubuntu 빌드는 OpenMP로 링크되어 처음 쓸 때 작업 스레드를 만들었다. 엔진 모듈을 불러오기 전에 `OMP_NUM_THREADS=1`을 정해 막는다 |
| sfizz | 1.2.3 고정, C++17 격리. 오프라인 표준 품질 = 실시간 품질, 고품질 = 보간 품질 10(STEP 1 결정) |
| liquidsfz | Linux 전용. Windows에서는 같은 SFZ를 sfizz로 재생한다(STEP 2 결정: 이식하지 않음) |
| click | 감쇠 코사인 30 ms, 첫 샘플이 최대값이라 시작 위치를 샘플 단위로 확인할 수 있다. key 1 = 강박(1,760 Hz) |
| audio | 출력은 무음, 엔진이 오디오 클립을 섞는다. 오디오 클립 트랙은 오디오 스레드가 직접 렌더한다(작업 스레드와 클립 메모리를 공유하지 않음) |
| testpulse | note on마다 임펄스. 시험용 고장 주입: `render_delay_us`, `delay_every`, `delay_count`, `delay_start`, `nan_after` |

## 7. 알려진 한계

- 실제 Windows 장치·WASAPI에서 돌린 결과가 없다(S2-05h BLOCKED).
- 마감 정책의 시간 판단은 벽시계 기준이다. VM에서는 실시간 우선순위 스레드도 가끔 1~2 ms 늦게 깨어나 마감 초과 블록의 콜백이 예산을 넘은 일이 있다(TECHNICAL_DEBT TD-20, STEP_2_REPORT 5.2절).
- 엔진 샘플레이트와 장치 샘플레이트는 같아야 한다. 바꾸면 엔진을 다시 만든다(서비스가 위치·재생 상태를 옮김).
