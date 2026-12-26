"""Beginner Learning & Project Intelligence helpers (Module 11)."""

from __future__ import annotations

import ast
import importlib.util
import os
import sys
from pathlib import Path
from typing import Dict, List

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "dist", "build"}
STDLIB = getattr(sys, "stdlib_module_names", set())

LEARNING_RESOURCES: Dict[str, str] = {
    "Python Official Tutorial": "https://docs.python.org/3/tutorial/",
    "PySide6 / Qt for Python": "https://doc.qt.io/qtforpython-6/",
    "Pydantic & Pydantic AI": "https://docs.pydantic.dev/",
    "Gemini API Docs": "https://ai.google.dev/gemini-api/docs",
    "Supabase Docs": "https://supabase.com/docs",
    "n8n Automation Docs": "https://docs.n8n.io/",
    "Git Handbook": "https://docs.github.com/en/get-started",
}


def explain_code_line_by_line(source: str, max_lines: int = 40) -> str:
    """Return simple beginner-friendly line-by-line explanations of Python code."""
    out: List[str] = []
    for idx, raw in enumerate(source.splitlines()[:max_lines], 1):
        s = raw.strip()
        if not s:
            continue
        if s.startswith("#"):
            note = "Comment (human note ignored by Python)"
        elif s.startswith("import ") or s.startswith("from "):
            note = "Imports a library/module so you can reuse its code"
        elif s.startswith("def "):
            note = f"Defines a reusable function `{s[4:].split('(')[0]}`"
        elif s.startswith("class "):
            note = f"Defines a blueprint/class `{s[6:].split('(')[0].rstrip(':')}`"
        elif s.startswith("if ") or s.startswith("elif "):
            note = "Makes a decision based on a True/False condition"
        elif s.startswith("else:"):
            note = "Runs when the `if` condition above was False"
        elif s.startswith("for ") or s.startswith("while "):
            note = "Repeats a block of code in a loop"
        elif s.startswith("try:"):
            note = "Starts a protected block that catches errors safely"
        elif s.startswith("except"):
            note = "Handles an error if something inside `try:` fails"
        elif s.startswith("return"):
            note = "Sends a result back to whoever called this function"
        elif "print(" in s:
            note = "Displays output text in the terminal"
        elif "=" in s and not s.startswith("=="):
            var = s.split("=", 1)[0].strip()
            note = f"Stores a value in variable `{var}`"
        else:
            note = "Executes this statement"
        out.append(f"**L{idx}**: `{s}`\n  → {note}")
    return "\n".join(out) or "Open a Python file to see a line-by-line explanation."


def detect_missing_dependencies(project_root: Path) -> List[str]:
    """Scan Python imports and list third-party modules not installed in current Python."""
    imports: set[str] = set()
    for root, dirnames, filenames in os.walk(project_root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_DIRS]
        for fn in filenames:
            if not fn.endswith(".py"):
                continue
            try:
                tree = ast.parse((Path(root) / fn).read_text(encoding="utf-8", errors="ignore"))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        imports.add(a.name.split(".")[0])
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    imports.add(node.module.split(".")[0])

    # Exclude local packages/modules inside project_root
    local_names = {p.stem for p in project_root.iterdir()}
    missing = []
    for mod in sorted(imports):
        if mod in STDLIB or mod in local_names or mod.startswith("_"):
            continue
        if importlib.util.find_spec(mod) is None:
            missing.append(mod)
    return missing


def generate_readme(project_root: Path) -> str:
    """Generate a rich, structured README.md from actual project files & AST metadata."""
    root = project_root.resolve()
    py_files: List[Path] = []
    dirs: List[str] = []
    for entry in sorted(root.iterdir()):
        if entry.is_dir() and entry.name not in SKIP_DIRS and not entry.name.startswith("."):
            dirs.append(entry.name)
    for cur, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in sorted(filenames):
            if fn.endswith(".py"):
                py_files.append(Path(cur) / fn)

    entry_file = next((c for c in ("main.py", "app.py", "server.py", "run.py") if (root / c).is_file()), None)
    run_cmd = f"python {entry_file}" if entry_file else "python <script>.py"

    # Parse module docstrings and top-level classes/functions
    module_rows: List[str] = []
    total_lines = 0
    for fp in py_files[:35]:
        rel = str(fp.relative_to(root)).replace("\\", "/")
        try:
            src = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        total_lines += len(src.splitlines())
        summary = ""
        symbols = []
        try:
            tree = ast.parse(src)
            doc = (ast.get_docstring(tree) or "").splitlines()
            summary = doc[0].strip() if doc else ""
            for node in tree.body:
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                    symbols.append(node.name)
        except SyntaxError:
            summary = "(syntax error)"
        sym_txt = f" — `{', '.join(symbols[:4])}`" if symbols else ""
        module_rows.append(f"| `{rel}` | {summary or 'Python module'}{sym_txt} |")

    req_file = root / "requirements.txt"
    deps: List[str] = []
    if req_file.is_file():
        deps = [
            l.strip()
            for l in req_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            if l.strip() and not l.startswith("#")
        ]

    lines = [
        f"# {root.name}",
        "",
        f"Auto-generated by **SmartIDE Project Intelligence** ({len(py_files)} Python files, ~{total_lines} lines).",
        "",
        "## Quick Start",
        "",
        "```bash",
    ]
    if deps:
        lines.append("pip install -r requirements.txt")
    lines.extend([
        run_cmd,
        "```",
        "",
    ])
    if dirs:
        lines.append("## Structure")
        lines.append("")
        lines.extend(f"- **`{d}/`**" for d in dirs[:18])
        lines.append("")
    if deps:
        lines.append("## Dependencies")
        lines.append("")
        lines.extend(f"- `{d}`" for d in deps[:20])
        lines.append("")
    lines.extend([
        "## Modules",
        "",
        "| File | Purpose / Key Symbols |",
        "| :--- | :--- |",
    ])
    lines.extend(module_rows or ["| `(no .py files yet)` | Add Python files to populate |"])
    return "\n".join(lines) + "\n"


def scan_architecture(project_root: Path) -> tuple[List[tuple[str, int]], List[tuple[str, str]]]:
    """Return (nodes, edges) where nodes=[(pkg, py_count)] and edges=[(src_pkg, dst_pkg)]."""
    root = project_root.resolve()
    pkgs = sorted(
        p.name for p in root.iterdir()
        if p.is_dir() and p.name not in SKIP_DIRS and not p.name.startswith(".")
    )
    pkg_set = set(pkgs)
    nodes: List[tuple[str, int]] = []
    edges: set[tuple[str, str]] = set()

    root_py = list(root.glob("*.py"))
    if root_py:
        nodes.append((root.name, len(root_py)))
        for fp in root_py:
            _collect_edges(fp, root.name, pkg_set, edges)

    for pkg in pkgs[:16]:
        files = list((root / pkg).rglob("*.py"))
        files = [f for f in files if not any(part in SKIP_DIRS for part in f.parts)]
        nodes.append((pkg, len(files)))
        for fp in files:
            _collect_edges(fp, pkg, pkg_set, edges)

    return nodes, sorted(edges)


def _collect_edges(fp: Path, src_name: str, pkg_set: set[str], edges: set[tuple[str, str]]) -> None:
    try:
        tree = ast.parse(fp.read_text(encoding="utf-8", errors="ignore"))
    except (SyntaxError, OSError):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                if top in pkg_set and top != src_name:
                    edges.add((src_name, top))
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            top = node.module.split(".")[0]
            if top in pkg_set and top != src_name:
                edges.add((src_name, top))


def generate_architecture_mermaid(project_root: Path) -> str:
    """Generate a Mermaid flowchart showing real package nodes and import dependencies."""
    root = project_root.resolve()
    nodes, edges = scan_architecture(root)
    lines = [
        f"# Architecture Diagram — {root.name}",
        "",
        "```mermaid",
        "flowchart TD",
    ]
    for name, count in nodes:
        nid = name.replace("-", "_").replace(" ", "_")
        lines.append(f'    {nid}["{name} ({count} .py)"]')
    for src, dst in edges:
        sid = src.replace("-", "_").replace(" ", "_")
        did = dst.replace("-", "_").replace(" ", "_")
        lines.append(f"    {sid} --> {did}")
    if not edges and len(nodes) > 1:
        rn = nodes[0][0].replace("-", "_").replace(" ", "_")
        for name, _c in nodes[1:]:
            lines.append(f"    {rn} --> {name.replace('-', '_').replace(' ', '_')}")
    lines.append("```")
    if edges:
        lines.append("")
        lines.append("## Detected Module Dependencies")
        lines.extend(f"- `{s}` → `{d}`" for s, d in edges[:30])
    return "\n".join(lines) + "\n"
