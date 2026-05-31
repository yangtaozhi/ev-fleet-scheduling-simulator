$ErrorActionPreference = "Stop"

$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonExe = Join-Path $ScriptRoot "..\.venv313\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $PythonExe)) {
  throw "Expected Python runtime was not found: $PythonExe"
}

Set-Location $ScriptRoot

Write-Host "Using Python: $PythonExe"
& $PythonExe -m PyInstaller `
  --noconfirm `
  --clean `
  .\EVFleetDispatchApp.spec

Write-Host ""
Write-Host "Build finished."
Write-Host "Executable folder: dist\\EVFleetDispatchApp"
