"""AI Tool Gateway with explicit permission/approval gating (Module 4)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


@dataclass
class RegisteredTool:
    name: str
    description: str
    handler: Callable[..., Any]
    requires_approval: bool = False


class AIToolGateway:
    """Registry mediating between AI models/MCP clients and SmartIDE tools."""

    def __init__(self, approval_callback: Optional[Callable[[str, dict], bool]] = None):
        self._tools: Dict[str, RegisteredTool] = {}
        self._approval_callback = approval_callback
        self.require_approval_for_writes: bool = True

    def register(self, name: str, description: str, handler: Callable[..., Any], requires_approval: bool = False) -> None:
        self._tools[name] = RegisteredTool(name, description, handler, requires_approval)

    def list_tools(self) -> List[RegisteredTool]:
        return list(self._tools.values())

    def invoke(self, name: str, args: Optional[dict] = None) -> tuple[bool, Any]:
        tool = self._tools.get(name)
        if not tool:
            return False, f"Unknown tool: {name}"
        payload = args or {}
        if tool.requires_approval and self.require_approval_for_writes and self._approval_callback:
            if not self._approval_callback(name, payload):
                return False, f"User denied tool call: {name}"
        try:
            return True, tool.handler(**payload)
        except Exception as e:
            return False, f"Tool '{name}' failed: {e}"
