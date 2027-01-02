# SONARIA Windows 검증 스크립트(STEP 0.5 작성, STEP 2 갱신: 네이티브 소스가 저장소 최상위 native/로 옮겨짐).
# 사용자 PC에서 실행. 관리자 권한은 필요 없다.
# 준비: Visual Studio 2022 Build Tools(C++), Git, Python 3.13 x64, vcpkg(환경 변수 VCPKG_ROOT)
# 실행(“x64 Native Tools Command Prompt for VS 2022”에서 PowerShell을 연 뒤):
#   powershell -ExecutionPolicy Bypass -File tools\windows\verify_windows.ps1
# 음원(FluidR3_GM.sf2 등)이 있으면 환경 변수 SONARIA_SF2_FLUIDR3, SONARIA_SF3_MUSESCORE, SONARIA_SAMPLES로 경로를 알려 준다.
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\..\.."
Set-Location $root
if (-not $env:VCPKG_ROOT) { throw "VCPKG_ROOT 환경 변수가 없습니다" }

& "$env:VCPKG_ROOT\vcpkg.exe" install "fluidsynth[sndfile]:x64-windows" portaudio:x64-windows libsndfile:x64-windows
python -m pip install pybind11==3.1.0 ninja numpy pydantic pytest soundfile mido PySide6 pyloudnorm keyring

if (-not (Test-Path ext\sfizz-1.2.3)) {
  git clone --depth 1 --branch 1.2.3 --recurse-submodules --shallow-submodules https://github.com/sfztools/sfizz.git ext\sfizz-1.2.3
}
$pb = python -m pybind11 --cmakedir
$py = (Get-Command python).Source
cmake -S . -B build/win -G Ninja -DCMAKE_BUILD_TYPE=Release `
  -DCMAKE_TOOLCHAIN_FILE="$env:VCPKG_ROOT/scripts/buildsystems/vcpkg.cmake" -DVCPKG_TARGET_TRIPLET=x64-windows `
  -Dpybind11_DIR="$pb" -DPython_EXECUTABLE="$py" -DSONARIA_SFIZZ_SOURCE_DIR="$root/ext/sfizz-1.2.3"
cmake --build build/win --parallel
ctest --test-dir build/win --output-on-failure

$env:SONARIA_BUILD = "$root\build\win"
$env:SONARIA_DLL_DIRS = "$env:VCPKG_ROOT\installed\x64-windows\bin"
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest -q tests/step0
python -m pip install -e . --no-deps
python -m pytest -q tests/step2 -m "not bench"

Write-Host "`n=== 출력 장치 목록(WASAPI 장치 번호를 고르세요) ==="
python tools/windows/run_device_tests.py --list
Write-Host "`n다음 명령으로 실제 장치 시험을 실행하세요(번호는 위 목록에서):"
Write-Host "  python tools/windows/run_device_tests.py t07 --device <WASAPI 번호> --minutes 10 --block 256"
Write-Host "  python tools/windows/run_device_tests.py t09 --device <WASAPI 번호> --fallback <다른 장치 번호>"
Write-Host "음원 경로 환경 변수를 설정했다면 성능 비교(약 15분, liquidsfz 트랙은 sfizz로 대체):"
Write-Host "  python tools/run_benchmarks.py"
Write-Host "STEP 2 실제 장치 시험(S2-05h: WASAPI 10분 연속 재생, 장치 분리·재연결, 할당 계측):"
Write-Host "  python tools/windows/step2_device_test.py"
Write-Host "결과: artifacts\step0\results\*.json, artifacts\step2\windows_device\result.json"
