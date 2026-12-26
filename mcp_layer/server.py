"""SmartIDE MCP Server exposing 8 approved IDE tools (Module 5).

Run standalone:
    python -m mcp_layer.server

Uses FastMCP when `mcp` package is installed; all 8 tool functions are also
directly callable by SmartIDE's AIToolGateway.
"""

from __future__ import annotations

import ast
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "dist", "build"}
_TERMINAL_LOG_BUFFER: List[str] = []


def record_terminal_output(text: str) -> None:
    if text:
        _TERMINAL_LOG_BUFFER.append(text)
        if len(_TERMINAL_LOG_BUFFER) > 200:
            del _TERMINAL_LOG_BUFFER[:-200]


def _safe_resolve(base: str, rel_path: str) -> Path:
    root = Path(base).resolve()
    target = (root / rel_path).resolve()
    if target != root and root not in target.parents:
        raise ValueError("Path escapes workspace root.")
    return target


# --- The 8 Approved SmartIDE MCP Tools ---
def read_project_file(path: str, project_root: str = ".") -> str:
    """Read UTF-8 text from a file inside the workspace."""
    target = _safe_resolve(project_root, path)
    if not target.is_file():
        return f"File not found: {path}"
    return target.read_text(encoding="utf-8", errors="replace")[:20000]


def search_project(query: str, project_root: str = ".") -> List[str]:
    """Search for text across Python/text files inside the workspace."""
    root = Path(project_root).resolve()
    hits: List[str] = []
    q = query.lower()
    for cur, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_DIRS]
        for fn in sorted(filenames):
            if not fn.endswith((".py", ".sql", ".md", ".json", ".txt")):
                continue
            fp = Path(cur) / fn
            try:
                for i, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                    if q in line.lower():
                        hits.append(f"{fp.relative_to(root)}:{i}: {line.strip()[:120]}")
                        if len(hits) >= 50:
                            return hits
            except OSError:
                continue
    return hits


def run_python_tests(project_root: str = ".") -> str:
    """Discover and run tests using pytest (if installed) or unittest."""
    root = Path(project_root).resolve()
    try:
        res = subprocess.run([sys.executable, "-m", "unittest", "discover", "-v"], cwd=str(root), capture_output=True, text=True, timeout=60)
        return (res.stdout + res.stderr)[:8000]
    except Exception as e:
        return f"Test execution error: {e}"


def get_database_schema(db_path: str = "app.db") -> Dict[str, List[str]]:
    """Return table -> column descriptions for a SQLite database."""
    p = Path(db_path)
    if not p.is_file():
        return {"error": [f"Database not found: {db_path}"]}
    conn = sqlite3.connect(str(p))
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
        schema: Dict[str, List[str]] = {}
        for tbl in tables:
            cols = conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()
            schema[tbl] = [f"{c[1]} {c[2]}" + (" PK" if c[5] else "") for c in cols]
        return schema
    finally:
        conn.close()


def analyze_code(path: str, project_root: str = ".") -> str:
    """Run AST syntax & security/quality audit on a Python file."""
    from panels.ai_templates import rich_local_reply

    source = read_project_file(path, project_root)
    return rich_local_reply("audit security bugs", {"filename": path, "content": source})


def get_git_status(project_root: str = ".") -> str:
    """Return porcelain Git status for the workspace."""
    try:
        res = subprocess.run(["git", "status", "--short", "--branch"], cwd=project_root, capture_output=True, text=True, timeout=10)
        return (res.stdout or res.stderr).strip()
    except Exception as e:
        return f"Git unavailable: {e}"


def prepare_deployment(project_root: str = ".") -> dict:
    """Run project detection and readiness checks without deploying."""
    from deploy.engine import DeploymentManager

    return DeploymentManager(project_root).plan()


def get_terminal_output() -> str:
    """Return recent SmartShell output captured by SmartIDE."""
    return "".join(_TERMINAL_LOG_BUFFER)[-6000:]


APPROVED_TOOLS = {
    "read_project_file": (read_project_file, "Read workspace file safely", False),
    "search_project": (search_project, "Search text across workspace files", False),
    "run_python_tests": (run_python_tests, "Run project unittest suite", True),
    "get_database_schema": (get_database_schema, "Inspect SQLite tables and columns", False),
    "analyze_code": (analyze_code, "Audit Python file for bugs/security", False),
    "get_git_status": (get_git_status, "Read Git branch and status", False),
    "prepare_deployment": (prepare_deployment, "Generate deployment plan & readiness report", False),
    "get_terminal_output": (get_terminal_output, "Read recent SmartShell output", False),
}


def main() -> None:
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:
        print("Install `mcp` to run standalone MCP server: pip install mcp", file=sys.stderr)
        sys.exit(1)

    mcp = FastMCP("SmartIDE MCP Server")
    for name, (fn, _desc, _approval) in APPROVED_TOOLS.items():
        mcp.tool(name=name)(fn)
    mcp.run()


if __name__ == "__main__":
    main()
