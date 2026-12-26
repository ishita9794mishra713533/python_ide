"""Integrations Hub sidebar panel: Gemini API, Google Antigravity SDK, Supabase, n8n, MCP."""

from __future__ import annotations

import datetime
import importlib.metadata
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from panels.ai_templates import TEMPLATES, resolve_secret


def _pkg_version(pkg: str) -> str:
    try:
        return importlib.metadata.version(pkg)
    except importlib.metadata.PackageNotFoundError:
        return ""


class IntegrationsPanelWidget(QWidget):
    """Unified hub for Gemini API, Google SDK, Supabase, n8n webhooks, and MCP servers."""

    new_tab_requested = Signal(str, str, str)  # (title_prefix, content, ext)
    run_in_terminal = Signal(str)
    output_message = Signal(str, str)

    def __init__(self, get_context_callback: Callable[[], dict], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._get_context = get_context_callback
        self.project_path: Optional[Path] = None
        self._init_ui()
        self.refresh_all()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        hdr = QHBoxLayout()
        title = QLabel("INTEGRATIONS HUB")
        title.setStyleSheet("font-weight: 700; font-size: 11px; color: #bbbbbb;")
        hdr.addWidget(title, 1)
        btn_ref = QPushButton("↻")
        btn_ref.setStyleSheet("padding: 2px 7px;")
        btn_ref.setToolTip("Refresh SDK & MCP status")
        btn_ref.clicked.connect(self.refresh_all)
        hdr.addWidget(btn_ref)
        layout.addLayout(hdr)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_google_tab(), "Gemini/SDK")
        self.tabs.addTab(self._build_supabase_tab(), "Supabase")
        self.tabs.addTab(self._build_n8n_tab(), "n8n")
        self.tabs.addTab(self._build_mcp_tab(), "MCP")
        layout.addWidget(self.tabs, 1)

    def set_project_path(self, path: Optional[Path | str]) -> None:
        self.project_path = Path(path).resolve() if path else None
        self.refresh_all()

    def refresh_all(self) -> None:
        self._refresh_google_status()
        self._refresh_mcp_list()
        proj = str(self.project_path) if self.project_path else None
        sb_url = resolve_secret("SUPABASE_URL", proj)
        if sb_url and not self.txt_sb_url.text():
            self.txt_sb_url.setText(sb_url)
        n8n_url = resolve_secret("N8N_WEBHOOK_URL", proj)
        if n8n_url and not self.txt_n8n_url.text():
            self.txt_n8n_url.setText(n8n_url)

    # ------------------------------------------------------------------
    # Tab 1: Gemini API & Google Antigravity SDK
    # ------------------------------------------------------------------
    def _build_google_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 6, 4, 4)
        lay.setSpacing(5)

        self.lbl_google_status = QLabel()
        self.lbl_google_status.setWordWrap(True)
        self.lbl_google_status.setStyleSheet("color: #4ec9b0; font-size: 11px;")
        lay.addWidget(self.lbl_google_status)

        key_row = QHBoxLayout()
        btn_install = QPushButton("Install google-genai")
        btn_install.clicked.connect(lambda: self.run_in_terminal.emit("pip install -U google-genai"))
        btn_key = QPushButton("Get API Key")
        btn_key.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://aistudio.google.com/app/api-keys")))
        key_row.addWidget(btn_install)
        key_row.addWidget(btn_key)
        lay.addLayout(key_row)

        lay.addWidget(QLabel("Gemini API Starters (Interactions API):"))
        for label, key in [
            ("Streaming Multi-Turn (gemini-4-hydrogen)", "gemini_interactions"),
            ("Decisions API (gemini-decision-2)", "gemini_decisions"),
            ("Deep Research Agent (v1beta)", "gemini_deep_research"),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _=False, k=key: self.new_tab_requested.emit(k, TEMPLATES[k], ".py"))
            lay.addWidget(btn)

        lay.addWidget(QLabel("Google Antigravity SDK Starters:"))
        for label, key in [
            ("Multi-Agent Swarm (Subagents)", "agy_swarm"),
            ("Agent + Custom Python Tool", "agy_agent"),
            ("Agent + MCP Server + Policy", "agy_mcp_agent"),
            ("Local Agent (Ollama / Offline)", "agy_local_ollama"),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _=False, k=key: self.new_tab_requested.emit(k, TEMPLATES[k], ".py"))
            lay.addWidget(btn)

        btn_install_agy = QPushButton("Install google-antigravity")
        btn_install_agy.clicked.connect(lambda: self.run_in_terminal.emit("pip install -U google-antigravity"))
        lay.addWidget(btn_install_agy)
        lay.addStretch()
        return w

    def _refresh_google_status(self) -> None:
        proj = str(self.project_path) if self.project_path else None
        genai_ver = _pkg_version("google-genai")
        agy_ver = _pkg_version("google-antigravity")
        has_key = bool(resolve_secret("GEMINI_API_KEY", proj) or resolve_secret("GOOGLE_API_KEY", proj))
        self.lbl_google_status.setText(
            f"google-genai       : {genai_ver or 'not installed'}\n"
            f"google-antigravity : {agy_ver or 'not installed'}\n"
            f"GEMINI_API_KEY     : {'SET ✓' if has_key else 'not set (env or .env)'}"
        )

    # ------------------------------------------------------------------
    # Tab 2: Supabase Studio
    # ------------------------------------------------------------------
    def _build_supabase_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 6, 4, 4)
        lay.setSpacing(5)

        sb_ver = _pkg_version("supabase")
        lbl = QLabel(f"supabase-py: {sb_ver or 'optional'}  •  Use publishable/anon key (never service_role).")
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #4ec9b0; font-size: 10px;")
        lay.addWidget(lbl)

        self.txt_sb_url = QLineEdit()
        self.txt_sb_url.setPlaceholderText("SUPABASE_URL (https://<ref>.supabase.co)")
        self.txt_sb_key = QLineEdit()
        self.txt_sb_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_sb_key.setPlaceholderText("Publishable key (or .env SUPABASE_PUBLISHABLE_KEY)")
        self.txt_sb_table = QLineEdit("notes")
        self.txt_sb_table.setPlaceholderText("Table name")
        lay.addWidget(self.txt_sb_url)
        lay.addWidget(self.txt_sb_key)
        lay.addWidget(self.txt_sb_table)

        row = QHBoxLayout()
        btn_fetch = QPushButton("Query Table")
        btn_fetch.clicked.connect(self._query_supabase)
        btn_inst = QPushButton("Install SDK")
        btn_inst.clicked.connect(lambda: self.run_in_terminal.emit("pip install supabase python-dotenv"))
        row.addWidget(btn_fetch)
        row.addWidget(btn_inst)
        lay.addLayout(row)

        btn_client = QPushButton("Scaffold Python Client")
        btn_client.clicked.connect(lambda: self.new_tab_requested.emit("supabase_app", TEMPLATES["supabase_client"], ".py"))
        btn_sql = QPushButton("Generate Secure RLS SQL")
        btn_sql.clicked.connect(lambda: self.new_tab_requested.emit("supabase_rls", TEMPLATES["supabase_rls_sql"], ".sql"))
        lay.addWidget(btn_client)
        lay.addWidget(btn_sql)

        self.txt_sb_out = QTextEdit()
        self.txt_sb_out.setReadOnly(True)
        self.txt_sb_out.setStyleSheet("background-color: #0f141e; color: #e2e8f0; font-family: 'Consolas', monospace; font-size: 11px;")
        lay.addWidget(self.txt_sb_out, 1)
        return w

    def _query_supabase(self) -> None:
        proj = str(self.project_path) if self.project_path else None
        url = (self.txt_sb_url.text().strip() or resolve_secret("SUPABASE_URL", proj)).rstrip("/")
        key = (
            self.txt_sb_key.text().strip()
            or resolve_secret("SUPABASE_PUBLISHABLE_KEY", proj)
            or resolve_secret("SUPABASE_ANON_KEY", proj)
            or resolve_secret("SUPABASE_KEY", proj)
        )
        table = self.txt_sb_table.text().strip()
        if not url or not key or not table:
            self.txt_sb_out.setPlainText("Enter SUPABASE_URL, publishable key (or set in .env), and table name.")
            return
        req = urllib.request.Request(
            f"{url}/rest/v1/{table}?select=*&limit=10",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            self.txt_sb_out.setPlainText(json.dumps(data, indent=2))
        except urllib.error.HTTPError as e:
            self.txt_sb_out.setPlainText(f"HTTP {e.code}: {e.read().decode('utf-8', errors='replace')[:400]}")
        except Exception as e:
            self.txt_sb_out.setPlainText(f"Error: {e}")

    # ------------------------------------------------------------------
    # Tab 3: n8n Webhook Automation Bridge
    # ------------------------------------------------------------------
    def _build_n8n_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 6, 4, 4)
        lay.setSpacing(5)

        lbl = QLabel("Trigger n8n webhooks directly from SmartIDE (e.g., error alerts, CI pings).")
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        lay.addWidget(lbl)

        self.txt_n8n_url = QLineEdit()
        self.txt_n8n_url.setPlaceholderText("N8N_WEBHOOK_URL (https://.../webhook/...)")
        lay.addWidget(self.txt_n8n_url)

        self.txt_n8n_payload = QTextEdit()
        self.txt_n8n_payload.setMaximumHeight(90)
        self.txt_n8n_payload.setPlainText('{\n  "event": "smartide_ping",\n  "message": "Hello from SmartIDE!"\n}')
        self.txt_n8n_payload.setStyleSheet("background-color: #0f141e; color: #e2e8f0; font-family: 'Consolas', monospace; font-size: 11px;")
        lay.addWidget(self.txt_n8n_payload)

        row = QHBoxLayout()
        btn_send = QPushButton("Send Webhook")
        btn_send.clicked.connect(self._send_n8n_webhook)
        btn_err = QPushButton("Send Last Error")
        btn_err.clicked.connect(self._send_last_error_to_n8n)
        row.addWidget(btn_send)
        row.addWidget(btn_err)
        lay.addLayout(row)

        btn_wf = QPushButton("Scaffold n8n Workflow JSON")
        btn_wf.clicked.connect(lambda: self.new_tab_requested.emit("n8n_smartide_workflow", TEMPLATES["n8n_workflow_json"], ".json"))
        lay.addWidget(btn_wf)

        self.txt_n8n_out = QTextEdit()
        self.txt_n8n_out.setReadOnly(True)
        self.txt_n8n_out.setStyleSheet("background-color: #0f141e; color: #e2e8f0; font-family: 'Consolas', monospace; font-size: 11px;")
        lay.addWidget(self.txt_n8n_out, 1)
        return w

    def _post_n8n(self, payload: dict) -> None:
        proj = str(self.project_path) if self.project_path else None
        url = self.txt_n8n_url.text().strip() or resolve_secret("N8N_WEBHOOK_URL", proj)
        if not url:
            self.txt_n8n_out.setPlainText("Enter an n8n Webhook URL (or set N8N_WEBHOOK_URL in .env).")
            return
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            self.txt_n8n_out.setPlainText(f"✓ HTTP {resp.status}\n{body[:1000]}")
        except Exception as e:
            self.txt_n8n_out.setPlainText(f"✗ Failed: {e}")

    def _send_n8n_webhook(self) -> None:
        try:
            payload = json.loads(self.txt_n8n_payload.toPlainText())
        except Exception as e:
            self.txt_n8n_out.setPlainText(f"Invalid JSON payload: {e}")
            return
        self._post_n8n(payload)

    def _send_last_error_to_n8n(self) -> None:
        ctx = self._get_context()
        self._post_n8n({
            "event": "smartide_error",
            "file": ctx.get("filename", "unknown"),
            "timestamp": datetime.datetime.now().isoformat(),
            "output": (ctx.get("terminal_output") or "")[-2000:],
        })

    # ------------------------------------------------------------------
    # Tab 4: MCP Server Manager (.mcp.json)
    # ------------------------------------------------------------------
    def _build_mcp_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 6, 4, 4)
        lay.setSpacing(5)

        self.lbl_mcp_file = QLabel(".mcp.json: open a project folder")
        self.lbl_mcp_file.setStyleSheet("color: #94a3b8; font-size: 10px;")
        self.lbl_mcp_file.setWordWrap(True)
        lay.addWidget(self.lbl_mcp_file)

        self.list_mcp = QListWidget()
        lay.addWidget(self.list_mcp, 1)

        row1 = QHBoxLayout()
        btn_probe = QPushButton("Test HTTP")
        btn_probe.clicked.connect(self._probe_selected_mcp)
        btn_del = QPushButton("Remove")
        btn_del.clicked.connect(self._remove_selected_mcp)
        row1.addWidget(btn_probe)
        row1.addWidget(btn_del)
        lay.addLayout(row1)

        lay.addWidget(QLabel("Add Quick Preset to .mcp.json:"))
        for label, name, cfg in [
            ("+ Supabase MCP", "supabase", {"type": "http", "url": "https://mcp.supabase.com/mcp"}),
            ("+ Gemini Docs MCP", "gemini-docs", {"type": "http", "url": "https://gemini-api-docs-mcp.dev"}),
            ("+ Local Python MCP", "smartide_local", {"command": "python", "args": ["mcp_server.py"]}),
        ]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _=False, n=name, c=cfg: self._add_mcp_entry(n, c))
            lay.addWidget(btn)

        btn_scaffold = QPushButton("Scaffold mcp_server.py (FastMCP)")
        btn_scaffold.clicked.connect(lambda: self.new_tab_requested.emit("mcp_server", TEMPLATES["mcp_server_py"], ".py"))
        lay.addWidget(btn_scaffold)

        self.txt_mcp_out = QTextEdit()
        self.txt_mcp_out.setReadOnly(True)
        self.txt_mcp_out.setMaximumHeight(95)
        self.txt_mcp_out.setStyleSheet("background-color: #0f141e; color: #e2e8f0; font-family: 'Consolas', monospace; font-size: 11px;")
        lay.addWidget(self.txt_mcp_out)
        return w

    def _mcp_path(self) -> Optional[Path]:
        return (self.project_path / ".mcp.json") if self.project_path else None

    def _load_mcp_json(self) -> dict:
        p = self._mcp_path()
        if p and p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                return {"mcpServers": {}}
        return {"mcpServers": {}}

    def _save_mcp_json(self, data: dict) -> None:
        p = self._mcp_path()
        if not p:
            QMessageBox.information(self, "MCP", "Open a project folder first.")
            return
        p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        self._refresh_mcp_list()

    def _refresh_mcp_list(self) -> None:
        self.list_mcp.clear()
        p = self._mcp_path()
        if not p:
            self.lbl_mcp_file.setText(".mcp.json: open a project folder")
            return
        self.lbl_mcp_file.setText(f"Config: {p}" + (" (exists)" if p.is_file() else " (will be created)"))
        servers = self._load_mcp_json().get("mcpServers", {})
        for name, cfg in servers.items():
            target = cfg.get("url") or f"{cfg.get('command', '')} {' '.join(cfg.get('args', []))}".strip()
            item = QListWidgetItem(f"● {name}  —  {target}")
            item.setData(Qt.ItemDataRole.UserRole, (name, cfg))
            self.list_mcp.addItem(item)

    def _add_mcp_entry(self, name: str, cfg: dict) -> None:
        data = self._load_mcp_json()
        data.setdefault("mcpServers", {})[name] = cfg
        self._save_mcp_json(data)
        self.txt_mcp_out.setPlainText(f"Added '{name}' to .mcp.json ✓")

    def _remove_selected_mcp(self) -> None:
        item = self.list_mcp.currentItem()
        if not item:
            return
        name, _ = item.data(Qt.ItemDataRole.UserRole)
        data = self._load_mcp_json()
        data.get("mcpServers", {}).pop(name, None)
        self._save_mcp_json(data)

    def _probe_selected_mcp(self) -> None:
        item = self.list_mcp.currentItem()
        if not item:
            return
        name, cfg = item.data(Qt.ItemDataRole.UserRole)
        url = cfg.get("url")
        if not url:
            self.txt_mcp_out.setPlainText(f"'{name}' is a stdio server ({cfg.get('command')}). Use Scaffold/Run to test it.")
            return
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=8) as resp:
                self.txt_mcp_out.setPlainText(f"✓ {name} reachable (HTTP {resp.status})")
        except urllib.error.HTTPError as e:
            note = " (expected: OAuth/token required)" if e.code == 401 else ""
            self.txt_mcp_out.setPlainText(f"● {name} reachable — HTTP {e.code}{note}")
        except Exception as e:
            self.txt_mcp_out.setPlainText(f"✗ {name} unreachable: {e}")
