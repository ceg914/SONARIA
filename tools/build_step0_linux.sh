#!/usr/bin/env bash
# 네이티브 엔진 빌드(Linux 검증 환경). STEP 2에서 소스를 저장소 최상위 native/로 옮겼고 루트 CMakeLists.txt가 진입점이다.
# 같은 빌드에서 앱 모듈 sonaria_native와 STEP 0/0.5 회귀 시험용 sonaria_poc가 함께 나온다. Windows 절차는 README.md 참고.
# 필요: cmake>=3.21, g++>=13, libfluidsynth-dev, portaudio19-dev, libsndfile1-dev, python3 + pybind11
# 환경 변수:
#   SONARIA_SFIZZ_SRC      sfizz 1.2.3 소스(서브모듈 포함) 경로. 없으면 sfizz 제외
#   SONARIA_LIQUIDSFZ_SRC  liquidsfz 소스 경로. 없으면 liquidsfz 제외
#   SONARIA_BUILD_DIR      기본 build/native(앱과 STEP 0 시험이 먼저 찾는 경로)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="${SONARIA_BUILD_DIR:-$ROOT/build/native}"
PY="${PYTHON:-python3}"
PYBIND11_DIR="$($PY -m pybind11 --cmakedir)"

cmake -S "$ROOT" -B "$BUILD" \
  -DCMAKE_BUILD_TYPE=Release \
  -DPython_EXECUTABLE="$(command -v "$PY")" \
  -Dpybind11_DIR="$PYBIND11_DIR" \
  -DSONARIA_SFIZZ_SOURCE_DIR="${SONARIA_SFIZZ_SRC:-}" \
  -DSONARIA_LIQUIDSFZ_SOURCE_DIR="${SONARIA_LIQUIDSFZ_SRC:-}"
cmake --build "$BUILD" -j"$(nproc)"
ctest --test-dir "$BUILD" --output-on-failure
echo "빌드 완료: $BUILD"
