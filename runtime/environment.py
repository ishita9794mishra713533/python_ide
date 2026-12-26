"""Runtime managers: Interpreter, Venv, Package, CommandParser, and plain-English explanations."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Tuple


COMMAND_EXPLANATIONS = {
    "python": "Runs the Python interpreter on a script or module.",
    "pip": "Installs, upgrades, or lists Python packages.",
    "git": "Runs Git version control commands (status, commit, push, pull, branch).",
    "cd": "Changes the current working directory in SmartShell.",
    "ls": "Lists files and folders in the current directory.",
    "dir": "Lists files and folders in the current directory (Windows).",
    "pytest": "Runs automated Python tests using pytest.",
    "ruff": "Formats or lints Python code with Ruff.",
    "bandit": "Runs static Python security checks with Bandit.",
    "docker": "Builds or runs containers using Docker.",
    "ssh": "Connects securely to a remote machine over SSH.",
    "rm": "CAUTION: Permanently deletes files/folders.",
    "del": "CAUTION: Permanently deletes files (Windows).",
    "rmdir": "CAUTION: Removes directories.",
}

DESTRUCTIVE_TOKENS = {"rm", "del", "rmdir", "rd", "format", "shutdown", "git push --force", "reset --hard"}


def explain_command(command_line: str) -> str:
    """Return a concise plain-English explanation of a shell command."""
    cmd = command_line.strip()
    if not cmd:
        return "Empty command."
    low = cmd.lower()
    if "rm -rf" in low or "reset --hard" in low or "push --force" in low:
        return "CAUTION: This command can permanently discard files or Git history. Review before running."
    head = cmd.split()[0].lower()
    return COMMAND_EXPLANATIONS.get(head, f"Executes `{head}` in the system shell.")


def is_destructive_command(command_line: str) -> bool:
    low = command_line.strip().lower()
    if not low:
        return False
    parts = low.split()
    return parts[0] in {"rm", "del", "rmdir", "rd", "format", "shutdown"} or any(
        tok in low for tok in ("git push --force", "reset --hard", "drop table")
    )


class CommandParser:
    """Parses shell command strings safely into (program, args)."""

    @staticmethod
    def parse(command_line: str) -> Tuple[str, List[str]]:
        try:
            tokens = shlex.split(command_line, posix=(os.name != "nt"))
        except ValueError:
            tokens = command_line.strip().split()
        if not tokens:
            return "", []
        return tokens[0], tokens[1:]


class InterpreterManager:
    """Discovers available Python interpreters (system, active, project venv)."""

    @staticmethod
    def discover(project_root: Optional[Path] = None) -> List[str]:
        found: List[str] = [sys.executable]
        if project_root:
            for venv_name in (".venv", "venv", "env"):
                cand = project_root / venv_name / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
                if cand.is_file():
                    found.insert(0, str(cand.resolve()))
        for name in ("python", "python3"):
            p = shutil.which(name)
            if p and str(Path(p).resolve()) not in found:
                found.append(str(Path(p).resolve()))
        return found


class VenvManager:
    """Creates and locates project virtual environments."""

    @staticmethod
    def get_project_venv(project_root: Path, name: str = ".venv") -> Optional[Path]:
        target = project_root / name
        return target if target.is_dir() else None

    @staticmethod
    def create_venv(project_root: Path, name: str = ".venv") -> Tuple[bool, str]:
        target = project_root / name
        try:
            res = subprocess.run([sys.executable, "-m", "venv", str(target)], capture_output=True, text=True, timeout=120)
            if res.returncode == 0:
                return True, f"Created virtual environment at {target}"
            return False, (res.stderr or res.stdout).strip()
        except Exception as e:
            return False, str(e)


class PackageManager:
    """Thin wrapper for pip list / install commands."""

    @staticmethod
    def build_install_cmd(packages: List[str], interpreter: Optional[str] = None) -> str:
        py = interpreter or sys.executable
        return f'"{py}" -m pip install ' + " ".join(packages)
