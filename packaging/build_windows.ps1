# ValoAim — build a portable Windows 11 distribution with PyInstaller.
# Run from any directory on Windows 11 with Python 3.11+ installed.
param([switch]$SkipTests)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host "== ValoAim Windows build ==" -ForegroundColor Cyan
python -m pip install --upgrade pip
python -m pip install -e ".[gui,windows,dev]"
if (-not $SkipTests) {
    python -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw "Tests failed; refusing to package." }
}
python -m pip install "pyinstaller>=6.6"
python -m PyInstaller --noconfirm --clean packaging/valoaim.spec

if (-not (Test-Path "dist\ValoAim\ValoAim.exe")) {
    throw "PyInstaller did not produce dist\ValoAim\ValoAim.exe"
}


$smoke = Start-Process -FilePath "dist\ValoAim\ValoAim.exe" -ArgumentList "--help" -Wait -PassThru
if ($smoke.ExitCode -ne 0) { throw "ValoAim.exe --help failed with exit code $($smoke.ExitCode)" }
$zip = "dist\ValoAim-windows-x64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path "dist\ValoAim\*" -DestinationPath $zip
Write-Host "Built $zip" -ForegroundColor Green
Write-Host "Smoke test on a clean Windows VM: run dist\ValoAim\ValoAim.exe --help and check exit code 0" -ForegroundColor Yellow
