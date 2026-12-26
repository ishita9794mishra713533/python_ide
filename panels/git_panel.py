"""Source Control / Git Version Control sidebar panel for SmartIDE."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


class GitPanelWidget(QWidget):
    """Lightweight Git Source Control panel backed by the system `git` CLI."""

    file_open_requested = Signal(str)
    output_message = Signal(str, str)  # (text, color)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.project_path: Optional[Path] = None
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # Header
        hdr = QHBoxLayout()
        title = QLabel("SOURCE CONTROL")
        title.setStyleSheet("font-weight: 600; font-size: 11px; color: #bbbbbb;")
        hdr.addWidget(title, 1)

        for label, tip, handler in [
            ("↻", "Refresh status", self.refresh),
            ("↓", "Git Pull", self._pull),
            ("↑", "Git Push", self._push),
            ("📜", "Recent Commits", self._show_log),
        ]:
            btn = QToolButton()
            btn.setText(label)
            btn.setToolTip(tip)
            btn.clicked.connect(handler)
            hdr.addWidget(btn)
        layout.addLayout(hdr)

        # Branch row
        br_row = QHBoxLayout()
        self.lbl_branch = QLabel("Branch: —")
        self.lbl_branch.setStyleSheet("color: #4ec9b0; font-size: 11px;")
        self.btn_branch = QPushButton("Switch")
        self.btn_branch.setStyleSheet("padding: 2px 8px; font-size: 11px;")
        self.btn_branch.clicked.connect(self._switch_or_create_branch)
        self.btn_init = QPushButton("Init Repo")
        self.btn_init.setStyleSheet("padding: 2px 8px; font-size: 11px;")
        self.btn_init.clicked.connect(self._init_repo)
        br_row.addWidget(self.lbl_branch, 1)
        br_row.addWidget(self.btn_branch)
        br_row.addWidget(self.btn_init)
        layout.addLayout(br_row)

        # Commit bar
        self.txt_commit = QLineEdit()
        self.txt_commit.setPlaceholderText("Commit message...")
        self.txt_commit.returnPressed.connect(self._commit)
        layout.addWidget(self.txt_commit)

        act_row = QHBoxLayout()
        self.btn_stage_all = QPushButton("Stage All")
        self.btn_stage_all.clicked.connect(self._stage_all)
        self.btn_ai_msg = QPushButton("AI Msg")
        self.btn_ai_msg.setToolTip("Generate a commit message from staged/pending diff")
        self.btn_ai_msg.clicked.connect(self._generate_ai_commit_msg)
        self.btn_commit = QPushButton("Commit")
        self.btn_commit.clicked.connect(self._commit)
        act_row.addWidget(self.btn_stage_all)
        act_row.addWidget(self.btn_ai_msg)
        act_row.addWidget(self.btn_commit)
        layout.addLayout(act_row)

        self.lbl_status = QLabel("Open a project folder.")
        self.lbl_status.setStyleSheet("color: #888888; font-size: 11px;")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)

        # Changes tree
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.tree, 1)

        # Bottom file actions
        btm = QHBoxLayout()
        btn_stage = QPushButton("Stage")
        btn_stage.clicked.connect(self._stage_selected)
        btn_unstage = QPushButton("Unstage")
        btn_unstage.clicked.connect(self._unstage_selected)
        btn_diff = QPushButton("Diff")
        btn_diff.clicked.connect(self._show_diff)
        btn_conflicts = QPushButton("Conflicts")
        btn_conflicts.setToolTip("Find Git merge conflict markers in workspace")
        btn_conflicts.clicked.connect(self._show_conflicts)
        btm.addWidget(btn_stage)
        btm.addWidget(btn_unstage)
        btm.addWidget(btn_diff)
        btm.addWidget(btn_conflicts)
        layout.addLayout(btm)

    # ------------------------------------------------------------------
    # Git helper
    # ------------------------------------------------------------------
    def _run_git(self, args: list[str]) -> Tuple[int, str, str]:
        if not self.project_path:
            return 1, "", "No project folder opened."
        try:
            res = subprocess.run(
                ["git"] + args,
                cwd=str(self.project_path),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
            )
            return res.returncode, res.stdout, res.stderr
        except FileNotFoundError:
            return 127, "", "git is not installed or not in PATH."
        except Exception as e:
            return 1, "", str(e)

    def set_project_path(self, path: Optional[Path | str]) -> None:
        self.project_path = Path(path).resolve() if path else None
        self.refresh()

    def refresh(self) -> None:
        self.tree.clear()
        if not self.project_path or not self.project_path.is_dir():
            self.lbl_branch.setText("Branch: —")
            self.lbl_status.setText("Open a project folder.")
            self.btn_init.setVisible(False)
            self.btn_branch.setVisible(False)
            return

        code, out, err = self._run_git(["rev-parse", "--is-inside-work-tree"])
        if code != 0:
            self.lbl_branch.setText("Not a Git repo")
            self.lbl_status.setText(err.strip() or "Click 'Init Repo' to start version control.")
            self.btn_init.setVisible(code != 127)
            self.btn_branch.setVisible(False)
            return

        self.btn_init.setVisible(False)
        self.btn_branch.setVisible(True)

        _, branch_out, _ = self._run_git(["branch", "--show-current"])
        branch = branch_out.strip() or "DETACHED"
        self.lbl_branch.setText(f"⎇ {branch}")

        code, status_out, err = self._run_git(["status", "--porcelain"])
        if code != 0:
            self.lbl_status.setText(err.strip())
            return

        staged_root = QTreeWidgetItem(["Staged Changes"])
        changes_root = QTreeWidgetItem(["Changes"])
        staged_root.setExpanded(True)
        changes_root.setExpanded(True)

        staged_count = 0
        change_count = 0

        for line in status_out.splitlines():
            if len(line) < 4:
                continue
            x, y = line[0], line[1]
            rel_path = line[3:].strip().strip('"')
            if " -> " in rel_path:
                rel_path = rel_path.split(" -> ", 1)[1]

            if x not in (" ", "?"):
                item = QTreeWidgetItem([f"[{x}] {rel_path}"])
                item.setData(0, Qt.ItemDataRole.UserRole, (rel_path, "staged"))
                staged_root.addChild(item)
                staged_count += 1
            if y != " " or x == "?":
                badge = "U" if x == "?" else y
                item = QTreeWidgetItem([f"[{badge}] {rel_path}"])
                item.setData(0, Qt.ItemDataRole.UserRole, (rel_path, "unstaged"))
                changes_root.addChild(item)
                change_count += 1

        if staged_count:
            staged_root.setText(0, f"Staged Changes ({staged_count})")
            self.tree.addTopLevelItem(staged_root)
        if change_count:
            changes_root.setText(0, f"Changes ({change_count})")
            self.tree.addTopLevelItem(changes_root)

        if staged_count == 0 and change_count == 0:
            self.lbl_status.setText("Working tree clean ✓")
        else:
            self.lbl_status.setText(f"{staged_count} staged, {change_count} pending.")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _selected_entry(self) -> Optional[Tuple[str, str]]:
        item = self.tree.currentItem()
        if not item:
            return None
        return item.data(0, Qt.ItemDataRole.UserRole)

    def _init_repo(self) -> None:
        code, out, err = self._run_git(["init"])
        self.output_message.emit((out or err).strip() + "\n", "#4ec9b0" if code == 0 else "#f14c4c")
        self.refresh()

    def _stage_all(self) -> None:
        code, _, err = self._run_git(["add", "-A"])
        if code != 0:
            QMessageBox.warning(self, "Git Add", err.strip())
        self.refresh()

    def _stage_selected(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        rel_path, _ = entry
        code, _, err = self._run_git(["add", "--", rel_path])
        if code != 0:
            QMessageBox.warning(self, "Git Add", err.strip())
        self.refresh()

    def _unstage_selected(self) -> None:
        entry = self._selected_entry()
        if not entry:
            return
        rel_path, _ = entry
        code, _, err = self._run_git(["restore", "--staged", "--", rel_path])
        if code != 0:
            code, _, err = self._run_git(["reset", "HEAD", "--", rel_path])
        if code != 0:
            QMessageBox.warning(self, "Git Unstage", err.strip())
        self.refresh()

    def _commit(self) -> None:
        msg = self.txt_commit.text().strip()
        if not msg:
            QMessageBox.information(self, "Git Commit", "Enter a commit message first.")
            return
        code, out, err = self._run_git(["commit", "-m", msg])
        if code == 0:
            self.txt_commit.clear()
            self.output_message.emit(f"[git commit] {out.strip()}\n", "#4ec9b0")
        else:
            QMessageBox.warning(self, "Git Commit", (err or out).strip())
        self.refresh()

    def _pull(self) -> None:
        code, out, err = self._run_git(["pull"])
        self.output_message.emit(f"[git pull] {(out or err).strip()}\n", "#4ec9b0" if code == 0 else "#f14c4c")
        self.refresh()

    def _push(self) -> None:
        code, out, err = self._run_git(["push"])
        self.output_message.emit(f"[git push] {(out or err).strip()}\n", "#4ec9b0" if code == 0 else "#f14c4c")
        self.refresh()

    def _switch_or_create_branch(self) -> None:
        code, out, _ = self._run_git(["branch", "--list"])
        branches = [b.lstrip("* ").strip() for b in out.splitlines() if b.strip()]
        name, ok = QInputDialog.getItem(
            self,
            "Git Branch",
            "Select an existing branch or type a new branch name:",
            branches,
            0,
            True,
        )
        if not ok or not name.strip():
            return
        name = name.strip()
        if name in branches:
            code, b_out, err = self._run_git(["checkout", name])
        else:
            code, b_out, err = self._run_git(["checkout", "-b", name])
        if code != 0:
            QMessageBox.warning(self, "Git Branch", (err or b_out).strip())
        else:
            self.output_message.emit(f"[git] {(err or b_out).strip()}\n", "#569cd6")
        self.refresh()

    def _show_diff(self) -> None:
        entry = self._selected_entry()
        if not entry:
            code, out, err = self._run_git(["diff"])
            title = "Git Diff (Working Tree)"
        else:
            rel_path, state = entry
            args = ["diff", "--cached", "--", rel_path] if state == "staged" else ["diff", "--", rel_path]
            code, out, err = self._run_git(args)
            title = f"Diff: {rel_path}"
        self._show_text_dialog(title, out or err or "No diff output.")

    def _generate_ai_commit_msg(self) -> None:
        code, stat, _ = self._run_git(["diff", "--cached", "--stat"])
        if not stat.strip():
            code, stat, _ = self._run_git(["status", "--porcelain"])
        lines = [l.strip() for l in stat.splitlines() if l.strip() and "changed" not in l]
        if not lines:
            self.txt_commit.setText("chore: update workspace")
            return
        files = [l.split()[0].lstrip("MADRCU?!") for l in lines[:3]]
        suffix = f" (+{len(lines) - 3} more)" if len(lines) > 3 else ""
        self.txt_commit.setText(f"chore: update {', '.join(files)}{suffix}")

    def _show_conflicts(self) -> None:
        code, out, err = self._run_git(["grep", "-n", "<<<<<<<"])
        if code == 0 and out.strip():
            self._show_text_dialog("Merge Conflicts Found", out)
        else:
            self._show_text_dialog("Merge Conflicts", "No merge conflict markers (<<<<<<<) found ✓")

    def _show_log(self) -> None:
        code, out, err = self._run_git(["log", "--oneline", "--decorate", "-n", "25"])
        self._show_text_dialog("Recent Commits", out or err or "No commits yet.")

    def _show_text_dialog(self, title: str, text: str) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(700, 460)
        lay = QVBoxLayout(dlg)
        viewer = QTextEdit()
        viewer.setReadOnly(True)
        viewer.setStyleSheet(
            "QTextEdit { background-color: #181818; color: #d4d4d4; "
            "font-family: 'Consolas', monospace; font-size: 12px; }"
        )
        viewer.setPlainText(text)
        lay.addWidget(viewer)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(dlg.accept)
        lay.addWidget(btn_close)
        dlg.exec()

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and self.project_path:
            rel_path, _ = data
            full_path = self.project_path / rel_path
            if full_path.is_file():
                self.file_open_requested.emit(str(full_path))
