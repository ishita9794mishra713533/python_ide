"""Non-GUI manager for automatic database setup injection and package checks."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from database.db_setup_templates import DatabaseSetupSpec
from utils.logger import get_logger

logger = get_logger("db_setup_manager")

# Priority order used when searching a project folder for its main server file
MAIN_SERVER_CANDIDATES: Tuple[str, ...] = (
    "app.py",
    "main.py",
    "server.py",
    "run.py",
    "manage.py",
    "wsgi.py",
)

# Maps pip package names to their Python import module names
PACKAGE_IMPORT_MAP: Dict[str, str] = {
    "sqlalchemy": "sqlalchemy",
    "psycopg2-binary": "psycopg2",
    "psycopg2": "psycopg2",
}

_MAIN_GUARD_PATTERN = re.compile(
    r'^[ \t]*if[ \t]+__name__[ \t]*==[ \t]*["\']__main__["\'][ \t]*:',
    re.MULTILINE,
)


class DBSetupManager:
    """Handles server file detection, safe code injection, and package checks."""

    @staticmethod
    def detect_main_server_file(project_dir: Path | str) -> Optional[Path]:
        """Find the main server Python file inside project_dir, if one exists."""
        root = Path(project_dir).resolve()
        if not root.is_dir():
            return None

        for candidate in MAIN_SERVER_CANDIDATES:
            candidate_path = root / candidate
            if candidate_path.is_file():
                logger.info("Detected main server file: %s", candidate_path)
                return candidate_path
        return None

    @staticmethod
    def get_default_server_file(project_dir: Path | str) -> Path:
        """Return detected main server file, or default to '<project_dir>/app.py'."""
        root = Path(project_dir).resolve()
        detected = DBSetupManager.detect_main_server_file(root)
        return detected if detected is not None else (root / "app.py")

    @staticmethod
    def is_package_installed(package_name: str) -> bool:
        """Check whether a Python package is importable in the active environment."""
        module_name = PACKAGE_IMPORT_MAP.get(package_name.lower(), package_name)
        try:
            return importlib.util.find_spec(module_name) is not None
        except Exception as exc:
            logger.warning("Error checking package '%s': %s", package_name, exc)
            return False

    @staticmethod
    def get_missing_packages(packages: List[str]) -> List[str]:
        """Filter and return only packages that are not currently installed."""
        missing: List[str] = []
        for pkg in packages:
            if not DBSetupManager.is_package_installed(pkg):
                missing.append(pkg)
        return missing

    @staticmethod
    def build_pip_install_args(packages: List[str]) -> List[str]:
        """Build safe pip install arguments for QProcess using sys.executable."""
        return ["-m", "pip", "install", *packages]

    @staticmethod
    def _read_text(file_path: Path) -> str:
        """Read file content using UTF-8 with latin-1 fallback."""
        try:
            return file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return file_path.read_text(encoding="latin-1")

    @staticmethod
    def _compose_updated_content(existing_content: str, snippet: str) -> str:
        """Insert snippet cleanly without overwriting existing user code.

        - If file is empty, writes snippet directly.
        - If 'if __name__ == "__main__":' exists, inserts snippet right above it
          so models and init_db() are defined before the entry point runs.
        - Otherwise, appends snippet after two blank lines.
        """
        clean_snippet = snippet.strip() + "\n"
        if not existing_content.strip():
            return clean_snippet

        match = _MAIN_GUARD_PATTERN.search(existing_content)
        if match:
            before = existing_content[: match.start()].rstrip()
            after = existing_content[match.start() :]
            if before:
                return f"{before}\n\n\n{clean_snippet}\n\n{after}"
            return f"{clean_snippet}\n\n{after}"

        return f"{existing_content.rstrip()}\n\n\n{clean_snippet}"

    @staticmethod
    def inject_setup_code(
        server_file: Path | str,
        spec: DatabaseSetupSpec,
        create_if_missing: bool = True,
    ) -> Tuple[bool, str, str]:
        """Inject database setup code and dummy model into server_file.

        Returns:
            Tuple of (success, status, message) where status is one of:
            - "injected": Code written successfully.
            - "already_exists": Setup marker already present; file left untouched.
            - "error": Operation failed.
        """
        target = Path(server_file).resolve()

        try:
            if not target.exists():
                if not create_if_missing:
                    return False, "error", f"Server file does not exist:\n{target}"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(spec.code.strip() + "\n", encoding="utf-8")
                logger.info("Created %s with %s setup code.", target, spec.short_label)
                return (
                    True,
                    "injected",
                    f"Created '{target.name}' and added {spec.display_name} setup code.",
                )

            existing = DBSetupManager._read_text(target)
            if spec.marker and spec.marker in existing:
                logger.info("%s setup already present in %s.", spec.short_label, target)
                return (
                    True,
                    "already_exists",
                    f"{spec.display_name} setup is already present in '{target.name}'.",
                )

            updated = DBSetupManager._compose_updated_content(existing, spec.code)
            target.write_text(updated, encoding="utf-8")
            logger.info("Injected %s setup code into %s.", spec.short_label, target)
            return (
                True,
                "injected",
                f"Added {spec.display_name} setup code and dummy Student model to '{target.name}'.",
            )
        except PermissionError:
            msg = f"Permission denied writing to '{target}'."
            logger.error(msg)
            return False, "error", msg
        except Exception as exc:
            msg = f"Failed to inject {spec.short_label} setup code: {exc}"
            logger.error(msg)
            return False, "error", msg
