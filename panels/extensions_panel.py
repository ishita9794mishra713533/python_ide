"""Extensions Marketplace & Terminal Extensions Manager (VS Code-style, Ctrl+Shift+X)."""

from __future__ import annotations

import importlib.metadata
import os
import subprocess
import sys
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from terminal.extension_manager import TerminalExtensionManager, USER_EXTENSIONS_DIR

# Curated catalog: (display_name, pip_package, category, description)
CATALOG: List[Tuple[str, str, str, str]] = [
    ("Ruff Formatter & Linter", "ruff", "Linter/Format", "Ultra-fast Python formatter & linter (used by Ctrl+Shift+R)."),
    ("Pyright Type Checker", "pyright", "Linter/Format", "Static type checker & LSP language server for Python."),
    ("Black Code Formatter", "black", "Linter/Format", "Opinionated Python code formatter."),
    ("Flake8 Linter", "flake8", "Linter/Format", "Classic style and error checker for Python."),
    ("Pytest Runner", "pytest", "Debug/Test", "Powerful Python testing framework (auto-detected by Testing panel)."),
    ("Coverage.py", "coverage", "Debug/Test", "Measures test code coverage across your project."),
    ("Debugpy (DAP Adapter)", "debugpy", "Debug/Test", "Standard Debug Adapter Protocol debugger for Python."),
    ("Bandit Security Scan", "bandit", "Security", "Static security vulnerability analyzer for Python."),
    ("pip-audit", "pip-audit", "Security", "Scans installed Python packages for known CVEs."),
    ("Google GenAI (Gemini)", "google-genai", "AI/SDK", "Official Gemini API SDK (Interactions API & streaming)."),
    ("Pydantic AI", "pydantic-ai", "AI/SDK", "Type-safe AI agent framework built on Pydantic."),
    ("MCP Python SDK", "mcp", "AI/SDK", "Model Context Protocol SDK for SmartIDE MCP Server."),
    ("SQLAlchemy", "sqlalchemy", "Data/DB", "SQL toolkit & ORM for MySQL, PostgreSQL, and Supabase."),
    ("Supabase Python", "supabase", "Data/DB", "Official Supabase client for Postgres, Auth, and Storage."),
    ("Pandas", "pandas", "Data/DB", "Data analysis and manipulation library."),
    ("NumPy", "numpy", "Data/DB", "Fundamental numerical computing package."),
    ("Jupyter Kernel", "ipykernel", "Data/DB", "Python kernel support for Jupyter notebooks."),
    ("FastAPI", "fastapi", "Web", "Modern high-performance Python web API framework."),
    ("Uvicorn", "uvicorn", "Web", "Lightning-fast ASGI server for FastAPI apps."),
    ("Requests", "requests", "Web", "Simple, popular HTTP client library for Python."),
    ("python-dotenv", "python-dotenv", "Web", "Loads environment variables from .env files."),
]


def _installed_version(pkg: str) -> str:
    try:
        return importlib.metadata.version(pkg)
    except importlib.metadata.PackageNotFoundError:
        return ""


class ExtensionsPanelWidget(QWidget):
    """VS Code-style Extensions Marketplace (PyPI tools/SDKs) + Terminal Extensions."""

    open_file_requested = Signal(str)
    run_command_requested = Signal(str)

    def __init__(self, ext_manager: TerminalExtensionManager, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.ext_manager = ext_manager
        self._init_ui()
        self.refresh()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        hdr = QHBoxLayout()
        title = QLabel("EXTENSIONS")
        title.setStyleSheet("font-weight: 700; font-size: 11px; color: #dcdcaa;")
        hdr.addWidget(title, 1)
        btn_ref = QPushButton("↻")
        btn_ref.setStyleSheet("padding: 2px 7px;")
        btn_ref.setToolTip("Refresh installed status & custom extensions")
        btn_ref.clicked.connect(self.refresh)
        hdr.addWidget(btn_ref)
        layout.addLayout(hdr)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_marketplace_tab(), "Marketplace")
        self.tabs.addTab(self._build_terminal_ext_tab(), "Terminal Ext")
        layout.addWidget(self.tabs, 1)

    # ------------------------------------------------------------------
    # Tab 1: Extensions Marketplace (Install / Upgrade / Uninstall via pip)
    # ------------------------------------------------------------------
    def _build_marketplace_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 6, 4, 4)
        lay.setSpacing(5)

        filter_row = QHBoxLayout()
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Search extensions (ruff, pytest, gemini...)")
        self.txt_search.textChanged.connect(self._render_catalog)
        self.cmb_cat = QComboBox()
        for cat in ("All", "Linter/Format", "Debug/Test", "Security", "AI/SDK", "Data/DB", "Web"):
            self.cmb_cat.addItem(cat)
        self.cmb_cat.currentIndexChanged.connect(self._render_catalog)
        filter_row.addWidget(self.txt_search, 1)
        filter_row.addWidget(self.cmb_cat)
        lay.addLayout(filter_row)

        self.list_catalog = QListWidget()
        self.list_catalog.currentItemChanged.connect(self._update_catalog_info)
        lay.addWidget(self.list_catalog, 1)

        self.lbl_cat_info = QLabel("Select an extension to install, upgrade, or uninstall.")
        self.lbl_cat_info.setWordWrap(True)
        self.lbl_cat_info.setStyleSheet("color: #94a3b8; font-size: 11px;")
        lay.addWidget(self.lbl_cat_info)

        btns = QHBoxLayout()
        self.btn_install = QPushButton("Install / Upgrade")
        self.btn_install.clicked.connect(self._install_selected)
        self.btn_uninstall = QPushButton("Uninstall")
        self.btn_uninstall.clicked.connect(self._uninstall_selected)
        btns.addWidget(self.btn_install)
        btns.addWidget(self.btn_uninstall)
        lay.addLayout(btns)

        # Custom PyPI package install box
        custom_row = QHBoxLayout()
        self.txt_custom_pkg = QLineEdit()
        self.txt_custom_pkg.setPlaceholderText("Any PyPI package name...")
        self.txt_custom_pkg.returnPressed.connect(self._install_custom)
        btn_custom = QPushButton("+ Install")
        btn_custom.clicked.connect(self._install_custom)
        custom_row.addWidget(self.txt_custom_pkg, 1)
        custom_row.addWidget(btn_custom)
        lay.addLayout(custom_row)
        return w

    def _render_catalog(self) -> None:
        self.list_catalog.clear()
        q = self.txt_search.text().strip().lower()
        cat_filter = self.cmb_cat.currentText()
        for name, pkg, cat, desc in CATALOG:
            if cat_filter != "All" and cat != cat_filter:
                continue
            if q and q not in name.lower() and q not in pkg.lower() and q not in desc.lower():
                continue
            ver = _installed_version(pkg)
            badge = f"✓ v{ver}" if ver else "not installed"
            it = QListWidgetItem(f"{name}  [{badge}]\n   {pkg} • {cat}")
            it.setData(Qt.ItemDataRole.UserRole, (name, pkg, cat, desc, ver))
            it.setToolTip(desc)
            self.list_catalog.addItem(it)

    def _update_catalog_info(self) -> None:
        it = self.list_catalog.currentItem()
        if not it:
            return
        name, pkg, cat, desc, ver = it.data(Qt.ItemDataRole.UserRole)
        status = f"Installed: v{ver}" if ver else "Not installed"
        self.lbl_cat_info.setText(f"{name} ({pkg}) — {status}\n{desc}")
        self.btn_install.setText("Upgrade" if ver else "Install")
        self.btn_uninstall.setEnabled(bool(ver))

    def _install_selected(self) -> None:
        it = self.list_catalog.currentItem()
        if not it:
            return
        _, pkg, _, _, _ = it.data(Qt.ItemDataRole.UserRole)
        self.run_command_requested.emit(f"pip install -U {pkg}")

    def _uninstall_selected(self) -> None:
        it = self.list_catalog.currentItem()
        if not it:
            return
        _, pkg, _, _, _ = it.data(Qt.ItemDataRole.UserRole)
        reply = QMessageBox.question(
            self,
            "Uninstall Extension",
            f"Uninstall Python package '{pkg}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.run_command_requested.emit(f"pip uninstall -y {pkg}")

    def _install_custom(self) -> None:
        pkg = self.txt_custom_pkg.text().strip()
        if not pkg:
            return
        self.txt_custom_pkg.clear()
        self.run_command_requested.emit(f"pip install -U {pkg}")

    # ------------------------------------------------------------------
    # Tab 2: Built-in & Custom Terminal Extensions
    # ------------------------------------------------------------------
    def _build_terminal_ext_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 6, 4, 4)
        lay.setSpacing(5)

        top_btns = QHBoxLayout()
        btn_new = QPushButton("+ New Ext")
        btn_new.clicked.connect(self._create_new)
        btn_reload = QPushButton("↻ Reload")
        btn_reload.clicked.connect(self._reload)
        btn_dir = QPushButton("Folder")
        btn_dir.clicked.connect(self._open_dir)
        top_btns.addWidget(btn_new)
        top_btns.addWidget(btn_reload)
        top_btns.addWidget(btn_dir)
        lay.addLayout(top_btns)

        self.list_ext = QListWidget()
        self.list_ext.itemChanged.connect(self._on_item_toggled)
        self.list_ext.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.list_ext.currentItemChanged.connect(self._update_info)
        lay.addWidget(self.list_ext, 1)

        self.lbl_info = QLabel("Select a terminal extension to view its commands.")
        self.lbl_info.setStyleSheet("color: #888888; font-size: 11px;")
        self.lbl_info.setWordWrap(True)
        lay.addWidget(self.lbl_info)

        btm_btns = QHBoxLayout()
        btn_run = QPushButton("Run Cmd")
        btn_run.clicked.connect(self._run_first_command)
        btn_edit = QPushButton("Edit")
        btn_edit.clicked.connect(self._edit_selected)
        btn_remove = QPushButton("Remove")
        btn_remove.clicked.connect(self._remove_selected)
        btm_btns.addWidget(btn_run)
        btm_btns.addWidget(btn_edit)
        btm_btns.addWidget(btn_remove)
        lay.addLayout(btm_btns)
        return w

    def refresh(self) -> None:
        self._render_catalog()
        self.list_ext.blockSignals(True)
        self.list_ext.clear()
        for ext in self.ext_manager.list_extensions():
            cmds = ", ".join(ext.commands.keys()) or "none"
            tag = "built-in" if ext.source == "builtin" else "custom"
            label = f"{ext.name}  [{cmds}]  ({tag})"
            if ext.error:
                label += " ⚠"
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if ext.enabled else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, ext.id)
            item.setToolTip(ext.error or ext.description)
            self.list_ext.addItem(item)
        self.list_ext.blockSignals(False)

    def _selected_ext(self):
        item = self.list_ext.currentItem()
        if not item:
            return None
        return self.ext_manager.extensions.get(item.data(Qt.ItemDataRole.UserRole))

    def _update_info(self) -> None:
        ext = self._selected_ext()
        if not ext:
            self.lbl_info.setText("Select a terminal extension to view its commands.")
            return
        if ext.error:
            self.lbl_info.setText(f"Error: {ext.error}")
        else:
            cmds = ", ".join(ext.commands.keys()) or "(none)"
            self.lbl_info.setText(f"{ext.description}\nCommands: {cmds}")

    def _on_item_toggled(self, item: QListWidgetItem) -> None:
        self.ext_manager.set_enabled(item.data(Qt.ItemDataRole.UserRole), item.checkState() == Qt.CheckState.Checked)

    def _on_item_double_clicked(self, _item: QListWidgetItem) -> None:
        self._run_first_command()

    def _run_first_command(self) -> None:
        ext = self._selected_ext()
        if ext and ext.commands:
            self.run_command_requested.emit(next(iter(ext.commands.keys())))

    def _create_new(self) -> None:
        name, ok = QInputDialog.getText(self, "New Terminal Extension", "Extension name:")
        if ok and name.strip():
            path = self.ext_manager.create_extension_file(name.strip())
            self.refresh()
            self.open_file_requested.emit(str(path))

    def _edit_selected(self) -> None:
        ext = self._selected_ext()
        if ext and ext.source != "builtin":
            self.open_file_requested.emit(ext.source)

    def _remove_selected(self) -> None:
        ext = self._selected_ext()
        if not ext:
            return
        ok, msg = self.ext_manager.remove_extension_file(ext.id)
        if not ok:
            QMessageBox.information(self, "Extensions", msg)
        self.refresh()

    def _reload(self) -> None:
        self.ext_manager.reload()
        self.refresh()

    def _open_dir(self) -> None:
        USER_EXTENSIONS_DIR.mkdir(parents=True, exist_ok=True)
        try:
            if os.name == "nt":
                subprocess.run(["explorer", str(USER_EXTENSIONS_DIR)], check=False)
            else:
                subprocess.run(["xdg-open", str(USER_EXTENSIONS_DIR)], check=False)
        except Exception:
            pass
