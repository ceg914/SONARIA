# SONARIA(소나리아)

판타지 게임 OST 제작용 오프라인 우선 DAW. 장기 요구 사항은 `MASTER_SPEC.md`(0.3.0)에 있다.

현재 상태: **STEP 2(네이티브 오디오 엔진) 구현 보고 완료, STEP 3 미착수.** 사용자 지시 없이 STEP 3으로 넘어가지 않는다. STEP 2 판정: FAIL 3건(S2-09a, S2-05i, S2-03 CI), Windows 실기기 BLOCKED. 자세한 내용은 `docs/STEP_2_REPORT.md`.

| 문서 | 내용 |
|---|---|
| `docs/STEP_2_REPORT.md` | STEP 2 구현·시험 결과, 사용자 결정 항목, 미검증 항목 |
| `docs/STEP_2_TEST_PLAN.md` | STEP 2 시험과 합격 기준(실행 전에 커밋) |
| `docs/AUDIO_ENGINE.md` | 네이티브 엔진 구조, 스레드, 마감 정책, 실시간 경로 규칙 |
| `docs/TRANSPORT_SCHEDULER.md` | 트랜스포트 명령, 음 소유 해제, 메트로놈·카운트인, ILC |
| `docs/AUDIO_DEVICE_SYSTEM.md` | 장치 선택·검증·감시·복구, Windows 실기기 시험 도구 |
| `docs/RENDERING_SYSTEM.md` | 내보내기 형식·범위·꼬리·stem, 안전한 쓰기 |
| `docs/MEMORY_ANALYSIS.md` | 샘플 공유, 유휴 트랙 해제, 이력·GC·GIL, 장시간 재생 |
| `docs/BENCHMARK_REPORT.md` | 성능 측정(STEP 0.5, STEP 2 10장) |
| `docs/STEP_1_REPORT.md` | STEP 1 구현·시험 결과, 미검증 항목 |
| `docs/STEP_1_TEST_PLAN.md` | STEP 1 시험과 합격 기준(실행 전에 커밋) |
| `docs/PROJECT_SCHEMA.md` | 프로젝트 파일 형식, 개체, 시간 모델, 저장·복구, 마이그레이션 |
| `docs/COMMAND_SYSTEM.md` | 편집 명령, 실행 취소, 공용 검증 계층 |
| `docs/THEME_SYSTEM.md` | 테마 토큰, 글꼴, 사용자 테마, 대비 검증 |
| `docs/TECHNICAL_DEBT.md` | 후속 단계 과제, T19-R2 설계 |
| `docs/ENGINE_S1_REPORT.md` | 엔진 종료 충돌(TD-71)의 원인, 수정, 시험 결과 |
| `docs/ARCHITECTURE_DECISIONS.md` | 아키텍처 결정 기록(STEP 0 ~ 2) |
| `docs/STEP_0_5_REPORT.md`, `docs/STEP_0_REPORT.md` | 이전 단계 보고서(기록 보존) |
| `prototypes/step0/README.md` | STEP 0/0.5 PoC 시험 절차(네이티브 소스는 STEP 2에서 `native/`로 옮김) |

## 실행

검증 환경: Python 3.13, Ubuntu 24.04(로컬·CI), Windows Server 2022(CI). Windows 실기기 화면은 아직 확인하지 않았다.

1) 의존성(고정 버전):

```bash
python -m pip install -r requirements/dev.txt
```

2) 글꼴(Pretendard·JetBrains Mono·Cinzel·Bravura, SIL OFL). 없으면 대체 글꼴로 실행된다:

```bash
python tools/fetch_fonts.py
```

3) 네이티브 엔진(재생·내보내기에 필요). 없어도 앱은 실행되고 재생·내보내기 동작만 이유와 함께 비활성이 된다. 루트 `CMakeLists.txt`로 빌드한다(`docs/AUDIO_ENGINE.md` 1장, Linux 한 번에: `tools/build_step0_linux.sh`). 빌드 경로가 `build/native`(Linux)·`build/win`(Windows)이 아니면 `SONARIA_BUILD`로 알려 준다. Windows는 vcpkg DLL 경로를 `SONARIA_DLL_DIRS`에 넣는다. MP3·OGG 내보내기에는 FFmpeg 실행 파일이 PATH에 있어야 한다.

```bash
cmake -S . -B build/native -DCMAKE_BUILD_TYPE=Release -DSONARIA_SFIZZ_SOURCE_DIR=<sfizz-1.2.3> -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
```

```bash
cmake --build build/native --parallel
```

4) 앱 설치(개발 모드)와 실행:

```bash
python -m pip install -e . --no-deps
```

```bash
python -m sonaria
```

```bash
python -m sonaria --dev
```

`--dev`는 사용자 데이터를 저장소의 `.sonaria-dev/`에 두고 자세한 로그를 콘솔에도 낸다. 일반 모드의 사용자 데이터는 Windows `%APPDATA%\SONARIA`, Linux `~/.local/share/sonaria`다.

## 시험

```bash
python -m pytest -q tests/step2 -m "not bench"
```

```bash
python -m pytest -q tests/step1
```

```bash
python -m pytest -q tests/step0
```

```bash
ctest --test-dir build/native --output-on-failure
```

화면 없이 돌릴 때는 `QT_QPA_PLATFORM=offscreen`을, 오디오 장치 없이 돌릴 때는 `SONARIA_AUDIO_DEVICE=null`(가상 장치)을 둔다. 결과 파일은 `artifacts/step1/results/`, `artifacts/step2/results/`(Git 제외)에 생긴다. `-m "not bench"`를 빼면 시간이 걸리는 성능 측정도 돈다. CI: `.github/workflows/sonaria-linux.yml`, `.github/workflows/sonaria-windows-msvc.yml`.

Windows 실기기 오디오 시험은 사용자 PC에서 `tools/windows/step2_device_test.py`로 한다(`docs/AUDIO_DEVICE_SYSTEM.md` 6장).
