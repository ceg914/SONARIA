# SONARIA 잔여 작업 계획표

2026-12-29. 상태의 원본은 `SONARIA_PROGRESS_STATE.json`이다. 저장소에 `ENGINE-S2` 명세는 없다. 사용자 지시서 3절을 엔진 잔여 범위로 쓰고 새 단계 번호는 만들지 않았다. 출처의 M은 `MASTER_SPEC.md`, A는 `STEP_2_ADDENDUM.md`, D는 지시서다.

상태: PASS, PARTIAL, BLOCKED, FAIL, PENDING_APPROVAL, NOT_RUN.

## 엔진 잔여와 STEP 2

| ID | 요구 | 출처 | 의존 | 구현·시험 | 통과 조건 | 상태 |
|---|---|---|---|---|---|---|
| E-01 | 실제 Windows 장치(재생 중 샘플레이트 변경, 종료, 분리·복구, 내보내기 취소) | D3, TD-01 | 사용자 PC | `tools/windows/verify_windows.ps1`, `verify_engine_shutdown.ps1`, `step2_device_test.py` | 물리 장치 결과 기록 | BLOCKED |
| E-02 | 호출 비용, 잠금 대기, 콜백 시간 | D3 | 없음 | `remaining_evidence/engine/bench_calls.py`, `bench_handle.cpp` | b298069·3d8eb7e·HEAD 같은 조건 수치 | PASS(Linux null 장치) |
| E-03 | 반복 생성·종료의 메모리·스레드 | D3, TD-25 | 없음 | `lifecycle.py`, `heap_in_use.py`, `fluid_leak.c` | 캐시와 누수 구분 | PASS |
| E-04 | 트랙 수별 메모리(S2-09a) | D3, TD-25 | 신스 공유 설계 | `tests/step2/test_s2_memory.py` | 추가 트랙 < 샘플 크기의 10% | PASS(Linux, 트랙당 SF3 3.25 MB·SF2 3.29 MB). 실제 사운드폰트가 없는 Windows CI는 FAIL |
| E-05 | 진단 스레드의 늦은 종료 | TD-83 | 없음 | `ui/bridges.py`, `test_s2_bridge_shutdown.py` | 5개 시험 | PASS |
| E-06 | 시간 기준의 부하 영향 | TD-82 | 없음 | `CMakeLists.txt` RUN_SERIAL, `test_engine_concurrency.cpp` | 기준 유지, 단독 실행 규칙 | PASS |
| E-07 | 24개 렌더 비교 | D3 | 없음 | `engine_s1_evidence/render_hash.py` | 세 빌드의 해시 같음 | PASS |
| E-08 | TSan, ASan+UBSan 분리 실행 | D3 | 네이티브 수명 변경 때 | `engine_s1_1_evidence/sanitizer_runs.txt` | 이번에 엔진 소스 변경 없음 | S1.1 결과 사용. ASan은 CTest로 재실행 |
| E-09 | 확장 인터페이스, 체인, Gain·Soft Clip, 진단 UI | A 전체 | 없음 | `STEP_2_REPORT.md` 12장, S2A-01~16 | 원래 판정 유지 | PASS |
| E-10 | S2-05i 남은 음 판정 규칙 | TD-28 | 사용자 | 없음 | 규칙 승인 | PENDING_APPROVAL |

## STEP 3

| ID | 요구 | 출처 | 의존 | 구현·시험 | 통과 조건 | 상태 |
|---|---|---|---|---|---|---|
| 3-01 | SF2·SF3·SFZ 검사, 손상 탐지 | M4.2, D4 | 없음 | `library/scan.py`, `test_scan_*` | 잘린 파일·없는 샘플 구분 | PASS |
| 3-02 | 색인, 검색·필터, 중복, 취소, 색인 손상 복구 | M4.2 | 3-01 | `library/index.py`, `test_index_*`, `test_folder_*` | 원본 파일을 지우지 않음 | PASS |
| 3-03 | 누락 음원 다시 연결 | TD-18 | 3-02 | `RelinkInstrument`, `test_ui_workflow` | 내용이 다르면 거절, undo | PASS |
| 3-04 | 지식·음원·음색의 ID 분리, 승인본만 사용 | M4.3, D4 | IKE 승인본 | `tools/build_instrument_knowledge.py`, `library/knowledge.py` | 승인본과 일치, 제한 값은 미확인 | PARTIAL(음역과 동시 발음만) |
| 3-05 | 현실·자유 작곡 모드 | M4.3, D4 | 3-04 | `SetComposeMode`, `check_live`, `test_modes_and_limits`, `test_s3_live` | 자유 모드는 음원 문제만 알림, 편집 중 음표에 표시 | PASS(트랙 음표 5,000개까지) |
| 3-06 | 미리 듣기 | M4.2 | 3-01 | `library/preview.py` | 녹음에 소리가 있음 | PASS(null 장치) |
| 3-07 | 팩 설치·제거·이동, 원자적 설치, 경로 탈출 방지 | M4.2 | 3-02 | `library/packs.py`, `ui/packs_ui.py`, `test_s3_packs` | 손상 팩 26가지가 흔적을 남기지 않음, 강제 종료 6지점 복구 | PASS(합성 팩) |
| 3-08 | HTTPS 내려받기와 재개 | M4.2 | 3-07 | `library/download.py`, `test_download_*` | 끊긴 뒤 이어받기, SHA-256 | PASS(로컬 시험 서버). 실제 팩 주소는 없다 |
| 3-09 | WAV 악기 등록 | M4.2 | 3-01 | `library/wavinst.py`, `test_wav_*` | 고른 음높이로 재생, 원본 불변 | PASS |
| 3-10 | 재생 때 누락 샘플·키스위치 지원 표시 | A2, TD-22·53·54 | 3-04 | `check_playback`, `check_articulations`, `test_s3_live` | 지원하지 않는 주법 경고 | PARTIAL(알림만. 주법을 적는 화면은 STEP 5, TD-22·54 열림) |
| 3-11 | 엔진별 음량 차이 | TD-05 | 3-01 | `test_engine_levels` | FluidSynth·sfizz 1 dB 안 | PARTIAL(0.4~0.6 dB로 통과. Linux 전용 liquidsfz는 4.2~4.6 dB 큼) |
| 3-12 | 14팩·200종 집계 | D4 | 3-07 | `library/targets.py`, `resources/instrument_targets.json` | 이름만 있는 항목을 세지 않음 | PARTIAL(MASTER_SPEC의 7팩 38종만. 200종 목록은 사용자가 정한다) |
| 3-13 | 음원 청취 | IKE 각 청취 안내서 | 사용자 | 없음 | 사용자 청취 | BLOCKED |
| 3-14 | CC Sampling Plus 음원 | TD-49 | 사용자 | 없음 | 채택 결정 | PENDING_APPROVAL |

## STEP 4

| ID | 요구 | 출처 | 구현·시험 | 상태 |
|---|---|---|---|---|
| 4-01 | 클립 이동·길이·나누기·합치기·복제, 여러 개 고르기 | M5, TD-12 | `commands/arrange.py`, `ui/panels/timeline.py`, `test_s4_edit` | PASS |
| 4-02 | 음표 범위 선택·복제·퀀타이즈·스윙·세기 | M5, TD-12 | `commands/arrange.py`, `ui/editor_ui.py`, `test_s4_edit` | PASS |
| 4-03 | MIDI 가져오기·내보내기와 왕복 손실 | D4 | `interchange/smf.py`, `interchange/midi.py`, `ui/midi_ui.py`, `test_s4_midi` | PASS(다른 음악 프로그램과는 확인 안 함) |
| 4-04 | 템포·박자 변화 지점 편집 화면 | TD-13 | `ui/dialogs/timing.py`, `test_s4_view` | PASS(계단식 템포. 선형 변화는 TD-13) |
| 4-05 | 벨로시티 레인, 고스트 노트, 스냅 선택, 확대 | M5 | `ui/panels/velocity_lane.py`, `ui/panels/piano_roll.py`, `test_s4_view` | PASS(가로 확대만) |
| 4-06 | 코드 트랙·음계 표시·패턴 | M5 | `commands/harmony.py`, `ui/dialogs/harmony.py`, `test_s4_harmony`, `test_s4_inspector` | PASS |
| 4-07 | 드럼 패턴 편집기, 기타·베이스 프렛보드 | A STEP 4 | `commands/drums.py`, `commands/frets.py`, `ui/panels/pattern_views.py`, `test_s4_patterns` | PASS |
| 4-08 | 이력 메모리 한도, 바뀐 음표만 다시 그리기 | TD-26, 30 | `commands/base.py`, `ui/panels/piano_roll.py`, `test_s4_harmony` | PASS |
| 4-09 | 인스펙터에서 음표 값 직접 편집 | M5, TD-86 | `ui/panels/side.py`, `commands/arrange.py`, `test_s4_inspector` | PASS |

## STEP 5

| ID | 요구 | 출처 | 구현·시험 | 상태 |
|---|---|---|---|---|
| 5-01 | CC·피치 벤드 자료형, 저장, 재생, MIDI 왕복 | M5, TD-54, 84 | `model/entities.py`(ControlLane), `audio/compile.py`, `test_s5_controls` | PASS(FluidSynth로 확인. sfizz의 소리는 안 잼) |
| 5-02 | 위치 이동·반복·재생 중 편집에서 컨트롤러 값 맞추기 | M5 | `native/engine/engine.cpp`, `test_s5_controls` | PASS |
| 5-03 | CC·벤드 레인 편집 화면 | M5 | `ui/panels/velocity_lane.py`, `test_s5_controls` | PASS |
| 5-04 | 음표의 시간·길이·세기 표현과 초기화 | M5 | `ui/panels/side.py`, `test_s4_inspector` | PASS |
| 5-05 | 아티큘레이션 고르기와 음원 연결, 미지원 경고 | M5, A STEP 5 | `model/articulation.py`, `audio/compile.py`, `ui/panels/express.py`, `test_s5_express`, `test_s5_express_ui` | PASS(키스위치는 합성 SFZ로 확인) |
| 5-06 | 휴머나이즈(같은 시드 재현) | M5 | `commands/express.py`(HumanizeNotes), `test_s5_express` | PASS |
| 5-07 | 믹서 자동화의 재생과 화면 | M5 | `native/engine/engine.cpp`(applyAutomation), `ui/panels/express.py`(AutomationStrip), `test_automation_synth`, `test_s5_express` | PASS(트랙 음량·팬) |
| 5-08 | 감산 신시사이저(발진기, ADSR, 필터, LFO, 프리셋) | A STEP 5 | `native/engine/synth.cpp`, `model/synth.py`, `ui/dialogs/synth.py`, `test_s5_express` | PASS(청취는 안 함) |
| 5-09 | 기타·베이스·드럼 주법과 연주 제약 | A STEP 5 | `commands/frets.py`(technique_issues), `StrumNotes`, `test_s5_express` | PARTIAL(슬랩·팝·하모닉스는 실제 음원으로 못 봄) |
| 5-10 | 초보자·전문가 모드 전환 | M5 | `ui/panels/express.py`(SimpleTools), `test_s5_express_ui` | PARTIAL(울림·공간감은 STEP 8 뒤) |
| 5-11 | AIFF 샘플 SFZ 알림 | TD-34 | `library_ui.check_playback`, `test_s5_express_ui` | PASS |

## STEP 6

한계와 수치는 `STEP_6_REPORT.md`에 있다. 분석 시험은 `test_s6_analysis`(A), 화면 시험은 `test_s6_ui`(U)다.

| ID | 요구 | 출처 | 구현·시험 | 상태 |
|---|---|---|---|---|
| 6-01 | 음원 불러오기, 원본 유지 | M6, 지시서 4절 | `ui/analysis_ui.py`(copy_source), `ImportAudio`, U | PASS |
| 6-02 | 구간 선택 | M6 | `RangeView`, A·U | PASS |
| 6-03 | 템포 후보, 박 위치, 박자 | M 144행 | `dsp.tempo`, `dsp.meter`, A | PASS(3박·4박만) |
| 6-04 | 조성 | M 144행 | `dsp.key`, A | PASS(조바꿈 제외) |
| 6-05 | 화성 | M 144행 | `dsp.chords`, A | PASS(7가지 종류) |
| 6-06 | 단선율 채보 | M 143행 | `dsp.melody`, A | PASS(합성 신호) |
| 6-07 | 다성 채보(별도 환경) | M 143행, AD-11 | `analysis/poly.py`, A, `run_t19_r2` | PASS(Linux에서 실제 실행. Windows는 안 함) |
| 6-08 | 악기 종류, 음압, 스펙트럼 | M 144행 | `dsp.sound`, `dsp.loudness`, A | PARTIAL(소리 성격만. 악기 이름 없음) |
| 6-09 | 반복 구조 | M 144행 | `dsp.sections`, A | PASS(마디 묶음 단위) |
| 6-10 | 불확실·모름 표시와 사용자 수정 | M 144행 | `effective`, `PutAnalysis`, A·U | PASS |
| 6-11 | 프로젝트에 적용, 손실 표시, 한 번에 되돌리기, 재열기 | M 68행 | `build_apply`, A·U | PASS |
| 6-12 | 캐시, 취소, 무효화 | M 145행 | `analysis/engine.py`, A·U | PASS |
| 6-13 | SONATLAS 교환 | M 141행 | `interchange/analysis_json.py`, A·U | BLOCKED(실제 스키마 없음. 자체 형식의 왕복만 확인) |
| 6-14 | T19-R2 | TD-06 | `tools/run_t19_r2.py` | PENDING_APPROVAL(a~c 측정, d는 청취 전) |

## STEP 7

요구의 출처는 M 148~164행과 지시서 4절이다. 한계는 `STEP_7_REPORT.md`에 있다. 핵심 시험은 `test_s7_core`(C), 화면 시험은 `test_s7_ui`(U)다.

| ID | 요구 | 구현·시험 | 상태 |
|---|---|---|---|
| 7-01 | 세 공급자 어댑터, 모델 목록 | `ai/providers.py`, C | PASS(모의 서버) |
| 7-02 | 다섯 역할과 권한 | `ai/schema.py`, C·U | PASS(모의 서버) |
| 7-03 | 응답의 로컬 검증(버전·리비전·권한·범위·보호·수치·순환·작업량) | `ai/check.py`, C·U | PASS |
| 7-04 | 취소, 시간 초과, 제한된 재시도 | `ai/transport.py`, C·U | PASS(모의 서버) |
| 7-05 | 요청 내용과 외부 전송 표시 | `ai/context.py`, C·U | PASS |
| 7-06 | 제안의 임시 분기와 차이 보기 | `ai/check.py`, `DiffView`, C·U | PASS |
| 7-07 | A/B와 음량 맞추기 | `AIController.listen`, U | PASS(null 장치, 청취 안 함) |
| 7-08 | 부분 승인, 되돌리기, 오래된 제안, 재열기 | `ApplySuggestion`, C·U | PASS |
| 7-09 | 프로젝트 기억 편집 | `SetMemory`, C·U | PASS |
| 7-10 | 변경 내역 저장(TD-14) | `storage/edit_log.py`, C·U | PASS |
| 7-11 | 키 보관, 로그·파일에 남지 않음 | `ai/keys.py`, C·U | PARTIAL(Windows 자격 증명 관리자 미확인) |
| 7-12 | AI 없이 편집 | U | PASS |
| 7-13 | 변주 관계 기록, 비평, 참조 분석 연결, 이름 붙은 분기 | 요청 글만 | PARTIAL |
| 7-14 | 실제 공급자 호출(TD-07) | - | PENDING_APPROVAL |

## STEP 8

출처는 M8, A의 STEP 8 절, 지시서 4절이다. 상세는 `STEP_8_REPORT.md`.

| ID | 요구 | 상태 |
|---|---|---|
| 8-01 | 그룹·센드·리턴, 순환 차단, 솔로 | PASS |
| 8-02 | 지연 보정, 임펄스 시험, stem 정렬 | PASS |
| 8-03 | 이펙터 19종(다이내믹·앰프·페달·공간·변조) | PASS(수치 시험, 청취 안 함) |
| 8-04 | 바이패스, NaN/Inf, 병렬(원음 섞기) | PASS |
| 8-05 | sanitizer, 24개 렌더 비교, 콜백 할당 | PASS(test_mix·test_effects) |
| 8-06 | 이펙터·마스터·센드 자동화 | PASS |
| 8-07 | RMS·트루 피크·LUFS 미터, 감쇄량 | PASS |
| 8-08 | 믹서 화면: 버스 만들기, 출력·센드, 이펙터 랙, 기타·베이스 체인 프리셋 | PASS(Linux null 장치, 고해상도 배율 미확인) |
| 8-09 | 프리즈와 복귀 | PASS(반복 경계에 소리가 걸치면 원본으로 재생) |
| 8-10 | 마스터링: 프리셋 5종, 자동 게인, 경고, 음량 일치 A/B | PASS(수치 시험, 청취 안 함) |
| 8-11 | 캐비닛 응답 파일 고르기 | PASS |
| 8-12 | EBU 공식 시험 세트(TD-08) | BLOCKED |

## STEP 8~13

아직 시작하지 않았다. 앞 단계가 끝나면 아래를 이 표처럼 나눈다.

| 단계 | 명세 | 먼저 풀 부채 | 첫 작업 | 상태 |
|---|---|---|---|---|
| 8 믹싱 | M8, A STEP 8 | TD-08, 25 | 8-12 | PARTIAL |
| 9 OST 작업 공간 | M9 | TD-15 | 9개 항목 PASS(`STEP_9_REPORT.md`) | PASS |
| 10 게임 음악 | M9 | STEP 8 | 8개 가운데 7개 PASS. 게임 엔진 확인(10-08)은 NOT_RUN(`STEP_10_REPORT.md`) | PARTIAL |
| 11 악보 | M12 단계표, D4 | STEP 4 | 7개 가운데 6개 PASS, 11-07(다른 프로그램에서 읽기)은 PARTIAL(`STEP_11_REPORT.md`) | PARTIAL |
| 12 안정화 | M13, D4 | TD-01, 16, 19, 20, 24, 27, 29, 31 | 통합 경로 시험, Windows 패키지 | PARTIAL(9개 중 6개 PASS, `STEP_12_REPORT.md`) |
| 13 VST3 | M 254행 | 별도 승인 | 조사와 설계 문서부터 | PENDING_APPROVAL. 설계 문서도 아직 없음 |
