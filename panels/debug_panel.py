"""Run & Debug sidebar panel backed by Python's built-in pdb."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# Matches pdb location lines like: > c:\path\file.py(12)<module>()
PDB_LOC_RE = re.compile(r"^>\s+(.+?)\((\d+)\)")


class RunDebugWidget(QWidget):
    """Simple Run & Debug panel using Python's built-in pdb debugger."""

    run_requested = Signal()
    run_with_args_requested = Signal(str)
    debug_line_changed = Signal(str, int)  # (file_path, line_no)
    debug_stopped = Signal()
    jump_requested = Signal(str, int)      # (file_path, line_no)
    output_message = Signal(str, str)      # (text, color)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._proc: Optional[QProcess] = None
        self._current_file: Optional[str] = None
        self._current_breakpoints: list[int] = []
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        title = QLabel("RUN AND DEBUG")
        title.setStyleSheet("font-weight: 600; font-size: 11px; color: #bbbbbb;")
        layout.addWidget(title)

        self.txt_args = QLineEdit()
        self.txt_args.setPlaceholderText("Optional CLI args (e.g. --port 8000)")
        layout.addWidget(self.txt_args)

        run_row = QHBoxLayout()
        self.btn_run = QPushButton("▶ Run (F5)")
        self.btn_run.clicked.connect(lambda: self.run_with_args_requested.emit(self.txt_args.text().strip()))
        self.btn_debug = QPushButton("🐞 Debug (pdb)")
        self.btn_debug.clicked.connect(self._emit_debug_start_hint)
        run_row.addWidget(self.btn_run)
        run_row.addWidget(self.btn_debug)
        layout.addLayout(run_row)

        # Step controls
        step_row = QHBoxLayout()
        step_row.setSpacing(3)
        self._step_buttons = []
        for label, tip, cmd in [
            ("▶|", "Continue (c)", "c"),
            ("⤵", "Step Over (n)", "n"),
            ("↓", "Step Into (s)", "s"),
            ("↑", "Step Out (r)", "r"),
            ("■", "Stop (q)", "q"),
        ]:
            btn = QPushButton(label)
            btn.setToolTip(tip)
            btn.setEnabled(False)
            btn.setStyleSheet("padding: 4px 6px;")
            if cmd == "q":
                btn.clicked.connect(self.stop_debug)
            else:
                btn.clicked.connect(lambda _=False, c=cmd: self.send_pdb_command(c))
            step_row.addWidget(btn)
            self._step_buttons.append(btn)
        layout.addLayout(step_row)

        self.lbl_state = QLabel("Status: Idle (click line gutter to set breakpoints)")
        self.lbl_state.setStyleSheet("color: #888888; font-size: 11px;")
        self.lbl_state.setWordWrap(True)
        layout.addWidget(self.lbl_state)

        # Breakpoints
        layout.addWidget(QLabel("Breakpoints:"))
        self.list_bp = QListWidget()
        self.list_bp.setMaximumHeight(95)
        self.list_bp.itemDoubleClicked.connect(self._on_bp_clicked)
        layout.addWidget(self.list_bp)

        # Variables / stack inspector
        inspect_row = QHBoxLayout()
        inspect_row.addWidget(QLabel("Debugger Console:"))
        btn_locals = QPushButton("Locals")
        btn_locals.setStyleSheet("padding: 2px 6px; font-size: 11px;")
        btn_locals.clicked.connect(lambda: self.send_pdb_command("pp {k: repr(v)[:80] for k, v in locals().items()}"))
        btn_stack = QPushButton("Stack")
        btn_stack.setStyleSheet("padding: 2px 6px; font-size: 11px;")
        btn_stack.clicked.connect(lambda: self.send_pdb_command("w"))
        inspect_row.addStretch()
        inspect_row.addWidget(btn_locals)
        inspect_row.addWidget(btn_stack)
        layout.addLayout(inspect_row)

        self.txt_debug_out = QTextEdit()
        self.txt_debug_out.setReadOnly(True)
        self.txt_debug_out.setStyleSheet(
            "QTextEdit { background-color: #181818; color: #d4d4d4; "
            "font-family: 'Consolas', monospace; font-size: 11px; border: 1px solid #333333; }"
        )
        layout.addWidget(self.txt_debug_out, 1)

        cmd_row = QHBoxLayout()
        self.txt_pdb_cmd = QLineEdit()
        self.txt_pdb_cmd.setPlaceholderText("pdb cmd (p var, b 10, n, c...)")
        self.txt_pdb_cmd.returnPressed.connect(self._on_cmd_entered)
        btn_send = QPushButton("Send")
        btn_send.clicked.connect(self._on_cmd_entered)
        cmd_row.addWidget(self.txt_pdb_cmd, 1)
        cmd_row.addWidget(btn_send)
        layout.addLayout(cmd_row)

        self._on_start_callback = None

    def set_start_callback(self, callback) -> None:
        self._on_start_callback = callback

    def _emit_debug_start_hint(self) -> None:
        if self._on_start_callback:
            self._on_start_callback()

    def update_breakpoints(self, file_path: Optional[str], lines: list[int]) -> None:
        self._current_file = file_path
        self._current_breakpoints = list(lines)
        self.list_bp.clear()
        if not file_path:
            return
        name = Path(file_path).name
        for ln in lines:
            item = QListWidgetItem(f"● {name}:{ln}")
            item.setData(Qt.ItemDataRole.UserRole, (file_path, ln))
            self.list_bp.addItem(item)

    def start_debug(self, file_path: str, breakpoints: list[int], extra_args: Optional[list[str]] = None) -> None:
        self.stop_debug()
        self.txt_debug_out.clear()
        self._current_file = str(Path(file_path).resolve())
        self.update_breakpoints(self._current_file, breakpoints)

        args = ["-u", "-m", "pdb", self._current_file]
        if extra_args:
            args.extend(extra_args)

        proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        proc.setProcessEnvironment(env)
        proc.setProgram(sys.executable)
        proc.setArguments(args)
        proc.setWorkingDirectory(str(Path(self._current_file).parent))
        proc.readyReadStandardOutput.connect(self._on_output)
        proc.readyReadStandardError.connect(self._on_output)
        proc.finished.connect(self._on_finished)

        self._proc = proc
        self._set_controls_enabled(True)
        self.lbl_state.setText(f"Debugging: {Path(self._current_file).name}")
        proc.start()

        # Queue initial breakpoints
        if breakpoints:
            for ln in breakpoints:
                proc.write(f"b {ln}\n".encode("utf-8"))
            proc.write(b"c\n")

    def send_pdb_command(self, cmd: str) -> None:
        if self._proc and self._proc.state() != QProcess.ProcessState.NotRunning:
            self.txt_debug_out.append(f"(Pdb) {cmd}")
            self._proc.write((cmd + "\n").encode("utf-8"))

    def stop_debug(self) -> None:
        if self._proc and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()
            self._proc.waitForFinished(1000)
        self._proc = None
        self._set_controls_enabled(False)
        self.lbl_state.setText("Status: Idle")
        self.debug_stopped.emit()

    def _set_controls_enabled(self, enabled: bool) -> None:
        for btn in self._step_buttons:
            btn.setEnabled(enabled)

    def _on_cmd_entered(self) -> None:
        cmd = self.txt_pdb_cmd.text().strip()
        self.txt_pdb_cmd.clear()
        if cmd:
            self.send_pdb_command(cmd)

    def _on_output(self) -> None:
        if not self._proc:
            return
        text = (
            self._proc.readAllStandardOutput().data().decode("utf-8", errors="replace")
            + self._proc.readAllStandardError().data().decode("utf-8", errors="replace")
        )
        if not text:
            return
        self.txt_debug_out.append(text.rstrip())
        for line in text.splitlines():
            match = PDB_LOC_RE.match(line.strip())
            if match:
                fp, ln = match.group(1), int(match.group(2))
                if Path(fp).exists():
                    self.debug_line_changed.emit(str(Path(fp).resolve()), ln)

    def _on_finished(self, exit_code: int, _status) -> None:
        self.txt_debug_out.append(f"\n[Debugger exited with code {exit_code}]")
        self._proc = None
        self._set_controls_enabled(False)
        self.lbl_state.setText(f"Status: Exited ({exit_code})")
        self.debug_stopped.emit()

    def _on_bp_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if data:
            fp, ln = data
            self.jump_requested.emit(fp, ln)
