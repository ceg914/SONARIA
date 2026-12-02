# STEP 2 CI 실행 기록

GitHub Actions(저장소 `ceg914/SONARIA`, 브랜치 `claude/great-goodall-dmc1fl`). 산출물(zip)은 이 작업 환경에서 받을 수 없어, 작업 로그(`gh api .../jobs/{id}/logs`)에 출력한 결과(`tools/print_failed_results.py`, 결과 요약 단계)로 확인했다. CI 러너에는 오디오 장치와 VSCO 음원이 없다. Linux CI는 apt로 FluidR3·MuseScore 사운드폰트를 설치하고, Windows CI는 합성 사인 악기(`tools/make_test_instruments.py`)만 쓴다.

| 실행 | 커밋 | 워크플로 | 결론 | 내용 |
|---|---|---|---|---|
| 46777282547 | c911807 | Windows | 실패(작업 없음) | 워크플로 YAML 오류: 단계 이름 "STEP 2 pytest(장치 없음: null 장치, …)"의 콜론. 따옴표로 고침(d8a06e6) |
| 46777285338 | c911807 | Linux | 실패 | 구성·빌드·CTest 5/5 통과. STEP 1 38/39: **S1-09d 실패**(초점 순회 중 QTabBar 2개 놓침, 아래 1). STEP 0 회귀 17 통과·6 건너뜀(VSCO 없음)·T17-R1 실패(알려진 CI 실패, TD-19). STEP 2 54 통과·3 실패: S2-09a FAIL(로컬과 같음, 아래 3), S2-01 FAIL(S1-09d 때문), S2-06l(BLOCKED로 기록했는데 pytest가 실패로 끝남, 아래 4). **S2-02 PASS(T17-R2)**. S1-08 저장 p95 11.7·최대 17.5 ms, 열기 16.9/26.2 ms |
| 46777387194 | d8a06e6 | Windows | 실패 | CTest 5/5, STEP 0 일부 9개 통과(T17-R1 PASS, **T17-R2 PASS**), STEP 1 39개 통과(S1-08 저장 p95 12.2·최대 184.8 ms). STEP 2 50 통과·1 건너뜀·6 실패: S2-04a(아래 2), S2-05f(아래 5), S2-09a(합성 악기라 의미 없음, 아래 3), S2-09d(아래 6), S2-01(아래 7), S2-06l(아래 4). **S2-02 PASS** |

## 실패 원인과 조치

1. **S1-09d(Linux CI)**: STEP 2에서 넣은 "남은 도크 탭 줄 숨기기"가 창이 보인 뒤 30 ms 타이머로 돌았다. 시험이 창을 띄운 직후 초점 후보를 모을 때는 탭 줄이 보였다가, 초점을 돌리는 사이 숨겨졌다. 프로그램 결함. 창이 보이는 순간(showEvent)에 바로 정리하도록 고침. 로컬 3회 PASS.
2. **S2-04a(Windows)**: 같은 소스로 만든 두 모듈을 한 프로세스에서 불러오면 MSVC에서 pybind11 타입 등록이 겹친다(`type "Engine" is already registered`). 프로그램 결함. `py::module_local()`로 고침.
3. **S2-09a**: Linux CI는 로컬과 같은 값(FluidR3 트랙당 12.97 MB, SF3 12.23 MB)으로 FAIL. Windows CI는 합성 사인 SF2(0.1 MB)라 기준(샘플 크기의 10%)이 의미 없다. 판정은 로컬 기록(FAIL)을 따른다.
4. **S2-06l**: VSCO 음원이 없어 T21-R1이 건너뛰어지면 BLOCKED로 기록하지만 pytest는 실패로 끝났다. 시험 코드 결함. BLOCKED일 때 건너뜀으로 바꿈.
5. **S2-05f(Windows)**: 샘플레이트를 바꾸면 엔진을 새로 만들고 탐색·재생 명령을 넣은 뒤 장치를 시작한다. 명령은 첫 콜백에서 처리되는데, 그 전에 위치·재생 여부를 읽어 0·정지로 보였다(Windows는 첫 콜백이 늦음). 프로그램 결함. 장치를 연 뒤 첫 콜백까지(최대 0.5초) 기다리도록 고침.
6. **S2-09d(Windows)**: 시험이 합성 사인 SF2에 없는 프로그램 8을 올리려 했다. 시험 코드 결함. 실제 음원이 없으면 프로그램 0.
7. **S2-01(Windows)**: Windows CI는 STEP 1 때부터 음원이 필요 없는 STEP 0 시험 일부만 돌린다. S2-01이 나머지를 "결과 없음"으로 셌다. 계획의 S2-01 기준은 로컬과 Linux CI만 정한다. 시험 코드 결함. Windows CI에서 돌리지 않은 STEP 0 시험은 "이 환경에서 실행 안 함"으로 따로 기록.
