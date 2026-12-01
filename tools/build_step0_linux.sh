#!/usr/bin/env bash
# STEP 0 네이티브 PoC 빌드 (Linux 검증 환경). Windows 절차는 prototypes/step0/README.md 참고.
# 필요: cmake>=3.21, g++>=13, libfluidsynth-dev, portaudio19-dev, libsndfile1-dev, python3 + pybind11
# 환경 변수:
#   SONARIA_SFIZZ_SRC      sfizz 1.2.3 소스(서브모듈 포함) 경로. 없으면 sfizz 제외
#   SONARIA_LIQUIDSFZ_SRC  liquidsfz 소스 경로. 없으면 liquidsfz 제외
#   SONARIA_BUILD_DIR      기본 build/step0
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="${SONARIA_BUILD_DIR:-$ROOT/build/step0}"
PY="${PYTHON:-python3}"
PYBIND11_DIR="$($PY -m pybind11 --cmakedir)"

cmake -S "$ROOT/prototypes/step0" -B "$BUILD" \
  -DCMAKE_BUILD_TYPE=Release \
  -DPython_EXECUTABLE="$(command -v "$PY")" \
  -Dpybind11_DIR="$PYBIND11_DIR" \
  -DSONARIA_SFIZZ_SOURCE_DIR="${SONARIA_SFIZZ_SRC:-}" \
  -DSONARIA_LIQUIDSFZ_SOURCE_DIR="${SONARIA_LIQUIDSFZ_SRC:-}"
cmake --build "$BUILD" -j"$(nproc)"
ctest --test-dir "$BUILD" --output-on-failure
echo "빌드 완료: $BUILD"
