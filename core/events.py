"""EventManager: lightweight Qt Signal pub/sub bus connecting SmartIDE modules."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class EventManager(QObject):
    """Central event bus so modules stay decoupled."""

    project_opened = Signal(str)
    file_opened = Signal(str)
    file_saved = Signal(str)
    mode_changed = Signal(str)              # "beginner" | "professional"
    theme_changed = Signal(str)             # "dark" | "vscode_dark" | "light"
    terminal_output = Signal(str, str)      # (text, color)
    command_requested = Signal(str)
    ai_status_changed = Signal(str)
    security_scan_done = Signal(int, int)   # (passes, issues)
    deployment_status = Signal(str, str)    # (stage, status)
    workspace_trust_changed = Signal(bool)
    plugin_event = Signal(str, str)         # (plugin_id, state)
    notification = Signal(str, int)         # (message, timeout_ms)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
