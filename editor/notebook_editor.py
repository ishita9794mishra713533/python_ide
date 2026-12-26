"""Lightweight Interactive Jupyter Notebook (.ipynb) Editor for SmartIDE."""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from editor.syntax_highlighter import PythonSyntaxHighlighter


class _NotebookCell(QFrame):
    """A single Code or Markdown cell inside NotebookEditorWidget."""

    run_requested = Signal(object)
    delete_requested = Signal(object)
    move_requested = Signal(object, int)  # (cell, delta -1/+1)
    content_changed = Signal()

    def __init__(self, cell_type: str = "code", source: str = "", outputs: Optional[list] = None, parent=None):
        super().__init__(parent)
        self.cell_type = cell_type
        self.outputs: list = list(outputs or [])
        self.exec_count: Optional[int] = None
        self.setStyleSheet(
            "QFrame { background-color: #161b26; border: 1px solid #263042; border-radius: 6px; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 5, 6, 5)
        lay.setSpacing(4)

        # Cell toolbar
        bar = QHBoxLayout()
        bar.setSpacing(4)
        self.lbl_tag = QLabel(f"[ ] {'CODE' if cell_type == 'code' else 'MARKDOWN'}")
        self.lbl_tag.setStyleSheet(
            f"color: {'#38bdf8' if cell_type == 'code' else '#a78bfa'}; "
            "font-family: 'Consolas', monospace; font-size: 11px; font-weight: 700; border: none;"
        )
        bar.addWidget(self.lbl_tag, 1)

        if cell_type == "code":
            btn_run = QPushButton("▶ Run")
            btn_run.setStyleSheet("padding: 2px 8px; font-size: 11px;")
            btn_run.clicked.connect(lambda: self.run_requested.emit(self))
            bar.addWidget(btn_run)

        for label, tip, cb in [
            ("↑", "Move Up", lambda: self.move_requested.emit(self, -1)),
            ("↓", "Move Down", lambda: self.move_requested.emit(self, 1)),
            ("✕", "Delete Cell", lambda: self.delete_requested.emit(self)),
        ]:
            b = QPushButton(label)
            b.setToolTip(tip)
            b.setStyleSheet("padding: 2px 6px; font-size: 11px;")
            b.clicked.connect(cb)
            bar.addWidget(b)
        lay.addLayout(bar)

        # Editor
        self.editor = QPlainTextEdit()
        self.editor.setPlainText(source)
        self.editor.setFont(QFont("Consolas", 11))
        self.editor.setStyleSheet(
            "QPlainTextEdit { background-color: #0b0f19; color: #e2e8f0; border: 1px solid #1e293b; border-radius: 4px; padding: 4px; }"
        )
        if cell_type == "code":
            self._highlighter = PythonSyntaxHighlighter(self.editor.document())
        self.editor.textChanged.connect(self._adjust_height)
        self.editor.textChanged.connect(self.content_changed.emit)
        self.editor.installEventFilter(self)
        lay.addWidget(self.editor)

        # Output area
        self.output_box = QTextEdit()
        self.output_box.setReadOnly(True)
        self.output_box.setFont(QFont("Consolas", 10))
        self.output_box.setStyleSheet(
            "QTextEdit { background-color: #070a12; color: #a7f3d0; border: 1px solid #1e293b; border-radius: 4px; padding: 4px; }"
        )
        self.output_box.setMaximumHeight(180)
        lay.addWidget(self.output_box)

        self._render_saved_outputs()
        self._adjust_height()

    def eventFilter(self, obj, event) -> bool:
        from PySide6.QtCore import QEvent

        if obj is self.editor and event.type() == QEvent.Type.KeyPress:
            if (
                event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and (event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                and self.cell_type == "code"
            ):
                self.run_requested.emit(self)
                return True
        return super().eventFilter(obj, event)

    def _adjust_height(self) -> None:
        lines = max(2, min(18, self.editor.blockCount()))
        self.editor.setFixedHeight(lines * 20 + 18)

    def _render_saved_outputs(self) -> None:
        if not self.outputs:
            self.output_box.hide()
            return
        chunks = []
        for out in self.outputs:
            if out.get("output_type") == "stream":
                txt = out.get("text", "")
                chunks.append("".join(txt) if isinstance(txt, list) else str(txt))
            elif out.get("output_type") in ("execute_result", "display_data"):
                plain = (out.get("data") or {}).get("text/plain", "")
                chunks.append("".join(plain) if isinstance(plain, list) else str(plain))
            elif out.get("output_type") == "error":
                chunks.append(f"{out.get('ename', 'Error')}: {out.get('evalue', '')}")
        text = "\n".join(chunks).strip()
        if text:
            self.output_box.setPlainText(text)
            self.output_box.show()
        else:
            self.output_box.hide()

    def set_result(self, count: int, text: str, is_error: bool = False) -> None:
        self.exec_count = count
        self.lbl_tag.setText(f"[{count}] CODE")
        self.outputs = (
            [{"output_type": "error", "ename": "Error", "evalue": text, "traceback": []}]
            if is_error
            else ([{"output_type": "stream", "name": "stdout", "text": text}] if text else [])
        )
        if text:
            self.output_box.setStyleSheet(
                f"QTextEdit {{ background-color: #070a12; color: {'#fca5a5' if is_error else '#a7f3d0'}; "
                "border: 1px solid #1e293b; border-radius: 4px; padding: 4px; }"
            )
            self.output_box.setPlainText(text)
            self.output_box.show()
        else:
            self.output_box.setStyleSheet(
                "QTextEdit { background-color: #070a12; color: #64748b; "
                "border: 1px solid #1e293b; border-radius: 4px; padding: 4px; }"
            )
            self.output_box.setPlainText("✓ Executed (no output)")
            self.output_box.show()

    def to_nbformat(self) -> Dict[str, Any]:
        src_lines = self.editor.toPlainText().splitlines(keepends=True)
        cell: Dict[str, Any] = {
            "cell_type": self.cell_type,
            "metadata": {},
            "source": src_lines,
        }
        if self.cell_type == "code":
            cell["execution_count"] = self.exec_count
            cell["outputs"] = self.outputs
        return cell


class NotebookEditorWidget(QWidget):
    """Cell-based Jupyter Notebook (.ipynb) editor with persistent Python execution namespace."""

    modification_changed = Signal(bool)
    file_saved = Signal(Path)

    def __init__(self, file_path: Optional[Path] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.file_path: Optional[Path] = Path(file_path).resolve() if file_path else None
        self._is_modified = False
        self._cells: List[_NotebookCell] = []
        self._exec_counter = 0
        self._namespace: Dict[str, Any] = {"__name__": "__main__"}
        self._metadata: Dict[str, Any] = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}}

        self._init_ui()
        if self.file_path and self.file_path.is_file():
            self.load_file(self.file_path)
        else:
            self.add_cell("code", 'print("Hello from SmartIDE Notebook!")')

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        bar = QHBoxLayout()
        lbl = QLabel("JUPYTER NOTEBOOK")
        lbl.setStyleSheet("color: #f59e0b; font-weight: 700; font-size: 11px;")
        bar.addWidget(lbl)
        bar.addStretch()

        for text, cb in [
            ("+ Code", lambda: self.add_cell("code", "")),
            ("+ Markdown", lambda: self.add_cell("markdown", "## Section")),
            ("▶ Run All", self.run_all_cells),
            ("Clear Outputs", self.clear_outputs),
            ("Reset Kernel", self.reset_kernel),
            ("Save", self.save_file),
        ]:
            btn = QPushButton(text)
            btn.setStyleSheet("padding: 4px 9px; font-size: 11px;")
            btn.clicked.connect(cb)
            bar.addWidget(btn)
        root.addLayout(bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: #0f141e; }")
        self._container = QWidget()
        self._container.setStyleSheet("background: #0f141e;")
        self._cells_layout = QVBoxLayout(self._container)
        self._cells_layout.setContentsMargins(8, 8, 8, 8)
        self._cells_layout.setSpacing(8)
        self._cells_layout.addStretch()
        scroll.setWidget(self._container)
        root.addWidget(scroll, 1)

    def add_cell(self, cell_type: str = "code", source: str = "", outputs: Optional[list] = None) -> _NotebookCell:
        cell = _NotebookCell(cell_type, source, outputs, self._container)
        cell.run_requested.connect(self.run_cell)
        cell.delete_requested.connect(self.delete_cell)
        cell.move_requested.connect(self.move_cell)
        cell.content_changed.connect(lambda: self.set_modified(True))
        self._cells.append(cell)
        self._cells_layout.insertWidget(self._cells_layout.count() - 1, cell)
        return cell

    def delete_cell(self, cell: _NotebookCell) -> None:
        if cell in self._cells:
            self._cells.remove(cell)
            self._cells_layout.removeWidget(cell)
            cell.deleteLater()
            self.set_modified(True)

    def move_cell(self, cell: _NotebookCell, delta: int) -> None:
        if cell not in self._cells:
            return
        idx = self._cells.index(cell)
        new_idx = idx + delta
        if not (0 <= new_idx < len(self._cells)):
            return
        self._cells[idx], self._cells[new_idx] = self._cells[new_idx], self._cells[idx]
        self._cells_layout.removeWidget(cell)
        self._cells_layout.insertWidget(new_idx, cell)
        self.set_modified(True)

    def run_cell(self, cell: _NotebookCell) -> None:
        if cell.cell_type != "code":
            return
        raw_code = cell.editor.toPlainText()
        if not raw_code.strip():
            cell.set_result(self._exec_counter or 1, "", is_error=False)
            return

        self._exec_counter += 1
        cell.lbl_tag.setText(f"[*] RUNNING...")
        QApplication.processEvents()

        # Run inside notebook's parent directory so relative files & local imports work
        prev_cwd = os.getcwd()
        nb_dir = str(self.file_path.parent) if self.file_path and self.file_path.parent.is_dir() else prev_cwd
        added_sys_path = False
        if nb_dir not in sys.path:
            sys.path.insert(0, nb_dir)
            added_sys_path = True

        # Interactive input() pops up a clean Qt dialog instead of crashing with EOFError
        def _nb_input(prompt: str = "") -> str:
            val, ok = QInputDialog.getText(self, "Notebook Input", str(prompt) or "Enter input:")
            return val if ok else ""

        self._namespace["input"] = _nb_input

        buf = io.StringIO()
        py_lines: List[str] = []
        shell_cmds: List[str] = []
        for line in raw_code.splitlines():
            s = line.strip()
            if s.startswith("!"):
                shell_cmds.append(s[1:].strip())
            elif s.startswith("%pip "):
                shell_cmds.append(f'"{sys.executable}" -m pip {s[5:].strip()}')
            elif s.startswith("%"):
                continue  # Ignore harmless Jupyter display magics like %matplotlib inline
            else:
                py_lines.append(line)

        code = "\n".join(py_lines)
        try:
            os.chdir(nb_dir)
            # Execute any !shell or %pip magics first
            for cmd in shell_cmds:
                res = subprocess.run(cmd, shell=True, cwd=nb_dir, capture_output=True, text=True, timeout=60)
                if res.stdout:
                    buf.write(res.stdout)
                if res.stderr:
                    buf.write(res.stderr)

            # Auto-display last bare expression just like Jupyter (e.g. `2 + 2` or `df.head()`)
            if code.strip():
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                    tree = ast.parse(code, filename=f"<cell-{self._exec_counter}>", mode="exec")
                    if tree.body and isinstance(tree.body[-1], ast.Expr):
                        last_expr = ast.Expression(body=tree.body.pop().value)
                        if tree.body:
                            exec(compile(tree, f"<cell-{self._exec_counter}>", "exec"), self._namespace)
                        result = eval(compile(last_expr, f"<cell-{self._exec_counter}>", "eval"), self._namespace)
                        if result is not None:
                            print(repr(result))
                    else:
                        exec(compile(tree, f"<cell-{self._exec_counter}>", "exec"), self._namespace)

            cell.set_result(self._exec_counter, buf.getvalue().rstrip(), is_error=False)
        except Exception:
            out = buf.getvalue() + traceback.format_exc()
            cell.set_result(self._exec_counter, out.rstrip(), is_error=True)
        finally:
            try:
                os.chdir(prev_cwd)
            except OSError:
                pass
            if added_sys_path and nb_dir in sys.path:
                sys.path.remove(nb_dir)

        self.set_modified(True)
        QApplication.processEvents()

    def run_all_cells(self) -> None:
        for c in list(self._cells):
            if c.cell_type == "code":
                self.run_cell(c)

    def clear_outputs(self) -> None:
        for c in self._cells:
            c.outputs = []
            c.exec_count = None
            c.lbl_tag.setText(f"[ ] {'CODE' if c.cell_type == 'code' else 'MARKDOWN'}")
            c.output_box.hide()
        self.set_modified(True)

    def reset_kernel(self) -> None:
        self._namespace = {"__name__": "__main__"}
        self._exec_counter = 0

    def load_file(self, path: Path) -> bool:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            QMessageBox.critical(self, "Notebook Error", f"Could not parse .ipynb file:\n{e}")
            return False
        self._metadata = data.get("metadata") or self._metadata
        for c in data.get("cells", []):
            src = c.get("source", "")
            if isinstance(src, list):
                src = "".join(src)
            self.add_cell(c.get("cell_type", "code"), src, c.get("outputs", []))
        self.set_modified(False)
        return True

    def save_file(self, target_path: Optional[Path | str] = None) -> bool:
        dest = Path(target_path).resolve() if target_path else self.file_path
        if not dest:
            return False
        nb = {
            "cells": [c.to_nbformat() for c in self._cells],
            "metadata": self._metadata,
            "nbformat": 4,
            "nbformat_minor": 5,
        }
        try:
            dest.write_text(json.dumps(nb, indent=2) + "\n", encoding="utf-8")
            self.file_path = dest
            self.set_modified(False)
            self.file_saved.emit(dest)
            return True
        except Exception as e:
            QMessageBox.critical(self, "Save Error", f"Could not save notebook:\n{e}")
            return False

    def is_modified(self) -> bool:
        return self._is_modified

    def set_modified(self, mod: bool) -> None:
        if self._is_modified != mod:
            self._is_modified = mod
            self.modification_changed.emit(mod)

    def get_file_name(self) -> str:
        return self.file_path.name if self.file_path else "Untitled.ipynb"

    def get_stats(self):
        lines = sum(c.editor.blockCount() for c in self._cells)
        text = "\n".join(c.editor.toPlainText() for c in self._cells)
        return lines, len(text.split()), len(text), 0
