# STEP 9 OST 작업 공간 보고서

2026-12-29. 9개 항목을 만들었고 모두 자동 시험으로 확인했다. Linux와 null 장치의 결과다. 다른 환경의 결과는 아래 표에 적는다.

## 결과

| ID | 항목 | 증거 | 상태 |
|---|---|---|---|
| 9-01 | 작업 공간 만들기·열기·저장 | `storage/workspace.py`, `test_interrupted_write_keeps_the_old_file`, `test_two_windows_do_not_overwrite_each_other` | PASS |
| 9-02 | 곡 만들기·등록·빼기·순서·상태·태그 | `test_song_list_is_read_without_opening`, `test_song_rows_edit_find_sort_relink_and_duplicate` | PASS |
| 9-03 | 찾기와 정렬(이름, 저장한 때, 길이, 템포) | 같은 시험 | PASS |
| 9-04 | 폴더 이동과 다시 연결, 한글·공백 경로 | `test_whole_workspace_and_single_song_can_move` | PASS |
| 9-05 | 복사한 프로젝트의 ID 중복(TD-15) | `test_copied_folder_gets_a_new_id_only_when_asked` | PASS |
| 9-06 | 모티프와 이펙터 체인 공유: 사본과 참조, 영향 범위, 한쪽만 독립 편집 | `test_two_songs_share_a_motif_and_one_goes_its_own_way`, `test_shared_chain_keeps_automation_and_sees_local_edits`, `test_pushing_a_chain_shows_who_is_affected` | PASS |
| 9-07 | 모티프 변주 관계(평화·전투·비극·오르골·그 밖) | `test_from_empty_to_shared_motif_in_two_songs` | PASS |
| 9-08 | 곡 버전(이름 붙인 저장본, 되돌리기) | `test_versions_survive_pruning_and_restore_keeps_the_present`, `test_versions_and_world` | PASS |
| 9-09 | 세계관 글, 구버전 열기와 재저장 | `test_versions_and_world`, `test_old_new_and_broken_files` | PASS |

## 동작

- 프로젝트는 스스로 완결된 폴더로 남는다. 작업 공간이 없거나 공유본이 지워져도 곡은 그대로 열린다.
- **사본**은 공유본과 이어지지 않는다. **참조**는 프로젝트 안의 사본에 연결 정보를 더한 것이다. 공유본이 바뀌어도 곡은 저절로 바뀌지 않는다. 그 곡을 열어 '공유본 받기'를 눌러야 바뀌고, 실행 취소된다.
- 공유본을 바꾸거나 지울 때는 참조하는 곡과 자리 수를 먼저 보여 준다. 저장된 파일 기준이라 저장하지 않은 편집은 세지 않는다.
- 체인을 받을 때 같은 자리의 같은 이펙터는 인스턴스 ID를 이어 쓴다. 그래서 그 이펙터의 자동화가 남는다.
- 버전으로 되돌리면 지금 상태를 새 버전으로 먼저 남긴다. 실행 취소 기록은 비워진다.
- 두 창이 같은 작업 공간을 고치면 나중 저장은 거부하고 최신 내용을 다시 읽는다.

## 고친 결함

- 체인을 놓은 뒤 다시 실행하면 이펙터 ID가 새로 생겨 뒤의 편집이 그 이펙터를 찾지 못했다. ID를 처음 한 번만 정하게 했다.
- 시작 화면에 단추를 더하자 창의 최소 폭이 760을 넘어 S1-13이 실패했다. 단추를 제목 줄로 옮겼다.
- '다른 이름으로 저장'한 사본에 원본의 버전 목록이 따라가면 가리키는 파일이 없다. 사본에서는 목록을 비운다.

## 한계

- 음형을 받아도 이미 클립에 놓은 음표는 바뀌지 않는다. 음형 목록의 내용만 바뀐다.
- 캐비닛 응답 파일을 쓰는 체인은 공유를 거부한다.
- 악기 설정은 공유하지 않는다. 사용자 팩(STEP 3)으로 옮긴다.
- 버전 사이의 차이를 보여 주지 않는다. 버전 이름을 지우면 그 세대는 다음 저장 때 정리된다.
- 다른 드라이브의 곡은 절대 경로로 적는다. Windows 실기에서 확인하지 않았다.
- TD-92 가운데 변주 관계와 이름 붙은 버전은 만들었다. AI 제안을 분기로 저장하는 일과 참고 음원 분석을 AI 요청에 넣는 일은 남았다.
