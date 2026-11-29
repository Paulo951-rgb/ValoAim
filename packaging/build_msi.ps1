# ValoAim — build a per-machine MSI from the PyInstaller onedir output.
# Requires WiX Toolset 3.11 (candle.exe, light.exe, heat.exe on PATH).
# This script is intentionally not executed by Linux CI; run it on Windows 11.
param([string]$Version = "2.0.0")

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

if (-not (Test-Path "dist\ValoAim\ValoAim.exe")) {
    throw "Run packaging\build_windows.ps1 first; dist\ValoAim\ValoAim.exe is missing."
}
foreach ($tool in @("heat.exe", "candle.exe", "light.exe")) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool not found. Install WiX Toolset 3.11 and add its bin directory to PATH."
    }
}

$build = Join-Path $root "build\msi"
New-Item -ItemType Directory -Force -Path $build | Out-Null
$sourceDir = Join-Path $root "dist\ValoAim"
$harvest = Join-Path $build "harvest.wxs"
$product = Join-Path $build "product.wxs"

heat.exe dir "$sourceDir" -cg ValoAimFiles -dr INSTALLFOLDER -var var.SourceDir `
    -srd -sreg -gg -out "$harvest"
if ($LASTEXITCODE -ne 0) { throw "heat.exe failed" }

@"
<?xml version="1.0" encoding="utf-8"?>
<Wix xmlns="http://schemas.microsoft.com/wix/2006/wi">
  <Product Id="*" Name="ValoAim" Language="1033" Version="$Version"
           Manufacturer="ValoAim" UpgradeCode="6C1B7B2E-5A9E-4E7B-9D6A-2A8C0F1E7B31">
    <Package InstallerVersion="500" Compressed="yes" InstallScope="perMachine" Platform="x64" />
    <MajorUpgrade DowngradeErrorMessage="A newer ValoAim is already installed." />
    <MediaTemplate EmbedCab="yes" />
    <Directory Id="TARGETDIR" Name="SourceDir">
      <Directory Id="ProgramFiles64Folder">
        <Directory Id="INSTALLFOLDER" Name="ValoAim" />
      </Directory>
    </Directory>
    <Feature Id="ProductFeature" Title="ValoAim" Level="1">
      <ComponentGroupRef Id="ValoAimFiles" />
    </Feature>
  </Product>
</Wix>
"@ | Set-Content -Encoding UTF8 "$product"

Push-Location $build
try {
    candle.exe -arch x64 -dSourceDir="$sourceDir" "$product" "$harvest"
    if ($LASTEXITCODE -ne 0) { throw "candle.exe failed" }
    light.exe -b "$sourceDir" -out "ValoAim-$Version-x64.msi" product.wixobj harvest.wixobj
    if ($LASTEXITCODE -ne 0) { throw "light.exe failed" }
    Copy-Item "ValoAim-$Version-x64.msi" (Join-Path $root "dist") -Force
    Write-Host "Built dist\ValoAim-$Version-x64.msi" -ForegroundColor Green
} finally {
    Pop-Location
}
