# AimLab — Windows 11 install script (PowerShell).
# Creates a virtual environment, installs dependencies and runs the tests.
# No GPU is assumed; the ONNX backend is optional.

$ErrorActionPreference = "Stop"

Write-Host "== AimLab install ==" -ForegroundColor Cyan

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "Python not found. Install Python 3.11+ from python.org and re-run." }

$ver = python -c "import sys; print('.'.join(map(str, sys.version_info[:2])))"
Write-Host "Python $ver detected"
if ([version]$ver -lt [version]"3.11") { throw "Python 3.11+ required (found $ver)." }

if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e ".[dev,gui,windows]"

Write-Host "For a DirectML-only GPU, use: pip install -e `".[windows-dml]`"" -ForegroundColor Yellow
Write-Host "Check capture/ONNX prerequisites: python -m aimlab.cli doctor" -ForegroundColor Yellow

& .\.venv\Scripts\python.exe -m pytest -q
Write-Host "Install complete. Activate with: .\.venv\Scripts\Activate.ps1" -ForegroundColor Green
Write-Host "Then run the desktop app: python -m aimlab.gui" -ForegroundColor Green
Write-Host "CLI validation: python -m aimlab.cli validate" -ForegroundColor Green
