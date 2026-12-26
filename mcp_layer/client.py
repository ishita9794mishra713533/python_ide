"""SmartIDE MCP Client (Module 5): manages `.mcp.json` and probes external servers."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, Optional, Tuple


class MCPClient:
    """Reads/writes workspace `.mcp.json` and tests HTTP MCP server connectivity."""

    def __init__(self, project_root: Optional[Path | str] = None):
        self.project_root = Path(project_root).resolve() if project_root else None

    def set_project_root(self, path: Optional[Path | str]) -> None:
        self.project_root = Path(path).resolve() if path else None

    def config_path(self) -> Optional[Path]:
        return (self.project_root / ".mcp.json") if self.project_root else None

    def load_servers(self) -> Dict[str, dict]:
        p = self.config_path()
        if p and p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8")).get("mcpServers", {})
            except Exception:
                return {}
        return {}

    def save_server(self, name: str, cfg: dict) -> None:
        p = self.config_path()
        if not p:
            return
        data = {"mcpServers": self.load_servers()}
        data["mcpServers"][name] = cfg
        p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def probe_http(self, url: str) -> Tuple[bool, str]:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=8) as resp:
                return True, f"Reachable (HTTP {resp.status})"
        except urllib.error.HTTPError as e:
            note = " (expected: auth required)" if e.code == 401 else ""
            return True, f"Reachable — HTTP {e.code}{note}"
        except Exception as e:
            return False, f"Unreachable: {e}"
