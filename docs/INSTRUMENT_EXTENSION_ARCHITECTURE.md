# 악기·합성기 확장 인터페이스

- 단계: STEP 2 ADDENDUM(2026-12-02)
- 관련: [AUDIO_ENGINE.md](AUDIO_ENGINE.md), [EFFECT_CHAIN_ARCHITECTURE.md](EFFECT_CHAIN_ARCHITECTURE.md)

`STEP_2_ADDENDUM.md` 2.2절은 "기존 백엔드 추상화가 있다면 확장한다"고 적었다. 이 문서는 새 구조를 만들지 않고, STEP 0부터 있던 `InstrumentBackend`/`BackendInfo`(`native/engine/backend.hpp`)가 2.2절이 요구하는 7개 항목을 이미 만족한다는 것을 확인·문서화한다. 실제로 추가한 것은 `features["drum_key_labels"]` 한 줄뿐이다(12.2).

## 1. 대응표

| ADDENDUM 2.2 항목 | 기존 계약 | 비고 |
|---|---|---|
| 준비 | `InstrumentBackend::prepare(sampleRate, maxBlock)`, 제어 스레드 전용 | 동시 발음 수는 `BackendConfig::polyphony`(생성 시 결정) |
| 이벤트 | `process(const BlockEvent* events, int numEvents, ...)`. `BlockEvent`는 note on/off·CC·pitch bend·패닉을 블록 내 샘플 오프셋까지 갖는다 | 패닉은 `allSoundOff()`가 별도 경로(즉시, 오디오 스레드) |
| 합성 | `process(..., float* const* out, int frames)`: 사전 할당된 버퍼에 쓴다. 동적 할당 없음(S2A-09) | 백엔드별 타이밍 기준은 그대로(FluidSynth 내부 64샘플 블록 등, [AUDIO_ENGINE.md](AUDIO_ENGINE.md) 6장) |
| 초기화·복구 | 정지·탐색·루프·장치 변경 시 엔진이 타임라인을 다시 계산해 보내고, 백엔드는 매 블록 들어오는 이벤트만 본다(백엔드 쪽에 별도 "정지/탐색" 콜백 없음 — 상태가 없게 설계) | 장치 변경 시 복구 순서는 [AUDIO_DEVICE_SYSTEM.md](AUDIO_DEVICE_SYSTEM.md) |
| 능력 조회 | `BackendInfo`: `features`(연주법·CC·피치 등 "yes"/"no"/상세), `presets`(뱅크·프로그램), `keyLabels`(드럼 매핑) | 이펙터 쪽 능력 조회(`effect_capabilities`)와는 별개 레지스트리 |
| 진단 | `activeVoices()`, `unknownOpcodes`(SFZ), 엔진 `stats()`의 할당·마감 초과 집계 | 메모리는 [MEMORY_ANALYSIS.md](MEMORY_ANALYSIS.md) |
| 리소스 수명 | 로드는 `createBackend()`가 `controlMutex_` **밖에서** 수행(다른 제어 호출을 막지 않음), 해제는 트랙 제거 시 graveyard로(작업 스레드가 아직 쓰면 지연) | `addTrack`의 "음원 로딩은 잠금 밖" 주석이 이미 이 요구를 지킨다 |

## 2. 드럼 키 매핑

새 구조를 만들지 않고 SFZ의 `label_key<n>`(`<control>` 헤더 opcode, sfizz `Synth.cpp`의 `"label_key&"` 처리) 추출을 그대로 드럼 키 매핑 계약으로 쓴다. `BackendInfo::keyLabels`가 비어 있지 않으면 `features["drum_key_labels"]`를 `"yes"`로, 비어 있으면 `"no"`로 채운다(기존 필드를 처음 채우는 것뿐, 구조 변경 아님).

SFZ 작성 시 주의(S2A-15에서 확인한 것): `label_key`는 `<region>` 안의 opcode가 아니라 `<control>` 헤더에 `label_key36=Kick`처럼 **인덱스가 붙은** opcode다. `<region> key=36 label_key=Kick`처럼 쓰면 sfizz가 `unknown_opcodes`로 분류해 무시한다.

FluidSynth(SF2/SF3)는 뱅크 128(GM 타악기 표준)을 `program`으로 조회할 수 있다(S2A-15). 실제 드럼 키트 음원 확보·매핑 UI는 STEP 3·4·13.

## 3. 이번 단계에서 하지 않은 것

- 새 신시사이저 알고리즘, VST3 SDK 도입.
- 실제 드럼 키트 음원 확보·매핑 UI.
- `InstrumentBackend` 인터페이스 자체의 변경(필요해지면 새 가상 함수를 추가하되, 기존 백엔드 4종의 구현을 깨지 않아야 한다).
