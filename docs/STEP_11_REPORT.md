# STEP 11 악보 보고서

2026-12-30. 7개 항목을 만들고 시험 21개로 확인했다. 도구는 보기 메뉴의 '악보 보기', 파일 메뉴의 악보 가져오기·내보내기다.

| ID | 항목 | 증거 | 상태 |
|---|---|---|---|
| 11-01 | 기보용 양자화. 원본의 시점·표현·자동화를 바꾸지 않음 | `test_human_timing_is_written_cleanly_but_kept`, `test_bars_are_full_and_symbols_are_writable`(무작위 40곡) | PASS |
| 11-02 | 오선보 표시 | `test_font_draws_and_the_view_follows_the_document`, 화면 갈무리 확인 | PASS(Linux) |
| 11-03 | 편집: 고르기, 음높이, 넣기, 지우기 | `test_click_and_keys_edit_the_note_but_never_its_timing`, `test_insert_lands_where_it_was_clicked` | PASS(Linux) |
| 11-04 | MusicXML 왕복: 화음·쉼표·붙임줄, 셋잇단, 성부, 큰보표, 이조, 박자 변경, 못갖춘마디, 타악기 | `test_round_trip_keeps_every_note_and_the_timing` 8개 | PASS |
| 11-05 | 내보내기 전에 손실을 알림 | `test_export_shows_losses_then_import_brings_it_back`, `test_what_is_lost_is_told` | PASS |
| 11-06 | 손상되거나 위험한 파일 거부, .mxl | `test_hostile_and_broken_files_are_refused`, `test_compressed_file_and_undo` | PASS |
| 11-07 | 다른 프로그램에서 읽기 | music21로 왕복 사례 8개를 읽어 시점·길이·음높이를 대조했다(타악기는 시점·길이만). MuseScore 등에서는 열어 보지 않았다 | PARTIAL |

## 동작

- 4분음표 길이마다 32분음표 격자와 셋잇단 격자 가운데 가까운 쪽을 고른다. 겹박자에는 셋잇단을 쓰지 않는다.
- 이조와 음자리표는 적는 방법만 바꾼다. 소리는 그대로다. 값은 `extensions.notation`에 저장한다.
- 못갖춘마디는 첫 박자표가 한 마디짜리이고 다음 마디보다 짧을 때 쓴다. 0번 마디로 적는다.
- 악보 글꼴은 Bravura 1.0.2(SIL OFL 1.1)다. 다른 글꼴처럼 `tools/fetch_fonts.py`가 해시를 확인하고 받는다.

## 한계

- 빔을 그리지 않고 깃발로 적는다. 가사, 아티큘레이션, 셈여림, 이음줄, 코드 기호, 되돌이표는 읽지도 적지도 않는다. 가져올 때 버린 수를 알린다.
- 5잇단·7잇단음표와 64분음표는 32분음표나 셋잇단 격자에 맞춰 적는다.
- 음이름은 조표로 정한다. 가져온 파일의 이명동음 표기는 남지 않는다.
- 한 보표에 성부는 넷까지다. 넘치면 짧게 적고 수를 알린다.
- 악보에서 음의 시작 위치와 길이를 바꾸려면 피아노 롤을 쓴다.
- 인쇄와 PDF는 없다. 여러 트랙을 한 화면에 함께 보지 않는다.
