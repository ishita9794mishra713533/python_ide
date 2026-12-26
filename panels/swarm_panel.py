"""Google Antigravity Swarm Studio panel for SmartIDE.

Runs a coordinated multi-agent swarm against the active file + goal:
- Uses parallel Gemini Interactions API workers when GEMINI_API_KEY is set (env/.env)
  or OpenAI-compatible/Ollama when selected.
- Automatically falls back to specialized parallel offline AST workers (architect,
  security reviewer, test engineer, optimizer) so it always delivers concrete results.
- Includes one-click export to Markdown tab and Antigravity SDK Swarm code scaffold.
"""

from __future__ import annotations

import ast
import datetime
import importlib.util
import json
import os
import urllib.request
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from panels.ai_templates import TEMPLATES, _audit_ast, generate_smart_tests, resolve_secret


DEFAULT_ROLES: List[Tuple[str, str, str]] = [
    ("architect", "Structure, modularity & dependencies", "Review module architecture, cohesion, imports, and design improvements."),
    ("reviewer", "Bugs, edge cases & security audit", "Find concrete bugs, edge cases, injection risks, and secret exposure with line numbers."),
    ("tester", "Runnable unit test generator", "Write practical unit tests covering normal inputs and edge cases."),
    ("optimizer", "Performance, loops & refactoring", "Identify slow patterns, long functions, complexity, and clean refactors."),
]


def _offline_role_report(role: str, goal: str, ctx: dict) -> str:
    """Specialized offline AST analysis tailored to each swarm worker role."""
    source = ctx.get("selection") or ctx.get("content", "")
    filename = os.path.basename(ctx.get("filename") or "Untitled.py")
    if not source.strip():
        return f"No code open in editor for @{role}."

    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return f"SyntaxError at line {e.lineno}: {e.msg}"

    if role == "tester":
        return generate_smart_tests(source, filename)

    findings = _audit_ast(tree, source)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]

    if role == "architect":
        lines = [
            f"File: `{filename}` ({len(source.splitlines())} lines, {len(imports)} imports, {len(classes)} classes, {len(funcs)} top-level funcs)",
            f"Goal context: {goal or 'General review'}",
        ]
        if classes:
            lines.append("Classes: " + ", ".join(f"{c.name} (L{c.lineno})" for c in classes))
        if funcs:
            lines.append("Functions: " + ", ".join(f"{f.name}() (L{f.lineno})" for f in funcs[:12]))
        if len(source.splitlines()) > 300:
            lines.append("Suggestion: File exceeds 300 lines — consider splitting cohesive submodules.")
        return "\n".join(lines)

    if role == "reviewer":
        sec_bug = [f for f in findings if any(tag in f for tag in ("[Bug]", "[Security]", "[Cleanup]"))]
        return "\n".join(sec_bug) if sec_bug else "✓ No obvious bugs, bare excepts, mutable defaults, SQL f-strings, or hardcoded secrets found."

    if role == "optimizer":
        perf = [f for f in findings if any(tag in f for tag in ("[Perf]", "[Refactor]", "[Style]"))]
        return "\n".join(perf) if perf else "✓ No nested-loop hotspots, oversized functions (>50 lines), or long lines (>120 chars) detected."

    # Custom user-added worker role
    return (
        f"Custom worker @{role} reviewed `{filename}` ({len(source.splitlines())} lines, {len(findings)} findings) "
        f"for goal: '{goal or 'Analyze code'}'.\n"
        + ("\n".join(findings[:6]) if findings else "No AST warnings found.")
    )


class _SwarmWorkerThread(QThread):
    """Executes one swarm worker (Gemini live API when key available, else specialized AST)."""

    completed = Signal(str, str, str)  # (role_name, mode_tag, report_text)

    def __init__(self, role: str, instruction: str, goal: str, ctx: dict, api_key: str, model: str):
        super().__init__()
        self.role = role
        self.instruction = instruction
        self.goal = goal
        self.ctx = ctx
        self.api_key = api_key
        self.model = model

    def run(self) -> None:
        if self.api_key:
            try:
                text = self._call_gemini()
                if text.strip():
                    self.completed.emit(self.role, "gemini-live", text.strip())
                    return
            except Exception:
                pass
        # Always produce concrete, role-specific results via AST fallback
        report = _offline_role_report(self.role, self.goal, self.ctx)
        self.completed.emit(self.role, "local-ast", report)

    def _call_gemini(self) -> str:
        snippet = self.ctx.get("selection") or self.ctx.get("content", "")
        numbered = "\n".join(f"{i:4d} | {ln}" for i, ln in enumerate(snippet.splitlines()[:300], 1))
        prompt = (
            f"You are @{self.role} in a multi-agent coding swarm.\n"
            f"Role focus: {self.instruction}\n"
            f"Swarm goal: {self.goal or 'Review and improve the active file.'}\n\n"
            f"File: `{self.ctx.get('filename', 'Untitled.py')}`\n```python\n{numbered}\n```\n"
            "Return concise, concrete bullet points or runnable code tailored strictly to your role."
        )
        if importlib.util.find_spec("google.genai") is not None:
            from google import genai

            client = genai.Client(api_key=self.api_key)
            resp = client.interactions.create(model=self.model, input=prompt)
            return resp.output_text or ""

        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1/interactions",
            data=json.dumps({"model": self.model, "input": prompt}).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data.get("output_text", "")


class SwarmPanelWidget(QWidget):
    """Multi-agent Swarm board & Antigravity SDK SubagentConfig scaffolder."""

    new_tab_requested = Signal(str, str, str)  # (title_prefix, content, ext)

    def __init__(self, get_context_callback: Callable[[], dict], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._get_context = get_context_callback
        self._roles: List[Tuple[str, str, str]] = list(DEFAULT_ROLES)
        self._workers: List[_SwarmWorkerThread] = []
        self._results: Dict[str, Tuple[str, str]] = {}
        self._pending: set[str] = set()
        self._last_report_md: str = ""
        self._init_ui()

    def _init_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(5)

        hdr = QHBoxLayout()
        title = QLabel("ANTIGRAVITY SWARM")
        title.setStyleSheet("color: #38bdf8; font-weight: 700; font-size: 11px;")
        self.lbl_state = QLabel("● IDLE")
        self.lbl_state.setStyleSheet("color: #94a3b8; font-size: 10px; font-weight: 700;")
        hdr.addWidget(title, 1)
        hdr.addWidget(self.lbl_state)
        lay.addLayout(hdr)

        self.txt_goal = QLineEdit()
        self.txt_goal.setPlaceholderText("Swarm goal (e.g. audit security & generate tests)...")
        self.txt_goal.returnPressed.connect(self.launch_swarm)
        lay.addWidget(self.txt_goal)

        # Worker roster checkboxes
        self.list_roster = QListWidget()
        self.list_roster.setMaximumHeight(112)
        self._reload_roster()
        lay.addWidget(self.list_roster)

        row_btns = QHBoxLayout()
        self.btn_launch = QPushButton("▶ Launch Swarm")
        self.btn_launch.clicked.connect(self.launch_swarm)
        btn_add = QPushButton("+ Worker")
        btn_add.clicked.connect(self._add_custom_worker)
        btn_stop = QPushButton("■")
        btn_stop.setMaximumWidth(32)
        btn_stop.setToolTip("Stop running swarm workers")
        btn_stop.clicked.connect(self.stop_swarm)
        row_btns.addWidget(self.btn_launch, 1)
        row_btns.addWidget(btn_add)
        row_btns.addWidget(btn_stop)
        lay.addLayout(row_btns)

        lay.addWidget(QLabel("Shared Message Board:"))
        self.txt_board = QTextEdit()
        self.txt_board.setReadOnly(True)
        self.txt_board.setStyleSheet(
            "QTextEdit { background-color: #0b0f19; color: #e2e8f0; "
            "font-family: 'Consolas', monospace; font-size: 11px; border: 1px solid #1e293b; border-radius: 6px; }"
        )
        self.txt_board.setPlaceholderText("Launch a swarm to watch @coordinator delegate to workers in parallel.")
        lay.addWidget(self.txt_board, 1)

        btm = QHBoxLayout()
        btn_export = QPushButton("Export Report")
        btn_export.clicked.connect(self._export_report)
        btn_sdk = QPushButton("Scaffold SDK Swarm")
        btn_sdk.setToolTip("Generate a runnable google-antigravity multi-tier SubagentConfig script")
        btn_sdk.clicked.connect(lambda: self.new_tab_requested.emit("agy_swarm", TEMPLATES["agy_swarm"], ".py"))
        btm.addWidget(btn_export)
        btm.addWidget(btn_sdk)
        lay.addLayout(btm)

    def _reload_roster(self) -> None:
        self.list_roster.clear()
        for role, desc, _instr in self._roles:
            it = QListWidgetItem(f"@{role} — {desc}")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked)
            it.setData(Qt.ItemDataRole.UserRole, role)
            self.list_roster.addItem(it)

    def _add_custom_worker(self) -> None:
        name, ok = QInputDialog.getText(self, "Add Swarm Worker", "Worker handle (e.g. docs_writer):")
        if not ok or not name.strip():
            return
        slug = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in name.strip().lower()).strip("_")
        if not slug:
            return
        desc, ok2 = QInputDialog.getText(self, "Worker Focus", f"What should @{slug} focus on?")
        focus = desc.strip() if ok2 and desc.strip() else "Specialized code review"
        self._roles.append((slug, focus, focus))
        self._reload_roster()

    def _selected_roles(self) -> List[Tuple[str, str, str]]:
        checked = set()
        for i in range(self.list_roster.count()):
            it = self.list_roster.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                checked.add(it.data(Qt.ItemDataRole.UserRole))
        return [r for r in self._roles if r[0] in checked]

    def _post(self, sender: str, text: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.txt_board.append(f"[{ts}] @{sender}: {text}")

    def launch_swarm(self) -> None:
        self.stop_swarm()
        roles = self._selected_roles()
        if not roles:
            self.lbl_state.setText("● NO WORKERS")
            return

        ctx = self._get_context()
        goal = self.txt_goal.text().strip() or f"Analyze {os.path.basename(ctx.get('filename') or 'active file')}"
        proj = ctx.get("project_path")
        api_key = resolve_secret("GEMINI_API_KEY", proj) or resolve_secret("GOOGLE_API_KEY", proj)
        mode_hint = "gemini-4-hydrogen (live)" if api_key else "parallel local AST workers"

        self.txt_board.clear()
        self._results.clear()
        self._pending = {r[0] for r in roles}
        self._last_report_md = ""
        self.btn_launch.setEnabled(False)
        self.lbl_state.setText(f"● RUNNING ({len(roles)})")
        self.lbl_state.setStyleSheet("color: #fbbf24; font-size: 10px; font-weight: 700;")

        self._post("coordinator", f"Goal: {goal} | Mode: {mode_hint}")
        self._post("coordinator", "Dispatching " + ", ".join(f"@{r[0]}" for r in roles) + " in parallel...")

        for role, _desc, instr in roles:
            worker = _SwarmWorkerThread(role, instr, goal, ctx, api_key, "gemini-4-hydrogen")
            worker.completed.connect(self._on_worker_done)
            self._workers.append(worker)
            worker.start()

    def _on_worker_done(self, role: str, mode_tag: str, text: str) -> None:
        self._results[role] = (mode_tag, text)
        self._pending.discard(role)
        preview = text.strip().replace("\n", "\n    ")
        self._post(role, f"[{mode_tag}] DONE\n    {preview}\n")

        if not self._pending:
            self.btn_launch.setEnabled(True)
            self.lbl_state.setText("● COMPLETE")
            self.lbl_state.setStyleSheet("color: #34d399; font-size: 10px; font-weight: 700;")
            self._post("coordinator", f"All {len(self._results)} workers finished. Click 'Export Report' for full Markdown summary.")
            self._build_report_md()

    def _build_report_md(self) -> None:
        ctx = self._get_context()
        lines = [
            f"# Antigravity Swarm Report — {os.path.basename(ctx.get('filename') or 'Untitled.py')}",
            f"- **Goal**: {self.txt_goal.text().strip() or 'General swarm analysis'}",
            f"- **Workers**: {', '.join('@' + r for r in self._results.keys())}",
            "",
        ]
        for role, (mode_tag, body) in self._results.items():
            lines.append(f"## @{role} ({mode_tag})")
            lines.append(body)
            lines.append("")
        self._last_report_md = "\n".join(lines)

    def _export_report(self) -> None:
        if not self._last_report_md:
            self._build_report_md()
        if self._last_report_md.strip():
            self.new_tab_requested.emit("swarm_report", self._last_report_md, ".md")

    def stop_swarm(self) -> None:
        for w in self._workers:
            if w.isRunning():
                w.requestInterruption()
                w.quit()
                w.wait(500)
        self._workers.clear()
        self._pending.clear()
        self.btn_launch.setEnabled(True)
        self.lbl_state.setText("● IDLE")
        self.lbl_state.setStyleSheet("color: #94a3b8; font-size: 10px; font-weight: 700;")
