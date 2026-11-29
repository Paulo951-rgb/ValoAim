#!/usr/bin/env bash
# ValoAim v3 — development setup on Linux/macOS.
# Screen/window capture is Windows-only; Linux uses video or the synthetic scene.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev,gui,onnx]"
QT_QPA_PLATFORM=offscreen python -m pytest tests/valoaim -q
python -m valoaim check
echo "Setup complete. Run: python -m valoaim gui"
