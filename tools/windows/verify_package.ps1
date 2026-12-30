# 설치 프로그램 검증: 설치 → 실행 → 저장·복원·내보내기 → 제거. 설치 폴더 밖의 도구에 기대지 않도록 PATH를 Windows 기본값으로 줄인다.
# 사용: powershell -ExecutionPolicy Bypass -File tools\windows\verify_package.ps1 -Setup <setup.exe> [-Sf2 <test.sf2>] [-Out 결과.json]
param([Parameter(Mandatory)][string]$Setup, [string]$Sf2 = "", [string]$Out = "package-verify.json")
$ErrorActionPreference = "Stop"
$work = Join-Path $env:TEMP ("소나리아 점검 " + [guid]::NewGuid().ToString("N").Substring(0, 8))
$app = Join-Path $work "설치 폴더\SONARIA"
$data = Join-Path $work "작업"
New-Item -ItemType Directory -Force $data | Out-Null
if ($Sf2) { Copy-Item $Sf2 (Join-Path $data "test.sf2") }
$r = [ordered]@{ setup = (Split-Path $Setup -Leaf); sha256 = (Get-FileHash $Setup -Algorithm SHA256).Hash.ToLower(); os = [Environment]::OSVersion.VersionString }
$p = Start-Process $Setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/DIR=`"$app`"", "/LOG=`"$work\install.log`"" -PassThru -Wait
$r.install_exit = $p.ExitCode
$cli = Join-Path $app "sonaria-cli.exe"
$r.installed = Test-Path $cli
foreach ($n in "PYTHONPATH", "PYTHONHOME", "SONARIA_BUILD", "SONARIA_DLL_DIRS", "SONARIA_RESOURCES", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM", "VCToolsRedistDir") { Remove-Item "Env:$n" -ErrorAction SilentlyContinue }
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
$env:PYTHONUTF8 = "1"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
if ($r.installed) {
    $ErrorActionPreference = "Continue"
    $r.version = (& $cli --version | Out-String).Trim()
    $text = & $cli --self-test $data 2> "$work\stderr.log"
    $r.self_test_exit = $LASTEXITCODE
    try { $r.self_test = ($text | Where-Object { $_ -like "{*" } | Select-Object -Last 1) | ConvertFrom-Json } catch { $r.self_test = "$text" }
    if ($r.self_test_exit -ne 0) { $r.stderr = (Get-Content "$work\stderr.log" -Tail 20 -Encoding UTF8) -join "`n" }
    # 창 프로그램도 뜨는지 본다. 5초 살아 있으면 닫는다
    $g = Start-Process (Join-Path $app "sonaria.exe") -ArgumentList "--data-dir", "`"$work\data`"" -PassThru
    Start-Sleep 8
    $g.Refresh()
    $r.gui_alive = -not $g.HasExited
    $r.gui_window = if ($g.HasExited) { "" } else { $g.MainWindowTitle }
    if (-not $g.HasExited) { $g.CloseMainWindow() | Out-Null; $r.gui_closed = $g.WaitForExit(30000); if (-not $r.gui_closed) { $g.Kill() } else { $r.gui_exit = $g.ExitCode } }
    $ErrorActionPreference = "Stop"
}
$un = Join-Path $app "unins000.exe"
if (Test-Path $un) {
    $p = Start-Process $un -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -PassThru -Wait
    $r.uninstall_exit = $p.ExitCode
    Start-Sleep 3
}
$left = @(if (Test-Path $app) { Get-ChildItem $app -Recurse -File | ForEach-Object { $_.FullName.Substring($app.Length) } })
$r.left_after_uninstall = $left
$r.project_kept = Test-Path (Join-Path $data "자체 점검\project.sonaria")
$r.ok = ($r.install_exit -eq 0) -and $r.installed -and ($r.self_test_exit -eq 0) -and $r.gui_alive -and ($r.uninstall_exit -eq 0) -and ($left.Count -eq 0) -and $r.project_kept
$json = $r | ConvertTo-Json -Depth 8
[IO.File]::WriteAllText((Join-Path (Get-Location) $Out), $json, (New-Object Text.UTF8Encoding $false))
$json
if (-not $r.ok) { exit 1 }
