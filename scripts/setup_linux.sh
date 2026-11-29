#!/usr/bin/env bash
# AimLab — development setup on Linux/macOS (no GPU assumed).
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev,gui,onnx]"
QT_QPA_PLATFORM=offscreen pytest -q
python -m aimlab.cli validate
python -m aimlab.cli benchmark
echo "Setup complete."
