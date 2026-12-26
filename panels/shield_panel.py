"""Smart Security Guardian panel (Module 8): Built-in + External Scanners + Report Export."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from panels.ai_templates import DEPLOY_TEMPLATES
from security.guardian import SecurityFinding, SmartSecurityGuardian


class ShieldPanelWidget(QWidget):
    """Unified Security Guardian (Bandit, pip-audit, Ruff, Pyright, Gitleaks, Trivy + AST)."""

    jump_requested = Signal(str, int)
    new_tab_requested = Signal(str, str, str)
    trust_changed = Signal(bool)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.project_path: Optional[Path] = None
        self.guardian = SmartSecurityGuardian()
        self._last_findings: List[SecurityFinding] = []
        self._init_ui()

    def _init_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        title = QLabel("SECURITY GUARDIAN")
        title.setStyleSheet("font-weight: 700; font-size: 11px; color: #34d399;")
        lay.addWidget(title)

        self.chk_trusted = QCheckBox("Trust This Workspace (allow approved plugins)")
        self.chk_trusted.toggled.connect(self.trust_changed.emit)
        lay.addWidget(self.chk_trusted)

        btns = QHBoxLayout()
        btn_scan = QPushButton("▶ Full Scan")
        btn_scan.clicked.connect(self.run_scan)
        btn_tools = QPushButton("External Tools")
        btn_tools.setToolTip("Run installed bandit/pip-audit/ruff/pyright/gitleaks/trivy")
        btn_tools.clicked.connect(self.run_external)
        btn_report = QPushButton("Report")
        btn_report.clicked.connect(self._export_report)
        btns.addWidget(btn_scan)
        btns.addWidget(btn_tools)
        btns.addWidget(btn_report)
        lay.addLayout(btns)

        self.lbl_score = QLabel("Built-in AST, secrets, SQLi, unsafe file ops & workspace trust.")
        self.lbl_score.setWordWrap(True)
        self.lbl_score.setStyleSheet("color: #94a3b8; font-size: 11px;")
        lay.addWidget(self.lbl_score)

        self.list_results = QListWidget()
        self.list_results.itemDoubleClicked.connect(self._on_item_clicked)
        lay.addWidget(self.list_results, 1)

        row = QHBoxLayout()
        for label, prefix, key in [("+ .gitignore", "gitignore", "gitignore"), ("+ .env.example", "env_example", "env_example")]:
            b = QPushButton(label)
            b.setStyleSheet("padding: 3px 6px; font-size: 11px;")
            b.clicked.connect(lambda _=False, p=prefix, k=key: self.new_tab_requested.emit(p, DEPLOY_TEMPLATES[k], ""))
            row.addWidget(b)
        lay.addLayout(row)

    def set_project_path(self, path: Optional[Path | str], trusted: bool = False) -> None:
        self.project_path = Path(path).resolve() if path else None
        self.chk_trusted.blockSignals(True)
        self.chk_trusted.setChecked(trusted)
        self.chk_trusted.blockSignals(False)

    def _render_findings(self, findings: List[SecurityFinding]) -> None:
        self._last_findings = findings
        self.list_results.clear()
        badge = {"PASS": "✓", "WARN": "⚠", "FAIL": "✗", "INFO": "•"}
        passes = sum(1 for f in findings if f.level == "PASS")
        issues = sum(1 for f in findings if f.level in ("WARN", "FAIL"))
        for f in findings:
            it = QListWidgetItem(f"{badge.get(f.level, '•')} [{f.level}] {f.tool}: {f.message}")
            if f.file_path:
                it.setData(Qt.ItemDataRole.UserRole, (f.file_path, f.line))
            self.list_results.addItem(it)
        color = "#34d399" if issues == 0 else "#fbbf24"
        self.lbl_score.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 600;")
        self.lbl_score.setText(f"{passes} passed  •  {issues} warning(s)/failure(s)")

    def run_scan(self) -> None:
        if not self.project_path or not self.project_path.is_dir():
            self.lbl_score.setText("Open a project folder first.")
            return
        self._render_findings(self.guardian.scan_builtin(self.project_path, self.chk_trusted.isChecked()))

    def run_external(self) -> None:
        if not self.project_path or not self.project_path.is_dir():
            return
        self._render_findings(self.guardian.run_external_scanners(self.project_path))

    def _export_report(self) -> None:
        if not self.project_path:
            return
        if not self._last_findings:
            self.run_scan()
        md = self.guardian.generate_markdown_report(self.project_path, self._last_findings)
        self.new_tab_requested.emit("security_report", md, ".md")

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if data:
            self.jump_requested.emit(data[0], data[1])
