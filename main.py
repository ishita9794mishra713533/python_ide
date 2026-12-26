"""SmartIDE - Application Entry Point.

Initializes Qt application, window icon, crash logging, themes, and CLI flags.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import platform
import shutil
import sys
import traceback
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.icons import get_icon
from app.main_window import MainWindow
from app.settings import SettingsManager
from app.styles import DarkTheme
from utils.constants import APP_NAME, APP_VERSION
from utils.logger import setup_logger

logger = setup_logger()


def _install_crash_hook() -> None:
    """Log uncaught exceptions cleanly instead of crashing silently on Windows."""
    def _handle_exception(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("Uncaught exception:\n%s", details)
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _handle_exception


def _run_health_check() -> int:
    """Print a concise SmartIDE environment & plugin readiness report."""
    print(f"{APP_NAME} v{APP_VERSION} — Environment Check")
    print(f"  Python      : {platform.python_version()} ({sys.executable})")
    for pkg in ("PySide6", "pydantic", "google-genai", "google-antigravity", "supabase", "mcp", "pytest"):
        try:
            ver = importlib.metadata.version(pkg)
            print(f"  {pkg:<18}: {ver}")
        except importlib.metadata.PackageNotFoundError:
            print(f"  {pkg:<18}: not installed (optional)")
    print(f"  git         : {'found' if shutil.which('git') else 'missing'}")
    print(f"  ssh         : {'found' if shutil.which('ssh') else 'missing'}")
    return 0


def parse_args():
    parser = argparse.ArgumentParser(description=f"{APP_NAME} v{APP_VERSION} - Unified Python IDE")
    parser.add_argument("path", nargs="?", default=None, help="Initial project folder or file to open")
    parser.add_argument("--reset-project", action="store_true", help="Clear remembered project folder")
    parser.add_argument("--terminal", action="store_true", help="Open SmartShell terminal immediately on launch")
    parser.add_argument("--check", action="store_true", help="Print environment health check and exit")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.check:
        return _run_health_check()

    _install_crash_hook()
    logger.info("Starting %s v%s", APP_NAME, APP_VERSION)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setWindowIcon(get_icon("terminal"))
    app.setStyleSheet(DarkTheme.get_stylesheet())

    if args.reset_project:
        SettingsManager().clear_last_project()
        logger.info("Cleared last opened project path from settings.")

    initial_path = str(Path(args.path).resolve()) if args.path else None

    window = MainWindow(initial_path=initial_path, open_terminal=args.terminal)
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
