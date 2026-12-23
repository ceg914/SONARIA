# IKE 변경 이력

판정 하나하나의 이력은 `flute/claims.json`의 `history`에 있다. 여기에는 문서·기준·도구의 변경만 적는다.

## P0.5 (2026-12-23)

커밋 순서가 곧 작업 순서다. 기준을 먼저 확정하고, 블라인드 결과를 비교 전에 고정했다.

| 순서 | 커밋 | 내용 |
|---|---|---|
| 1 | `c64c0ef` | 기준 확정: 프로토콜 2판, 스키마, 음원 검증 기준 1판, 블라인드 질문 Q01~Q14 |
| 2 | `2d19dfe` | 블라인드 결과 고정(`blind.json`), 검증·탐침 도구, 플루트 패치 측정 |
| 3 | `1761ac9` | 도구 시험, 추가 질문 Q15 결과 고정(`blind_q15.json`) |
| 4 | `0801641` | 플루트 주장 2판 형식 초안(검토 전) |
| 5 | `0315638` | 명세 2판, P1 계획 초안, 내보내기 재현 모드, 음높이 추정기 수정 |
| 6 | (이 문서와 같은 커밋) | 비교 검토 반영, 배포 데이터, 보고서 |

### 기준

- 프로토콜 1판 → 2판. 바뀐 점과 사유는 [IKE_VALIDATION_PROTOCOL.md](IKE_VALIDATION_PROTOCOL.md) 12장. 확정 커밋 뒤로 고치지 않았다.
- 음원 검증 기준 1판 신설. 시범 측정 뒤 6장에 결함과 개정 제안을 덧붙였다. 1~5장은 확정 커밋 그대로다.
- 블라인드 질문에 Q15(최저음)를 추가했다. T1인데 처음 세트에서 빠뜨렸다. 블라인드 세션이 기존 결과를 보기 전에 물었다.

### 데이터

- P0의 `research.json`, `review.json`, `flute_approved.json`, `IKE_P0_REPORT.md`는 고치지 않았다. 도구가 해시로 확인한다(R03).
- 새 원본은 `flute/claims.json`이다. P0 이력 35건을 원문 그대로 앞에 두고 뒤에 덧붙였다.
- `flute_approved.json`(P0) 대신 `flute/flute_release.json`을 쓴다. P0 파일은 기록으로 남긴다.

### 도구에서 고친 오류

| 도구 | 오류 | 영향 |
|---|---|---|
| `ike_patch_probe.py` | PE-10의 발음 전 잡음을 앞 음의 여운이 남은 때 쟀다 | 첫 실행 결과가 틀림. `archive/flute_patch_results_first_run.json`에 보존 |
| `ike_patch_probe.py` | 음높이 추정이 100 Hz 아래와 4 kHz 위에서 틀렸다 | 플루트에는 없음(값이 모두 같음을 확인). 회귀 시험 추가 |
| `test_ike_tools.py` | 시험 데이터가 이력을 덧붙이지 않고 갈아 끼웠다 | 도구가 J04로 잡아냄 |

### 옮긴 문서

`archive/IKE_VALIDATION_PROTOCOL_v1.md`, `archive/IKE_SINGLE_MODEL_SPEC_v1.md`. `IKE_FOLLOWUP_PLAN.md`는 그대로 두고 [IKE_P1_PLAN.md](IKE_P1_PLAN.md)가 대신한다.

## P0 (2026-12-15)

`fb1fca7`(프로토콜 1판) → `44f3be3`(주장 32개) → `c1f5245`(명세) → `2709a62`(검토 반영, 35개) → `5946319`(보고서). 이전 다중 모델 단계의 기록은 저장소에 없다.
