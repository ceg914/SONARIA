# 의존성 조사 (STEP 0)

- 조사일: 2026-11-27
- 검증 환경: Ubuntu 24.04.5 LTS, x86_64, Intel Xeon 2.10 GHz 4코어, RAM 15 GiB, GPU 없음, 오디오 장치 없음(클라우드 컨테이너)
- "사용 버전"은 이 환경에서 실제 설치·실행한 버전이다. "최신 확인"은 조사일에 공식 저장소·패키지 색인에서 본 값이며, 출처를 직접 열지 못한 항목은 그렇다고 적었다.
- 라이선스는 패키지 메타데이터, 데비안 copyright 파일, 소스의 LICENSE 파일에서 확인했다. "메타데이터 미표시"는 원문 재확인이 필요하다.

## 1. 네이티브(C/C++)

| 구성 요소 | 사용 버전(설치 경로) | 최신 확인 | 라이선스 | 역할 / 판정 | 비고 |
|---|---|---|---|---|---|
| CMake | 3.28.3 (Ubuntu) | — | BSD-3 | 빌드 | 프로젝트 최소 3.21 |
| GCC | 13.3.0 (Ubuntu) | — | GPL(컴파일러) | Linux 빌드 | MSVC 미검증 |
| FluidSynth | 2.3.4 (apt `libfluidsynth-dev`) | 2.6.3(GitHub Releases "Latest", 11월 22일 표기, 연도 미표시) | LGPL-2.1+ (데비안 copyright) | SF2/SF3 합성. 동작 확인 | 64샘플 이벤트 양자화(AD-02). 2.6.x에서 바뀌었는지 미확인 |
| sfizz | 1.2.3 (GitHub 태그, 커밋 4e70dc0) | 1.2.3이 마지막 태그. 원본 저장소 2026-06-21 보관(archived) | BSD-2-Clause | SFZ 합성. 동작 확인 | C++17 필요. 서브모듈 abseil-cpp(Apache-2.0), dr_libs, simde 등 포함. 2026-12-23부터 `FilePool.cpp`의 함수 하나를 고친 사본으로 빌드한다(AD-41). 원본 소스는 고치지 않음 |
| liquidsfz | 0.4.2 (커밋 4cc901d, 2026-10-27) | 0.4.2 (README) | MPL-2.0 | SFZ 합성. 동작 확인 | libsndfile 필요. Windows 빌드 "실험적" |
| pysfizz | 0.1.3 (PyPI, 설치만) | 0.1.3 | BSD-2-Clause | 참고용. 제품 경로 아님 | sdist에 sfizz 포크(michaelknoch) 포함 |
| PortAudio | V19.6.0-devel (apt `portaudio19-dev`) | 미확인(검색 결과 없음) | MIT 계열(PortAudio 라이선스) | 장치 출력. 가상 장치로 API 경로 확인 | WASAPI 미검증 |
| miniaudio | 미설치 | 0.11.25(PyPI 바인딩 페이지 기준, 간접) | 원문 미확인(PyPI는 MIT로 표기) | 대체 후보, 미시험 | 0.12부터 .c/.h 분리 예정이라는 기록 있음 |
| pybind11 | 3.1.0 (PyPI) | 3.1.0 | BSD-3(메타데이터 미표시) | Python 바인딩. 동작 확인 | |
| libebur128 | 1.2.6 (apt) | 미확인 | MIT(Expat) | 음압 측정 후보. 동작 확인 | |
| libsndfile | 1.2.2 (apt) | — | LGPL-2.1+ | WAV/FLAC/OGG 읽기(liquidsfz, soundfile) | MP3 직접 디코딩 여부는 T_ffmpeg_decode 결과 참고 |
| FFmpeg | 6.1.1 (Ubuntu 빌드) | — | LGPL/GPL(빌드 구성에 따름) | 디코딩·인코딩 시험 | Ubuntu 빌드는 libmp3lame 등 포함 |

## 2. Python(앱 쪽, 시스템 Python 3.13.18)

| 패키지 | 버전 | 라이선스 | 용도 |
|---|---|---|---|
| PySide6 | 6.12.0 | LGPL-3.0-only OR GPL-2.0/3.0 | UI 시험 |
| pydantic | 2.13.5 | MIT(메타데이터 미표시) | 저장·AI 스키마 |
| numpy | 2.5.3 | BSD-3(메타데이터 미표시) | 신호 처리 |
| soundfile | 0.14.0 | BSD-3-Clause | WAV 읽기 검증 |
| mido | 1.3.3 | MIT | MIDI fixture |
| pyloudnorm | 0.2.0 | MIT(메타데이터 미표시) | 음압 교차 확인 |
| keyring | 25.7.0 | MIT(메타데이터 미표시) | 앱 의존성(STEP 7). Windows 자격 증명 저장소 접근(실기기 미검증) |
| sf2utils | 1.0.0 | **GPLv3+** | SF2 zone 분석(시험 도구 전용, 배포물에 넣지 않음) |
| pytest | 9.1.1 | MIT | 시험 |

## 3. Python(분석용 별도 가상환경)

| 패키지 | 버전 | 라이선스 | 비고 |
|---|---|---|---|
| basic-pitch | 0.4.0 | Apache-2.0(메타데이터 미표시) | `--no-deps` 설치. Python ≥3.11(비 macOS)에서 `tensorflow<2.15.1`을 요구하는데, 이 범위의 TensorFlow는 Python 3.12 이상을 지원하지 않는다 |
| onnxruntime | 1.32.0 | MIT | Basic Pitch ONNX 모델 실행(CPU) |
| librosa | 1.0.1 | ISC | pYIN, onset |
| mir_eval | 0.8.2 | MIT | 정답 비교 |
| pretty_midi / resampy / scikit-learn / scipy | 0.2.11.post0 / 0.4.2 / 1.9.1 / 1.18.1 | MIT / ISC / BSD-3 / BSD-3 | basic-pitch 의존 |

## 4. 음원·글꼴(저장소 밖)

| 자료 | 버전/출처 | 라이선스 | 상태 |
|---|---|---|---|
| FluidR3 GM SF2 | Ubuntu `fluid-soundfont-gm` 3.1-5.3 | MIT | 확보·로드·렌더 |
| MuseScore General Lite SF3 | Ubuntu `musescore-general-soundfont-small` 0.2.1-1 | MIT(일부 PD/CC0) | 확보·로드·렌더 |
| TimGM6mb SF2 | Ubuntu `timgm6mb-soundfont` 1.3-5 | GPL-2 | 확보만(재배포 조건 주의) |
| VSCO 2 CE 하프·플루트 SFZ | github.com/sgossner/VSCO-2-CE, SFZ 브랜치 커밋 6dd651d | CC0-1.0 | 확보·로드·렌더 |
| Pretendard 1.3.9 | npm `pretendard` | SIL OFL 1.1(예약 글꼴 이름 Pretendard) | Qt 로드 확인 |
| JetBrains Mono | npm `@fontsource/jetbrains-mono` 5.3.0(woff, latin 부분집합) | SIL OFL 1.1 | Qt 로드 확인. 제품에는 공식 TTF 사용 권장 |
| Cinzel | npm `@fontsource/cinzel` 5.3.0(woff, latin) | SIL OFL 1.1 | Qt 로드 확인. 한글 글리프 없음 |

## 5. AI 공급자 API(조사만, 실호출 없음)

| 공급자 | 확인한 형식 | 출처 열람 | 모델·가격 |
|---|---|---|---|
| Anthropic | Messages API: `content[]`의 `{"type":"tool_use","id","name","input"}`, `stop_reason:"tool_use"`. 구조화 출력은 `output_config.format`(`type: json_schema`), 결과는 text 블록의 JSON 문자열, 거부 시 `stop_reason:"refusal"`. 스트리밍: `message_start` … `content_block_delta`(`input_json_delta.partial_json`) … `message_stop`. 오류 본문 `{"type":"error","error":{"type":...}}`, 429 `rate_limit_error`, 529 `overloaded_error`. SDK 기본 재시도 2회 | platform.claude.com 문서 직접 열람 | 모델 개요 페이지 표기: claude-opus-5-5 $4/$20, claude-sonnet-5-5 $2/$10, claude-haiku-5-5 "From $0.10/$0.50", claude-fable-5-2 $8/$40 (입력/출력, 백만 토큰당). 요금 페이지 자체는 미열람 |
| OpenAI | Responses API: `output[]`의 `type:"function_call"`(`name`, `arguments`=JSON 문자열, `call_id`), 결과 반환은 `function_call_output`. Structured Outputs는 `text.format` `json_schema`(+`strict`) | **공식 페이지 직접 열람 실패**(이 환경에서 platform.openai.com 접속 불가). 검색 요약(developers.openai.com) 기반 | 검색 결과끼리 상충(GPT-5.5 $5/$30이라는 공식 페이지 스냅샷과 다른 3자 자료). **미확인** |
| Google Gemini | `candidates[0].content.parts[].functionCall{name,args}`, `finishReason`, `usageMetadata.promptTokenCount` 등. JSON 모드 `responseMimeType:"application/json"` + 스키마 | **공식 페이지 직접 열람 실패**(ai.google.dev 접속 불가). 검색 요약 기반 | 모델명·가격이 검색 결과마다 다름. **미확인** |

실호출 시험은 세 공급자 모두 BLOCKED(키 없음, 비용 발생 호출은 사용자 승인 필요). 실호출 전에 공식 문서로 형식과 가격을 다시 확인한다.

## 6. 설치 조건 요약

- Linux 검증 환경의 시스템 패키지 설치 명령과 빌드 절차: `prototypes/step0/README.md`
- 대용량 다운로드: FluidR3 GM 패키지 약 130 MB, MuseScore General Lite 약 34 MB, VSCO 하프·플루트 샘플 약 150 MB(117개 WAV), Pretendard npm 패키지 약 72 MB(필요한 OTF 3개만 추출)
- 버전 고정: 위 표의 버전을 STEP 1의 lock 파일 후보로 쓴다. Windows용 vcpkg 포트 버전은 아직 정하지 않았다.
