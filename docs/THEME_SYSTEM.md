# 테마 시스템

- 단계: STEP 1
- 코드: `src/sonaria/themes/tokens.py`(토큰·검증·대비), `themes/manager.py`(기본·사용자 테마), `ui/theme_apply.py`(글꼴·QSS·그리기 색), `ui/dialogs/editors.py`(테마 편집기)
- 리소스: `resources/themes/*.json`(기본 3종, schema_version 2), `resources/fonts/fonts.lock.json`

## 1. 기본 테마

기본 테마는 Eclipse Cathedral이고, Lunar Cathedral과 Obsidian Crown이 추가 테마다. 색은 MASTER_SPEC 10장 표 그대로이며 STEP 0.5에서 확정한 상호작용 토큰 4개를 포함한다. 기본 테마는 읽기 전용이다(편집하려면 복제).

| 토큰 | 쓰는 곳 |
|---|---|
| `background` | 창·입력 칸 바탕 |
| `panel` | 패널·도크·메뉴·타임라인·피아노 롤 바탕 |
| `border_selection` | **장식용 경계만**(패널 테두리, 눈금선). 선택·포커스 표시에 쓰지 않음 |
| `accent_primary` / `accent_secondary` | 강조, 진행 막대, 보조 글자 |
| `text_primary` | 본문 |
| `success` `warning` `error` `info` `ai_suggestion` | 상태 색. 색만으로 구분하지 않고 문구를 함께 씀(예: "개발 예정(STEP 2)") |
| `selection_bg` / `selection_border` | 선택 항목 바탕·테두리(목록, 메뉴, 선택한 음표·클립) |
| `focus_ring` | 키보드 포커스 표시(버튼·입력 칸 2px 테두리, 타임라인·피아노 롤 2px 테두리) |
| `interactive_border` | 버튼·입력 칸 등 상호작용 컨트롤의 평소 테두리 |
| `track_colors.*` | 트랙 분류 10종의 초기 색(트랙 `category`와 같은 이름) |

## 2. 글꼴

| 용도 | 글꼴 | 대체 |
|---|---|---|
| UI(한글 포함) | Pretendard 1.3.9(Regular·SemiBold·Bold) | Noto Sans CJK KR → Malgun Gothic → 시스템 |
| 수치(위치·템포·인스펙터 값) | JetBrains Mono(라틴) | Consolas → DejaVu Sans Mono |
| 영문 장식 제목(시작 화면 "SONARIA") | Cinzel(라틴) | UI 글꼴 |

글꼴 파일은 저장소에 넣지 않는다. `tools/fetch_fonts.py`가 npm 레지스트리에서 고정 버전을 받아 압축 파일과 꺼낸 파일의 SHA-256을 모두 확인하고, lock 파일에 적힌 경로만 꺼낸다. 세 글꼴 모두 SIL OFL 1.1이며 라이선스 파일을 함께 둔다. 글꼴이 없으면 대체 글꼴로 실행하고 진단 정보와 로그에 남긴다.

## 3. 적용

- `apply_theme`가 앱 전체 스타일시트(QSS)를 바꾸고, 사용자 그리기 위젯(타임라인·피아노 롤)에 색 묶음(`Palette`)을 넘긴다. 재시작하지 않는다.
- 크기: 기본 13px, 제목 18px, 모서리 3~4px. 발광·그림자·그라데이션은 쓰지 않는다.
- 비활성 컨트롤은 테두리를 점선으로 그려 색 외의 단서를 둔다.

## 4. 사용자 테마

| 기능 | 동작 |
|---|---|
| 만들기 | 지금 고른 테마를 복제(ID `user-n`). 기준 테마(`base_id`)를 기록 |
| 편집 | 토큰마다 색 견본(색 고르기)과 #RRGGBB 입력 칸. 바꿀 때마다 저장하고 대비를 다시 검사 |
| 저장 위치 | 사용자 데이터 디렉터리 `themes/<ID>.json`(원자적 저장) |
| 가져오기 | 256 KB 초과·JSON 오류는 거부. 잘못된 색·누락 토큰은 기준 테마 값으로 대체하고 경고. 알 수 없는 토큰은 무시하고 경고. ID가 형식에 맞지 않거나(경로 문자 등) 기본 테마 ID면 `user_theme`로 바꿈. 같은 ID가 있으면 번호를 붙여 덮어쓰지 않음 |
| 내보내기 | ID·이름·기준 테마·색 토큰만 쓴 JSON |
| 삭제 | 사용자 테마만. 확인을 받음 |

## 5. 대비 검증

필수 대비(STEP 0.5 확정, WCAG 2.x 상대 휘도):

| 전경 | 배경 | 목표 |
|---|---|---|
| 본문 | 바탕, 패널, 선택 바탕 | 4.5:1 |
| 선택 테두리 | 패널, 바탕, 선택 바탕 | 3:1 |
| 포커스 링 | 패널, 바탕, 선택 바탕 | 3:1 |
| 상호작용 경계 | 패널, 바탕 | 3:1 |

사용자 테마가 목표에 못 미치면 **색을 바꾸지 않고** 편집기 "검사 결과"에 경고를 보여 준다.

## 6. 시험 결과(Linux offscreen)

| ID | 내용 | 결과 |
|---|---|---|
| S1-09a | 기본 3종 필수 대비 | PASS(미달 0) |
| S1-09b | 테마 전환 뒤 패널·버튼 테두리·포커스 링 픽셀 = 새 토큰(채널당 ±2), 50회 전환 뒤 최상위 위젯 수 불변 | PASS |
| S1-09c | 만들기·편집·저장·다시 읽기, 내보내기·가져오기 왕복, 잘못된 파일 6종 | PASS |
| S1-09d | Tab으로 메인 창 활성 컨트롤 모두 도달, 각 컨트롤에 포커스 링 색 픽셀 | PASS |

S1-09b는 첫 실행에서 FAIL이었다. "초점 없는 버튼"으로 고른 버튼이 실제로는 초점을 가지고 있어 포커스 링 색이 찍혔다(프로그램은 맞게 동작). 초점을 다른 컨트롤로 옮긴 뒤 표본을 뜨도록 시험만 고쳤다.

## 7. 실행 화면

`docs/step1_evidence/ui/`: 기본 테마 3종 메인 창(예제 프로젝트, 플루트 클립과 음표 하나 선택)과 시작 화면. offscreen 플랫폼에서 Qt가 실제로 그린 화면을 `QWidget.grab()`으로 저장했다. 운영체제 창 테두리는 들어 있지 않고, Windows 실기기 화면은 아니다.

```bash
python -m sonaria --screenshots docs/step1_evidence/ui
```
