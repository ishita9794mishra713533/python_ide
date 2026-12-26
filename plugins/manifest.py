"""Typed plugin manifest with explicit API version, category, and permissions."""

from __future__ import annotations

from typing import List, Literal

from pydantic import BaseModel, Field

SUPPORTED_API_VERSION = "1.0"

PluginCategory = Literal[
    "language",
    "database",
    "ai_provider",
    "theme",
    "deployment",
    "terminal",
    "template",
]

Permission = Literal[
    "terminal.register_command",
    "editor.read",
    "fs.read_workspace",
    "network.http",
    "db.read",
    "deploy.provider",
]


class PluginManifest(BaseModel):
    """Schema for plugin.json — plugins MUST declare permissions explicitly."""

    id: str
    name: str
    version: str = "0.1.0"
    api_version: str = SUPPORTED_API_VERSION
    category: PluginCategory = "terminal"
    description: str = ""
    author: str = "Community"
    entrypoint: str = "plugin.py"
    permissions: List[Permission] = Field(default_factory=list)
