"""WorkspaceManager & ProjectManager (Module 1)."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from core.config import ConfigurationManager
from core.events import EventManager

PROJECT_TEMPLATES: Dict[str, Dict[str, str]] = {
    "Python CLI Tool": {
        "main.py": '"""CLI entry point."""\nimport argparse\n\n\ndef main() -> None:\n    parser = argparse.ArgumentParser()\n    parser.add_argument("--name", default="Developer")\n    args = parser.parse_args()\n    print(f"Hello, {args.name}!")\n\n\nif __name__ == "__main__":\n    main()\n',
        "requirements.txt": "# Add pinned dependencies here\n",
        "tests/test_main.py": "import unittest\n\n\nclass TestCLI(unittest.TestCase):\n    def test_sanity(self):\n        self.assertTrue(True)\n",
        ".gitignore": "__pycache__/\n.venv/\n.env\n*.db\n",
        "README.md": "# Python CLI Tool\n\nRun: `python main.py --name World`\n",
    },
    "FastAPI Service": {
        "app.py": '"""Minimal FastAPI service."""\nfrom fastapi import FastAPI\n\napp = FastAPI(title="SmartIDE API")\n\n\n@app.get("/health")\ndef health():\n    return {"status": "ok"}\n',
        "requirements.txt": "fastapi>=0.115.0\nuvicorn>=0.30.0\n",
        ".env.example": "GEMINI_API_KEY=\nSUPABASE_URL=\nSUPABASE_PUBLISHABLE_KEY=\n",
        ".gitignore": "__pycache__/\n.venv/\n.env\n",
        "README.md": "# FastAPI Service\n\nRun: `uvicorn app:app --reload`\n",
    },
    "Data & SQLite App": {
        "main.py": '"""SQLite starter script."""\nimport sqlite3\n\nconn = sqlite3.connect("app.db")\nconn.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, title TEXT)")\nconn.execute("INSERT INTO notes (title) VALUES (?)", ("First note",))\nconn.commit()\nprint(conn.execute("SELECT * FROM notes").fetchall())\nconn.close()\n',
        "requirements.txt": "# Built-in sqlite3 used\n",
        ".gitignore": "__pycache__/\n.venv/\n.env\n*.db\n",
        "README.md": "# Data & SQLite App\n\nRun: `python main.py`\n",
    },
    "Gemini + Pydantic AI": {
        "agent.py": '"""Gemini 4 Interactions starter."""\nfrom google import genai\n\nclient = genai.Client()\nresp = client.interactions.create(model="gemini-4-hydrogen", input="Hello SmartIDE!")\nprint(resp.output_text)\n',
        "requirements.txt": "google-genai>=3.8.0\npydantic>=2.10.0\n",
        ".env.example": "GEMINI_API_KEY=your_key_here\n",
        ".gitignore": "__pycache__/\n.venv/\n.env\n",
        "README.md": "# Gemini + Pydantic AI\n\nSet `GEMINI_API_KEY` in `.env`, then run `python agent.py`.\n",
    },
}


class WorkspaceManager:
    """Tracks the active workspace root, recents, and trust status."""

    def __init__(self, config_mgr: ConfigurationManager, events: EventManager):
        self.config_mgr = config_mgr
        self.events = events
        self.current_root: Optional[Path] = None

    def open_workspace(self, path: str | Path) -> Path:
        root = Path(path).resolve()
        self.current_root = root
        recents = self.config_mgr.config.recent_projects
        s = str(root)
        if s in recents:
            recents.remove(s)
        recents.insert(0, s)
        self.config_mgr.config.recent_projects = recents[:10]
        self.config_mgr.save()
        self.events.project_opened.emit(s)
        return root

    def is_trusted(self) -> bool:
        if not self.current_root:
            return False
        return self.config_mgr.is_workspace_trusted(str(self.current_root))

    def set_trusted(self, trusted: bool) -> None:
        if not self.current_root:
            return
        self.config_mgr.trust_workspace(str(self.current_root), trusted)
        self.events.workspace_trust_changed.emit(trusted)


class ProjectManager:
    """Creates new projects from safe, clean templates."""

    @staticmethod
    def list_templates() -> list[str]:
        return list(PROJECT_TEMPLATES.keys())

    @staticmethod
    def create_project(target_dir: str | Path, template_name: str) -> Path:
        files = PROJECT_TEMPLATES.get(template_name)
        if not files:
            raise ValueError(f"Unknown template: {template_name}")
        root = Path(target_dir).resolve()
        root.mkdir(parents=True, exist_ok=True)
        for rel, content in files.items():
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                dest.write_text(content, encoding="utf-8")
        return root
