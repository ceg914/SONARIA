# 편집 명령 시스템

- 단계: STEP 1
- 코드: `src/sonaria/commands/base.py`(트랜잭션·명령·기록), `edits.py`(구체 명령), `requests.py`(선언형 요청·검증 계층)
- 시험: `tests/step1/test_model_commands.py`(S1-04, S1-05), `tools/bench_step1.py`(S1-07)

## 1. 원칙

1. 문서는 명령으로만 바꾼다. GUI·자동 도구·AI 제안(STEP 7)이 모두 같은 경로를 쓴다.
2. 명령은 만들 때 모든 값을 정한다(새 ID 포함). 같은 상태에서 다시 적용하면 같은 결과가 나와야 다시 실행이 정확하다.
3. 검증(`validate`)은 문서를 바꾸지 않는다. 검증에 걸린 명령은 문서와 실행 취소 기록을 그대로 둔다.
4. 적용(`run`)은 `Tx`(트랜잭션 기록)를 거쳐서만 문서를 바꾼다. Tx는 바꾸기 전 값을 남기므로, 적용 도중 예외가 나면 기록을 거꾸로 되돌려 원래 상태로 돌아간다. 실행 취소도 같은 기록을 되돌린다.
5. 문서 개체는 불변이다. 바꿀 때는 새 객체로 교체하고, 실행 취소는 옛 객체를 돌려놓는다.

## 2. 흐름

```text
명령 생성 ─▶ validate(문서, 정책) ─┬─ 문제 있음 → ValidationFailed(문서·기록 불변)
                                   └─ 통과 → Tx 시작 → run(문서, Tx)
                                                   ├─ 예외 → Tx.rollback() → 예외 전달(문서 불변)
                                                   └─ 성공 → 실행 취소 스택에 (명령, Tx) 저장
                                                             다시 실행 스택 비움, 변경 내역 기록, 문서 버전+1, 화면 알림
실행 취소: Tx.rollback()          다시 실행: 같은 명령을 다시 validate·run
```

## 3. Tx 기본 조작

| 조작 | 되돌리는 방법 |
|---|---|
| `put_note` / `del_note` | 옛 음표를 다시 넣거나 새 음표를 뺌(클립 색인 함께) |
| `set_expression` | 옛 표현을 다시 넣거나 뺌 |
| `put_clip` / `del_clip` | 옛 클립 복원(트랙 색인 함께) |
| `insert_track` / `remove_track` | 같은 위치에 다시 넣거나 뺌 |
| `replace_track`, `move_track` | 옛 트랙·옛 위치로 |
| `put_in(사전, 키, 값)` | 믹스·자동화·악기·마커 등 사전형 개체 |
| `set_attr(이름, 값)` | 시간 맵·마스터·반복 구간·확장 |

## 4. 명령 목록

| 명령 | 검증 | 비고 |
|---|---|---|
| `AddNotes(음표들)` | 새 ID, 클립 존재, 시작이 클립 안, 트랙 보호 | |
| `DeleteNotes(ID들)` | 존재, 음표·트랙 보호 | 연주 표현도 함께 지움(취소하면 함께 복원) |
| `MoveNotes(ID들, Δtick, Δ음높이)` | 보호, 결과 위치 ≥ 0, 클립 안, 음높이 0~127, 표현 적용 결과 | 클립은 바꾸지 않음 |
| `ResizeNotes(ID들, 길이 또는 Δ길이)` | 보호, 길이 ≥ 1, 표현 적용 결과 | |
| `SetExpression(음표 ID, 표현 또는 없음)` | 보호, 표현 적용 결과 | 작곡 데이터(composition)는 바뀌지 않음(S1-04c) |
| `AddClip(클립)` / `DeleteClip(ID)` | 트랙 존재·보호, 보호 음표 | 클립 삭제는 음표·표현을 함께 지움 |
| `AddTrack(트랙, 위치, 채널)` | 새 ID, 악기 존재, 위치 범위 | 믹스 채널을 함께 만듦 |
| `DeleteTrack(ID)` | 존재, 보호 트랙·보호 음표 | 클립·음표·표현·자동화·채널, 다른 트랙에서 이 트랙(리턴)으로 가는 송신까지 함께 처리 |
| `MoveTrack(ID, 위치)` | 존재, 위치 범위 | |
| `RenameTrack(ID, 이름)` | 존재, 1~128자 | |
| `SetTiming(Timing)` | 템포·박자·조성 맵 규칙, 앞당기는 표현이 음수 위치가 되지 않는지 | 재생 컨트롤 영역의 템포·박자·조성 편집 |
| `CompositeCommand(하위 명령들)` | 개수 한도(정책). 하위 명령은 앞 명령이 적용된 상태에서 하나씩 검증 | 하나라도 실패하면 전체를 되돌림(S1-05d) |
| `AddEffect(track_id, EffectInstance)` | 트랙 존재(`track_id=None`이면 마스터), ID 중복, 알려진 `type_id`, 체인 용량(8) | STEP 2 ADDENDUM. `instance_id`는 호출자가 미리 정한다(`new_id()`, `AddTrack`/`AddClip`과 같은 원칙) |
| `RemoveEffect(track_id, instance_id)` | 트랙 존재, 이펙터 존재 | STEP 2 ADDENDUM |
| `ReorderEffect(track_id, instance_id, new_index)` | 트랙 존재, 이펙터 존재, 인덱스 범위 | STEP 2 ADDENDUM |
| `SetEffectParam(track_id, instance_id, name, value)` | 트랙 존재, 이펙터 존재, 유한값, 알려진 타입이면 파라미터 범위(모르는 타입은 범위를 모르니 통과) | STEP 2 ADDENDUM. 엔진은 인스턴스를 다시 만들지 않고 원자값만 바꾼다(스무딩 유지) |
| `SetEffectEnabled(track_id, instance_id, enabled)` | 트랙 존재, 이펙터 존재 | STEP 2 ADDENDUM(바이패스) |

보호(`protected`): 보호한 음표·트랙은 기본 정책에서 수정·삭제할 수 없다. 사용자가 보호를 풀거나 정책이 허용할 때만 바뀐다. AI 제안(STEP 7)은 이 보호를 넘지 못한다.

## 5. 실행 취소 기록과 변경 내역

- 한도: 설정 `undo_limit`(기본 1,000, MASTER_SPEC 13장 목표). 넘으면 가장 오래된 것부터 버린다.
- 저장 상태: 저장한 시점의 기록 위치를 기억해 "저장 안 됨" 여부를 판단한다. 실행 취소로 저장 시점에 돌아오면 다시 "저장됨"이 된다. 백그라운드 저장은 스냅샷을 뜬 시점의 위치를 저장 시점으로 삼는다(저장 중 편집은 "저장 안 됨"으로 남음).
- 변경 내역(`CommandHistory.entries`): 순번, 시각, 동작(실행·실행 취소·다시 실행), 명령 라벨 키와 매개변수, 요약(명령 종류·개수), 문서 버전. 최근 5,000개를 보관하고 "편집 → 변경 내역"에서 본다. 프로젝트 파일에는 저장하지 않는다(STEP 7 `ai_history/`와 함께 형식을 정함).

## 6. 공용 검증 계층(선언형 편집 요청)

STEP 7 AI 제안이 같은 검증을 쓰도록, 편집을 JSON 요청으로도 표현한다.

```json
{
  "schema_version": 1,
  "base_version": 42,
  "source": "ai",
  "operations": [
    {"op": "move_note", "note_id": "…", "delta_tick": 240, "delta_pitch": 2},
    {"op": "resize_note", "note_id": "…", "length_tick": 120},
    {"op": "add_note", "clip_id": "…", "pitch": 69, "start_tick": 0, "length_tick": 480, "velocity": 90}
  ]
}
```

| 단계 | 하는 일 |
|---|---|
| 1. 형식 검증(`parse_request`) | 판별 유니언으로 알려진 작업만 받는다. 알 수 없는 작업(`run_shell` 등)·추가 필드·범위 밖 값·NaN·작업 0개 또는 10,000개 초과를 거부 |
| 2. 기준 버전 | `base_version`이 있으면 문서 버전과 같아야 한다(오래된 제안 거부) |
| 3. 명령 변환(`build_command`) | 새 ID를 여기서 정해 복합 명령 하나로 만든다 |
| 4. 미리 보기(`preview`) | 문서에 적용해 보고 곧바로 되돌려 문제 목록만 돌려준다(차이 표시·승인 화면용, STEP 7) |
| 5. 실행 | `CommandHistory.execute(명령, 정책)`. 정책: 출처(user·ai), 보호 허용 여부, 작업 수 한도 |

지원 작업: `add_note`, `delete_note`, `move_note`, `resize_note`, `set_expression`, `add_track`, `delete_track`, `move_track`. 셸·코드·파일 작업은 스키마에 없다.

## 7. 시험 결과(Linux)

| ID | 내용 | 결과 |
|---|---|---|
| S1-05a | 명령 13종 적용 → 취소 → 다시 실행 | PASS(취소 = 적용 전, 다시 실행 = 적용 후, 상태 해시 비교) |
| S1-05b | 무작위 명령 1,000개 → 취소 1,000 → 다시 실행 1,000 | PASS(검증 거부 15개는 기록되지 않음) |
| S1-05c | 검증 위반 12종 | PASS(상태·기록 불변) |
| S1-05d | 복합 명령 6단계 중 k번째가 적용 도중 예외(모든 k) | PASS(전부 되돌림) |
| S1-05e | 변경 내역 순서 | PASS |
| S1-05f | 잘못된 요청 10종 거부, 정상 요청 = 직접 명령 결과 | PASS |
| S1-07d | 음표 100,000개 이동 한 명령: 적용 / 취소 / 다시 실행 | 0.91초 / 0.17초 / 0.82초(기준 각 2초) |
| S1-07e | 음표 1개 명령 1,000회 / 취소 1,000회 | 0.011초 / 0.005초(기준 각 2초) |

S1-05f는 첫 실행에서 FAIL로 기록됐다. 직접 명령과 비교할 문서를 따로 만들면서 생성 시각(`created_at`)이 달라진 시험 코드 결함이었다. 같은 시작 문서를 복사해 비교하도록 시험만 고쳤고 기준은 그대로다.
