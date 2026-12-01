# SONARIA(소나리아)

판타지 게임 OST 제작용 오프라인 우선 DAW. 장기 요구 사항은 `MASTER_SPEC.md`(0.3.0)에 있다.

현재 상태: **STEP 1(기반) 구현 보고 완료, STEP 2 미착수.** 사용자 지시 없이 STEP 2로 넘어가지 않는다.

| 문서 | 내용 |
|---|---|
| `docs/STEP_1_REPORT.md` | STEP 1 구현·시험 결과, 미검증 항목 |
| `docs/STEP_1_TEST_PLAN.md` | STEP 1 시험과 합격 기준(실행 전에 커밋) |
| `docs/PROJECT_SCHEMA.md` | 프로젝트 파일 형식, 개체, 시간 모델, 저장·복구, 마이그레이션 |
| `docs/COMMAND_SYSTEM.md` | 편집 명령, 실행 취소, 공용 검증 계층 |
| `docs/THEME_SYSTEM.md` | 테마 토큰, 글꼴, 사용자 테마, 대비 검증 |
| `docs/TECHNICAL_DEBT.md` | 후속 단계 과제, T19-R2 설계 |
| `docs/ARCHITECTURE_DECISIONS.md` | 아키텍처 결정 기록(STEP 0 ~ 1) |
| `docs/STEP_0_5_REPORT.md`, `docs/STEP_0_REPORT.md` | 이전 단계 보고서(기록 보존) |
| `prototypes/step0/README.md` | 네이티브 엔진 PoC 빌드·시험 절차 |

## 실행

검증 환경: Python 3.13, Ubuntu 24.04(로컬·CI), Windows Server 2022(CI). Windows 실기기 화면은 아직 확인하지 않았다.

1) 의존성(고정 버전):

```bash
python -m pip install -r requirements/dev.txt
```

2) 글꼴(Pretendard·JetBrains Mono·Cinzel, SIL OFL). 없으면 대체 글꼴로 실행된다:

```bash
python tools/fetch_fonts.py
```

3) 네이티브 엔진(선택). 없어도 앱은 실행되고 엔진이 필요한 동작만 비활성이 된다. 빌드 절차는 `prototypes/step0/README.md`. 빌드 경로가 `build/step0`(Linux)·`build/win`(Windows)이 아니면 `SONARIA_BUILD`로 알려 준다. Windows는 vcpkg DLL 경로를 `SONARIA_DLL_DIRS`에 넣는다.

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
python -m pytest -q tests/step1
```

```bash
python -m pytest -q tests/step0
```

```bash
ctest --test-dir build/step0 --output-on-failure
```

화면 없이 돌릴 때는 `QT_QPA_PLATFORM=offscreen`을 둔다. 결과 파일은 `artifacts/step1/results/*.json`(Git 제외)에 생긴다. CI: `.github/workflows/sonaria-linux.yml`, `.github/workflows/sonaria-windows-msvc.yml`.

`prototypes/step0/`의 코드는 검증용 PoC 엔진이며 STEP 2에서 제품 구조로 옮긴다.
