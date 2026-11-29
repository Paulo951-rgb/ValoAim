"""Desktop application entry point."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox

from aimlab.config.loader import load_config
from aimlab.gui.controller import AimLabController
from aimlab.gui.main_window import MainWindow
from aimlab.gui.theme import apply_theme
from aimlab.logging.setup import configure_logging
from aimlab.paths import ensure_user_config, logs_dir, user_config_dir

_log = logging.getLogger("aimlab.gui.app")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AimLab desktop research harness")
    parser.add_argument("--config", default="", help="YAML config path (default: user profile)")
    parser.add_argument("--no-onboarding", action="store_true", help="Skip the first-run dialog")
    parser.add_argument("--reset-onboarding", action="store_true", help="Show onboarding again")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config_path = Path(args.config) if args.config else ensure_user_config()
    try:
        cfg = load_config(config_path)
    except Exception as exc:  # noqa: BLE001
        # The GUI may not exist yet; print a clear terminal error and return non-zero.
        print(f"Cannot load configuration {config_path}: {exc}", file=sys.stderr)
        return 2

    log_file = cfg.logging.file or str(logs_dir() / "aimlab.log")
    configure_logging(cfg.logging.level, log_file)
    _log.info("starting AimLab GUI; config=%s", config_path)

    app = QApplication.instance() or QApplication(sys.argv[:1])
    apply_theme(app)
    try:
        controller = AimLabController(config_path)
        window = MainWindow(controller, show_onboarding=False)
        window.show()
        marker = user_config_dir() / ".onboarding-done"
        first_run = not marker.exists() and not args.no_onboarding
        if args.reset_onboarding:
            first_run = True
        if first_run:
            skip = window.show_onboarding()
            if not skip:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text("shown\n", encoding="utf-8")
        return app.exec()
    except Exception as exc:  # noqa: BLE001
        _log.exception("GUI startup failed")
        QMessageBox.critical(None, "AimLab failed to start", f"{type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
