# ValoAim v3 — run the desktop app, self-checks or a headless session.
param(
    [ValidateSet("gui", "check", "sources", "run", "analyze", "benchmark")]
    [string]$Task = "gui",
    [string]$InputPath = "images",
    [string]$Model = "models/best.onnx",
    [int]$Seconds = 10,
    [string]$Source = "screen",
    [int]$Monitor = 1,
    [string]$Window = ""
)

$ErrorActionPreference = "Stop"
$python = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

switch ($Task) {
    "gui"       { & $python -m valoaim gui }
    "check"     { & $python -m valoaim check }
    "sources"   { & $python -m valoaim sources }
    "run"       {
        if ($Window) {
            & $python -m valoaim run --seconds $Seconds --source window --window $Window
        } else {
            & $python -m valoaim run --seconds $Seconds --source $Source --monitor $Monitor
        }
    }
    "analyze"   { & $python -m valoaim analyze --input $InputPath --model $Model --out artifacts/analysis }
    "benchmark" { & $python -m valoaim benchmark --input $InputPath --model $Model --input-size 640 }
}
