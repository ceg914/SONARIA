# ENGINE-S1 계획: TD-71 엔진 종료 충돌

2026-12-26. 시작 커밋 `ab41793`. 본체 코드를 고치기 전에 커밋한다. 합격 기준과 반복 횟수는 결과를 보고 바꾸지 않는다.

## 1. 환경

| 항목 | 값 |
|---|---|
| 위치 | `/home/user/SONARIA`, 브랜치 `claude/great-goodall-dmc1fl`, 작업 트리 깨끗함 |
| AGENTS.md | 없음 |
| 기기 | Linux 6.18 컨테이너, 4코어, 메모리 15 GB. 실제 오디오 장치 없음(null 장치) |
| 컴파일러 | GCC 13.3.0(C++20, Release). Clang 18.1.3도 있음 |
| 진단 도구 | gdb, valgrind, ASan, UBSan, TSan |
| Windows | 이 컨테이너에는 없음. `native/**`를 푸시하면 GitHub 러너에서 `sonaria-windows-msvc.yml`이 돈다. 실제 PC 검증과 나누어 적는다 |

## 2. 조사 대상

- `native/engine/engine.cpp`, `engine.hpp`: 소멸자, `shutdown`, `setWorkerThreads`, `stopWorkers`, `workerLoop`, `processChunk`의 작업 게시
- `native/engine/device.cpp`: 콜백 정지와 `close()`
- `native/bindings/module.cpp`: `PyEngine`
- `native/tests/test_step2_engine.cpp`, `CMakeLists.txt`

## 3. 지금 구조(코드로 확인)

- **스레드:** 제어 스레드(생성·정지·해제), 오디오 스레드(PortAudio 콜백 또는 null 장치 스레드), 작업 스레드 n−1개.
- **소유권:** `PyEngine`이 `Engine`과 `AudioOutput`을 갖는다. `AudioOutput`은 `Engine&`만 갖는다. 작업 스레드는 `this`를 그대로 잡는다. 공유 소유권은 없다.
- **종료 순서:** 장치 닫기(콜백 정지, null 스레드 join) → `Engine::shutdown` → 해제.
- **신호:** `workerStop_`(atomic bool), `workGen_`(atomic uint32, `wait/notify`), `workerExited_`(스레드마다 atomic bool). 조건 변수는 없다.
- `stopWorkers`는 종료 표시를 1 ms마다 보고, 모두 켜지면 join한다. 시간이 지나면 false.
- 소멸자는 10초 뒤에도 멈추지 않으면 스레드를 detach하고 멤버를 해제한다.

## 4. 확인할 가설

| 번호 | 가설 | 확인 방법 |
|---|---|---|
| H1 | 작업 스레드가 `workGen_`을 처음 읽기 전에 정지 요청이 오면 놓친다 | `setWorkerThreadHook`으로 스레드를 붙잡고 `shutdown` 뒤에 풀어 준다. sleep을 쓰지 않는다 |
| H2 | 소멸자가 살아 있는 스레드를 떼고 엔진을 해제해 해제된 메모리를 읽는다 | 같은 순서를 ASan 빌드로 돌려 heap-use-after-free의 해제 스택과 접근 스택을 얻는다 |
| H3 | `workerExited_`에서 죽은 까닭은, 같은 주소에 만든 다음 엔진의 알림이 떼어 놓은 스레드를 깨웠기 때문이다 | 엔진 둘을 같은 저장 공간에 차례로 만들어 gdb로 스택을 얻는다 |
| H4 | 스레드 생성이 예외를 던지면 `workerExited_`와 `workers_`의 개수가 어긋나 정지가 끝나지 않는다 | 시험 프로그램에서 `pthread_create`를 가로채 두 번째 생성을 실패시킨다(Linux, 계측 없는 빌드) |
| H5 | `shutdown`이 false를 준 뒤 스레드가 나중에 끝나도 소멸자가 join하지 않는다(`leaked_`) | 렌더 지연 중 짧은 `shutdown`, 지연이 끝난 뒤 다시 `shutdown`과 해제 |
| H6 | H1과 같은 까닭으로 첫 작업 게시도 놓친다 | 오디오 스레드가 렌더를 돕지 않게 하고 첫 블록을 게시한 뒤 스레드를 풀어 준다 |

요청 문서 5장의 12가지 가능성은 보고서에서 하나씩 판정한다.

## 5. 시험

새 시험 `native/tests/test_engine_shutdown.cpp`를 만들고 본체 수정 전과 후에 같은 파일을 돌린다. 본체에 계측을 더하지 않는다. 이미 있는 `setWorkerThreadHook`만 쓴다.

| 이름 | 내용 | 합격 |
|---|---|---|
| immediate | 생성 직후 종료 1,000회(`shutdown`, 소멸자, 스레드 수 변경을 번갈아) | 모두 true, 한 번도 1초를 넘지 않음 |
| before_entry | 스레드 진입 전 정지 요청, 그 뒤 진입 | 두 번째 `shutdown`이 true |
| destroy_entry | 소멸자가 기다리는 동안 스레드 진입 | 5초 안에 해제 |
| reuse | destroy_entry 뒤 같은 저장 공간에 새 엔진 | 충돌 없음 |
| idle / busy | 대기 중 종료 / 렌더 중 종료 | true |
| repeat | `shutdown` 3번, 그 뒤 해제 | 모두 true |
| late_finish | 렌더가 막힌 동안 `shutdown(50)`, 끝난 뒤 다시 | false 다음 true, 해제 정상 |
| create_fail | 두 번째 스레드 생성 실패 | 예외 전달, 1초 안에 해제, 재시도 성공 |
| first_block | 첫 게시 뒤 진입 | 블록을 렌더함, 시간 초과 0 |
| recreate | 스레드 수 변경과 재생성, null 장치 재생 직후 닫기 | 정상, 프로세스 스레드 수가 시작 값 |

소멸자와 진입의 순서는 밖에서 볼 수 없다. destroy_entry와 reuse는 소멸자를 부르고 200 ms 뒤 스레드를 풀어 준다. 이 지연이 부족하면 결함을 놓칠 뿐, 정상 코드가 실패하지는 않는다. 순서가 정해진 판정은 before_entry가 맡는다.

| 묶음 | 횟수 |
|---|---|
| 새 시험 전체 | Release 100회 이상(immediate만 10만 회) |
| `test_step2_engine` 부하 | 수정 전 40회, 수정 후 100회. 네 개를 한꺼번에 돌리고 CPU 부하 4개를 더한다 |
| ASan+UBSan, TSan | 새 시험 각 10회, `test_step2_engine`과 `test_effects` 각 1회 |
| CTest 전체, pytest step0·1·2 | 수정 후 1회. S2-07g는 따로 |
| 성능, 할당 | `sonaria_bench`와 `rt_alloc_probe`를 수정 전과 후에 같은 조건으로 |
| 출력 | 오프라인 렌더의 해시를 수정 전과 후에 비교(1·4스레드, testpulse·FluidSynth·sfizz) |

모든 실행을 세고 정상, 세그폴트, 시간 초과, 교착 의심, sanitizer 오류, 시간 기준 실패, 기타로 나눈다. 시간 기준 실패는 세그폴트와 섞지 않는다. 기존 시험의 제한은 바꾸지 않는다.

예상 시간: 수정 전 부하 1~5분, 수정 후 3~10분, sanitizer 10분, pytest 30분.

## 6. 수정 방침

확인된 원인만 고친다. 렌더 경로(`processChunk`, `runTasks`)는 바꾸지 않는다. 10초 제한은 늘리지 않는다. 응답 없는 백엔드에서 `PyEngine`이 엔진을 남기는 기존 설계(AD-30)는 그대로 두되, 정상 스레드의 종료가 거기에 기대면 불합격이다.

## 7. 판정

- **합격:** H1~H6의 결과가 근거와 함께 나오고, 새 시험이 수정 전 실패·수정 후 통과이며, 계획한 반복에서 세그폴트·교착·sanitizer 새 오류가 0이고, 출력이 비트 동일하고 콜백 할당이 0이다.
- **성능:** 같은 컨테이너의 앞뒤 측정에서 차이가 수정 전 반복 사이의 폭 안에 있으면 유지로 본다.
- **미검증:** 돌리지 못한 환경은 통과로 적지 않는다. 실제 Windows PC와 실제 오디오 장치는 이 단계에서 확인할 수 없다. 그래서 가장 좋은 판정은 B이고, A는 줄 수 없다.
- 이미 알려진 실패(TD-25, TD-28, TD-50)는 새 회귀와 나누어 적는다.

## 8. 예산(신규 처리 토큰)

목표 300,000, 중단선 400,000, 상한 500,000. 인계 45,000 포함, 계획을 쓰기 전 누적 125,047.

| 작업 | 몫 |
|---|---:|
| 계획, 시험 작성, 수정 전 재현과 기준 측정 | 50,000 |
| 수정, 수정 후 시험 | 45,000 |
| CI 확인, 문서, 보고, 마무리 | 60,000 |
