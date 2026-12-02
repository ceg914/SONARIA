# 인서트 이펙터 체인

- 단계: STEP 2 ADDENDUM(2026-12-02)
- 관련: [AUDIO_ENGINE.md](AUDIO_ENGINE.md), [INSTRUMENT_EXTENSION_ARCHITECTURE.md](INSTRUMENT_EXTENSION_ARCHITECTURE.md), [PROJECT_SCHEMA.md](PROJECT_SCHEMA.md), [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md) AD-36~AD-40

## 1. 위치

| 경로 | 내용 |
|---|---|
| `native/engine/effects.hpp/cpp` | `EffectProcessor`·`EffectChain`·레지스트리·`buildEffectChain`, Gain·Soft Clip(C++20 전용, sfizz C++17 경계와 무관) |
| `native/engine/dsp_util.hpp` | `dbToLin`/`linToDb`. 엔진의 트랙·마스터 게인과 이펙터가 **같은 심볼**을 쓴다 |
| `native/bindings/module.cpp` | 체인·파라미터·바이패스 get/set(트랙·마스터), `known_effect_types`·`effect_capabilities`·`effect_param_decls` |
| `src/sonaria/model/effects_registry.py` | 파이썬 레지스트리(네이티브 모듈 없이도 동작). C++과 타입 ID·파라미터 이름·범위·기본값이 같아야 한다(S2A-07 파리티) |
| `src/sonaria/audio/effects.py` | `model.effects_registry`를 다시 내보내기만 함(오디오 계층이 model을 보되, model은 audio를 모르는 방향을 지키려고) |
| `src/sonaria/model/entities.py` | `EffectInstance`, `ChannelStrip`/`Master.insert_effects` |
| `src/sonaria/commands/edits.py` | `AddEffect`/`RemoveEffect`/`ReorderEffect`/`SetEffectParam`/`SetEffectEnabled` |
| `src/sonaria/audio/service.py` | `AudioEngineService._apply_mix`/`_sync_effect_chain` |
| `src/sonaria/audio/render.py` | `build_render_engine`이 렌더 엔진에도 체인을 민다 |
| `src/sonaria/ui/dialogs/effects.py` | 진단 대화상자(도구 메뉴 "이펙터 체인(검증용)") |

## 2. DSP 모듈

| 모듈 | 파라미터 | 전달 함수 |
|---|---|---|
| Gain/Trim(`builtin.gain`) | `gain_db`(−24~+24, 기본 0) | 선형 이득 = `dbToLin(gain_db)`. 0 dB는 정확히 1.0f |
| Soft Clip(`builtin.soft_clip`) | `drive_db`(0~+24, 기본 0) | `u = x·dbToLin(drive_db)`; `\|u\|≤1`이면 `y=1.5u−0.5u³`, 아니면 `y=sign(u)`. 다항식만 쓴다(tanh 등 초월함수는 Linux/Windows libm ULP 차이가 나서 금지) |

둘 다 `latencySamples=0`, `rtSafe`·`deterministic` true. Soft Clip은 제품 품질의 이펙터가 아니라 체인 구조(추가·제거·순서바꿈·바이패스)를 검증하는 용도다(UI 라벨 "구조 검증용").

스무딩: 파라미터가 바뀌면 그 블록 동안 현재값→목표값으로 선형 램프하고 블록 끝에 목표값으로 스냅한다(트랙 게인·팬 램프와 같은 방식). **생성 뒤 그 인스턴스가 맞는 첫 처리는 램프하지 않고 그 시점 목표값으로 바로 스냅한다**(`primed_` 플래그, AD-38) — 그렇지 않으면 "재생 전 조용한 콜백이 먼저 있었는가"에 따라 오프라인 렌더와 실시간 캡처의 첫 블록이 달라진다(S2A-11, 실측으로 확인).

## 3. 체인·인스턴스 수명

- 트랙·마스터 각각 최대 8개(`kMaxChainEffects`). 같은 타입 중복 허용.
- 구조 변경(추가·삭제·순서바꿈)은 제어 스레드에서 새 `EffectChain` 스냅샷을 만들어 원자적으로 게시한다(기존 `TrackSet`/`Timeline`과 같은 세대+graveyard 패턴).
- 같은 `instance_id`는 새 스냅샷에서도 같은 `EffectProcessor`를 `shared_ptr` **복사**로 재사용한다(파라미터·스무딩 상태가 이어짐). `prev`(현재 활성 체인)는 다른 스레드가 `process()` 중일 수 있어 절대 그 자리에서 고치지 않는다 — 처음 구현은 `unique_ptr` move로 재사용해 다른 스레드와 경쟁했다(UAF, ASan으로 발견·TSan으로 결정적 재현, AD-36).
- 파라미터·바이패스 변경은 기존 인스턴스의 원자값만 바꾸고 다시 만들지 않는다(재생성하면 스무딩이 끊겨 클릭이 난다).
- 모르는(미래) `type_id`는 레지스트리에 없어도 체인에 그대로 남아 저장·열기 왕복에서 보존되고, 엔진은 조용히 바이패스한다(`proc=nullptr`).

## 4. 삽입 위치와 결정성

| 위치 | 삽입점 | 미터·stem |
|---|---|---|
| 트랙 | `mixRegions`(오디오 클립 믹스) 뒤, 기존 트랙 게인·팬 램프 앞(프리페이더) | 트랙 피크 미터는 게인·팬 적용 뒤(포스트페이더, 바뀌지 않음). stem은 트랙 인서트+게인·팬이 모두 적용된 뒤 값(트랙 인서트는 stem에 포함) |
| 마스터 | 트랙 합산(슬롯 순서 고정 합) 뒤, 기존 마스터 게인 램프 앞 | 마스터 체인은 트랙 합산 뒤라 stem에는 없다 → 마스터 체인이 비어 있지 않으면 **stem 합 ≠ 마스터**(S2A-16). 마스터 체인이 비어 있으면 기존 S2-10e(stem 합 = 마스터) 그대로 |

체인이 있어도 표준 품질 오프라인 렌더 = null 장치 실시간 캡처(비트 동일, S2A-11: testpulse·FluidSynth·sfizz 전부 확인됨).

## 5. 실시간 안전성

`process()`는 다른 실시간 경로와 같은 규칙을 지킨다: 파이썬 호출·파일 입출력·동적 할당·잠금 대기·끝없는 대기 없음(S2A-09, `rt_alloc_probe`의 `ilc=3`/`rt_alloc_probe_cxx`의 `"step2_chain"` 시나리오 — 기존 `step2`/`S2-08a·b` 자체는 바꾸지 않고 재생 중 체인 추가·제거·순서바꿈·파라미터·바이패스를 기존 믹서 명령과 섞어 추가했다).

구조 편집은 제어 스레드에서 매번 새 `EffectChain`을 `make_unique`하므로(제어 스레드는 할당해도 된다), 재생 중 구조 편집을 최소 1,000회(실제 3,000회) 반복해도 충돌·멈춤·비유한 출력이 없어야 한다(S2A-10, `test_structural_edit_stress_realtime` + ASan). ASan 타깃은 `sonaria_engine_asan`(test_effects.cpp만이 아니라 effects.cpp·engine.cpp까지 계측, AD-40)으로 돌린다 — 이 경쟁류는 ASan으로 안정적으로 잡히지 않고(AD-36·AD-40에서 15회 중 0회), TSan이 결정적으로 잡는다는 점은 그대로 남는 한계다.

`AudioEngineService._apply_mix`는 체인 **구조**가 실제로 바뀌었을 때만 `set_*_effect_chain`을 부른다. 이 호출은 장치가 재생 중이면 작업 스레드의 ack를 최대 2초까지 기다릴 수 있는 무거운 호출이라(`waitForTrackChainAck`), 구조가 그대로인데도 매번 부르면 재생 중 체인 편집이 다른 믹서 조작과 섞일 때 GUI 호출(`apply_mix`, GUI 스레드에서 직접 부름)이 멈출 위험이 있다(검토 중 발견, S2A-14에서 실측). 파라미터·바이패스는 가볍지만(기다리지 않음) 그래도 바뀐 것만 보낸다.

## 6. 저장 형식

체인이 비어 있으면 `insert_effects` 필드 자체를 쓰지 않아, 체인을 쓰지 않는 프로젝트는 이 ADDENDUM 이전 형식과 바이트 단위로 같다(S2A-08). 읽을 때 필드가 없으면 pydantic 기본값(빈 튜플)으로 자동 채워진다(별도 코드 없음). 자세한 스키마는 [PROJECT_SCHEMA.md](PROJECT_SCHEMA.md).

## 7. 알려진 한계

- `set_track_effect_chain`으로 체인을 막 만든 뒤, 같은 호출 묶음에서 바로 뒤따르는 `set_track_effect_param`이 실행되기 전의 아주 짧은 틈에 작업 스레드가 끼어들어 기본값(0 dB)으로 한 블록을 처리할 가능성이 이론적으로 남아 있다(AD-38). 콜백 주기보다 훨씬 짧아 실제로 걸릴 가능성은 매우 낮고, S2A-11에서 재현되지 않았다. 완전히 없애려면 체인 생성과 초기 파라미터를 한 번의 원자적 호출로 묶어야 한다(API 변경, 이번 범위 밖).
- 새 신시사이저 알고리즘, VST3, 실제 드럼 키트 음원·매핑 UI는 이번 단계에 없다(STEP 3·4·13).
- EQ·컴프레서·리버브 등 다른 DSP 모듈, 버스·센드, 자동화 재생은 STEP 5·8.
