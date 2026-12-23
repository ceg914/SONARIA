# IKE Claude 단일 모델 명세 2판

- 2026-12-23, P0.5. 1판은 [archive/IKE_SINGLE_MODEL_SPEC_v1.md](archive/IKE_SINGLE_MODEL_SPEC_v1.md).
- P0.5.1(2026-12-23)에서 3장과 4장의 파일·도구 목록만 고쳤다. 확정 결정과 세션 구성은 그대로다.
- 규칙은 [IKE_VALIDATION_PROTOCOL.md](IKE_VALIDATION_PROTOCOL.md), 음원 시험은 [IKE_PATCH_VALIDATION_SPEC.md](IKE_PATCH_VALIDATION_SPEC.md)에 있다. 이 문서는 구조만 다룬다.

## 1. 확정 결정

1판의 결정을 그대로 유지한다.

1. Claude만 쓴다. Gemini·Codex 오케스트레이션과 Orca 워커, P0-B 비교 실험은 다시 시작하지 않는다.
2. IKE 개발 목표, 14개 악기 팩, 200종 악기·음색 프리셋을 장기 목표로 유지한다. 저장소에서 확인되는 팩은 13개이고 200종의 목록은 없다. 목록은 사용자가 정한다.
3. IKE 작업은 SONARIA 본체(`src/`, `native/`)와 음원·리소스(`resources/`)를 고치지 않는다. 반영은 STEP 3의 별도 작업이다.
4. `AGENTS.md`는 저장소에 없다. 생기면 따른다.

## 2. 세션 구성

```text
기준 확정(커밋) ─▶ 블라인드 세션 ──▶ blind.json (커밋·해시)
      │              질문만 받음            │
      └────▶ 조사 세션 ──▶ claims.json ─────┤
                  ▲                         ▼
                  │                비교 검토 세션 ──▶ review.json
                  └──── 조정 ◀──────────────┘
                          │
                    ike_validate ──▶ ike_release ──▶ 배포 데이터
```

- 세 세션 모두 Claude다. 서로의 대화를 물려받지 않는다.
- 파일과 렌더로 확인되는 것은 세션이 아니라 스크립트가 확인한다. 같은 값이 다시 나오면 충분하다.
- 세션끼리의 동의는 승인 근거가 아니다. 승인은 근거 수가 정하고, 도구가 다시 센다.
- 사람이 하는 일: 사이트 허용, 범위와 기준 결정, 청취 평가, 제품 반영 결정.

## 3. 데이터

| 파일 | 내용 | 만드는 주체 |
|---|---|---|
| `<악기>/claims.json` | 출처, 주장, 이력, 연결표. 유일한 원본 | 조사 세션 |
| `<악기>/blind*.json`, `*review*.json` | 독립 세션의 결과. 고치지 않음 | 각 세션 |
| `<악기>/patch_results.json` | 파일 검사·렌더 측정 | `ike_patch_probe.py` |
| `<악기>/manual_checks.json` | 도구가 판단하지 못하는 항목을 사람이나 독립 세션이 확인한 기록 | 검토 세션 |
| `<악기>/cause_results.json` | 음원 문제의 원인 구분(음원·패치·엔진·측정) | `ike_cause.py` |
| `<악기>/<악기>_release.json` | 제품이 읽을 데이터. 필드마다 쓸 수 있는지와 하면 안 되는 일이 붙어 있음 | `ike_release.py` |

스키마: [schema/ike_claims_v2.schema.json](schema/ike_claims_v2.schema.json), [schema/ike_release_v3.schema.json](schema/ike_release_v3.schema.json). 적용 제한 규칙: [schema/ike_application_rules.json](schema/ike_application_rules.json).

### 네 계층과 제품 코드의 대응

| 계층 | 답하는 질문 | 제품 쪽 대응(STEP 0 구조) |
|---|---|---|
| `physical` 구조·음역·물리 | 이 악기로 낼 수 있는 음인가 | `InstrumentProfile` |
| `performance` 연주법·난이도·표현 | 연주자가 할 수 있고 어떻게 들리는가 | `InstrumentProfile` |
| `patch` 음원·패치 | 이 파일에 들어 있는가 | `PatchCapabilities` |
| `engine` 엔진 재생 | 실제로 틀림없이 소리 나는가 | `PatchCapabilities`(새 항목이 필요) |

연결표(`capability_matrix`)가 연주법마다 네 계층을 잇는다. 읽는 쪽은 `usable`만 본다.

| `usable` | 뜻 | 제품이 할 일 |
|---|---|---|
| `true` | 악기·패치·엔진이 모두 확인됨 | 쓴다 |
| `false` | 패치에 없거나 렌더 시험에 불합격 | 쓰지 않는다. 악기가 할 수 있으면 "이 음원에는 없음"이라고 알린다 |
| `unknown` | 확인되지 않은 계층이 있음 | "없음"으로 바꾸지 않는다. 미확인이라고 알리고 자동 제안에 쓰지 않는다 |

제품과 AI 편곡은 배포 파일을 직접 읽지 않고 `ike_gate.py`의 `read()`로 읽는다. 보류·없음인 필드는 값 대신 제한으로 나온다(프로토콜 14장). 지금 제품은 아직 이 데이터를 읽지 않는다.

## 4. 도구

| 도구 | 하는 일 |
|---|---|
| `tools/ike_validate.py` | 스키마, ID, 인용문, 필드, 판정, 이력, 계층 간 충돌, 배포 데이터 검사와 수동 확인 목록(`--list-manual`) |
| `tools/ike_release.py` | 배포 데이터 생성. 보류와 미검토 주장은 `not_released`로 |
| `tools/ike_gate.py` | 배포 데이터를 읽는 통로. 확인되지 않은 필드는 제한으로 돌려줌 |
| `tools/ike_fetch.py` | 출처를 내려받아 대조용 본문을 만듦. 원문은 저장소에 넣지 않음 |
| `tools/ike_patch_probe.py` | 음원 시험 기준 3판의 PF·PE 시험. 이전 도구는 `archive/ike_patch_probe_v1.py`, `_v2.py` |
| `tools/ike_cause.py` | 원본 WAV와 SFZ 규정으로 계산한 기대값과 렌더를 비교해 원인을 가름 |
| `tools/ike_render_dropout.py`, `tools/ike_export_matrix.py` | 오프라인 렌더와 제품 내보내기의 소리 빠짐 시험 |
| `tools/ike_realtime_dropout.py` | 가상 장치로 실시간 재생의 소리 빠짐 측정(판정 없음) |
| `tests/test_ike_tools.py` | 데이터 도구 시험(정상 데이터와 망가뜨린 데이터) |
| `tests/test_ike_patch_v2.py`, `test_ike_patch_v3.py` | 음원 기준 2판(보관본)과 3판, 원인 구분의 시험(정답을 아는 합성 음원) |

- `docs/ike/` 안에 둔 까닭: `tools/`와 `tests/`는 CI 실행 조건에 걸려, IKE 문서만 고쳐도 본체 빌드와 전체 시험이 돈다.
- 검증 도구는 `jsonschema` 4.x가 필요하다. `requirements/`에는 넣지 않았다(제품이 쓰지 않음).
- 렌더 시험은 빌드된 `sonaria_native`와 음원이 있어야 한다. 없으면 파일 검사까지만 된다.

## 5. 한계

- 같은 모델이라 세션을 나눠도 같은 방향으로 틀릴 수 있다. P0에서 조사와 검토가 똑같이 놓친 오류가 실제로 있었다(`IKE_P05_REPORT.md` 2장).
- 블라인드 세션의 파일 접근은 막을 수 없고, 끝난 뒤 기록으로만 확인한다.
- 읽을 수 있는 자료는 세션의 허용 사이트로 제한된다.
- 청취는 사람만 할 수 있다.
