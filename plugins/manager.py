"""Permission-gated PluginManager (Module 12).

Safety rules:
- Scans ~/.smartide/plugins/<id>/plugin.json (and <project>/.smartide/plugins/ only if trusted).
- NEVER imports or executes plugin code unless explicitly approved by the user.
- Checks api_version compatibility before loading.
"""

from __future__ import annotations

import importlib.util
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from plugins.manifest import SUPPORTED_API_VERSION, PluginManifest
from utils.constants import APP_DATA_DIR
from utils.logger import get_logger

logger = get_logger("plugins")
PLUGINS_DIR = APP_DATA_DIR / "plugins"


@dataclass
class LoadedPlugin:
    manifest: PluginManifest
    folder: Path
    approved: bool = False
    loaded: bool = False
    error: str = ""
    hooks: Dict[str, Any] = field(default_factory=dict)


class PluginManager:
    """Discovers, validates, gates, and loads SmartIDE plugins safely."""

    def __init__(self, config_mgr=None, events=None):
        self.config_mgr = config_mgr
        self.events = events
        self.plugins: Dict[str, LoadedPlugin] = {}

    def discover(self, project_root: Optional[Path] = None, workspace_trusted: bool = False) -> List[LoadedPlugin]:
        self.plugins.clear()
        PLUGINS_DIR.mkdir(parents=True, exist_ok=True)
        roots = [PLUGINS_DIR]
        if project_root and workspace_trusted:
            proj_plugins = project_root / ".smartide" / "plugins"
            if proj_plugins.is_dir():
                roots.append(proj_plugins)

        approved_ids = set(self.config_mgr.config.approved_plugins) if self.config_mgr else set()

        for root in roots:
            for mf_path in sorted(root.glob("*/plugin.json")):
                try:
                    raw = json.loads(mf_path.read_text(encoding="utf-8"))
                    manifest = PluginManifest.model_validate(raw)
                except Exception as e:
                    logger.warning("Invalid plugin manifest %s: %s", mf_path, e)
                    continue
                if manifest.api_version != SUPPORTED_API_VERSION:
                    self.plugins[manifest.id] = LoadedPlugin(
                        manifest=manifest,
                        folder=mf_path.parent,
                        error=f"Incompatible API version {manifest.api_version} (expected {SUPPORTED_API_VERSION})",
                    )
                    continue
                self.plugins[manifest.id] = LoadedPlugin(
                    manifest=manifest,
                    folder=mf_path.parent,
                    approved=manifest.id in approved_ids,
                )
        return list(self.plugins.values())

    def approve_and_load(self, plugin_id: str) -> tuple[bool, str]:
        lp = self.plugins.get(plugin_id)
        if not lp:
            return False, f"Plugin not found: {plugin_id}"
        if lp.error:
            return False, lp.error

        if self.config_mgr:
            self.config_mgr.approve_plugin(plugin_id, True)
        lp.approved = True

        entry = lp.folder / lp.manifest.entrypoint
        if not entry.is_file():
            lp.error = f"Entrypoint missing: {entry.name}"
            return False, lp.error

        try:
            spec = importlib.util.spec_from_file_location(f"smartide_plugin_{plugin_id}", entry)
            if not spec or not spec.loader:
                return False, "Cannot create module spec"
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "register") and callable(mod.register):
                lp.hooks = mod.register() or {}
            lp.loaded = True
            if self.events:
                self.events.plugin_event.emit(plugin_id, "loaded")
            return True, f"Loaded {lp.manifest.name} v{lp.manifest.version}"
        except Exception as e:
            lp.error = str(e)
            return False, str(e)

    def disable(self, plugin_id: str) -> None:
        lp = self.plugins.get(plugin_id)
        if self.config_mgr:
            self.config_mgr.approve_plugin(plugin_id, False)
        if lp:
            lp.approved = False
            lp.loaded = False
            lp.hooks.clear()
            if self.events:
                self.events.plugin_event.emit(plugin_id, "disabled")

    def create_sample_plugin(self, plugin_id: str) -> Path:
        slug = "".join(c if c.isalnum() or c == "_" else "_" for c in plugin_id.lower()).strip("_") or "hello_plugin"
        folder = PLUGINS_DIR / slug
        folder.mkdir(parents=True, exist_ok=True)
        manifest = PluginManifest(
            id=slug,
            name=slug.replace("_", " ").title(),
            description="Sample SmartIDE plugin with explicit permissions.",
            category="terminal",
            permissions=["terminal.register_command"],
        )
        (folder / "plugin.json").write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
        (folder / "plugin.py").write_text(
            '"""Sample approved SmartIDE plugin."""\n\n\ndef register():\n    return {\n        "commands": {\n            "'
            + slug
            + '": lambda args, cwd: f"Plugin says hi! args={args}, cwd={cwd}"\n        }\n    }\n',
            encoding="utf-8",
        )
        self.discover()
        return folder / "plugin.json"
