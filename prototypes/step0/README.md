# SONARIA STEP 0/0.5 검증 PoC

제품 코드가 아니다. 기술 선택과 위험 확인용이며 STEP 1에서 그대로 쓰지 않는다.

> **STEP 2 변경**: 네이티브 엔진(`native/`)과 sfizz 격리 빌드(`third_party/sfizz`), `cmake/SonariaSfizzPin.cmake`를 저장소 최상위로 옮겼다(`docs/AUDIO_ENGINE.md`). 빌드 진입점은 루트 `CMakeLists.txt`이고 기본 빌드 경로는 `build/native`다. 같은 빌드가 앱 모듈 `sonaria_native`와 이 PoC 시험용 `sonaria_poc`를 함께 만든다(같은 소스, `build_info()`의 소스 해시로 확인). 아래 표의 `native/…` 경로는 이제 저장소 최상위 기준이다. `tools/build_step0_linux.sh`도 새 위치로 바꿨다. 이전 빌드 `build/step0`가 남아 있으면 `python/step0_common.py`가 그것도 찾는다.

## 구성

| 경로 | 내용 |
|---|---|
| `native/engine/` | C++20 엔진: 템포 맵(tick→sample), `InstrumentBackend`(FluidSynth·sfizz·liquidsfz·testpulse), 트랙 스냅샷·무잠금 명령 큐, 블록 내부 샘플 위치 스케줄링, 믹서, PortAudio/null 출력, WAV 쓰기 |
| `native/bindings/module.cpp` | pybind11 모듈 `sonaria_poc` |
| `native/tests/` | CTest 시험(`test_tempo_map`, `test_engine_core`)과 콜백 할당 계측기(`rt_alloc_probe`, Linux 전용) |
| `python/` | 공용 도우미, 합성 측정, 저장/복구, AI 명령 검증·공급자 어댑터, 라이브러리 인덱스, 테마, 음압 측정 |
| `../../tests/step0/` | pytest 시험과 자체 작성 fixture |
| `../../tools/` | 빌드·실시간·분석 실행 스크립트 |

## Linux에서 재현(실제로 실행한 절차)

검증 환경: Ubuntu 24.04.5, x86_64, GCC 13.3, CMake 3.28.3, Python 3.13.18.

```bash
sudo apt-get install -y --no-install-recommends libfluidsynth-dev portaudio19-dev libebur128-dev libsndfile1-dev ffmpeg fluid-soundfont-gm musescore-general-soundfont-small timgm6mb-soundfont
```

```bash
python3 -m pip install PySide6==6.12.0 soundfile==0.14.0 mido==1.3.3 pyloudnorm==0.2.0 keyring==25.7.0 pybind11==3.1.0 pydantic==2.13.5 pytest==9.1.1 sf2utils==1.0.0 numpy==2.5.3
```

sfizz 1.2.3(원본, 서브모듈 포함)과 liquidsfz 소스를 저장소 밖에 받는다.

```bash
git clone --depth 1 --branch 1.2.3 --recurse-submodules --shallow-submodules https://github.com/sfztools/sfizz.git ~/src/sfizz-1.2.3
```

```bash
git clone https://github.com/swesterfeld/liquidsfz.git ~/src/liquidsfz && git -C ~/src/liquidsfz checkout 4cc901d18b316cd377276f7eb6b8c325329b9860
```

```bash
SONARIA_SFIZZ_SRC=~/src/sfizz-1.2.3 SONARIA_LIQUIDSFZ_SRC=~/src/liquidsfz tools/build_step0_linux.sh
```

음원(VSCO 2 CE 하프·플루트)은 `tools/fetch_step0_instruments.sh`로 `~/step0-samples`에 받는다. 저장소에는 넣지 않는다.

```bash
tools/fetch_step0_instruments.sh
```

시험 실행:

```bash
python3 -m pytest -q tests/step0
```

```bash
python3 tools/run_realtime_step0.py t21
```

```bash
python3 tools/run_realtime_step0.py t07 --minutes 10 --block 256
```

```bash
python3 tools/render_step0_fixtures.py
```

분석(Basic Pitch)은 별도 가상환경에서 실행한다. Python 3.13에서는 basic-pitch 0.4.0의 TensorFlow 의존성을 설치할 수 없어 `--no-deps`로 넣고 ONNX 모델을 쓴다.

```bash
python3 -m venv ~/venv-analysis && ~/venv-analysis/bin/pip install librosa mir_eval pretty_midi "resampy<0.4.3,>=0.2.2" scikit-learn scipy onnxruntime soundfile numpy mido && ~/venv-analysis/bin/pip install --no-deps basic-pitch==0.4.0
```

```bash
~/venv-analysis/bin/python tools/run_analysis_step0.py
```

결과 JSON은 `artifacts/step0/results/`, WAV·스크린샷·로그는 `artifacts/step0/`에 생긴다(Git 제외).

## STEP 0.5 추가 시험 실행

```bash
python3 tools/measure_latency.py
```

```bash
PYTHONPATH=~/venv-analysis/lib/python3.13/site-packages python3 tools/run_t19_r1.py
```

```bash
python3 tools/run_benchmarks.py
```

```bash
python3 tools/sfz_compat.py
```

```bash
python3 tools/make_listening_wavs.py
```

```bash
python3 tools/run_rt_alloc_probe.py
```

```bash
python3 -m pytest -q tests/step0/test_t08_r1_timing.py
```

```bash
python3 tools/check_cxx_standards.py build/step0/compile_commands.json
```

## Windows(MSVC)

GitHub Actions `windows-2022` 러너에서 `.github/workflows/sonaria-windows-msvc.yml`로 빌드한다(vcpkg FluidSynth·PortAudio·libsndfile, Ninja + MSVC, sfizz 포함). 러너에는 오디오 장치가 없으므로 실제 장치 시험은 사용자 PC에서 한다.

사용자 PC 절차(“x64 Native Tools Command Prompt for VS 2022”에서):

```bash
powershell -ExecutionPolicy Bypass -File tools\windows\verify_windows.ps1
```

```bash
python tools\windows\run_device_tests.py t07 --device <WASAPI 장치 번호> --minutes 10 --block 256
```

```bash
python tools\windows\run_device_tests.py t09 --device <WASAPI 장치 번호> --fallback <다른 장치 번호>
```

Windows에서 확인한 빌드 사항(자세한 내용은 `docs/ENGINE_COMPARISON.md`):

- Python 3.8 이후 Windows는 확장 모듈의 의존 DLL을 PATH에서 찾지 않는다. `SONARIA_DLL_DIRS`에 vcpkg `installed\x64-windows\bin`을 넣으면 `step0_common.load_engine_module()`이 `os.add_dll_directory()`로 추가한다.
- sfizz 1.2.3의 `sfizz::cxxopts` 중복 ALIAS와 MSVC 정적 런타임(/MT) 강제는 `third_party/sfizz/CMakeLists.txt`에서 우회한다(sfizz 소스는 고치지 않음).
- liquidsfz는 MSVC(`#error "unsupported compiler"`)와 clang-cl(`sys/time.h` 없음) 모두에서 컴파일되지 않는다.
- `rt_alloc_probe`는 glibc 전용이다.

## STEP 1에서 바뀐 점

- 내보내기 품질: 바인딩 `add_track(..., offline=True, quality="standard"|"high")`. 표준은 실시간과 같은 보간 품질(sfizz도 실시간 모드와 비트 동일), 고품질은 sfizz 오프라인 기본 품질(10). 시험 `tests/step1/test_engine_decisions.py`.
- sfizz 버전 고정: `cmake/SonariaSfizzPin.cmake`가 구성 첫머리에서 sfizz 1.2.3(커밋 4e70dc0)인지 확인하고 아니면 멈춘다.
- 엔진 찾기: 앱(`src/sonaria/engine/native.py`)은 설정의 엔진 경로나 `SONARIA_BUILD`를 지정하면 그 경로만, 지정이 없으면 `build/step0`·`build/win`을 찾는다.
- `Engine.setWorkerThreadHook`(계측 전용)은 STEP 0.5에서 추가한 것 그대로다.
