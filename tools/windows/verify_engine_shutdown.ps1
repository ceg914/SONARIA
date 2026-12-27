# TD-71, TD-81 엔진 종료·동시성 시험(ENGINE-S1.1). 사용자 PC에서 실행한다. 관리자 권한은 필요 없다.
# 먼저 tools\windows\verify_windows.ps1로 build\win을 만들어 둔다. 이 스크립트는 설치도 빌드도 하지 않는다.
# 실행:  powershell -ExecutionPolicy Bypass -File tools\windows\verify_engine_shutdown.ps1 [-Repeat 100] [-SkipPytest]
# 시스템 설정과 프로젝트 파일은 바꾸지 않는다. 로그는 artifacts\engine_s1_1\<시각>에만 쓴다. PATH는 이 창에서만 바꾼다.
param([int]$Repeat = 100, [string]$BuildDir = "", [switch]$SkipPytest, [int]$TimeoutSec = 300)
$ErrorActionPreference = "Continue"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
if (-not $BuildDir) { $BuildDir = Join-Path $root "build\win" }
$log = Join-Path $root ("artifacts\engine_s1_1\" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Force $log | Out-Null
$oldPath = $env:PATH
$rows = New-Object System.Collections.ArrayList

function Get-Kind($code) {
  if ($code -eq "timeout") { return "timeout(교착 의심)" }
  switch ([int64]$code) {
    0           { return "정상" }
    1           { return "시험 실패" }
    -1073741819 { return "메모리 접근 오류(0xC0000005)" }
    -1073741515 { return "DLL 없음(0xC0000135)" }
    -1073740791 { return "강제 종료(0xC0000409)" }
    -1073740940 { return "힙 손상(0xC0000374)" }
    default     { return "종료 코드 $code" }
  }
}
function Invoke-Test([string]$name, [string]$exe, [string]$arguments, [int]$times) {
  $kinds = @{}; $bad = 0
  for ($i = 1; $i -le $times; $i++) {
    $out = Join-Path $log ("{0}_{1:d4}.log" -f $name, $i)
    $o = @{ FilePath = $exe; PassThru = $true; NoNewWindow = $true; WorkingDirectory = $root
            RedirectStandardOutput = $out; RedirectStandardError = "$out.err" }
    if ($arguments) { $o.ArgumentList = $arguments }
    $p = Start-Process @o
    $null = $p.Handle  # 없으면 ExitCode가 비어 있을 수 있다
    if ($p.WaitForExit($TimeoutSec * 1000)) { $p.WaitForExit(); $code = $p.ExitCode }
    else { $code = "timeout"; try { $p.Kill() } catch { } }
    $k = Get-Kind $code
    $kinds[$k] = 1 + $kinds[$k]
    if ($code -ne 0) { $bad++ }
    elseif ($times -gt 1 -and $i -gt 1) { Remove-Item $out, "$out.err" -ErrorAction SilentlyContinue }  # 정상 로그는 첫 회만 남긴다
  }
  $text = ($kinds.GetEnumerator() | ForEach-Object { "$($_.Key) $($_.Value)" }) -join ", "
  [void]$rows.Add([pscustomobject]@{ name = $name; runs = $times; failed = $bad; kinds = $text })
  Write-Host ("{0,-26} {1,4}회  실패 {2,3}  ({3})" -f $name, $times, $bad, $text)
}

# 1) 빌드 결과
$exes = "test_engine_shutdown", "test_engine_concurrency", "test_step2_engine"
$missing = @($exes | Where-Object { -not (Test-Path (Join-Path $BuildDir "$_.exe")) })
if (-not (Get-ChildItem $BuildDir -Filter "sonaria_native*.pyd" -ErrorAction SilentlyContinue)) { $missing += "sonaria_native*.pyd" }
if ($missing.Count) {
  Write-Host "빌드 결과가 없습니다: $($missing -join ', ')  (폴더 $BuildDir)"
  Write-Host "먼저 tools\windows\verify_windows.ps1을 실행하세요."
  exit 2
}
# 2) 실행에 필요한 DLL
$dll = $env:SONARIA_DLL_DIRS
if (-not $dll -and $env:VCPKG_ROOT) { $dll = Join-Path $env:VCPKG_ROOT "installed\x64-windows\bin" }
if ($dll) { $env:PATH = "$dll;$env:PATH"; $env:SONARIA_DLL_DIRS = $dll }
foreach ($d in "portaudio.dll", "libfluidsynth-3.dll") {
  $found = (Get-Command $d -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $BuildDir $d))
  Write-Host ("DLL {0}: {1}" -f $d, $(if ($found) { "있음" } else { "찾지 못함(아래 시험이 0xC0000135로 끝나면 VCPKG_ROOT를 확인)" }))
}

try {
  # 3) 종료 시험(TD-71)과 동시성 시험(TD-81)
  Invoke-Test "engine_shutdown" (Join-Path $BuildDir "test_engine_shutdown.exe") "" ([Math]::Max(1, [int]($Repeat / 10)))
  Invoke-Test "engine_concurrency" (Join-Path $BuildDir "test_engine_concurrency.exe") "" ([Math]::Max(1, [int]($Repeat / 10)))
  foreach ($t in "double_shutdown", "slow_backend", "device_controls") {
    Invoke-Test "concurrency_$t" (Join-Path $BuildDir "test_engine_concurrency.exe") $t $Repeat
  }
  # 4) 관련 CTest. step2_engine은 부하가 있으면 시간 기준을 넘을 수 있다(TD-82)
  Invoke-Test "ctest" "ctest" "--test-dir `"$BuildDir`" -R `"engine_shutdown|engine_concurrency|engine_core|step2_engine`" --output-on-failure" 1
  # 5) 파이썬 바인딩과 제품 경로
  if (-not $SkipPytest) {
    $env:SONARIA_BUILD = $BuildDir; $env:QT_QPA_PLATFORM = "offscreen"; $env:SONARIA_AUDIO_DEVICE = "null"; $env:PYTHONUTF8 = "1"
    Invoke-Test "pytest_shutdown_race" "python" "-m pytest -q -p no:cacheprovider tests/step2/test_s2_shutdown_race.py" 1
  }
} finally { $env:PATH = $oldPath }

# 6) 집계
$failed = ($rows | Measure-Object -Property failed -Sum).Sum
$sum = [pscustomobject]@{ date = (Get-Date -Format s); os = [Environment]::OSVersion.VersionString; cpu = $env:NUMBER_OF_PROCESSORS
                          commit = "$(git -C $root rev-parse HEAD)"; failed = $failed; tests = $rows }
$sum | ConvertTo-Json -Depth 4 | Out-File (Join-Path $log "result.json") -Encoding utf8
Write-Host "`n실패 합계: $failed   로그: $log"
Write-Host "실제 장치 시험은 따로 합니다(위 시험은 null 장치만 씁니다):"
Write-Host "  1) python tools/windows/step2_device_test.py"
Write-Host "  2) 앱에서 재생 중 오디오 설정의 샘플레이트를 44100과 48000으로 10번 번갈아 바꾼다. 오류 창이 없어야 한다."
Write-Host "  3) 재생 중 앱을 닫는다. 이어서 긴 곡을 내보내는 중에 앱을 닫는다. 프로세스가 끝나고, 있던 파일이 그대로여야 한다."
exit $(if ($failed) { 1 } else { 0 })
