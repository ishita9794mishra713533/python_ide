"""Beginner Learning, Project Intelligence & Approved Plugins panel (Modules 11 & 12)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.workspace import ProjectManager
from learning.intelligence import (
    LEARNING_RESOURCES,
    detect_missing_dependencies,
    explain_code_line_by_line,
    generate_architecture_mermaid,
    generate_readme,
    scan_architecture,
)
from plugins.manager import PluginManager


class _TreeDiagramCanvas(QWidget):
    """Horizontal painted Tree Diagram: Project Root -> Packages -> Module Files."""

    def __init__(self, root_path: Path, parent=None):
        super().__init__(parent)
        self.root_path = root_path.resolve()
        self.branches = self._scan_tree()
        total_rows = max(1, sum(max(1, len(files)) for _pkg, files in self.branches))
        self.setMinimumSize(860, max(480, total_rows * 26 + 60))

    def _scan_tree(self) -> List[Tuple[str, List[str]]]:
        skip = {".git", "__pycache__", ".venv", "venv", "node_modules", "dist", "build"}
        branches: List[Tuple[str, List[str]]] = []
        root_files = sorted(p.name for p in self.root_path.glob("*.py"))[:8]
        if root_files:
            branches.append(("(root)", root_files))
        for entry in sorted(self.root_path.iterdir()):
            if entry.is_dir() and entry.name not in skip and not entry.name.startswith("."):
                files = sorted(p.name for p in entry.glob("*.py"))[:10]
                if files:
                    branches.append((f"{entry.name}/", files))
        return branches[:18]

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0b0f19"))

        # Dot grid
        p.setPen(QColor("#1e293b"))
        for gx in range(20, self.width(), 24):
            for gy in range(20, self.height(), 24):
                p.drawPoint(gx, gy)

        if not self.branches:
            p.setPen(QColor("#94a3b8"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No Python files found.")
            return

        # Compute vertical row positions for leaf files and package centers
        row_y = 32
        row_step = 25
        pkg_layout = []
        for pkg, files in self.branches:
            start_y = row_y
            file_ys = []
            for fn in files:
                file_ys.append((fn, row_y))
                row_y += row_step
            end_y = row_y - row_step
            pkg_layout.append((pkg, (start_y + end_y) / 2.0, file_ys))
            row_y += 12

        root_rect = QRectF(26, (pkg_layout[0][1] + pkg_layout[-1][1]) / 2.0 - 18, 148, 36)
        pkg_x, pkg_w, pkg_h = 250, 152, 26
        file_x, file_w, file_h = 490, 210, 20

        # Draw connectors: Root -> Packages -> Files
        p.setPen(QPen(QColor("#38bdf8"), 1.5))
        for _pkg, py, file_ys in pkg_layout:
            mid_x = (root_rect.right() + pkg_x) / 2.0
            p.drawLine(QPointF(root_rect.right(), root_rect.center().y()), QPointF(mid_x, root_rect.center().y()))
            p.drawLine(QPointF(mid_x, root_rect.center().y()), QPointF(mid_x, py))
            p.drawLine(QPointF(mid_x, py), QPointF(pkg_x, py))

            p.setPen(QPen(QColor("#475569"), 1.2))
            fmid_x = (pkg_x + pkg_w + file_x) / 2.0
            for _fn, fy in file_ys:
                p.drawLine(QPointF(pkg_x + pkg_w, py), QPointF(fmid_x, py))
                p.drawLine(QPointF(fmid_x, py), QPointF(fmid_x, fy))
                p.drawLine(QPointF(fmid_x, fy), QPointF(file_x, fy))
            p.setPen(QPen(QColor("#38bdf8"), 1.5))

        # Root box
        p.setPen(QPen(QColor("#34d399"), 2.0))
        p.setBrush(QColor("#064e3b"))
        p.drawRoundedRect(root_rect, 8, 8)
        p.setPen(QColor("#f8fafc"))
        p.drawText(root_rect, Qt.AlignmentFlag.AlignCenter, self.root_path.name[:20])

        # Package & file boxes
        for pkg, py, file_ys in pkg_layout:
            prect = QRectF(pkg_x, py - pkg_h / 2.0, pkg_w, pkg_h)
            p.setPen(QPen(QColor("#a78bfa"), 1.5))
            p.setBrush(QColor("#231942"))
            p.drawRoundedRect(prect, 6, 6)
            p.setPen(QColor("#f8fafc"))
            p.drawText(prect, Qt.AlignmentFlag.AlignCenter, pkg[:20])

            for fn, fy in file_ys:
                frect = QRectF(file_x, fy - file_h / 2.0, file_w, file_h)
                p.setPen(QPen(QColor("#334155"), 1.0))
                p.setBrush(QColor("#111827"))
                p.drawRoundedRect(frect, 4, 4)
                p.setPen(QColor("#e2e8f0"))
                p.drawText(QRectF(frect.x() + 8, frect.y(), frect.width() - 12, frect.height()), Qt.AlignmentFlag.AlignVCenter, fn[:28])


class _ArchDiagramDialog(QDialog):
    """Scrollable Architecture Tree Diagram dialog with PNG export & Mermaid tab."""

    def __init__(self, title: str, root_path: Path, mermaid_md: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Architecture Tree Diagram — {title}")
        self.resize(980, 660)
        lay = QVBoxLayout(self)

        hint = QLabel("Horizontal Tree Diagram showing project root, packages, and Python files.")
        hint.setStyleSheet("color: #94a3b8; font-size: 11px;")
        lay.addWidget(hint)

        self.tabs = QTabWidget()
        self.tree_canvas = _TreeDiagramCanvas(root_path, self)
        scroll_tree = QScrollArea()
        scroll_tree.setWidgetResizable(True)
        scroll_tree.setWidget(self.tree_canvas)
        scroll_tree.setStyleSheet("QScrollArea { border: 1px solid #1e293b; background: #0b0f19; }")
        self.tabs.addTab(scroll_tree, "Tree Diagram")

        md_box = QTextEdit()
        md_box.setReadOnly(True)
        md_box.setStyleSheet("background:#0b0f19; color:#e2e8f0; font-family:'Consolas',monospace; font-size:12px;")
        md_box.setPlainText(mermaid_md)
        self.tabs.addTab(md_box, "Mermaid Code")
        lay.addWidget(self.tabs, 1)

        btns = QHBoxLayout()
        btn_png = QPushButton("Export PNG...")
        btn_png.clicked.connect(self._export_png)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        btns.addStretch()
        btns.addWidget(btn_png)
        btns.addWidget(btn_close)
        lay.addLayout(btns)

    def _export_png(self) -> None:
        dest, _ = QFileDialog.getSaveFileName(self, "Save Architecture Tree Diagram", "architecture.png", "PNG Image (*.png)")
        if dest:
            self.tree_canvas.grab().save(dest, "PNG")


class LearningPluginsPanelWidget(QWidget):
    """Combines Module 11 (Learning & Project Intelligence) and Module 12 (Plugins)."""

    new_tab_requested = Signal(str, str, str)
    project_created = Signal(str)
    run_in_terminal = Signal(str)

    def __init__(
        self,
        get_context_callback: Callable[[], dict],
        plugin_mgr: PluginManager,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._get_context = get_context_callback
        self.plugin_mgr = plugin_mgr
        self.project_path: Optional[Path] = None
        self._init_ui()

    def _init_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        title = QLabel("LEARN & PLUGINS")
        title.setStyleSheet("font-weight: 700; font-size: 11px; color: #a78bfa;")
        lay.addWidget(title)

        tabs = QTabWidget()
        tabs.addTab(self._build_learning_tab(), "Learn & Intel")
        tabs.addTab(self._build_plugins_tab(), "Plugins")
        lay.addWidget(tabs, 1)

    def set_project_path(self, path: Optional[Path | str], trusted: bool = False) -> None:
        self.project_path = Path(path).resolve() if path else None
        self.refresh_plugins(trusted)

    # ------------------------------------------------------------------
    # Tab 1: Beginner Learning & Project Intelligence
    # ------------------------------------------------------------------
    def _build_learning_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 6, 4, 4)
        lay.setSpacing(5)

        btns1 = QHBoxLayout()
        b_explain = QPushButton("Explain Line-by-Line")
        b_explain.clicked.connect(self._explain_lines)
        b_missing = QPushButton("Missing Deps")
        b_missing.clicked.connect(self._check_missing_deps)
        btns1.addWidget(b_explain)
        btns1.addWidget(b_missing)
        lay.addLayout(btns1)

        btns2 = QHBoxLayout()
        b_readme = QPushButton("Generate README")
        b_readme.clicked.connect(self._gen_readme)
        b_arch = QPushButton("Arch Diagram")
        b_arch.clicked.connect(self._gen_diagram)
        btns2.addWidget(b_readme)
        btns2.addWidget(b_arch)
        lay.addLayout(btns2)

        b_new_proj = QPushButton("+ Create Project from Template...")
        b_new_proj.clicked.connect(self._create_project_template)
        lay.addWidget(b_new_proj)

        self.txt_learn = QTextEdit()
        self.txt_learn.setReadOnly(True)
        self.txt_learn.setStyleSheet("background-color: #0f141e; color: #e2e8f0; font-size: 11px;")
        self.txt_learn.setPlaceholderText("Click any tool above for beginner-friendly guidance and project docs.")
        lay.addWidget(self.txt_learn, 1)

        lay.addWidget(QLabel("Learning Resources:"))
        self.list_res = QListWidget()
        self.list_res.setMaximumHeight(95)
        for label, url in LEARNING_RESOURCES.items():
            it = QListWidgetItem(f"↗ {label}")
            it.setData(Qt.ItemDataRole.UserRole, url)
            self.list_res.addItem(it)
        self.list_res.itemDoubleClicked.connect(lambda it: QDesktopServices.openUrl(QUrl(it.data(Qt.ItemDataRole.UserRole))))
        lay.addWidget(self.list_res)
        return w

    def _explain_lines(self) -> None:
        ctx = self._get_context()
        self.txt_learn.setPlainText(explain_code_line_by_line(ctx.get("selection") or ctx.get("content", "")))

    def _resolve_project_path(self) -> Path:
        """Always resolve a valid directory (project_path -> active file dir -> cwd)."""
        if self.project_path and self.project_path.is_dir():
            return self.project_path
        ctx = self._get_context()
        proj = ctx.get("project_path")
        if proj and Path(proj).is_dir():
            return Path(proj).resolve()
        fn = ctx.get("filename", "")
        if fn and Path(fn).parent.is_dir():
            return Path(fn).parent.resolve()
        return Path.cwd().resolve()

    def _check_missing_deps(self) -> None:
        target = self._resolve_project_path()
        missing = detect_missing_dependencies(target)
        if not missing:
            self.txt_learn.setPlainText(f"✓ All detected imports in '{target.name}' are installed.")
        else:
            cmd = "pip install " + " ".join(missing)
            self.txt_learn.setPlainText(f"Missing packages in '{target.name}':\n- " + "\n- ".join(missing) + f"\n\nRun in SmartShell:\n{cmd}")

    def _gen_readme(self) -> None:
        target = self._resolve_project_path()
        md = generate_readme(target)
        self.new_tab_requested.emit("README", md, ".md")
        self.txt_learn.setPlainText(f"✓ Generated README.md for '{target.name}' in a new editor tab.\nPress Ctrl+S to save it to your project folder.")

    def _gen_diagram(self) -> None:
        target = self._resolve_project_path()
        nodes, edges = scan_architecture(target)
        md = generate_architecture_mermaid(target)
        self.new_tab_requested.emit("architecture", md, ".md")
        self.txt_learn.setPlainText(
            f"✓ Architecture diagram generated for '{target.name}': "
            f"{len(nodes)} package(s), {len(edges)} dependency link(s)."
        )
        dlg = _ArchDiagramDialog(target.name, target, md, self)
        dlg.exec()

    def _create_project_template(self) -> None:
        tpl, ok = QInputDialog.getItem(self, "Project Template", "Choose a starter template:", ProjectManager.list_templates(), 0, False)
        if not ok:
            return
        folder = QFileDialog.getExistingDirectory(self, "Choose Empty Target Folder for New Project")
        if not folder:
            return
        root = ProjectManager.create_project(folder, tpl)
        self.project_created.emit(str(root))
        self.txt_learn.setPlainText(f"Created '{tpl}' project at:\n{root}")

    # ------------------------------------------------------------------
    # Tab 2: Permission-Gated Plugin Ecosystem (Module 12)
    # ------------------------------------------------------------------
    def _build_plugins_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 6, 4, 4)
        lay.setSpacing(5)

        lbl = QLabel("Plugins declare explicit permissions and require approval before loading.")
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #94a3b8; font-size: 10px;")
        lay.addWidget(lbl)

        self.list_plugins = QListWidget()
        lay.addWidget(self.list_plugins, 1)

        row = QHBoxLayout()
        b_approve = QPushButton("Approve & Load")
        b_approve.clicked.connect(self._approve_selected)
        b_disable = QPushButton("Disable")
        b_disable.clicked.connect(self._disable_selected)
        b_new = QPushButton("+ Sample")
        b_new.clicked.connect(self._create_sample)
        row.addWidget(b_approve)
        row.addWidget(b_disable)
        row.addWidget(b_new)
        lay.addLayout(row)

        self.lbl_plugin_msg = QLabel("No unapproved plugin code is ever executed.")
        self.lbl_plugin_msg.setWordWrap(True)
        self.lbl_plugin_msg.setStyleSheet("color: #34d399; font-size: 10px;")
        lay.addWidget(self.lbl_plugin_msg)
        return w

    def refresh_plugins(self, trusted: bool = False) -> None:
        self.list_plugins.clear()
        for lp in self.plugin_mgr.discover(self.project_path, workspace_trusted=trusted):
            state = "LOADED" if lp.loaded else ("APPROVED" if lp.approved else "RESTRICTED")
            perms = ", ".join(lp.manifest.permissions) or "none"
            it = QListWidgetItem(f"[{state}] {lp.manifest.name} v{lp.manifest.version} ({lp.manifest.category})\n   perms: {perms}")
            it.setData(Qt.ItemDataRole.UserRole, lp.manifest.id)
            self.list_plugins.addItem(it)

    def _approve_selected(self) -> None:
        it = self.list_plugins.currentItem()
        if not it:
            return
        pid = it.data(Qt.ItemDataRole.UserRole)
        ok, msg = self.plugin_mgr.approve_and_load(pid)
        self.lbl_plugin_msg.setText(msg if ok else f"Error: {msg}")
        self.refresh_plugins()

    def _disable_selected(self) -> None:
        it = self.list_plugins.currentItem()
        if not it:
            return
        self.plugin_mgr.disable(it.data(Qt.ItemDataRole.UserRole))
        self.refresh_plugins()

    def _create_sample(self) -> None:
        name, ok = QInputDialog.getText(self, "Sample Plugin", "Plugin ID (e.g. my_helper):")
        if ok and name.strip():
            path = self.plugin_mgr.create_sample_plugin(name.strip())
            self.lbl_plugin_msg.setText(f"Created sample manifest: {path}")
            self.refresh_plugins()
