"""Lightweight Terminal Extension Manager for SmartIDE.

Supports built-in utility commands and user-defined `.py` extensions placed in:
  - ~/.smartide/extensions/
  - <project>/.smartide/extensions/

Each extension file only needs:
    EXTENSION_NAME = "My Ext"
    EXTENSION_DESC = "Short description"
    COMMANDS = {"mycmd": lambda args, cwd: "output text"}
"""

from __future__ import annotations

import importlib.util
import json
import os
import platform
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from utils.constants import APP_DATA_DIR
from utils.logger import get_logger

logger = get_logger("terminal_extensions")

CommandHandler = Callable[[List[str], str], str]

USER_EXTENSIONS_DIR = APP_DATA_DIR / "extensions"
TEMPLATE_EXTENSION = '''"""Custom SmartIDE Terminal Extension."""

EXTENSION_NAME = "{name}"
EXTENSION_DESC = "Custom terminal command extension"


def greet(args, cwd):
    who = " ".join(args) if args else "Developer"
    return f"Hello, {{who}}! Working dir: {{cwd}}"


COMMANDS = {{
    "{cmd}": greet,
}}
'''


@dataclass
class ExtensionInfo:
    """Metadata and registered commands for a single terminal extension."""

    id: str
    name: str
    description: str
    source: str  # "builtin" or file path
    enabled: bool = True
    commands: Dict[str, CommandHandler] = field(default_factory=dict)
    error: str = ""


class TerminalExtensionManager:
    """Discovers, enables/disables, and executes terminal extensions."""

    def __init__(self, settings=None, project_path: Optional[Path] = None):
        self.settings = settings
        self.project_path = project_path
        self.extensions: Dict[str, ExtensionInfo] = {}
        self.reload()

    def set_project_path(self, path: Optional[Path | str]) -> None:
        self.project_path = Path(path).resolve() if path else None
        self.reload()

    # ------------------------------------------------------------------
    # Enable / Disable persistence
    # ------------------------------------------------------------------
    def _disabled_set(self) -> set[str]:
        if not self.settings:
            return set()
        raw = self.settings.get("terminal/disabled_extensions", [])
        if isinstance(raw, str):
            try:
                return set(json.loads(raw))
            except Exception:
                return set()
        return set(raw or [])

    def _save_disabled_set(self, disabled: set[str]) -> None:
        if self.settings:
            self.settings.set("terminal/disabled_extensions", json.dumps(sorted(disabled)))

    def set_enabled(self, ext_id: str, enabled: bool) -> None:
        disabled = self._disabled_set()
        if enabled:
            disabled.discard(ext_id)
        else:
            disabled.add(ext_id)
        self._save_disabled_set(disabled)
        if ext_id in self.extensions:
            self.extensions[ext_id].enabled = enabled

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------
    def reload(self) -> None:
        self.extensions.clear()
        disabled = self._disabled_set()

        # 1. Built-in extensions
        for ext in self._build_builtins():
            ext.enabled = ext.id not in disabled
            self.extensions[ext.id] = ext

        # 2. User extensions directory
        USER_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
        scan_dirs = [USER_EXTENSIONS_DIR]
        if self.project_path:
            proj_ext_dir = self.project_path / ".smartide" / "extensions"
            if proj_ext_dir.is_dir():
                scan_dirs.append(proj_ext_dir)

        for folder in scan_dirs:
            for py_file in sorted(folder.glob("*.py")):
                if py_file.name.startswith("_"):
                    continue
                ext = self._load_file_extension(py_file)
                ext.enabled = ext.id not in disabled
                self.extensions[ext.id] = ext

    def _build_builtins(self) -> List[ExtensionInfo]:
        def cmd_sysinfo(_args: List[str], cwd: str) -> str:
            lines = [
                f"OS      : {platform.system()} {platform.release()} ({platform.machine()})",
                f"Python  : {platform.python_version()} ({sys.executable})",
                f"CWD     : {cwd}",
            ]
            try:
                import psutil

                mem = psutil.virtual_memory()
                lines.append(f"CPU     : {psutil.cpu_count()} cores ({psutil.cpu_percent(interval=0.1)}%)")
                lines.append(f"Memory  : {mem.used // (1024**2)} MB / {mem.total // (1024**2)} MB ({mem.percent}%)")
            except Exception:
                pass
            return "\n".join(lines)

        def cmd_jsonfmt(args: List[str], cwd: str) -> str:
            if not args:
                return "Usage: jsonfmt <file.json>  OR  jsonfmt '{\"a\":1}'"
            raw = " ".join(args)
            candidate = Path(cwd) / raw
            if candidate.is_file():
                text = candidate.read_text(encoding="utf-8")
            else:
                text = raw
            try:
                return json.dumps(json.loads(text), indent=2, ensure_ascii=False)
            except Exception as e:
                return f"Invalid JSON: {e}"

        def cmd_tree(args: List[str], cwd: str) -> str:
            root = Path(cwd)
            max_depth = int(args[0]) if args and args[0].isdigit() else 2
            skip = {".git", "__pycache__", ".venv", "venv", "node_modules"}
            out = [f"{root.name}/"]

            def walk(folder: Path, prefix: str, depth: int) -> None:
                if depth > max_depth:
                    return
                try:
                    entries = sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
                except PermissionError:
                    return
                entries = [e for e in entries if e.name not in skip][:40]
                for i, entry in enumerate(entries):
                    connector = "└── " if i == len(entries) - 1 else "├── "
                    suffix = "/" if entry.is_dir() else ""
                    out.append(f"{prefix}{connector}{entry.name}{suffix}")
                    if entry.is_dir():
                        walk(entry, prefix + ("    " if i == len(entries) - 1 else "│   "), depth + 1)

            walk(root, "", 1)
            return "\n".join(out)

        def cmd_venv(args: List[str], cwd: str) -> str:
            root = Path(cwd)
            name = args[0] if args else ".venv"
            target = root / name
            if target.exists():
                py = target / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
                return f"Venv exists: {target}\nInterpreter: {py}"
            return (
                f"To create a venv here, run:\n"
                f"  python -m venv {name}\n"
                f"Then activate with:\n"
                f"  {name}\\Scripts\\activate  (Windows)  |  source {name}/bin/activate  (macOS/Linux)"
            )

        def cmd_ext(_args: List[str], _cwd: str) -> str:
            lines = ["Installed Terminal Extensions:"]
            for ext in self.extensions.values():
                status = "ON " if ext.enabled else "OFF"
                cmds = ", ".join(ext.commands.keys()) or "(none)"
                lines.append(f"  [{status}] {ext.name} — commands: {cmds}")
            return "\n".join(lines)

        def cmd_pydantic_info(_args: List[str], _cwd: str) -> str:
            import importlib.metadata

            lines = []
            for pkg, hint in [
                ("pydantic", "pip install pydantic"),
                ("pydantic-ai", "pip install pydantic-ai"),
                ("openai", "optional"),
            ]:
                try:
                    ver = importlib.metadata.version(pkg)
                    lines.append(f"{pkg:<12}: {ver} (installed)")
                except importlib.metadata.PackageNotFoundError:
                    lines.append(f"{pkg:<12}: NOT installed  ({hint})")
            return "\n".join(lines)

        return [
            ExtensionInfo(
                id="builtin.sysinfo",
                name="System Info",
                description="Shows OS, Python, CPU, memory, and CWD (cmd: sysinfo)",
                source="builtin",
                commands={"sysinfo": cmd_sysinfo},
            ),
            ExtensionInfo(
                id="builtin.jsonfmt",
                name="JSON Formatter",
                description="Pretty-prints JSON files or inline JSON (cmd: jsonfmt)",
                source="builtin",
                commands={"jsonfmt": cmd_jsonfmt},
            ),
            ExtensionInfo(
                id="builtin.tree",
                name="Project Tree",
                description="Displays a clean directory tree (cmd: tree [depth])",
                source="builtin",
                commands={"tree": cmd_tree},
            ),
            ExtensionInfo(
                id="builtin.venv",
                name="Venv Helper",
                description="Checks or prints setup commands for virtualenvs (cmd: venv)",
                source="builtin",
                commands={"venv": cmd_venv},
            ),
            ExtensionInfo(
                id="builtin.pydantic",
                name="Pydantic AI Status",
                description="Checks pydantic / pydantic-ai / openai versions (cmd: pai)",
                source="builtin",
                commands={"pai": cmd_pydantic_info},
            ),
            ExtensionInfo(
                id="builtin.extlist",
                name="Extension Registry",
                description="Lists installed terminal extensions & commands (cmd: ext)",
                source="builtin",
                commands={"ext": cmd_ext},
            ),
        ]

    def _load_file_extension(self, file_path: Path) -> ExtensionInfo:
        ext_id = f"file.{file_path.stem}"
        try:
            spec = importlib.util.spec_from_file_location(f"smartide_ext_{file_path.stem}", file_path)
            if not spec or not spec.loader:
                return ExtensionInfo(ext_id, file_path.stem, "Invalid module", str(file_path), error="Cannot load spec")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            name = str(getattr(module, "EXTENSION_NAME", file_path.stem))
            desc = str(getattr(module, "EXTENSION_DESC", f"Loaded from {file_path.name}"))
            raw_cmds = getattr(module, "COMMANDS", {})
            cmds = {str(k): v for k, v in raw_cmds.items() if callable(v)} if isinstance(raw_cmds, dict) else {}
            return ExtensionInfo(ext_id, name, desc, str(file_path), commands=cmds)
        except Exception as e:
            logger.warning("Failed to load extension %s: %s", file_path, e)
            return ExtensionInfo(ext_id, file_path.stem, "Failed to load", str(file_path), enabled=False, error=str(e))

    # ------------------------------------------------------------------
    # Execution & Management
    # ------------------------------------------------------------------
    def try_execute(self, command_line: str, cwd: str) -> Tuple[bool, str]:
        """Execute a matching enabled extension command. Returns (handled, output)."""
        parts = command_line.strip().split()
        if not parts:
            return False, ""
        cmd, args = parts[0], parts[1:]

        for ext in self.extensions.values():
            if not ext.enabled:
                continue
            handler = ext.commands.get(cmd)
            if handler:
                try:
                    result = handler(args, cwd)
                    return True, "" if result is None else str(result)
                except Exception as e:
                    return True, f"[Extension '{ext.name}' error]: {e}"
        return False, ""

    def list_extensions(self) -> List[ExtensionInfo]:
        return list(self.extensions.values())

    def create_extension_file(self, name: str) -> Path:
        """Create a new user terminal extension template file."""
        USER_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
        slug = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in name.strip().lower()).strip("_") or "custom_ext"
        path = USER_EXTENSIONS_DIR / f"{slug}.py"
        if not path.exists():
            path.write_text(TEMPLATE_EXTENSION.format(name=name.strip() or slug, cmd=slug), encoding="utf-8")
        self.reload()
        return path

    def remove_extension_file(self, ext_id: str) -> Tuple[bool, str]:
        ext = self.extensions.get(ext_id)
        if not ext or ext.source == "builtin":
            return False, "Built-in extensions cannot be removed (disable instead)."
        try:
            Path(ext.source).unlink(missing_ok=True)
            self.reload()
            return True, f"Removed {ext.name}."
        except Exception as e:
            return False, str(e)
