# AGENTS.md — repository knowledge

## Purpose and scope
AimLab is a computer-vision aim-assist **research harness** for a developer-sanctioned
test shooter. It must never target commercial games or bypass anti-cheat. Aim
corrections leave the system only through `AimSink`; the official game input adapter
(`control/game_api.py`) is intentionally unimplemented because its API spec is unknown.

## Golden rules
- Never claim a feature works before it is tested. No fabricated metrics.
- Windows-only pieces (WGC/DXGI capture, game input) raise
  `NotValidatedOnTargetError`; do not replace them with fake implementations.
- `src/aimlab/contracts.py` is the authoritative interface. Update
  `docs/05-interface-contracts.md` before changing a contract.
- Coordinates: top-left origin, `(x, y, w, h)` px. Timestamps: monotonic seconds.
  Confidence in `[0,1]`. Mouse deltas in counts.
- `counts_per_degree == 0` means uncalibrated ⇒ `counts is None` ⇒ no command applied.

## Commands
```bash
pytest -q                                   # 184 tests (175 headless + 9 GUI)
python -m aimlab.cli validate               # 27 checks -> docs/validation-report.*
python -m aimlab.cli benchmark              # 10 scenarios -> benchmarks/bench-*
python -m aimlab.cli controllers            # -> docs/controller-comparison.md
python -m aimlab.cli run static --frames 60
python -m aimlab.cli hardware
python -m aimlab.gui                        # desktop app (QT_QPA_PLATFORM=offscreen on headless Linux)
```

## Layout
- `pipeline.py` — synchronous single-frame integration (`process_frame`) + `run`.
- `runner.py` — threaded capture/process with `LatestSlot` (latest-wins, bounded).
- `evaluation.py` — scenario measurement vs ground truth (used by validation+bench).
- `sim/scenarios.py` — the 10 mandatory scenarios.
- `capture/synthetic.py`, `capture/replay.py` — real frame producers; `windows.py` stubs.
- `detection/color_blob.py` — real CV for synthetic; `yolo_onnx.py` — adapter, post-proc and fixture inference tested.
- `gui/` — PySide6 desktop app; `RunWorker`/`BenchmarkWorker` run off the GUI thread; all displayed metrics come from real snapshots.

## Environment of record
Headless Linux, CPU only, no display/GPU/game. Benchmark numbers are synthetic Linux
CPU numbers; re-measure on the Windows target before quoting them. GUI tests use the
offscreen Qt platform; Windows visual/DPI validation remains open.
