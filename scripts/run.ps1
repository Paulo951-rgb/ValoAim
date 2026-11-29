# AimLab — run validation, benchmark and controller comparison.
param(
    [ValidateSet("validate", "benchmark", "controllers", "scenarios", "hardware")]
    [string]$Task = "validate"
)

$ErrorActionPreference = "Stop"
$python = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

switch ($Task) {
    "validate"    { & $python -m aimlab.cli validate }
    "benchmark"   { & $python -m aimlab.cli benchmark --config config/default.yaml }
    "controllers" { & $python -m aimlab.cli controllers }
    "scenarios"   { & $python -m aimlab.cli scenarios }
    "hardware"    { & $python -m aimlab.cli hardware }
}
