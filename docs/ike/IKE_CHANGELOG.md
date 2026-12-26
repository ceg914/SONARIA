# IKE 변경 이력

판정 하나하나의 이력은 `flute/claims.json`의 `history`에 있다. 여기에는 문서·기준·도구의 변경만 적는다.

## P2-F.2 미재검토 항목의 후속 검증 (2026-12-26)

결과는 [IKE_P2F2_REPORT.md](IKE_P2F2_REPORT.md), 사용량은 [IKE_P2F2_USAGE_REPORT.md](IKE_P2F2_USAGE_REPORT.md).

- DBS-R-02, 06, 08, 11, 13의 `check.review`를 `reviewed`로 바꿨다. 문장은 그대로다.
- DBS-R-03의 `ai_action`에 낮은음자리표 조건을 넣고 덧붙임의 마침표를 고쳤다. 재검토에서 동의를 받았다.
- VLN-I-051, VLA-I-033, VCL-I-039를 좁힌 문장으로 승인했다. BOW-07을 공통으로, BOW-09의 바이올린을 확인으로 되돌렸다. 프로토콜은 4판 그대로다.
- 이전 자료는 `archive/p2f2_before/`에 있다.

## P2-F.1 더블베이스 보완 검증 (2026-12-26)

내용과 결과는 [IKE_P2F1_REPORT.md](IKE_P2F1_REPORT.md), 계획은 [IKE_P2F1_PLAN.md](IKE_P2F1_PLAN.md).

- 앞선 악기의 판정을 바꿨다. VLN-I-051, VLA-I-033, VCL-I-039가 승인에서 보류로 내려갔다. 근거와 영향은 [IKE_BOWED_SOURCE_AUDIT.md](IKE_BOWED_SOURCE_AUDIT.md). 이전 배포본은 `archive/p2f1_before/`에 있다.
- `common/bowed_strings.json`에서 BOW-07을 공통에서 뺐다. BOW-09의 바이올린은 조건부다.
- 더블베이스 규칙 28개에 `check` 칸을 달고 6개의 글을 고쳤다. 이 6개는 재검토 전이다. `rev`는 4다.
- 새 도구: `ike_overlap.py`, `ike_rule_check.py`, `ike_notes.py`, `ike_loop_check.py`, `ike_octave_judge.py`, `ike_listening_zip.py`. 고친 도구: `ike_flatten_sfz.py`(옛 판은 `archive/ike_flatten_sfz_v1.py`), `ike_octave_check.py`, `ike_validate.py`.
- 상태를 확인하던 시험 5개(`test_ike_bowed.py`, `test_ike_violin.py`, `test_ike_voices.py`)를 위의 보류에 맞췄다. 내려간 주장 하나만 빠졌는지 보는 시험을 더했다.
- 프로토콜과 음원 명세는 4판 그대로다. 저음 C 익스텐션은 다음 단계로 넘겼다. 기술 부채 TD-72·73을 닫고 TD-78~80을 더했다.

## P2-F 더블베이스 (2026-12-26)

내용과 결과는 [IKE_P2F_DOUBLE_BASS_REPORT.md](IKE_P2F_DOUBLE_BASS_REPORT.md), 계획은 [IKE_P2F_DOUBLE_BASS_PLAN.md](IKE_P2F_DOUBLE_BASS_PLAN.md).

- 악기 주장 78개(승인 47, 조건부 8, 보류 23)와 규칙 28개(악기 18, 음원 10)를 만들었다. 비교 검토 수정 비율은 악기 주장 17.2%, 규칙 39.3%다. 청취는 미실시다.
- `common/bowed_strings.json`에 더블베이스의 상태를 정했다. 형식은 `ike.family_candidates.v3`이고 공통은 네 악기가 모두 확인일 때만 참이다. 공통은 전과 같은 넷이다. 이전 파일은 `archive/bowed_strings_before_p2f.json`에 있다.
- `schema/ike_voice_states.json`에 더블베이스 한 줄을 더했다.
- `ike_brass_probe.py`에 더블베이스의 측정 건반을 더했다. 다른 악기의 값은 그대로다. `ike_double_bass_rules.py`와 `ike_double_bass_listening.py`를 새로 만들었다.
- `test_ike_bowed.py`와 `test_ike_violin.py`의 시험 하나씩은 더블베이스가 조사 전이라는 것을 확인하던 것이라 보관본을 보게 고쳤다.
- 프로토콜과 음원 명세는 4판 그대로다. 기술 부채 TD-72~77을 더했다.

## F 밸브 테너 트롬본 추가 (2026-12-26)

내용과 결과는 [IKE_TROMBONE_F_REPORT.md](IKE_TROMBONE_F_REPORT.md). 사용자 요청으로 더했다. 관현악에서만 F 밸브 테너가 기본이고 나머지는 F 밸브 없는 테너다(`common/trombone_default.json`, 사용자 결정).

- `trombone_f/`에 기본 테너와 다른 점만 담았다. 주장 9개(승인 5, 보류 4), 규칙 3개. 나머지는 `ike_profile.py`로 기본 테너에서 물려받는다.
- 1차 비교 검토는 33.3%로 상한 30%를 넘어 초안으로 냈다. 고친 뒤 사용자 승인으로 전체를 다시 검토해 0/5가 나왔고 `trombone_f_approved.json`으로 확정했다.
- TBN-I-036(관현악 테너의 F 밸브)의 근거 하나를 P2-E2에서 놓쳤다. 보고서 7장에 적었고 판정은 그대로 두었다.
- `ike_low_brass_rules.py`에 F 밸브 계산을 더했다. 기본 테너의 결과는 바뀌지 않았다. `ike_voice_states.json`에 한 줄 더했다.

## P2-E2 (2026-12-25)

내용과 결과는 [IKE_P2E2_LOW_BRASS_REPORT.md](IKE_P2E2_LOW_BRASS_REPORT.md), 계획은 [IKE_P2E2_TROMBONE_TUBA_PLAN.md](IKE_P2E2_TROMBONE_TUBA_PLAN.md).

- 트롬본 36개, 튜바 34개의 악기 주장과 규칙 38개(악기 26, 음원 12)를 만들었다. 비교 검토 수정 비율은 21.4%와 14.8%다. 튜바의 기본 조는 미확인으로 두었다. 청취는 미실시다.
- 금관 공통 지식을 정했다. 열 후보 중 BRS-01과 BRS-05만 `common`이 참이다. `common/brass.json`은 `ike.family_candidates.v3`이다.
- 프로토콜과 음원 명세는 4판 그대로다. `ike_brass_probe.py`는 재기 전에 고쳤다(TD-67 닫음).
- 새 도구: `ike_low_brass_rules.py`, `ike_low_brass_listening.py`. `schema/ike_voice_states.json`에 두 악기를 더했다.
- 새 기술 부채 TD-68~71(TD-71은 본체 엔진 시험의 세그폴트 한 번). 생성 스크립트는 `archive/p2e2_build/`에 있다.

## P2-E1 (2026-12-25)

내용과 결과는 [IKE_P2E1_BRASS_REPORT.md](IKE_P2E1_BRASS_REPORT.md), 계획은 [IKE_P2E1_BRASS_PLAN.md](IKE_P2E1_BRASS_PLAN.md).

- 트럼펫 31개, 호른 35개의 악기 주장과 규칙 35개(악기 24, 음원 11)를 만들었다. 비교 검토 수정 비율은 16.7%와 17.9%이고 재검토까지 합치면 33.3%와 32.1%다. 청취는 미실시다.
- 프로토콜과 음원 명세는 4판 그대로다. 보충 시험 BP-01~09는 재기 전에 계획에 적었다.
- 새 도구: `ike_brass_probe.py`, `ike_brass_rules.py`, `ike_brass_listening.py`. `ike_usage.py`에 한도 계산을 더했다(인자가 없으면 결과가 같다).
- `schema/ike_voice_states.json`에 두 악기를 더했다. `common/brass.json`은 후보 목록이고 공통으로 확정한 것은 없다.
- 새 기술 부채 TD-64~67. 생성 스크립트는 `archive/p2e1_build/`에 있다. [P2-E2 계획](IKE_P2E2_TROMBONE_TUBA_PLAN.md)은 승인 전이다.

## P2-D (2026-12-24)

내용과 결과는 [IKE_P2D_TIMPANI_REPORT.md](IKE_P2D_TIMPANI_REPORT.md), 계획은 [IKE_P2D_TIMPANI_PLAN.md](IKE_P2D_TIMPANI_PLAN.md).

- 팀파니의 주장 51개와 규칙 19개를 만들었다. 비교 검토 수정 비율은 5.7%이고 승인 데이터를 냈다. 청취는 미실시다.
- 프로토콜과 음원 명세는 4판 그대로다. 보충 시험 TP-01~10은 재기 전에 계획에 적었다.
- 새 도구: `ike_timpani_probe.py`, `ike_timpani_rules.py`, `ike_timpani_listening.py`. 앞에 있던 도구는 고치지 않았다.
- `schema/ike_voice_states.json`에 팀파니를 더했다. `common/percussion.json`은 후보 목록이고 공통으로 확정한 것은 없다.
- 새 기술 부채 TD-59~63. 생성 스크립트는 `archive/p2d_build/`에 있다.
- 청취 답(2026-12-25)을 `timpani/listening_results.json`에 기록했다. T1·T4·T5는 소리마다 점수가 같다는 답을 뒤에 받았다. T2의 번호는 답이 없다. 측정 판정과 주장은 그대로다.

## P2-C.1 (2026-12-24)

- 피아노 공통 데이터 4판. 문장과 판정은 그대로, PNO-I-008의 상충 하나와 인용 셋, 보류 둘의 근거를 더함. 3차 검토 기록은 `piano/review.json#third_review`
- TD-56: `application.polyphony.voices`를 더하고 "한 번에 한 음만 쓴다"를 없앰. 선언은 `schema/ike_voice_states.json`. 아홉 악기의 배포 파일을 다시 만들었고 바뀌기 전 것은 `archive/td56_before/`에 둠. 주장과 판정은 바꾸지 않음
- 도구 추가: `ike_profile.py`, `schema/ike_profile_links.json`. 두 피아노의 `profile_linked.json`을 만듦
- `ike_gate.py`가 배포 데이터 4판 형식도 읽음(이전에는 3판만 읽어 현악기와 피아노를 거절함)
- 프로토콜 14장에 덧붙임. 판정 기준은 4판 그대로

## P2-C 후속: 공통 주장의 2차 검토 (2026-12-24)

내용과 결과는 [IKE_P2C_PIANO_REPORT.md](IKE_P2C_PIANO_REPORT.md) 11장, 기준은 [IKE_P2C_COMMON_REVIEW2_PLAN.md](IKE_P2C_COMMON_REVIEW2_PLAN.md).

- 피아노 공통 주장 21개를 새 세션에서 다시 비교 검토했다. 고칠 것이 3개(14.3%)라 공통 데이터를 확정했다. 1차의 38.1%는 `review.json`에 그대로 있고 2차는 `second_review`에 있다.
- 문장 셋(PNO-I-010·012·021)과 근거 하나(PNO-I-014)를 고쳤다. `piano_approved.json`이 `piano_draft_held.json`을 대신한다.
- 공통 지식은 PIA-01·04·10·16이다. PIA-07은 조건부로 바뀌어 넣지 않았다.
- `test_ike_piano.py`의 보류 전제를 새 상태로 바꾸고, 비율을 판정에서 다시 세는 검사와 배포본이 지금 주장에서 나왔는지 보는 검사를 더했다. 도구와 프로토콜은 그대로다. 스크립트는 `archive/p2c2_build/`에 있다.

## P2-C (2026-12-24)

내용과 결과는 [IKE_P2C_PIANO_REPORT.md](IKE_P2C_PIANO_REPORT.md), 계획은 [IKE_P2C_PIANO_PLAN.md](IKE_P2C_PIANO_PLAN.md).

- 피아노 공통, 그랜드, 업라이트의 주장과 규칙을 만들었다. 그랜드와 업라이트는 승인 데이터를 냈고, 공통은 비교 검토 수정 비율이 38.1%라 배포를 보류했다.
- 프로토콜과 음원 명세는 4판 그대로다. 피아노 보충 시험 PP-01~12는 재기 전에 계획에 적었다.
- 새 도구: `ike_piano_probe.py`(보충 시험), `ike_piano_rules.py`(계산기와 반례 탐색), `ike_piano_listening.py`(청취 파일). 앞에 있던 도구는 고치지 않았다.
- 새 기술 부채 TD-51~56. 생성 스크립트는 `archive/p2c_build/`에 있다.

## P2-B (2026-12-24)

내용과 결과는 [IKE_P2B_BOWED_REPORT.md](IKE_P2B_BOWED_REPORT.md), 계획은 [IKE_P2B_BOWED_PLAN.md](IKE_P2B_BOWED_PLAN.md).

- 비올라·첼로의 주장, 규칙, 승인 데이터를 만들고 활현악기 공통 지식 4개를 확정했다.
- 끝난 뒤 다른 세션이 본체 시험과 하프 인용문을 다시 확인했다(보고서의 덧붙임, TD-46, TD-50).

## P2-A (2026-12-23)

내용과 결과는 [IKE_P2A_VIOLIN_REPORT.md](IKE_P2A_VIOLIN_REPORT.md), 계획은 [IKE_P2A_PLAN.md](IKE_P2A_PLAN.md).

- 프로토콜 3판 → 4판(`fbcff89`, 바이올린 조사 전). 기초 지식, 악기군 자료, 출처 편중 기준을 정했다. 플루트, 하프, 클라리넷에는 적용하지 않는다. 3판은 `archive/`에 있다.
- 바이올린의 주장, 규칙, 승인 데이터와 활현악기 공통 후보를 만들었다. 본체에는 넣지 않았다.
- 음원 명세는 4판 그대로다. 비브라토(`ike_vibrato.py`)와 무작위 변주의 빈틈(`ike_variant_gap.py`)을 따로 쟀다.
- `ike_validate.py`와 `ike_release.py`에 4판 기준을 더했다. 이전 악기의 판정과 배포 파일은 바뀌지 않는다.
- 새 기술 부채 TD-41~45. 생성 스크립트는 `archive/p2a_build/`에 있다.

## P1.5 (2026-12-23)

내용과 결과는 [IKE_P15_REPORT.md](IKE_P15_REPORT.md), 기준은 [IKE_P15_PLAN.md](IKE_P15_PLAN.md). 프로토콜은 3판 그대로다.

- 사용자가 하프를 부분 완료 상태로 승인했다. 이조는 보류를 유지한다.
- 음원 기준 3판 → 4판. 바뀐 점은 명세 6장. 3판 문서와 도구는 `archive/`에 있다. 플루트와 하프의 정식 판정은 그대로다.
- 클라리넷의 주장, 규칙, 승인 데이터를 만들었다(부분 완료). 실제 녹음 하나를 명세 4판으로 쟀다.
- 사용자가 클라리넷을 부분 완료 상태로 승인했다. 동시 발음 수는 보류를 유지한다.
- P1.5에서 보고서와 클라리넷 규칙을 찍어 낸 스크립트를 `archive/p15_build/`에 옮겨 두었다. 원래 `build/p15/`에서 돌리던 것이라 경로가 그대로 남아 있다. 다시 돌리지 않는 기록이다.

### 도구

| 파일 | 하는 일 |
|---|---|
| `ike_session.py` | 읽기·찾기 도구만 있는 검토 세션을 돌린다. 저장소와 웹은 보지 못한다 |
| `ike_usage.py` | 대화 기록에서 토큰만 읽어 마지막 문맥과 새 토큰을 나눠 적는다 |
| `ike_box.py` | 검토 세션에 줄 폴더(주장 묶음, 쓰는 본문, 측정, 명세)를 만든다 |
| `ike_pitch.py`, `ike_spec4_compare.py` | 배음 전체로 음높이를 잰다. 3판과 4판을 정답 있는 소리로 견준다 |
| `ike_templates.py` | 측정값에서 문장을 찍어 낸다 |
| `ike_rules.py`, `ike_harp_search.py`, `ike_clarinet_rules.py` | 규칙의 강제 수준 검사와 반례 탐색 |
| `ike_map.py` | 악기 지식–패치–프리셋 연결을 검사한다 |
| `ike_harp_listening.py` | 하프 청취용 WAV를 만든다 |
| `ike_patch_probe.py` 4판 | 클라리넷을 재면서 두 군데를 고침. 순서가 하나뿐인 `seq_length=1`은 라운드로빈으로 세지 않는다. PE-10의 반복 렌더는 소리 나는 건반만 견준다. 문턱은 그대로. `FluteSusVib.sfz`를 다시 재니 결과가 모두 같았다(그 파일에는 앞 도구의 해시가 남아 있다) |
| `ike_pitch_recordings.py` | 원본 WAV마다 음높이 계산을 돌려 `pitch_keycenter`와 견준다 |
| `ike_sf2_info.py` | SoundFont의 음색 하나가 어떤 샘플로 되어 있는지 읽는다. 렌더하지 않는다 |
| `ike_validate.py` | 옛 도구로 잰 측정은 기준선에 고정한 파일일 때만 인정한다. V01이 적는 음을 이조만큼 옮겨 견주고, 아래 첨자 숫자(B♭₆)를 읽는다 |

### 커밋

| 순서 | 커밋 | 내용 |
|---|---|---|
| 1 | `b658a23` | 계획과 관문 합격 기준 |
| 2 | `1d5e9a8`, `820d160`, `8b09737` | 명세 4판, 문장 틀과 규칙 탐색기, 연결표 |
| 3 | `2230983` | 하프 청취 자료, 기술 부채 TD-35~40 |
| 4 | `32485eb`, `a3fc9d3` | 관문 지시문, 관문 통과 |
| 5 | `5d11cb5`, `9738963` | 클라리넷 질문과 자료 목록(자료를 읽기 전) |
| 6 | `f2a9f61` | 블라인드 답 |
| 7 | `2221fa9`, `ed9c6cf` | 주장 1판, 규칙 1판, 검토 지시문 |
| 8 | `7623d89`, `12fe728` | 비교 검토와 재확인 반영, 승인 데이터 |
| 9 | `501a03f` | 보고서, 사용량 보고서, 확장 계획 |
| 10 | `a007727`, `4c7694d` | 최고음 조건부 승인(octatone.com), V01 수정, 문서 갱신 |
| 11 | `98ded1f` | 클라리넷 음원 측정 계획(재기 전) |
| 12 | 이 줄과 같은 커밋 | 클라리넷 음원 측정, 음원 규칙 다섯 개, 도구 두 군데 수정 |

## P1 하프 (2026-12-23)

내용과 결과는 [IKE_P1_HARP_REPORT.md](IKE_P1_HARP_REPORT.md), 계획은 [harp/HARP_P1_TEST_PLAN.md](harp/HARP_P1_TEST_PLAN.md).

### 기준과 도구 (하프를 조사·렌더하기 전에 확정)

- 음원 기준 2판 → 3판. 바뀐 점은 명세 6장, 남은 한계는 7장. 2판 문서와 도구는 `archive/`에 있다. 플루트의 판정은 그대로다.
- `ike_patch_probe.py` 3판: PE-00(음 분리), PE-13(화음·다성), PF-11(녹음한 음)을 더하고 PE-08·06·11을 여운이 긴 음에 맞게 고쳤다. 시험은 `tests/test_ike_patch_v3.py`.
- `ike_cause.py`: 소리가 아예 안 난 음에서 멈추던 것을 고쳤다. 순환 변주가 있는 패치의 어긋남은 엔진 탓으로 적지 않고 `unknown`으로 둔다.
- `ike_validate.py`: 키스위치가 없는 패치의 속도층·변주·녹음 음 주장과, 화음·엔벨로프·렌더 품질·정리 시험의 주장을 측정 파일과 대조한다.
- `ike_export_matrix.py`: 전 음역 훑기와 화음을 함께 쓰는 조건 I·J를 더했다.
- 프로토콜은 3판 그대로 쓴다.

### 조사하면서 더한 도구 (판정 기준은 그대로)

| 파일 | 하는 일 |
|---|---|
| `ike_sample_check.py` | 원본 WAV의 배음 간격, 크기, 녹음 끝의 크기를 잰다. PE-02의 옥타브 오류를 가려냄 |
| `ike_regliss_check.py` | 같은 건반이 50 ms 간격으로 잇달아 나올 때 빠지는 음을 찾는다. 비교 검토의 지적으로 만듦 |
| `ike_harp_rules.py` | 줄·페달·손 배정 계산, 규칙의 강제 수준 검사. 비교 검토의 반례로 조율과 손 폭 계산을 고침 |
| `ike_packet.py` | 검토 세션에 줄 묶음(인용문과 앞뒤 문맥, 측정값) |
| `ike_sources.py` | 악기별 출처를 모아 `common/sources.json`을 만듦 |
| `ike_validate.py` | 밀리초로 잰 값을 초로 쓴 문장, 연주법 이름 목록(`patch.techniques_named`)을 대조한다 |

시험: `tests/test_ike_harp_rules.py`, `tests/test_ike_harp_data.py`. IKE 시험은 모두 198개.

### 커밋

| 순서 | 커밋 | 내용 |
|---|---|---|
| 1 | `a1180fa` | 기준 확정: 음원 명세 3판, 블라인드 질문, 시험 계획 |
| 2 | `a6168fc` | 하프 음원 측정 |
| 3 | `6d5fe1d` | 블라인드 결과 고정 |
| 4 | `6732404` | 주장 1판, 규칙 초안(검토 전) |
| 5 | `cb1a45f` | `common/`, 청취 목록 |
| 6 | `83c5be9` | 비교 검토 반영(2판, 재확인 전) |
| 7 | `55cb310` | 재확인 반영(3판), 배포 데이터 |
| 8 | 이 줄과 같은 커밋 | 보고서, 사용량 기록 |

## P0.5.1 (2026-12-23)

내용과 결과는 [IKE_P051_REPORT.md](IKE_P051_REPORT.md). 기준을 먼저 커밋하고 → 고치고 → 쟀다. 새 악기 조사는 하지 않았다.

| 순서 | 커밋 | 내용 |
|---|---|---|
| 1 | `25b19bc` | 기준 확정: 시험 계획, 음원 기준 2판, 프로토콜 3판 |
| 2 | `f6e5c06` | 실패 감지(S2-10m)·대기열 초과(S2-10n) 시험과 수정 전 결과, 수정 전 내보내기 행렬 |
| 3 | `4e5d323` | 본체 수정(AD-42) |
| 4 | `29ff0f1` | 수정 후 행렬, 음원 도구 2판, 데이터 도구 보완, 플루트 주장 4판 초안(검토 전) |
| 5 | `797e4f1` | 독립 확인 반영, 배포 데이터 v3, 2판 도구 시험, 회귀 기록 |
| 6 | 이 줄과 같은 커밋 | 보고서, STEP 2 보고서 14장, 재생 비용 비교 |

### 기준

- 프로토콜 2판 → 3판. 바뀐 점은 13장, 적용 제한은 14장. 음원 기준 1판 → 2판. 바뀐 점은 6장. 이전 판은 `archive/`에 있다.
- **소급하지 않는다.** 플루트의 1판 결과(`flute/patch_results.json`)와 판정은 그대로다. 2판으로 잰 플루트 값은 `flute/patch_results_spec2_trial.json`에 따로 두었고 정식 판정이 아니다.

### 데이터

- `flute/claims.json` 4판. 3판과 그 배포 데이터·검증 결과는 `archive/flute_*_rev3.json`.
- `FLT-I-005`를 셋으로 나눴다(`FLT-I-005`, `FLT-I-032`, `FLT-I-033`).
- `FLT-E-002`, `FLT-E-003`, `FLT-E-006`의 숫자를 정식 측정 파일에 맞췄다. 첫 측정의 값이 남아 있었다. 판정은 그대로다.
- 독립 확인에서 측정보다 넓다는 지적을 받은 엔진 문장 6개를 좁혔다(`FLT-E-002·004·008·009·010·013`). 내보내기 행렬은 새 주장 `FLT-E-014`로 넣었다.
- `FLT-E-009`(고치기 전 엔진의 결함)는 좁힌 문장에도 반례가 나와 승인 → 보류. `FLT-I-023`(트리플 텅잉)은 플루트를 직접 말하는 출처가 하나뿐이어서 승인 → 보류.
- 패치의 플러터 텅잉·하모닉스·멀티포닉은 "없음" → "미확인". 이름이 없다는 것만 확인했기 때문이다.
- 배포 데이터 형식 v2 → v3. 필드마다 쓸 수 있는지와 제한(`application`)이 붙는다. v2 파일은 `ike_gate.py`가 거부한다.

### 도구

- 새로: `ike_gate.py`, `ike_cause.py`, `ike_export_matrix.py`, `ike_realtime_dropout.py`, `tests/test_ike_patch_v2.py`.
- `ike_validate.py`: 자동 검사 Q06·V01·X08·R04, 수동 확인 목록 M01~M04. X08은 문장 속 소수와 측정 스크립트의 해시까지 본다.
- `ike_patch_probe.py`: 2판 기준. 1판 도구는 `archive/ike_patch_probe_v1.py`. 확정 뒤 드러난 한계 1건은 명세 7장에 적고 기준은 고치지 않았다.

## P0.5 이후 (2026-12-23)

SONARIA 본체의 내보내기 결함을 고쳤다(AD-41). IKE에서 바뀐 것은 셋이다. 기준은 바뀌지 않았고 악기 조사도 하지 않았다.

- `flute/claims.json` 3판: `FLT-E-009`(소리 빠짐)의 범위를 수정 전 엔진으로 한정하고, 고친 엔진의 측정 `FLT-E-013`을 더했다. 주장은 모두 56개다.
- `flute/dropout_results_after_fix.json`: 고친 뒤의 측정. 고치기 전의 `dropout_results.json`은 그대로 둔다.
- `IKE_P1_PLAN.md` 5장의 선행 조건 1을 해결로 바꿨다.
- 플루트 렌더 시험을 고친 엔진으로 다시 쟀다(`flute/patch_results_after_fix.json`). P0.5의 측정은 고치기 전 엔진에서 "엔진을 만든 뒤 0.3초 대기"에 기댔는데, 이 결함은 음이 시작될 때마다 생길 수 있어 그 대기만으로는 안전을 보장하지 못한다. 비교하니 달라진 것은 PE-10(반복 렌더 일치, 불합격 → 합격)과 무작위 샘플을 쓰는 스타카토의 PE-12 엔진 비교값뿐이다. 나머지 주장에 쓴 값은 모두 같다. 이 패치의 불합격은 5종에서 4종(PE-04·07·08·09)이 됐다.

## P0.5 (2026-12-23)

커밋 순서가 곧 작업 순서다. 기준을 먼저 확정하고, 블라인드 결과를 비교 전에 고정했다.

| 순서 | 커밋 | 내용 |
|---|---|---|
| 1 | `c64c0ef` | 기준 확정: 프로토콜 2판, 스키마, 음원 검증 기준 1판, 블라인드 질문 Q01~Q14 |
| 2 | `2d19dfe` | 블라인드 결과 고정(`blind.json`), 검증·탐침 도구, 플루트 패치 측정 |
| 3 | `1761ac9` | 도구 시험, 추가 질문 Q15 결과 고정(`blind_q15.json`) |
| 4 | `0801641` | 플루트 주장 2판 형식 초안(검토 전) |
| 5 | `0315638` | 명세 2판, P1 계획 초안, 내보내기 재현 모드, 음높이 추정기 수정 |
| 6 | `834d4f8` | 이 문서, 음원 기준의 결함과 개정 제안 |
| 7 | `5f53ffb` | 비교 검토 반영(`claims.json` 2판), 배포 데이터, 보고서 |
| 8 | 이 줄과 같은 커밋 | 최종 점검: 엔진 문장 재확인, 레가토·더블·트리플 텅잉을 미확인으로, 3판 제안 |

### 기준

- 프로토콜 1판 → 2판. 바뀐 점과 사유는 [IKE_VALIDATION_PROTOCOL.md](IKE_VALIDATION_PROTOCOL.md) 12장. 1~12장은 확정 커밋 뒤로 고치지 않았고, 끝난 뒤 13장(3판 제안)을 덧붙였다.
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
| `ike_patch_probe.py` | PE-12가 음량 차의 부호를 버렸다 | 어느 엔진이 큰지 알 수 없었다. 비교 검토가 지적. 부호를 남기도록 고쳐 다시 잼 |
| `ike_patch_probe.py` | 무작위 샘플을 5회 이상 반복하라는 기준을 어기고 한 번씩만 쟀다(PE-04·05·09) | 스타카토 93번 건반의 음량 하락이 사라짐. 합격 판정은 그대로 |
| `test_ike_tools.py` | 시험 데이터가 이력을 덧붙이지 않고 갈아 끼웠다 | 도구가 J04로 잡아냄 |

### 옮긴 문서

`archive/IKE_VALIDATION_PROTOCOL_v1.md`, `archive/IKE_SINGLE_MODEL_SPEC_v1.md`. `IKE_FOLLOWUP_PLAN.md`는 그대로 두고 [IKE_P1_PLAN.md](IKE_P1_PLAN.md)가 대신한다.

## P0 (2026-12-15)

`fb1fca7`(프로토콜 1판) → `44f3be3`(주장 32개) → `c1f5245`(명세) → `2709a62`(검토 반영, 35개) → `5946319`(보고서). 이전 다중 모델 단계의 기록은 저장소에 없다.

## 2026-12-24 P2-B 비올라·첼로

- 데이터 추가: `viola/`, `cello/`. 바이올린·하프·클라리넷·플루트 데이터는 고치지 않음
- `common/bowed_strings.json`: 공통 확정 4개(BOW-07·12·13·14), 악기별 판정 추가
- `common/evidence_restrictions.json`: 하프 인용문 4건의 다시 쓰기 제한(TD-46)
- 도구 추가: `ike_flatten_sfz.py`, `ike_octave_check.py`, `ike_bowed_rules.py`, `ike_bowed_listening.py`. 프로토콜과 명세는 4판 그대로
