# SONARIA(소나리아)

판타지 게임 OST 제작용 오프라인 우선 DAW. 장기 요구 사항은 `MASTER_SPEC.md`(0.2.0)에 있다.

현재 상태: **STEP 0.5(기술 재검증) 보고 완료, STEP 1 미착수.** 사용자 지시 없이 STEP 1로 넘어가지 않는다.

| 문서 | 내용 |
|---|---|
| `docs/STEP_0_5_REPORT.md` | STEP 0.5 시험별 결과, 미검증 항목, 게이트 판정, 결정 요청 |
| `docs/ENGINE_COMPARISON.md` | FluidSynth·sfizz·liquidsfz 비교, Windows 빌드 결과, SFZ opcode·표현 호환성 |
| `docs/INSTRUMENT_LATENCY_REPORT.md` | 악기 발음 지연 측정, 보정(ILC) 구현·검증, T19-R1 |
| `docs/BENCHMARK_REPORT.md` | 8~64트랙, 버퍼, 동시 발음별 처리 시간과 병렬 처리 판단 |
| `docs/ARCHITECTURE_DECISIONS.md` | 아키텍처 결정 기록(STEP 0 + 0.5) |
| `docs/STEP_0_REPORT.md` | STEP 0 보고서(기록 보존) |
| `docs/research/` | 의존성, 악기 출처, SONATLAS 자료 요청 |
| `prototypes/step0/README.md` | PoC 빌드·실행 절차(Linux 실행, Windows는 CI 빌드와 사용자 PC 스크립트) |

`prototypes/step0/`의 코드는 검증용이며 제품 코어가 아니다.
