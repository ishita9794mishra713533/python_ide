"""Project-wide Code Search sidebar panel for SmartIDE."""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache", ".pytest_cache", "dist", "build"}
BINARY_EXTS = {".db", ".sqlite", ".sqlite3", ".pyc", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".exe", ".dll", ".zip", ".pdf"}
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_RESULTS = 500


class CodeSearchWidget(QWidget):
    """Simple, fast project-wide text/regex search panel."""

    match_selected = Signal(str, int, int)  # (file_path, line, col)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.project_path: Optional[Path] = None
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        header = QLabel("CODE SEARCH")
        header.setStyleSheet("font-weight: 600; font-size: 11px; color: #bbbbbb;")
        layout.addWidget(header)

        row = QHBoxLayout()
        row.setSpacing(4)
        self.txt_query = QLineEdit()
        self.txt_query.setPlaceholderText("Search in project...")
        self.txt_query.returnPressed.connect(self.run_search)
        self.btn_search = QPushButton("Search")
        self.btn_search.clicked.connect(self.run_search)
        row.addWidget(self.txt_query, 1)
        row.addWidget(self.btn_search)
        layout.addLayout(row)

        self.txt_glob = QLineEdit()
        self.txt_glob.setPlaceholderText("File filter (e.g. *.py, *.sql)")
        self.txt_glob.returnPressed.connect(self.run_search)
        layout.addWidget(self.txt_glob)

        opts = QHBoxLayout()
        self.chk_case = QCheckBox("Aa")
        self.chk_case.setToolTip("Match case")
        self.chk_word = QCheckBox("Word")
        self.chk_word.setToolTip("Match whole word")
        self.chk_regex = QCheckBox(".*")
        self.chk_regex.setToolTip("Use regex")
        opts.addWidget(self.chk_case)
        opts.addWidget(self.chk_word)
        opts.addWidget(self.chk_regex)
        opts.addStretch()
        layout.addLayout(opts)

        self.lbl_summary = QLabel("Enter a query and press Enter.")
        self.lbl_summary.setStyleSheet("color: #888888; font-size: 11px;")
        layout.addWidget(self.lbl_summary)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.itemDoubleClicked.connect(self._on_item_activated)
        self.tree.itemClicked.connect(self._on_item_activated)
        layout.addWidget(self.tree, 1)

    def set_project_path(self, path: Optional[Path | str]) -> None:
        self.project_path = Path(path).resolve() if path else None

    def focus_input(self) -> None:
        self.txt_query.setFocus()
        self.txt_query.selectAll()

    def run_search(self) -> None:
        self.tree.clear()
        query = self.txt_query.text()
        if not query:
            self.lbl_summary.setText("Type text to search.")
            return
        if not self.project_path or not self.project_path.is_dir():
            self.lbl_summary.setText("Open a project folder first.")
            return

        flags = 0 if self.chk_case.isChecked() else re.IGNORECASE
        raw_pattern = query if self.chk_regex.isChecked() else re.escape(query)
        if self.chk_word.isChecked():
            raw_pattern = rf"\b{raw_pattern}\b"

        try:
            regex = re.compile(raw_pattern, flags)
        except re.error as e:
            self.lbl_summary.setText(f"Invalid regex: {e}")
            return

        globs = [g.strip() for g in self.txt_glob.text().split(",") if g.strip()]
        total_matches = 0
        files_matched = 0

        for path in self._iter_files(self.project_path, globs):
            if total_matches >= MAX_RESULTS:
                break
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            file_hits = []
            for line_no, line in enumerate(text.splitlines(), 1):
                match = regex.search(line)
                if match:
                    file_hits.append((line_no, match.start() + 1, line.strip()[:140]))
                    total_matches += 1
                    if total_matches >= MAX_RESULTS:
                        break

            if file_hits:
                files_matched += 1
                rel = path.relative_to(self.project_path)
                file_item = QTreeWidgetItem([f"{rel}  ({len(file_hits)})"])
                file_item.setExpanded(True)
                for line_no, col, preview in file_hits:
                    child = QTreeWidgetItem([f"L{line_no}: {preview}"])
                    child.setData(0, Qt.ItemDataRole.UserRole, (str(path), line_no, col))
                    file_item.addChild(child)
                self.tree.addTopLevelItem(file_item)

        cap_note = " (limit reached)" if total_matches >= MAX_RESULTS else ""
        self.lbl_summary.setText(f"{total_matches} match(es) in {files_matched} file(s){cap_note}.")

    def _iter_files(self, root: Path, globs: list[str]):
        stack = [root]
        while stack:
            folder = stack.pop()
            try:
                entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
            except PermissionError:
                continue
            for entry in entries:
                if entry.is_dir():
                    if entry.name not in SKIP_DIRS:
                        stack.append(entry)
                elif entry.is_file():
                    if entry.suffix.lower() in BINARY_EXTS:
                        continue
                    if globs and not any(fnmatch.fnmatch(entry.name, g) for g in globs):
                        continue
                    try:
                        if entry.stat().st_size > MAX_FILE_BYTES:
                            continue
                    except OSError:
                        continue
                    yield entry

    def _on_item_activated(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data:
            file_path, line_no, col = data
            self.match_selected.emit(file_path, line_no, col)
