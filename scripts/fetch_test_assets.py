#!/usr/bin/env python3
"""Download optional real-data assets for manual integration tests.

The files are not part of the source tree. Check each model licence before
redistributing it. Usage:
    python scripts/fetch_test_assets.py --out /tmp/aimlab-assets
"""

from __future__ import annotations

import argparse
import hashlib
import urllib.request
from pathlib import Path

ASSETS = {
    "yolo11n.onnx": (
        "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.onnx",
        "634279b40c07c6391472c51ad45b81ebc48706a9a1fe72dd3396322acd0c053b",
    ),
    "yolo11n-pose.onnx": (
        "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n-pose.onnx",
        "93e2866b0ce678f99b4dd88af0c12e9ea2edf079a361dc2ecbc6226b77ff6408",
    ),
    "bus.jpg": (
        "https://ultralytics.com/images/bus.jpg",
        "c02019c4979c191eb739ddd944445ef408dad5679acab6fd520ef9d434bfbc63",
    ),
    "vtest.avi": (
        "https://raw.githubusercontent.com/opencv/opencv/master/samples/data/vtest.avi",
        "45cddc9490be69345cbdab64ca583be65987e864ca408038e648db99e10516cf",
    ),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/tmp/aimlab-assets")
    parser.add_argument("--no-verify", action="store_true", help="skip SHA-256 verification")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failed = False
    for name, (url, expected) in ASSETS.items():
        dest = out / name
        if not (dest.is_file() and dest.stat().st_size > 0):
            print(f"download {url}")
            with urllib.request.urlopen(url, timeout=120) as response, dest.open("wb") as fh:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
        actual = sha256(dest)
        ok = args.no_verify or actual == expected
        print(f"{'ok' if ok else 'MISMATCH'} {dest} {dest.stat().st_size} bytes sha256={actual}")
        if not ok:
            print(f"  expected sha256={expected}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
