"""Debug Adapter Protocol (DAP) stdio client (Module 6 — compatible with debugpy)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QObject, QProcess, Signal


class DAPClient(QObject):
    """Content-Length framed JSON-RPC client speaking Debug Adapter Protocol."""

    stopped = Signal(dict)         # DAP stopped event body
    output = Signal(str, str)      # (category, text)
    terminated = Signal()

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._proc: Optional[QProcess] = None
        self._buffer = bytearray()
        self._seq = 1
        self._callbacks: Dict[int, Callable[[dict], None]] = {}

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning

    def start_debugpy(self, script_path: str | Path, stop_on_entry: bool = True) -> bool:
        """Start `python -m debugpy.adapter` if debugpy is installed."""
        self.stop()
        proc = QProcess(self)
        proc.setProgram(sys.executable)
        proc.setArguments(["-m", "debugpy.adapter"])
        proc.setWorkingDirectory(str(Path(script_path).resolve().parent))
        proc.readyReadStandardOutput.connect(self._on_stdout)
        proc.finished.connect(lambda _c, _s: self.terminated.emit())
        proc.start()
        self._proc = proc
        self.send_request(
            "initialize",
            {"adapterID": "smartide", "linesStartAt1": True, "columnsStartAt1": True},
            callback=lambda _r: self.send_request(
                "launch",
                {
                    "program": str(Path(script_path).resolve()),
                    "console": "internalConsole",
                    "stopOnEntry": stop_on_entry,
                },
            ),
        )
        return True

    def stop(self) -> None:
        if self._proc and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.kill()
            self._proc.waitForFinished(500)
        self._proc = None
        self._buffer.clear()
        self._callbacks.clear()

    def send_request(self, command: str, arguments: Optional[dict] = None, callback: Optional[Callable[[dict], None]] = None) -> int:
        seq = self._seq
        self._seq += 1
        if callback:
            self._callbacks[seq] = callback
        msg = {"seq": seq, "type": "request", "command": command, "arguments": arguments or {}}
        if self.is_running() and self._proc is not None:
            body = json.dumps(msg).encode("utf-8")
            frame = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body
            self._proc.write(frame)
        return seq

    def set_breakpoints(self, file_path: str | Path, lines: List[int], conditions: Optional[Dict[int, str]] = None) -> None:
        bps = []
        for ln in lines:
            entry: dict = {"line": ln}
            if conditions and ln in conditions:
                entry["condition"] = conditions[ln]
            bps.append(entry)
        self.send_request("setBreakpoints", {"source": {"path": str(Path(file_path).resolve())}, "breakpoints": bps})

    def continue_exec(self, thread_id: int = 1) -> None:
        self.send_request("continue", {"threadId": thread_id})

    def step_over(self, thread_id: int = 1) -> None:
        self.send_request("next", {"threadId": thread_id})

    def step_into(self, thread_id: int = 1) -> None:
        self.send_request("stepIn", {"threadId": thread_id})

    def step_out(self, thread_id: int = 1) -> None:
        self.send_request("stepOut", {"threadId": thread_id})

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
            self._handle_msg(msg)

    def _handle_msg(self, msg: dict) -> None:
        mtype = msg.get("type")
        if mtype == "response":
            seq = msg.get("request_seq")
            if seq in self._callbacks:
                self._callbacks.pop(seq)(msg.get("body") or {})
        elif mtype == "event":
            ev = msg.get("event")
            body = msg.get("body") or {}
            if ev == "stopped":
                self.stopped.emit(body)
            elif ev == "output":
                self.output.emit(body.get("category", "console"), body.get("output", ""))
            elif ev == "terminated":
                self.terminated.emit()
