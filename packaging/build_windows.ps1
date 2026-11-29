# AimLab — build a portable Windows 11 distribution with PyInstaller.
# Run from any directory on Windows 11 with Python 3.11+ installed.
param([switch]$SkipTests)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host "== AimLab Windows build ==" -ForegroundColor Cyan
python -m pip install --upgrade pip
python -m pip install -e ".[gui,windows,dev]"
if (-not $SkipTests) {
    python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed; refusing to package." }
}
python -m pip install "pyinstaller>=6.6"
python -m PyInstaller --noconfirm --clean packaging/aimlab.spec

if (-not (Test-Path "dist\AimLab\AimLab.exe")) {
    throw "PyInstaller did not produce dist\AimLab\AimLab.exe"
}
New-Item -ItemType Directory -Force -Path "dist\AimLab\config" | Out-Null
Copy-Item "config\default.yaml" "dist\AimLab\config\default.yaml" -Force
$smoke = Start-Process -FilePath "dist\AimLab\AimLab.exe" -ArgumentList "--help" -Wait -PassThru
if ($smoke.ExitCode -ne 0) { throw "AimLab.exe --help failed with exit code $($smoke.ExitCode)" }
$zip = "dist\AimLab-windows-x64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path "dist\AimLab\*" -DestinationPath $zip
Write-Host "Built $zip" -ForegroundColor Green
Write-Host "Smoke test on a clean Windows VM: dist\AimLab\AimLab.exe --no-onboarding" -ForegroundColor Yellow
