"""Testing sidebar panel for discovering and running unittest / pytest suites."""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QProcess, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "dist", "build"}


class TestingWidget(QWidget):
    """Lightweight Python test explorer (auto-uses pytest if installed, else unittest)."""

    jump_requested = Signal(str, int)
    output_message = Signal(str, str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.project_path: Optional[Path] = None
        self._proc: Optional[QProcess] = None
        self._has_pytest = importlib.util.find_spec("pytest") is not None
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        hdr = QHBoxLayout()
        title = QLabel("TESTING")
        title.setStyleSheet("font-weight: 600; font-size: 11px; color: #bbbbbb;")
        hdr.addWidget(title, 1)
        runner_name = "pytest" if self._has_pytest else "unittest"
        badge = QLabel(runner_name)
        badge.setStyleSheet("color: #4ec9b0; font-size: 10px;")
        hdr.addWidget(badge)
        layout.addLayout(hdr)

        btns = QHBoxLayout()
        btn_discover = QPushButton("↻ Discover")
        btn_discover.clicked.connect(self.discover_tests)
        btn_run_all = QPushButton("▶ Run All")
        btn_run_all.clicked.connect(self.run_all_tests)
        btn_run_sel = QPushButton("▶ Run Sel")
        btn_run_sel.clicked.connect(self.run_selected_test)
        btns.addWidget(btn_discover)
        btns.addWidget(btn_run_all)
        btns.addWidget(btn_run_sel)
        layout.addLayout(btns)

        self.lbl_status = QLabel("Open a project folder and click Discover.")
        self.lbl_status.setStyleSheet("color: #888888; font-size: 11px;")
        layout.addWidget(self.lbl_status)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.tree, 1)

        self.txt_output = QTextEdit()
        self.txt_output.setReadOnly(True)
        self.txt_output.setMaximumHeight(160)
        self.txt_output.setStyleSheet(
            "QTextEdit { background-color: #181818; color: #d4d4d4; "
            "font-family: 'Consolas', monospace; font-size: 11px; border: 1px solid #333333; }"
        )
        layout.addWidget(self.txt_output)

    def set_project_path(self, path: Optional[Path | str]) -> None:
        self.project_path = Path(path).resolve() if path else None
        self.discover_tests()

    def discover_tests(self) -> None:
        self.tree.clear()
        if not self.project_path or not self.project_path.is_dir():
            self.lbl_status.setText("Open a project folder first.")
            return

        test_count = 0
        file_count = 0
        for py_file in sorted(self.project_path.rglob("*.py")):
            if any(part in SKIP_DIRS for part in py_file.parts):
                continue
            if not (py_file.name.startswith("test_") or py_file.name.endswith("_test.py")):
                continue

            try:
                tree = ast.parse(py_file.read_text(encoding="utf-8", errors="ignore"))
            except SyntaxError:
                continue

            rel = py_file.relative_to(self.project_path)
            file_item = QTreeWidgetItem([f"🧪 {rel}"])
            file_item.setData(0, Qt.ItemDataRole.UserRole, (str(py_file), 1, ""))
            file_item.setExpanded(True)
            found_in_file = False

            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                    fn_item = QTreeWidgetItem([f"• {node.name}"])
                    fn_item.setData(0, Qt.ItemDataRole.UserRole, (str(py_file), node.lineno, node.name))
                    file_item.addChild(fn_item)
                    test_count += 1
                    found_in_file = True
                elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                    cls_item = QTreeWidgetItem([f"▸ {node.name}"])
                    cls_item.setData(0, Qt.ItemDataRole.UserRole, (str(py_file), node.lineno, node.name))
                    cls_item.setExpanded(True)
                    for sub in node.body:
                        if isinstance(sub, ast.FunctionDef) and sub.name.startswith("test_"):
                            m_item = QTreeWidgetItem([f"• {sub.name}"])
                            m_item.setData(
                                0,
                                Qt.ItemDataRole.UserRole,
                                (str(py_file), sub.lineno, f"{node.name}.{sub.name}"),
                            )
                            cls_item.addChild(m_item)
                            test_count += 1
                            found_in_file = True
                    file_item.addChild(cls_item)

            if found_in_file:
                self.tree.addTopLevelItem(file_item)
                file_count += 1

        self.lbl_status.setText(f"Found {test_count} test(s) in {file_count} file(s).")

    def run_all_tests(self) -> None:
        if not self.project_path:
            return
        if self._has_pytest:
            self._run_command(["-m", "pytest", "-v"])
        else:
            self._run_command(["-m", "unittest", "discover", "-v"])

    def run_selected_test(self) -> None:
        item = self.tree.currentItem()
        if not item or not self.project_path:
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        file_path, _line, symbol = data
        rel = str(Path(file_path).relative_to(self.project_path))
        if self._has_pytest:
            target = rel if not symbol else f"{rel}::{symbol.replace('.', '::')}"
            self._run_command(["-m", "pytest", "-v", target])
        else:
            module = rel.replace("\\", "/").removesuffix(".py").replace("/", ".")
            target = module if not symbol else f"{module}.{symbol}"
            self._run_command(["-m", "unittest", "-v", target])

    def _run_command(self, args: list[str]) -> None:
        if not self.project_path:
            return
        if self._proc and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()
            self._proc.waitForFinished(500)

        self.txt_output.clear()
        self.lbl_status.setText("Running tests...")
        proc = QProcess(self)
        proc.setProgram(sys.executable)
        proc.setArguments(args)
        proc.setWorkingDirectory(str(self.project_path))
        proc.readyReadStandardOutput.connect(self._on_output)
        proc.readyReadStandardError.connect(self._on_output)
        proc.finished.connect(self._on_finished)
        self._proc = proc
        proc.start()

    def _on_output(self) -> None:
        if not self._proc:
            return
        data = (
            self._proc.readAllStandardOutput().data().decode("utf-8", errors="replace")
            + self._proc.readAllStandardError().data().decode("utf-8", errors="replace")
        )
        if data:
            self.txt_output.append(data.rstrip())

    def _on_finished(self, exit_code: int, _status) -> None:
        if exit_code == 0:
            self.lbl_status.setText("Tests passed ✓")
            self.output_message.emit("[Testing] All tests passed ✓\n", "#4ec9b0")
        else:
            self.lbl_status.setText(f"Tests failed (exit {exit_code})")
            self.output_message.emit(f"[Testing] Tests failed (exit {exit_code})\n", "#f14c4c")
        self._proc = None

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data:
            file_path, line_no, _ = data
            self.jump_requested.emit(file_path, line_no)
