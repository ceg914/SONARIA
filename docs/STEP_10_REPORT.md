# STEP 10 게임 음악 보고서

2026-12-30. 내보내기, 메타데이터, 설정 화면을 만들고 시험 13개로 확인했다. 앱에서는 도구 메뉴의 '게임 음악'으로 연다. 게임 엔진에서 재생하는 확인만 남았다.

| ID | 항목 | 증거 | 상태 |
|---|---|---|---|
| 10-01 | 구간(인트로·반복·아웃트로)과 샘플 단위 경계 | `test_lengths_metadata_and_loop_points_are_sample_exact` | PASS |
| 10-02 | 반복 접합, 앞 바퀴의 울림이 든 반복 | `test_loop_is_what_the_engine_plays_with_echo_wrapped`, `test_effect_latency_does_not_leak_the_next_lap` | PASS |
| 10-03 | 수직 레이어와 스템 일괄 출력 | `test_layers_add_up_to_the_mix_and_rest_is_collected` | PASS |
| 10-04 | 구간 전환 규칙(즉시·박·마디·끝, 페이드, 경유 구간)과 확인용 파일 | `test_exit_points_and_joined_preview` | PASS |
| 10-05 | 게임용 JSON, WAV 반복 위치(smpl) | 10-01과 같은 시험 | PASS |
| 10-06 | 취소·실패 때 대상 폴더 보존, 실행 취소, 저장 | `test_bad_settings_cancel_and_failure_leave_nothing`, `test_settings_undo_save_and_match_plain_render` | PASS |
| 10-07 | 설정 화면, 내보내기 단추, 반복 미리 듣기 | `tests/step10/test_s10_ui.py` 4개 | PASS(Linux null 장치) |
| 10-08 | 실제 게임 엔진에서 재생 | 없음 | NOT_RUN |

## 동작

- 위치는 모두 샘플이고 끝은 포함하지 않는다.
- 반복 구간 파일은 [첫 바퀴][반복 바퀴]다. 처음부터 재생하고 `loop_start`~`loop_end`를 반복한다. 빠져나갈 때의 울림은 `_tail` 파일에 있다.
- 층은 트랙 페이더 뒤의 소리다. 마스터 이펙터는 걸지 않는다. 그래서 마스터 이펙터가 있으면 층의 합이 전체 믹스와 다르다. 버스에 컴프레서가 있어도 다르다.
- 어느 층에도 없는 트랙은 `rest` 층으로 모은다.
- 변조 이펙터처럼 바퀴마다 소리가 달라지면 이음매를 20 ms 섞고 경고한다(`test_modulation_is_reported_and_the_seam_is_blended`).

## 한계

- 이음매는 앞뒤 샘플의 차이로 쟀다. FluidR3 현악으로도 쟀다. 청취는 하지 않았다.
- '이음매 반복해 듣기'는 곡의 반복 구간을 고른 구간으로 바꾼다. 실행 취소로 되돌린다.
- WAV와 FLAC만 받는다. MP3·OGG는 앞뒤에 빈 샘플이 붙을 수 있어 받지 않는다.
- `GameMetadata.layers`의 형식을 이름 목록에서 층 목록으로 바꿨다. 이 값을 쓰던 화면이나 명령은 없었다.

## 고친 결함

- 이펙터 지연이 있으면 반복 구간의 `_tail`에 다음 바퀴의 소리가 섞였다. 바퀴의 끝에서 멈추게 했다.
- 구간 위치를 잘못 적으면 이유 없이 무시했다. 이유를 적고 앞의 값으로 되돌린다.
- 정지 직후에 누른 재생을 버렸다. STEP 2부터 있던 결함이고 S2-05e가 가끔 실패한 원인이다.
