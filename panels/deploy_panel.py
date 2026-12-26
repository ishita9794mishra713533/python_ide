"""One-Click Deployment Center UI panel (Module 10)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from deploy.engine import DeploymentManager


class DeployPanelWidget(QWidget):
    """Unified 11-stage deployment pipeline UI (Local, Docker, Cloud, Health, Rollback)."""

    run_in_terminal = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.project_path: Optional[Path] = None
        self._init_ui()

    def _init_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        title = QLabel("DEPLOYMENT CENTER")
        title.setStyleSheet("font-weight: 700; font-size: 11px; color: #38bdf8;")
        lay.addWidget(title)

        row = QHBoxLayout()
        self.cmb_target = QComboBox()
        self.cmb_target.addItem("Localhost", "local")
        self.cmb_target.addItem("Docker Container", "docker")
        self.cmb_target.addItem("Cloud (Container)", "cloud")
        self.chk_tests = QCheckBox("Run Tests")
        self.chk_tests.setChecked(True)
        row.addWidget(self.cmb_target, 1)
        row.addWidget(self.chk_tests)
        lay.addLayout(row)

        btn_deploy = QPushButton("▶ Run One-Click Deploy Pipeline")
        btn_deploy.clicked.connect(self.run_pipeline)
        lay.addWidget(btn_deploy)

        self.lbl_summary = QLabel("11-stage pipeline: Detect → Secure → Test → Build → Health → Rollback.")
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setStyleSheet("color: #94a3b8; font-size: 11px;")
        lay.addWidget(self.lbl_summary)

        self.list_stages = QListWidget()
        lay.addWidget(self.list_stages, 1)

        btm = QHBoxLayout()
        btn_health = QPushButton("Health Check")
        btn_health.clicked.connect(self._health_check)
        btn_rollback = QPushButton("Rollback")
        btn_rollback.clicked.connect(self._rollback)
        btn_launch = QPushButton("Launch Local")
        btn_launch.clicked.connect(self._launch_local)
        btm.addWidget(btn_health)
        btm.addWidget(btn_rollback)
        btm.addWidget(btn_launch)
        lay.addLayout(btm)

    def set_project_path(self, path: Optional[Path | str]) -> None:
        self.project_path = Path(path).resolve() if path else None

    def run_pipeline(self) -> None:
        self.list_stages.clear()
        if not self.project_path or not self.project_path.is_dir():
            self.lbl_summary.setText("Open a project folder first.")
            return

        mgr = DeploymentManager(self.project_path)
        target = self.cmb_target.currentData()
        results = mgr.run_pipeline(target=target, run_tests=self.chk_tests.isChecked())
        icons = {"PASS": "✓", "READY": "▸", "WARN": "⚠", "FAIL": "✗", "INFO": "•", "SKIP": "–"}
        fails = 0
        for stage, status, detail in results:
            if status == "FAIL":
                fails += 1
            self.list_stages.addItem(QListWidgetItem(f"{icons.get(status, '•')} {stage}: [{status}] {detail}"))

        color = "#34d399" if fails == 0 else "#f87171"
        self.lbl_summary.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 600;")
        self.lbl_summary.setText("Pipeline ready to ship ✓" if fails == 0 else f"Blocked by {fails} critical failure(s).")

    def _health_check(self) -> None:
        if not self.project_path:
            return
        ok, msg = DeploymentManager(self.project_path).health_check()
        self.list_stages.addItem(QListWidgetItem(f"{'✓' if ok else '•'} Health: {msg}"))

    def _rollback(self) -> None:
        if not self.project_path:
            return
        ok, msg = DeploymentManager(self.project_path).rollback()
        self.list_stages.addItem(QListWidgetItem(f"{'✓' if ok else '⚠'} Rollback: {msg}"))

    def _launch_local(self) -> None:
        if not self.project_path:
            return
        cmd = DeploymentManager(self.project_path).detect_project()["run_cmd"]
        self.run_in_terminal.emit(cmd)
