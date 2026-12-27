# 엔진 동시 호출 계약

ENGINE-S1.1(TD-81)에서 정했다. 공개 API는 파이썬의 `Engine`(바인딩 `PyEngine`)과 `AudioEngineService`다. C++ `Engine`과 `AudioOutput`은 내부용이다.

## 1. 소유권과 수명

| 객체 | 만드는 쪽 | 소유 | 접근하는 스레드 | 해제하는 쪽 |
|---|---|---|---|---|
| C++ `Engine`, `AudioOutput` | `EngineHandle` 생성자 | `EngineHandle`(`unique_ptr`) | 호출한 스레드, 오디오 콜백, 작업 스레드 | `EngineHandle::shutdown`을 끝낸 스레드 하나 |
| 작업 스레드 n−1개 | `Engine::setWorkerThreads` | `Engine` | 자신 | `Engine::shutdown`이 join |
| 파이썬 `Engine` | 서비스, 내보내기, 진단 | 파이썬 참조. 호출 중에는 호출이 참조를 쥔다 | 제한 없음 | 마지막 참조가 사라질 때. 종료 전이면 최대 5초 기다린다 |
| 재생 엔진 | `AudioEngineService._new_engine` | 서비스 | GUI, `sonaria-audio`(제어), `sonaria-audio-watch`(감시) | 교체 때 제어 스레드, 앱 종료 때 GUI 스레드 |
| 내보내기 엔진 | `render_project` | 그 함수 | 작업 스레드 하나 | 같은 함수의 `finally` |
| 진단 엔진 | `_EngineWorker` | 그 함수 | `sonaria-engine-bridge` 하나 | 같은 함수. 예외면 참조 해제 |

GIL은 엔진의 수명을 지키지 않는다. 종료와 해제는 GIL 밖에서 돌기 때문에, GIL을 잡고 도는 짧은 호출과도 겹친다.

## 2. 규칙

1. `Engine`의 메서드는 끝날 때까지 엔진을 붙잡는다. 그동안 엔진과 장치를 해제하지 않는다.
2. `shutdown(timeout_ms)`은 요청 즉시 새 호출을 `RuntimeError`로 거절한다. 되돌릴 수 없다.
3. 진행 중인 오프라인 렌더는 다음 블록 앞에서 `RuntimeError`("엔진이 종료되어 렌더를 멈췄습니다")로 끝난다. 덜 된 결과를 돌려주지 않는다. 마지막 블록까지 끝낸 렌더는 정상 결과를 준다.
4. 순서는 새 호출 거절 → 진행 중인 호출 끝 → 장치 닫기 → 작업 스레드 join → 해제다.
5. `True`는 해제까지 끝났다는 뜻이다. `False`는 제한 시간 안에 못 끝냈고 아무것도 해제하지 않았다는 뜻이다. 다시 불러 이어서 끝낼 수 있다.
6. `shutdown`은 여러 스레드에서 겹쳐 불러도 된다. 해제는 한 번이고 모두 실제 결과를 받는다.
7. 끝내 멈추지 않은 엔진은 마지막 참조가 사라질 때 해제하지 않고 남기며 `build_info()["leaked_engines"]`에 센다.
8. 오디오 콜백과 `process()`는 이 잠금을 거치지 않는다.

상태는 셋이면 충분하다. 열림, 종료 요청됨, 닫힘. 렌더 중인지는 진행 중인 호출 수로 안다. 실패는 "종료 요청됨"에 머문 상태다.

## 3. 조합별 판정

번호는 요청 문서 5장의 구분이다(1 지원, 2 호출자가 직렬화, 3 금지, 4 호출자가 위반, 5 불명확, 6 오류 확인).

| 조합 | 수정 전 | 수정 후 |
|---|---|---|
| render와 shutdown | 5, 6 | 1. 렌더가 예외로 멈춤 |
| render와 해제(파이썬) | 1. 호출이 참조를 쥠 | 1 |
| render와 해제(C++ `EngineHandle`) | 5 | 3. 호출이 진행 중인 객체를 해제하면 안 됨 |
| 내보내기와 shutdown | 2. 같은 스레드 | 2 |
| 내보내기와 취소 | 1. 덩어리 사이에서 확인 | 1 |
| 내보내기와 앱 종료 | 6. 취소가 전달되지 않음 | 1 |
| 내보내기와 프로젝트 전환 | 1. 스냅샷과 별도 엔진을 씀 | 1 |
| 재생 시작과 엔진 교체 | 4, 6 | 1. 서비스의 `_lock`이 순서를 정함 |
| 음원 로딩과 종료 | 네이티브는 5. 서비스는 2(제어 실행기를 먼저 끝냄) | 네이티브 1. 로딩은 중간에 멈추지 않아 제한 시간을 넘으면 `False` |
| shutdown과 shutdown | 5, 6 | 1 |
| shutdown 뒤 새 호출 | 1. 예외 | 1 |
| 장치 종료와 엔진 해제 | 2. 장치를 먼저 닫음 | 1 |
| 장치 열기·시작·정지·닫기끼리 | 2. 제어 스레드 하나 | 2. 바꾸지 않음 |

## 4. 서비스에서 지킬 것

- GUI에서 바로 부르는 메서드에는 `@_uses_engine`을 붙인다. 도는 동안 엔진이 교체되지 않는다.
- 서비스 밖에서 엔진을 직접 부를 때는 `with service.using_engine() as e:` 안에서만 쓰고 `e`를 보관하지 않는다.
- 이 안에서 제어 스레드의 `Future`를 기다리지 않는다. 엔진 교체와 서로 기다리게 된다.
- C++ `Engine::shutdown`은 다른 호출이 진행 중일 때 부르면 안 된다. `EngineHandle`을 거친다.

시험: `engine_concurrency`, `engine_concurrency_asan`, `tests/step2/test_s2_shutdown_race.py`.
