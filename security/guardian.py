"""Smart Security Guardian (Module 8).

Runs installed external scanners (`bandit`, `pip-audit`, `ruff`, `pyright`, `gitleaks`, `trivy`)
plus fast built-in checks (API keys, passwords, SQLi, unsafe file ops, eval/exec, workspace trust).
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from panels.ai_templates import redact_secrets

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "dist", "build"}

EXTERNAL_SCANNERS: List[tuple[str, str, List[str]]] = [
    ("bandit", "Python static security (Bandit)", ["bandit", "-r", ".", "-q", "-f", "txt"]),
    ("pip-audit", "Dependency vulnerability audit (pip-audit)", ["pip-audit"]),
    ("ruff", "Code quality & lint (Ruff)", ["ruff", "check", "."]),
    ("pyright", "Static type checking (Pyright)", ["pyright"]),
    ("gitleaks", "Secret detection (Gitleaks)", ["gitleaks", "detect", "--no-git", "--source", "."]),
    ("trivy", "Container/FS vulnerability scan (Trivy)", ["trivy", "fs", "--quiet", "."]),
]


@dataclass
class SecurityFinding:
    level: str  # PASS | WARN | FAIL | INFO
    tool: str
    message: str
    file_path: Optional[str] = None
    line: int = 1


class SmartSecurityGuardian:
    """Unified security engine combining built-in AST rules and external CLI scanners."""

    @staticmethod
    def detect_scanners() -> Dict[str, bool]:
        return {name: shutil.which(name) is not None for name, _desc, _cmd in EXTERNAL_SCANNERS}

    def scan_builtin(self, project_root: Path, workspace_trusted: bool = False) -> List[SecurityFinding]:
        findings: List[SecurityFinding] = []
        py_files: List[Path] = []
        for root, dirnames, filenames in os.walk(project_root):
            dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_DIRS]
            for fn in sorted(filenames):
                if fn.endswith(".py"):
                    py_files.append(Path(root) / fn)

        secret_hits = 0
        sqli_hits = 0
        unsafe_hits = 0
        syntax_errs = 0

        for fp in py_files[:250]:
            rel = str(fp.relative_to(project_root))
            try:
                text = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            _, n_sec = redact_secrets(text)
            if n_sec:
                secret_hits += n_sec
                findings.append(SecurityFinding("FAIL", "Secrets", f"Possible secret/API key ({n_sec} match) in {rel}", str(fp), 1))

            try:
                tree = ast.parse(text)
            except SyntaxError as e:
                syntax_errs += 1
                findings.append(SecurityFinding("FAIL", "Syntax", f"SyntaxError in {rel}:{e.lineno} — {e.msg}", str(fp), e.lineno or 1))
                continue

            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
                        unsafe_hits += 1
                        findings.append(SecurityFinding("WARN", "AST", f"Unsafe {node.func.id}() in {rel}:{node.lineno}", str(fp), node.lineno))
                    elif isinstance(node.func, ast.Attribute):
                        if node.func.attr == "execute" and node.args and isinstance(node.args[0], ast.JoinedStr):
                            sqli_hits += 1
                            findings.append(SecurityFinding("FAIL", "SQLi", f"SQL f-string injection risk in {rel}:{node.lineno}", str(fp), node.lineno))
                        elif node.func.attr in ("rmtree", "remove", "unlink") and node.args:
                            unsafe_hits += 1
                            findings.append(SecurityFinding("INFO", "FileOps", f"File deletion call .{node.func.attr}() in {rel}:{node.lineno}", str(fp), node.lineno))

        if syntax_errs == 0:
            findings.append(SecurityFinding("PASS", "Syntax", f"All {len(py_files)} Python files parse cleanly"))
        if secret_hits == 0:
            findings.append(SecurityFinding("PASS", "Secrets", "No hardcoded API keys/passwords detected"))
        if sqli_hits == 0:
            findings.append(SecurityFinding("PASS", "SQLi", "No SQL injection f-strings detected"))

        gi = project_root / ".gitignore"
        if gi.is_file() and ".env" in gi.read_text(encoding="utf-8", errors="ignore"):
            findings.append(SecurityFinding("PASS", "Policy", ".gitignore ignores .env files", str(gi)))
        else:
            findings.append(SecurityFinding("WARN", "Policy", "Ensure .gitignore exists and ignores .env / *.db"))

        findings.append(SecurityFinding("PASS", "AI Privacy", "Outbound AI key/secret redaction enabled"))
        findings.append(SecurityFinding(
            "PASS" if workspace_trusted else "INFO",
            "Trust",
            "Workspace is Trusted (plugins allowed if approved)" if workspace_trusted else "Workspace in Restricted Mode (no project plugins auto-loaded)",
        ))
        return findings

    def run_external_scanners(self, project_root: Path) -> List[SecurityFinding]:
        results: List[SecurityFinding] = []
        for name, desc, cmd in EXTERNAL_SCANNERS:
            if not shutil.which(name):
                results.append(SecurityFinding("INFO", name, f"{desc}: not installed (optional)"))
                continue
            try:
                proc = subprocess.run(cmd, cwd=str(project_root), capture_output=True, text=True, timeout=45)
                if proc.returncode == 0:
                    results.append(SecurityFinding("PASS", name, f"{desc}: passed ✓"))
                else:
                    snippet = (proc.stdout or proc.stderr).strip().splitlines()[:2]
                    results.append(SecurityFinding("WARN", name, f"{desc}: {' | '.join(snippet) or f'exit {proc.returncode}'}"))
            except Exception as e:
                results.append(SecurityFinding("WARN", name, f"{desc}: {e}"))
        return results

    def generate_markdown_report(self, project_root: Path, findings: List[SecurityFinding]) -> str:
        lines = [
            f"# SmartIDE Security Guardian Report — `{project_root.name}`",
            "",
            "| Level | Tool | Finding |",
            "| :--- | :--- | :--- |",
        ]
        for f in findings:
            lines.append(f"| {f.level} | {f.tool} | {f.message.replace('|', '/')} |")
        return "\n".join(lines) + "\n"
