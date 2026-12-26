"""Lightweight stdio JSON-RPC LSP Client (Module 2 — Smart Code Editor).

Connects to an installed Language Server such as `pyright-langserver`, `pylsp`,
or `jedi-language-server` without re-implementing Python language intelligence.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QObject, QProcess, Signal


LSP_CANDIDATES: List[tuple[str, List[str]]] = [
    ("pyright-langserver", ["--stdio"]),
    ("pylsp", []),
    ("jedi-language-server", []),
]


def detect_language_server() -> Optional[tuple[str, List[str]]]:
    """Return the first installed Python LSP server (program, args), or None."""
    for cmd, args in LSP_CANDIDATES:
        found = shutil.which(cmd)
        if found:
            return found, args
    return None


class LSPClient(QObject):
    """Minimal Content-Length framed LSP client over QProcess stdio."""

    diagnostics_received = Signal(str, list)   # (uri, diagnostics)
    server_status = Signal(str)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._proc: Optional[QProcess] = None
        self._buffer = bytearray()
        self._next_id = 1
        self._callbacks: Dict[int, Callable[[dict], None]] = {}
        self.server_name: str = ""

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning

    def start(self, root_path: str | Path, program: Optional[str] = None, args: Optional[List[str]] = None) -> bool:
        self.stop()
        if not program:
            detected = detect_language_server()
            if not detected:
                self.server_status.emit("No Python LSP installed (optional: pip install pyright / python-lsp-server)")
                return False
            program, args = detected

        self.server_name = Path(program).name
        proc = QProcess(self)
        proc.setProgram(program)
        proc.setArguments(args or [])
        proc.readyReadStandardOutput.connect(self._on_stdout)
        proc.start()
        self._proc = proc

        root_uri = Path(root_path).resolve().as_uri()
        self.request(
            "initialize",
            {
                "processId": None,
                "rootUri": root_uri,
                "capabilities": {"textDocument": {"completion": {"completionItem": {"snippetSupport": False}}}},
            },
            callback=lambda _res: (self.notify("initialized", {}), self.server_status.emit(f"LSP ready: {self.server_name}")),
        )
        return True

    def stop(self) -> None:
        if self._proc and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()
            self._proc.waitForFinished(500)
        self._proc = None
        self._buffer.clear()
        self._callbacks.clear()
        self.server_name = ""

    def _send(self, payload: dict) -> None:
        if not self.is_running() or self._proc is None:
            return
        body = json.dumps(payload).encode("utf-8")
        frame = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body
        self._proc.write(frame)

    def notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict, callback: Optional[Callable[[dict], None]] = None) -> int:
        req_id = self._next_id
        self._next_id += 1
        if callback:
            self._callbacks[req_id] = callback
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        return req_id

    def did_open(self, file_path: str | Path, text: str, language_id: str = "python") -> None:
        uri = Path(file_path).resolve().as_uri()
        self.notify("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": language_id, "version": 1, "text": text}})

    def did_change(self, file_path: str | Path, text: str, version: int = 2) -> None:
        uri = Path(file_path).resolve().as_uri()
        self.notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": version}, "contentChanges": [{"text": text}]})

    def completion(self, file_path: str | Path, line_0: int, col_0: int, callback: Callable[[dict], None]) -> None:
        uri = Path(file_path).resolve().as_uri()
        self.request(
            "textDocument/completion",
            {"textDocument": {"uri": uri}, "position": {"line": line_0, "character": col_0}},
            callback=callback,
        )

    def _on_stdout(self) -> None:
        if not self._proc:
            return
        self._buffer.extend(bytes(self._proc.readAllStandardOutput().data()))
        while True:
            sep = self._buffer.find(b"\r\n\r\n")
            if sep == -1:
                break
            header = bytes(self._buffer[:sep]).decode("ascii", errors="ignore")
            length = 0
            for line in header.splitlines():
                if line.lower().startswith("content-length:"):
                    length = int(line.split(":", 1)[1].strip())
                    break
            end = sep + 4 + length
            if len(self._buffer) < end:
                break
            raw = bytes(self._buffer[sep + 4 : end]).decode("utf-8", errors="replace")
            del self._buffer[:end]
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            self._handle_message(msg)

    def _handle_message(self, msg: dict) -> None:
        if "id" in msg and msg["id"] in self._callbacks:
            cb = self._callbacks.pop(msg["id"])
            cb(msg.get("result") or {})
        elif msg.get("method") == "textDocument/publishDiagnostics":
            params = msg.get("params") or {}
            self.diagnostics_received.emit(params.get("uri", ""), params.get("diagnostics", []))
