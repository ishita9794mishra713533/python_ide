"""ConfigurationManager: typed Pydantic settings persisted via QSettings."""

from __future__ import annotations

import json
from typing import List, Literal

from pydantic import BaseModel, Field

from app.settings import SettingsManager


class SmartIDEConfig(BaseModel):
    """Validated application configuration."""

    mode: Literal["beginner", "professional"] = "beginner"
    theme: Literal["dark", "vscode_dark", "light"] = "dark"
    auto_save: bool = False
    execution_timeout_sec: int = Field(default=60, ge=5, le=600)
    confirm_commands_in_beginner: bool = True
    workspace_trusted: bool = False
    default_ai_provider: str = "gemini"
    default_ai_model: str = "gemini-4-hydrogen"
    redact_ai_secrets: bool = True
    require_ai_tool_approval: bool = True
    approved_plugins: List[str] = Field(default_factory=list)
    trusted_workspaces: List[str] = Field(default_factory=list)
    recent_projects: List[str] = Field(default_factory=list)


class ConfigurationManager:
    """Loads, validates, and persists SmartIDEConfig using QSettings."""

    KEY = "smartide/config_json"

    def __init__(self, settings: SettingsManager | None = None):
        self.settings = settings or SettingsManager()
        self.config: SmartIDEConfig = self.load()

    def load(self) -> SmartIDEConfig:
        raw = self.settings.get(self.KEY, None)
        if raw:
            try:
                data = json.loads(raw) if isinstance(raw, str) else raw
                return SmartIDEConfig.model_validate(data)
            except Exception:
                pass
        return SmartIDEConfig()

    def save(self) -> None:
        self.settings.set(self.KEY, self.config.model_dump_json())

    def set_mode(self, mode: Literal["beginner", "professional"]) -> None:
        self.config.mode = mode
        self.save()

    def set_theme(self, theme: Literal["dark", "vscode_dark", "light"]) -> None:
        self.config.theme = theme
        self.save()

    def set_auto_save(self, enabled: bool) -> None:
        self.config.auto_save = enabled
        self.save()

    def is_workspace_trusted(self, path: str) -> bool:
        return path in self.config.trusted_workspaces

    def trust_workspace(self, path: str, trusted: bool = True) -> None:
        if trusted and path not in self.config.trusted_workspaces:
            self.config.trusted_workspaces.append(path)
        elif not trusted and path in self.config.trusted_workspaces:
            self.config.trusted_workspaces.remove(path)
        self.config.workspace_trusted = trusted
        self.save()

    def approve_plugin(self, plugin_id: str, approved: bool = True) -> None:
        if approved and plugin_id not in self.config.approved_plugins:
            self.config.approved_plugins.append(plugin_id)
        elif not approved and plugin_id in self.config.approved_plugins:
            self.config.approved_plugins.remove(plugin_id)
        self.save()
