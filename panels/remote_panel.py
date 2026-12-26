"""Remote Explorer panel for SSH hosts and active local dev ports."""

from __future__ import annotations

import json
import subprocess
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


class _AddHostDialog(QDialog):
    """Minimal dialog to add a saved SSH target (uses system ssh keys/agent)."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Add SSH Host")
        self.resize(340, 180)
        layout = QFormLayout(self)
        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("My Server")
        self.txt_host = QLineEdit()
        self.txt_host.setPlaceholderText("example.com or 192.168.1.10")
        self.txt_user = QLineEdit()
        self.txt_user.setPlaceholderText("ubuntu")
        self.txt_port = QLineEdit("22")

        layout.addRow("Label:", self.txt_name)
        layout.addRow("Host:", self.txt_host)
        layout.addRow("User:", self.txt_user)
        layout.addRow("Port:", self.txt_port)

        btns = QHBoxLayout()
        btn_ok = QPushButton("Save")
        btn_ok.clicked.connect(self.accept)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_ok)
        btns.addWidget(btn_cancel)
        layout.addRow(btns)

    def get_host(self) -> dict:
        return {
            "name": self.txt_name.text().strip() or self.txt_host.text().strip(),
            "host": self.txt_host.text().strip(),
            "user": self.txt_user.text().strip(),
            "port": self.txt_port.text().strip() or "22",
        }


class RemoteExplorerWidget(QWidget):
    """Manages SSH host shortcuts and lists active local listening ports."""

    run_in_terminal = Signal(str)
    output_message = Signal(str, str)

    def __init__(self, settings=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.settings = settings
        self.hosts: list[dict] = self._load_hosts()
        self._init_ui()
        self.refresh()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        title = QLabel("REMOTE EXPLORER")
        title.setStyleSheet("font-weight: 600; font-size: 11px; color: #bbbbbb;")
        layout.addWidget(title)

        btn_row = QHBoxLayout()
        btn_add = QPushButton("+ SSH Host")
        btn_add.clicked.connect(self._add_host)
        btn_del = QPushButton("Remove")
        btn_del.clicked.connect(self._remove_host)
        btn_refresh = QPushButton("↻")
        btn_refresh.setToolTip("Refresh hosts & local ports")
        btn_refresh.clicked.connect(self.refresh)
        btn_row.addWidget(btn_add)
        btn_row.addWidget(btn_del)
        btn_row.addWidget(btn_refresh)
        layout.addLayout(btn_row)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.itemDoubleClicked.connect(self._on_item_activated)
        layout.addWidget(self.tree, 1)

        act_row = QHBoxLayout()
        btn_ssh = QPushButton("Open SSH")
        btn_ssh.clicked.connect(self._connect_selected)
        btn_ls = QPushButton("List Files")
        btn_ls.clicked.connect(self._list_remote_files)
        btn_test = QPushButton("Test")
        btn_test.clicked.connect(self._test_selected)
        act_row.addWidget(btn_ssh)
        act_row.addWidget(btn_ls)
        act_row.addWidget(btn_test)
        layout.addLayout(act_row)

        note = QLabel("Uses system SSH keys/agent — no passwords stored.")
        note.setStyleSheet("color: #777777; font-size: 10px;")
        note.setWordWrap(True)
        layout.addWidget(note)

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _load_hosts(self) -> list[dict]:
        if not self.settings:
            return []
        raw = self.settings.get("remote/ssh_hosts", "[]")
        try:
            data = json.loads(raw) if isinstance(raw, str) else raw
            return list(data) if isinstance(data, list) else []
        except Exception:
            return []

    def _save_hosts(self) -> None:
        if self.settings:
            self.settings.set("remote/ssh_hosts", json.dumps(self.hosts))

    # ------------------------------------------------------------------
    # UI refresh
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self.tree.clear()

        ssh_root = QTreeWidgetItem([f"SSH Targets ({len(self.hosts)})"])
        ssh_root.setExpanded(True)
        for idx, h in enumerate(self.hosts):
            target = f"{h['user']}@{h['host']}" if h.get("user") else h["host"]
            label = f"🖥 {h['name']}  ({target}:{h.get('port', '22')})"
            item = QTreeWidgetItem([label])
            item.setData(0, Qt.ItemDataRole.UserRole, {"type": "ssh", "index": idx})
            ssh_root.addChild(item)
        self.tree.addTopLevelItem(ssh_root)

        ports_root = QTreeWidgetItem(["Forwarded / Local Listening Ports"])
        ports_root.setExpanded(True)
        for port_info in self._scan_local_ports():
            item = QTreeWidgetItem([f"🌐 {port_info}"])
            item.setData(0, Qt.ItemDataRole.UserRole, {"type": "port", "label": port_info})
            ports_root.addChild(item)
        self.tree.addTopLevelItem(ports_root)

    def _scan_local_ports(self) -> list[str]:
        results: list[str] = []
        try:
            import psutil

            seen: set[int] = set()
            for conn in psutil.net_connections(kind="inet"):
                if conn.status == "LISTEN" and conn.laddr:
                    port = conn.laddr.port
                    if port in seen or len(results) >= 20:
                        continue
                    seen.add(port)
                    proc_name = ""
                    if conn.pid:
                        try:
                            proc_name = f" ({psutil.Process(conn.pid).name()})"
                        except Exception:
                            pass
                    results.append(f"localhost:{port}{proc_name}")
            results.sort()
        except Exception:
            results.append("Install psutil to inspect listening ports.")
        return results or ["No listening ports detected"]

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _selected_host(self) -> Optional[dict]:
        item = self.tree.currentItem()
        if not item:
            return None
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data.get("type") == "ssh":
            return self.hosts[data["index"]]
        return None

    def _add_host(self) -> None:
        dlg = _AddHostDialog(self)
        if dlg.exec():
            entry = dlg.get_host()
            if not entry["host"]:
                QMessageBox.warning(self, "SSH Host", "Host address is required.")
                return
            self.hosts.append(entry)
            self._save_hosts()
            self.refresh()

    def _remove_host(self) -> None:
        item = self.tree.currentItem()
        if not item:
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data.get("type") == "ssh":
            self.hosts.pop(data["index"])
            self._save_hosts()
            self.refresh()

    def _ssh_cmd_prefix(self, h: dict) -> str:
        target = f"{h['user']}@{h['host']}" if h.get("user") else h["host"]
        port = h.get("port", "22")
        port_flag = f"-p {port} " if str(port) != "22" else ""
        return f"ssh {port_flag}{target}"

    def _connect_selected(self) -> None:
        h = self._selected_host()
        if not h:
            return
        self.run_in_terminal.emit(self._ssh_cmd_prefix(h))

    def _list_remote_files(self) -> None:
        h = self._selected_host()
        if not h:
            return
        self.run_in_terminal.emit(f"{self._ssh_cmd_prefix(h)} ls -la")

    def _test_selected(self) -> None:
        h = self._selected_host()
        if not h:
            return
        target = f"{h['user']}@{h['host']}" if h.get("user") else h["host"]
        args = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-p", str(h.get("port", "22")), target, "echo OK"]
        try:
            res = subprocess.run(args, capture_output=True, text=True, timeout=8)
            if res.returncode == 0:
                self.output_message.emit(f"[Remote] Connected to {target} ✓\n", "#4ec9b0")
            else:
                self.output_message.emit(f"[Remote] {res.stderr.strip() or 'Connection failed'}\n", "#f14c4c")
        except Exception as e:
            self.output_message.emit(f"[Remote] Error: {e}\n", "#f14c4c")

    def _on_item_activated(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data.get("type") == "ssh":
            self._connect_selected()
