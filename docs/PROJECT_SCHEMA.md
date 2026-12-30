# 프로젝트 스키마(v1)

- 단계: STEP 1(STEP 2에서 `Clip` 오디오 필드 추가)
- 코드: `src/sonaria/model/`(개체·문서·시간), `src/sonaria/storage/`(저장·복구·잠금·마이그레이션)
- 스키마 버전: 프로젝트 v1(`SCHEMA_VERSION = 1`), 설정 v1, 테마 v2

## 1. 프로젝트 폴더

프로젝트 하나는 폴더 하나다. 사용자가 여는 파일은 폴더 안의 `project.sonaria`(manifest)다. 확장자는 `.sonaria`로 정했다(MASTER_SPEC 14장의 미확정 항목).

```text
<프로젝트 이름>/
  project.sonaria            manifest(JSON): 현재 세대와 보관 세대 목록
  .sonaria.lock              잠금(경로·호스트·PID·세션)
  revisions/<세대 ID>/       파일 조각 11개 + meta.json
  autosave/<세대 ID>/        자동 저장본(최근 2개) + autosave/latest.json
  recovery/                  손상 세대 사본(원본은 지우지 않음)
  assets/                    원본 오디오 등(자산 표의 상대 경로 기준)
  analysis/ exports/ ai_history/ branches/   해당 STEP에서 사용
```

세대 ID는 `r000123-1a2b3c4d`(순번 6자리 + 임의 8자리)다. 자동 저장본은 `a000045-…`다. 순번은 manifest가 손상됐을 때 가장 새로운 세대를 찾는 데 쓴다.

### 1.1 manifest(`project.sonaria`)

| 필드 | 뜻 |
|---|---|
| `format` | 항상 `"sonaria-project"` |
| `schema_version` | 1. 프로그램보다 크면 열지 않는다(덮어쓰기 방지) |
| `app_version` | 저장한 프로그램 버전 |
| `project_id`, `name` | 프로젝트 ID, 이름 |
| `current_revision` | 현재 세대 |
| `revisions` | 보관 중인 세대(오래된 것부터). 설정 `revisions_keep`(기본 10)개 |
| `updated_at` | 저장 시각(유닉스 초) |
| `last_saved_path` | 저장한 폴더 경로. 지금 경로와 다르면 "복사 또는 이동된 프로젝트"로 알린다 |

### 1.2 세대 메타(`revisions/<세대>/meta.json`)

`revision`, `sequence`, `parent`(직전 세대), `schema_version`, `app_version`, `saved_at`, `message`, `files`(조각 이름 → SHA-256).

## 2. 파일 조각

한 세대는 아래 11개 JSON 파일이다. 모든 조각은 `{"part": 이름, "schema_version": 1, …}` 머리말을 가진다. 원본 작곡(`composition`)과 연주 표현(`performance`)은 다른 파일이다.

| 조각 | 내용 |
|---|---|
| `info` | 프로젝트 정보 |
| `timing` | PPQ, 샘플레이트, 템포·박자·조성 맵 |
| `arrangement` | 트랙 순서, 트랙, 클립, 마커, 반복 구간 |
| `composition` | 음표(원본 작곡) |
| `performance` | 음표별 연주 표현 |
| `instruments` | 악기 정의와 발음 지연 보정 설정 |
| `automation` | 자동화 레인 |
| `mix` | 트랙별 채널(음량·팬·mute·solo·송신) |
| `master` | 마스터 음량, 음압 목표, 내보내기 설정 |
| `assets` | 자산(상대 경로·크기·SHA-256) |
| `extensions` | 분기·분석·게임 메타데이터(확장 규격) |

직렬화 규칙(같은 데이터는 항상 같은 바이트):

- 작은 조각은 키 정렬, 들여쓰기 1칸 JSON.
- `composition`·`performance`는 목록을 ID 순으로 정렬하고, **한 줄에 음표 1,000개** 덩어리로 쓴다. 읽을 때 덩어리 단위로 검증해 백그라운드 열기 중에도 GUI가 멈추지 않게 한다(S1-08). 다른 형식(손으로 고친 파일 등)도 통째로 읽을 수 있다.
- NaN·Inf는 쓰지도 받지도 않는다.

### 2.1 개체

모든 개체는 불변(frozen)이고 알 수 없는 필드를 받지 않는다(`extra="forbid"`).

**ID**: 영문·숫자로 시작, `A-Za-z0-9_-.:` 1~64자. 경로 문자(`/`, `\`, `..`)는 쓸 수 없다. 새 ID는 UUID4다.

| 개체 | 필드(범위) |
|---|---|
| `Note` | `id`, `clip_id`, `pitch`(0~127), `start_tick`(≥0, **클립 시작 기준**), `length_tick`(>0), `velocity`(1~127), `tuning_cents`(−100~100), `protected` |
| `NoteExpression` | `note_id`, `timing_offset_ms`(−500~500), `length_scale`(0 초과~4), `velocity`(1~127 또는 없음), `articulation`(≤64자), `humanize_seed`(0~2³¹−1) |
| `Track` | `id`, `name`(1~128자), `kind`(instrument·audio·group·return·master), `category`(건반·현악 등 10종, 테마 트랙 색과 같은 이름), `color`(#RRGGBB 또는 없음=분류 색), `instrument_id`, `protected` |
| `Clip` | `id`, `track_id`, `name`, `start_tick`(≥0), `length_tick`(>0), `asset_id`(오디오 클립의 원본 자산 또는 없음), `source_offset_s`(원본 안 시작 위치 0~86,400초), `gain_db`(−96~24) — 뒤의 세 필드는 STEP 2에서 추가 |
| `Marker` | `id`, `tick`, `name` |
| `LoopRange` | `start_tick`, `end_tick`(> start) |
| `Instrument` | `id`, `name`, `engine`(fluidsynth·sfizz·liquidsfz·wav·testpulse), `source_kind`(file·library), `source`, `bank`, `program`, `version`, `sha256`, `latency` |
| `LatencySettings` | `enabled`, `metric`(t10 기본·t01·attack50·manual·off), `manual_offset_ms`(0~250), `profile_ref`(측정 표 위치), `per_articulation`(연주법 → 표 위치) |
| `AutomationLane` | `id`, `track_id`, `parameter`(gain_db·pan), `interpolation`(step·linear), `points`(tick 오름차순, 중복 없음) |
| `EffectInstance` | `instance_id`, `type_id`, `enabled`, `params`(이름→값 dict) — STEP 2 ADDENDUM에서 추가 |
| `ChannelStrip` | `track_id`, `gain_db`(−96~12), `pan`(−1~1), `mute`, `solo`, `sends`(리턴 트랙으로만), `insert_effects`(`EffectInstance` 튜플, 최대 8개) — 마지막 필드는 STEP 2 ADDENDUM에서 추가 |
| `Master` | `gain_db`(−24~12), `loudness_target_lufs`(−30~−5 또는 없음), `export_quality`(**standard**·high), `export_sample_rate`(44100·48000), `export_bit_depth`(16·24·32), `insert_effects`(`EffectInstance` 튜플, 최대 8개) — 마지막 필드는 STEP 2 ADDENDUM에서 추가 |
| `Timing` | `ppq`(960 고정), `sample_rate`(44100·48000), `tempo`, `meter`, `key` |
| `Asset` | `id`, `path`(프로젝트 기준 상대 경로), `kind`, `sha256`, `size` |
| `ProjectInfo` | `id`, `name`, `description`, `created_at`, `copied_from`(사본이면 원본 프로젝트 ID) |

STEP 2에서 `Clip`에 오디오 클립 필드 세 개를 더했다. 스키마 버전은 그대로 v1이다.

- 세 필드가 기본값(`asset_id` 없음, 0초, 0 dB)이면 파일에 쓰지 않는다. 음표 클립만 있는 프로젝트는 STEP 1과 바이트 단위로 같은 `arrangement`를 쓴다.
- STEP 1 프로젝트는 그대로 열린다(필드가 없으면 기본값).
- STEP 1 프로그램은 이 필드가 든 파일을 `extra="forbid"` 때문에 열지 못한다. 오디오 클립을 쓴 프로젝트만 해당한다.
- 검증: `asset_id`는 있는 자산을 가리켜야 하고(`error.model.ref_missing`), 오디오 클립은 `kind=audio` 트랙에만 둔다(`error.model.audio_clip_track`).
- 재생: 원본 파일을 서비스 제어 스레드에서 디코드해 엔진에 올린다. 샘플레이트가 엔진과 다르면 FFmpeg로 바꾸고, FFmpeg가 없으면 그 클립은 한국어 문제 알림과 함께 빠진다. 3채널 이상은 앞 두 채널만 쓴다. 클립 길이를 넘는 원본은 자르고, 반복 경계에서도 샘플 단위로 맞는다(S2-07d). 오디오 클립을 만드는 편집 UI는 STEP 4 범위다.

STEP 2 ADDENDUM에서 `ChannelStrip`·`Master`에 `insert_effects`를 더했다(자세한 동작은 [EFFECT_CHAIN_ARCHITECTURE.md](EFFECT_CHAIN_ARCHITECTURE.md)).

- 비어 있으면(기본값, 빈 튜플) 파일에 쓰지 않는다. 체인을 쓰지 않는 프로젝트는 이 ADDENDUM 이전 형식과 바이트 단위로 같다(S2A-08).
- ADDENDUM 이전 프로젝트는 그대로 열린다(필드가 없으면 빈 튜플).
- 모르는(미래 버전의) `type_id`는 검증에서 거부하지 않고 그대로 보존한다. 엔진은 조용히 바이패스한다(12.2).
- 검증: 같은 체인 안에서 `instance_id` 중복은 거부한다(`error.model.effect_duplicate_instance`, 두 슬롯이 같은 처리기를 가리켜 게인이 제곱되는 등 잘못된 결과를 막기 위해). 알려진 `type_id`의 파라미터 범위는 검사하고(`error.model.effect_param_range`), 모르는 타입은 범위를 모르니 검사하지 않는다.

ID 규칙:

- 삭제한 개체의 ID는 다시 쓰지 않는다. 실행 취소로 되살리면 같은 ID가 돌아온다.
- 복제한 개체는 새 ID를 받는다(STEP 4 복제 명령에서 적용).
- 프로젝트 사본(다른 이름으로 저장)은 **프로젝트 ID만 새로** 받고, 내부 개체 ID는 유지한다. 원본 프로젝트 ID는 `copied_from`에 남는다.

### 2.2 확장 규격(기능은 해당 STEP에서)

| 개체 | 필드 | 쓰는 단계 |
|---|---|---|
| `Branch` | `id`, `name`, `parent_revision`, `base_revision`, `created_at`, `origin`(user·ai), `description` | STEP 7(AI 편곡 분기). 분기가 참조하는 세대는 오래된 세대 정리에서 지우지 않는다 |
| `AnalysisItem` | `id`, `asset_id`, `kind`(melody·tempo·key·chords·reference·other), `created_at`, `params`, `result_path` | STEP 6 |
| `GameMetadata` | `cue_name`, `usage`(bgm·ambience·stinger·jingle·other), `intro_end_tick`, `loop_start_tick`, `loop_end_tick`, `layers`, `tags` | STEP 10 |
| `Workspace` | `id`, `name`, `projects`(프로젝트 ID·상대 경로·이름), `motifs`, `presets` | STEP 9. STEP 1은 모델만 정의 |

## 3. 시간 모델

| 항목 | 규칙 |
|---|---|
| 기본 단위 | 정수 tick, 960 PPQ |
| 템포 맵 | 계단식. 첫 지점 tick 0, tick 엄격히 증가, 20~400 BPM. 선형 템포 변화는 STEP 4 이후 |
| 박자 맵 | 첫 지점 tick 0. 바뀌는 지점은 앞 박자의 마디 경계여야 함. 분모 1·2·4·8·16·32, 분자 1~32 |
| 조성 맵 | 첫 지점 tick 0, tick 증가. 으뜸음 17종(C, C#, Db …), 선법 8종 |
| tick → 샘플 | 네이티브 엔진과 같은 배정밀도 연산 순서: 구간 시작 샘플(누적) + (tick − 구간 tick) × (60 × SR) / (BPM × PPQ), 그 뒤 floor(x + 0.5) |
| 샘플 → tick | `tick_to_sample(t) ≤ sample`인 가장 큰 t. 반올림 때문에 단순 내림으로는 왕복이 어긋날 수 있어 주변을 확인한다 |
| 마디:박:tick | 마디·박은 1부터, tick은 박 안의 0부터. 표시용이며 저장 기준은 tick |

검증 결과(S1-03): 무작위 템포 맵 200개 × 2개 샘플레이트, 404,147개 지점에서 네이티브 엔진과 불일치 0, 유리수 정확값과의 차이 최대 0.5샘플, 왕복 실패 0.

## 4. 교차 검증

`ProjectDocument.from_parts`가 읽을 때마다 모두 확인한다. 하나라도 걸리면 그 세대를 쓰지 않는다.

- 조각 누락, 머리말(`part`·`schema_version`) 불일치, 형식 오류
- ID 중복(같은 종류 안, 음표·클립·트랙 사이)
- 참조: 음표 → 클립, 클립 → 트랙, 트랙 → 악기, 표현 → 음표, 믹스·자동화 → 트랙, 송신 → 리턴 트랙
- 음표 시작이 클립 길이 안(끝은 넘어도 됨)
- 표현 적용 결과: 실제 시작 샘플 ≥ 0, 실제 길이 ≥ 1 tick
- 트랙 순서 목록 = 트랙 집합
- 시간 맵 규칙(3장), 반복 구간(끝 > 시작), 자동화 지점 순서·범위

## 5. 저장·복구

### 5.1 저장 순서

1. `revisions/.tmp-<세대>/`에 조각 11개와 `meta.json`을 쓰고 각각 fsync
2. 임시 디렉터리를 `revisions/<세대>`로 이름 변경, 상위 디렉터리 fsync
3. manifest 임시 파일을 쓰고 fsync → `os.replace`로 교체
4. 보관 수를 넘는 오래된 세대 삭제(분기가 참조하는 세대는 남김)

어느 단계에서 멈춰도 manifest는 직전 유효 세대를 가리킨다. 실패 주입 6지점 시험(S1-06b)과 무작위 강제 종료 30회(S1-06e)에서 모두 저장했던 상태 중 하나로 열렸다.

Windows는 디렉터리 fsync를 지원하지 않는다. 파일 단위 fsync와 `os.replace`(MoveFileEx)에 의존하며, 실제 Windows 파일 시스템에서의 강제 종료 시험은 아직 하지 않았다(TECHNICAL_DEBT).

### 5.2 열기와 복구

1. 남은 임시 파일 정리(유효 세대는 건드리지 않음)
2. manifest를 읽고 현재 세대부터 거꾸로 시도. 각 조각의 SHA-256과 교차 검증을 통과한 첫 세대를 연다
3. 실패한 세대는 `recovery/corrupt-<세대>-<시각>/`에 사본을 남긴다(원본 삭제 없음)
4. manifest가 손상되면 세대 디렉터리를 순번 순으로 훑는다
5. 복구한 세대로 열렸으면 "저장 안 됨" 상태로 두어 다시 저장하면 manifest가 바로잡히게 한다

### 5.3 자동 저장

- 편집 변경이 있고 마지막 자동 저장 뒤 문서가 바뀌었을 때, 설정 간격(기본 60초)마다 `autosave/`에 쓴다. 본 세대와 manifest는 건드리지 않는다.
- 정상 저장에 성공하면 자동 저장본을 지운다.
- 열 때 자동 저장본이 마지막 저장보다 새로우면 복구를 묻는다. 복구하면 "저장 안 됨" 상태가 된다.

### 5.4 잠금

| 상황 | 처리 |
|---|---|
| 잠금 없음 | 배타 생성(`O_EXCL`) |
| 같은 경로, 같은 컴퓨터, 살아 있는 PID | 거부(중복 실행) |
| 같은 경로, 같은 컴퓨터, 죽은 PID | 인수. 비정상 종료 흔적으로 보고 자동 저장 복구를 확인 |
| 같은 경로, 다른 컴퓨터 | 거부. 사용자가 확인하면 강제로 인수 |
| 잠금에 적힌 경로가 지금과 다름 | 복사·이동된 프로젝트. 잠금을 무시하고 새로 잡음 |

PID 확인은 Linux에서 `kill(pid, 0)`, Windows에서 `OpenProcess` + `GetExitCodeProcess`(STILL_ACTIVE)다. Windows 경로는 CI에서만 실행했다.

### 5.5 다른 이름으로 저장(사본)

새 프로젝트 ID와 `copied_from`, 내부 개체 ID 유지, 세대 하나로 시작, `assets/`는 복사, 잠금·자동 저장·복구본·옛 세대는 복사하지 않는다. 원본 폴더는 바뀌지 않는다(S1-06h).

### 5.6 누락 리소스

악기 파일(`source_kind=file`)과 자산(경로·크기·SHA-256)을 확인해 없음·내용 바뀜·크기 다름·프로젝트 밖 경로를 보고한다(S1-06j). 다시 연결하는 기능은 STEP 3이다.

## 6. 마이그레이션

| 원본 | 처리 |
|---|---|
| v0: STEP 0 저장 PoC(`project.json` + `revisions/…/composition.json` 등) | 메모리에서 v1로 변환. 트랙마다 클립 하나를 만들고 음표를 옮긴다. `duration_scale` → `length_scale`, 트랙 음량·팬 → 믹스, 악기 참조 → 라이브러리 악기. AI 제안 기록은 옮기지 않고 원본 파일에 그대로 둔다(보고에 표시) |
| v1보다 새 스키마 | 열지 않는다(`error.storage.schema_too_new`) |

변환은 원본 파일을 바꾸지 않는다. 사용자가 저장하면 같은 폴더에 v1 manifest(`project.sonaria`)와 새 세대가 생기고, 옛 `project.json`은 남는다(S1-06i).

## STEP 9·10에서 더한 필드

- `extensions.links`: 작업 공간의 공유본을 가리키는 연결. 비어 있으면 쓰지 않는다.
- `extensions.game`: `segments`, `transitions`는 비어 있으면 쓰지 않는다. `layers`는 이름과 트랙 목록이다.
- 작업 공간 파일은 `workspace.json` 형식 2다. 형식 1은 열 때 옮기고 `workspace.v1.json`으로 남긴다.

- `extensions.notation`(STEP 11): 못갖춘마디 여부와 트랙별 이조·음자리표. 기본값이면 쓰지 않는다.
