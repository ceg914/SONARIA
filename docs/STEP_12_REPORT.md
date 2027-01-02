# STEP 12 안정화와 Windows 패키지 보고서

2026-12-30. 안정판이 아니다. 실제 오디오 장치, 청취, 사람이 쓰는 Windows PC에서의 설치를 확인하지 않았다.

| ID | 항목 | 증거 | 상태 |
|---|---|---|---|
| 12-01 | 한 프로젝트로 악기 등록 → 편집 → 표현·자동화 → 믹싱 → 프리즈와 해제 → OST 재열기 → 루프·스템·MusicXML | `test_one_project_from_instrument_to_export` | PASS |
| 12-02 | 모의 AI 제안의 승인·취소·복구를 따로 확인 | `tests/step7/test_s7_ui.py`의 `test_ask_review_partial_apply_undo_reopen` | PASS(모의 서버) |
| 12-03 | 32트랙, 동시 발음 256 이상, 10분 | `docs/step12_evidence/load_32tracks_null.json` | FAIL(가상 장치에서 늦은 콜백 4번. 목표 0) |
| 12-04 | 실제 장치 10분, 별도 장시간 시험 | 없음(TD-01) | NOT_RUN |
| 12-05 | 음표 10만 개 편집, 되돌리기 1,000회 | S1-07 벤치마크, `test_s1_05b_random_1000_undo_redo` | PASS(Linux) |
| 12-06 | 저장 중단, 손상 프로젝트, 장치 분리, 누락 음원, 네트워크 단절 | STEP 1, 2, 3, 7의 시험을 이번 전체 회귀에서 다시 실행 | PASS(장치 분리는 가상 장치) |
| 12-07 | 바쁠 때 앱 종료, 트랙 사이의 오염 | `test_closing_a_busy_app_loses_nothing` 3개 시점, `test_tracks_do_not_leak_into_each_other` | PASS |
| 12-08 | Windows x64 패키지: Qt 플러그인, DLL, 라이선스 고지 | `packaging/build.py`의 검사 | PASS(GitHub Windows 러너, `0629fe8`. 빠진 DLL 0개, 고지 없는 구성 요소 0개. vcpkg DLL 10개를 꾸러미와 대조) |
| 12-09 | 설치 → 실행 → 저장·복원·내보내기 → 제거 | `tools/windows/verify_package.ps1`, GitHub Windows 러너 | PARTIAL(GitHub Windows 러너에서 `0629fe8`의 모든 단계 통과. 자체 점검에 SF2, SF3, SFZ 포함. 한글 경로에 설치했다. 깨끗한 Windows에서는 하지 않음) |

## 부하 시험

버퍼 256, 처리 스레드 4, 가상 장치, 4코어 VM. FluidR3와 MuseScore 음원을 썼다. 예산은 콜백마다 5,333 µs다.

| 조건 | 동시 발음 | 콜백 | 늦음 | 마감 초과 | P50 | P95 | P99 | 최대 | CPU | 메모리 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 다른 작업 없음 | 496~784 | 112,498 | 4 | 1 | 612 µs | 796 | 953 | 7,159 | 0.37코어 | 336 → 337 MB |
| 패키지를 만들면서 | 496~784 | 112,493 | 21 | 10 | 646 µs | 847 | 1,022 | 15,299 | 0.38코어 | 335 → 336 MB |

P99는 예산의 18%다. 늦은 4번은 이 VM에서 실시간 스레드도 가끔 1~2 ms 늦게 깨는 현상(TD-20)과 비슷하지만 하나씩 원인을 확인하지는 않았다.

## 고친 것

- TD-93: 곡 맨 앞 512샘플이 0 dB에서 믹서 값으로 옮겨 가던 것. 렌더 8개를 이전 엔진과 대조해 첫 블록만 달라진 것을 확인했다. 24개 렌더 해시 가운데 18개가 바뀌어 기준을 `docs/step12_evidence/render_hash_24.json`으로 다시 떴다.
- TD-96: 큰 트랙의 악보를 작업 스레드에서 계산하고 보이는 줄만 배치한다. 화면이 멈추는 시간이 1만 음에서 360 → 34 ms, 10만 음에서 3.7 → 0.35초다.
- TD-97: AI 창이 편집마다 음 10만 개를 끝까지 세던 것. 200 ms대 → 18~25 ms(다른 시험과 함께 돌릴 때).
- 묶은 실행 파일이 한글 결과를 파이프로 낼 때 멈추던 것.

## 패키지

- 만들기: `python packaging/build.py --native build/win --dlls <vcpkg>/installed/x64-windows --sfizz <소스>`, 이어서 `ISCC /DAppVersion=0.1.0 packaging\sonaria.iss`. 결과는 `build/package/`에 생긴다.
- 폴더형이다. LGPL DLL을 바꿔 끼울 수 있다. 관리자 권한 없이 사용자별로 설치하고, 제거해도 프로젝트와 설정은 남긴다. Windows 10 1703 이상이 필요하다.
- 음원은 넣지 않았다. 서명하지 않아 Windows가 경고할 수 있다.
- 저장소가 비공개일 때만 CI가 설치 파일을 14일 동안 올린다. 2027-01-02에는 공개 상태여서 올리지 않았고, 지금 받을 수 있는 패키지 파일은 없다. PC 시험 순서는 `docs/WINDOWS_TEST_GUIDE.md`에 있다.
- 체크섬(CI에서 만들 때마다 달라진다): `0629fe8`의 설치 파일 SHA-256 `51e4353d8fd178c2feddb0dd98f145d20304d58ee0ecb6ba61633827aa033d10`
- `cd17d08`까지의 패키지는 FluidSynth에 `sndfile` 기능이 없어 SF3를 열지 못했다.

## 남은 것

- GitHub 러너에는 개발 도구가 깔려 있다. PATH를 줄이고 DLL을 정적으로 검사했지만 깨끗한 Windows는 아니다.
- Windows에서 S2-09a, S2-09d, S2A-01, S2A-13이 실패한다. 모두 이전부터 있던 실패다.
- STEP 12에 속한 부채 가운데 TD-16, 19, 20, 23, 24, 27, 29, 31, 90, 91, 95는 손대지 않았다.
