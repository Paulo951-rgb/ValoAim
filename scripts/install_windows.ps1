# ValoAim v3 — Windows 11 install script (PowerShell).
# Creates a virtual environment, installs the GUI and real capture backends,
# then runs the automated suite. No game server or Unreal project is required.
param(
    [switch]$DirectML,
    [switch]$SkipTests
)

$ErrorActionPreference = "Stop"

Write-Host "== ValoAim install ==" -ForegroundColor Cyan

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "Python not found. Install Python 3.11+ from python.org and re-run." }

$ver = python -c "import sys; print('.'.join(map(str, sys.version_info[:2])))"
Write-Host "Python $ver detected"
if ([version]$ver -lt [version]"3.11") { throw "Python 3.11+ required (found $ver)." }

if (-not (Test-Path ".venv")) { python -m venv .venv }
$venvPython = ".\.venv\Scripts\python.exe"
& $venvPython -m pip install --upgrade pip

if ($DirectML) {
    Write-Host "Installing DirectML build (AMD/Intel GPU)..." -ForegroundColor Yellow
    & $venvPython -m pip install -e ".[gui,windows-dml]"
} else {
    & $venvPython -m pip install -e ".[gui,windows,onnx]"
}

if (-not $SkipTests) {
    & $venvPython -m pytest tests/valoaim -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed." }
}

Write-Host "Checking runtime..." -ForegroundColor Cyan
& $venvPython -m valoaim check
Write-Host "Install complete. Activate with: .\.venv\Scripts\Activate.ps1" -ForegroundColor Green
Write-Host "Then run the desktop app: python -m valoaim gui" -ForegroundColor Green
