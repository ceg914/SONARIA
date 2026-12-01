# STEP 0 검증 PoC

제품 코드가 아니다. 기술 선택과 위험 확인용이며 STEP 1에서 그대로 쓰지 않는다.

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

## Windows(MSVC) 절차 — 미검증

이번 작업 환경에 Windows가 없어 **한 번도 실행하지 않았다**. 아래는 실제 Windows PC에서 T01을 실행할 때의 출발점이다.

1. Visual Studio 2022 Build Tools(MSVC v143, Windows 11 SDK), CMake 3.21 이상, Git, Python 3.12 또는 3.13 x64.
2. vcpkg로 의존성 설치: `vcpkg install fluidsynth:x64-windows portaudio:x64-windows libsndfile:x64-windows libebur128:x64-windows` (포트 이름과 WASAPI 활성 여부는 설치 시 확인).
3. `python -m pip install pybind11==3.1.0` 후 구성:

```bash
cmake -S prototypes/step0 -B build/step0 -G "Visual Studio 17 2022" -A x64 -DCMAKE_TOOLCHAIN_FILE=%VCPKG_ROOT%/scripts/buildsystems/vcpkg.cmake -Dpybind11_DIR=<python -m pybind11 --cmakedir 결과> -DSONARIA_SFIZZ_SOURCE_DIR=<sfizz-1.2.3>
```

```bash
cmake --build build/step0 --config Release
```

```bash
ctest --test-dir build/step0 -C Release --output-on-failure
```

확인할 위험:

- Python 3.8 이후 Windows는 확장 모듈의 의존 DLL(fluidsynth, portaudio, sndfile)을 PATH에서 찾지 않는다. `os.add_dll_directory()`로 vcpkg `bin`을 추가하거나 DLL을 모듈 옆에 두어야 한다.
- sfizz는 C++17로 빌드해야 한다(이 CMake가 강제). liquidsfz는 Windows 빌드가 "실험적"이라고 저장소 README에 적혀 있어 `SONARIA_LIQUIDSFZ_SOURCE_DIR`를 비우고 먼저 시험한다.
- `rt_alloc_probe`는 glibc 전용이다. Windows에서는 다른 계측 방법(예: 사용자 정의 할당자 후킹)이 필요하다.
- PortAudio 기본 호스트 API가 MME일 수 있다. WASAPI 장치를 명시적으로 골라 T07/T09를 실행해야 한다.
