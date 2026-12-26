"""Right-side AI Copilot, Pydantic AI Lab, and offline Code Insights panel.

Supports:
- Gemini API (`google-genai` Interactions API w/ `previous_interaction_id` & streaming,
  plus zero-dependency REST fallback) using current models (`gemini-4-hydrogen`,
  `gemini-4-neon`, `gemini-4-carbon`, `gemini-3.5-flash-lite`).
- OpenAI-compatible endpoints (Ollama Local, OpenAI, Groq) with multi-turn history.
- Deep AST + traceback offline analyzer when no API key or local server is configured.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.icons import get_icon
from panels.ai_templates import is_general_question, redact_secrets, resolve_secret, rich_local_reply

DEFAULT_API_KEY = "smartide-local"
AI_STUDIO_KEYS_URL = "https://aistudio.google.com/app/api-keys"

SYSTEM_PROMPT = (
    "You are SmartIDE's clear, accurate Python & engineering assistant. "
    "Match answer length to the question: answer simple questions (e.g., 'What is Python?') "
    "in 2-4 crisp sentences; give deeper explanations, exact line numbers, and fenced ```python "
    "code only when reviewing code, fixing bugs, or asked for detail."
)


def _detect_env_key(provider_kind: str, base_url: str, project_path: Optional[str]) -> str:
    if provider_kind == "gemini":
        return resolve_secret("GEMINI_API_KEY", project_path) or resolve_secret("GOOGLE_API_KEY", project_path)
    low = base_url.lower()
    if "groq" in low:
        return resolve_secret("GROQ_API_KEY", project_path)
    if "localhost" in low or "127.0.0.1" in low:
        return DEFAULT_API_KEY
    return resolve_secret("OPENAI_API_KEY", project_path)


class _AIChatWorker(QThread):
    """Background worker supporting Gemini Interactions API (SDK/REST) and OpenAI-compat."""

    delta_text = Signal(str)
    finished_ok = Signal(str, str)  # (full_text, interaction_id_or_empty)
    finished_err = Signal(str)

    def __init__(
        self,
        provider_kind: str,
        base_url: str,
        api_key: str,
        model: str,
        messages: list[dict],
        previous_interaction_id: Optional[str] = None,
        json_mode: bool = False,
    ):
        super().__init__()
        self.provider_kind = provider_kind
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.messages = messages
        self.previous_interaction_id = previous_interaction_id
        self.json_mode = json_mode

    def run(self) -> None:
        if self.provider_kind == "gemini":
            self._run_gemini()
        else:
            self._run_openai_compat()

    def _run_gemini(self) -> None:
        user_prompt = self.messages[-1]["content"] if self.messages else ""
        # 1. Prefer official google-genai SDK (Interactions API) when installed
        if importlib.util.find_spec("google.genai") is not None:
            try:
                from google import genai

                client = genai.Client(api_key=self.api_key)
                kwargs: Dict[str, Any] = {
                    "model": self.model,
                    "input": user_prompt,
                    "system_instruction": SYSTEM_PROMPT,
                }
                if self.previous_interaction_id:
                    kwargs["previous_interaction_id"] = self.previous_interaction_id
                if self.json_mode:
                    kwargs["response_mime_type"] = "application/json"
                    resp = client.interactions.create(**kwargs)
                    text = resp.output_text or ""
                    self.finished_ok.emit(text, getattr(resp, "id", "") or "")
                    return

                # Streaming SSE via Interactions API
                full_parts: List[str] = []
                new_id = ""
                for event in client.interactions.create(stream=True, **kwargs):
                    etype = getattr(event, "event_type", "")
                    if etype == "interaction.created":
                        inter = getattr(event, "interaction", None)
                        new_id = getattr(inter, "id", "") or new_id
                    elif etype == "step.delta":
                        delta = getattr(event, "delta", None)
                        if getattr(delta, "type", "") == "text":
                            chunk = getattr(delta, "text", "") or ""
                            if chunk:
                                full_parts.append(chunk)
                                self.delta_text.emit(chunk)
                self.finished_ok.emit("".join(full_parts), new_id)
                return
            except Exception as e:
                self.finished_err.emit(f"Gemini SDK error: {e}")
                return

        # 2. Zero-dependency REST fallback to Gemini Interactions API
        url = "https://generativelanguage.googleapis.com/v1/interactions"
        payload: Dict[str, Any] = {
            "model": self.model,
            "input": user_prompt,
            "system_instruction": SYSTEM_PROMPT,
        }
        if self.previous_interaction_id:
            payload["previous_interaction_id"] = self.previous_interaction_id
        if self.json_mode:
            payload["response_mime_type"] = "application/json"

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            text = data.get("output_text", "")
            if not text:
                chunks = []
                for step in data.get("steps", []):
                    if step.get("type") == "model_output":
                        for item in step.get("content", []):
                            if item.get("type") == "text":
                                chunks.append(item.get("text", ""))
                text = "".join(chunks)
            self.finished_ok.emit(text, data.get("id", ""))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:400]
            self.finished_err.emit(f"Gemini API HTTP {e.code}: {body}")
        except Exception as e:
            self.finished_err.emit(f"Gemini API error: {e}")

    def _run_openai_compat(self) -> None:
        url = self.base_url if self.base_url.endswith("/chat/completions") else f"{self.base_url}/chat/completions"
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + self.messages,
            "temperature": 0.2,
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {"Content-Type": "application/json"}
        if self.api_key and self.api_key != DEFAULT_API_KEY:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            content = data["choices"][0]["message"]["content"]
            self.finished_ok.emit(content, "")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:400]
            self.finished_err.emit(f"HTTP {e.code}: {body}")
        except Exception as e:
            self.finished_err.emit(str(e))


# ---------------------------------------------------------------------------
# Safe AST helpers for Pydantic AI Lab (never execs user editor code)
# ---------------------------------------------------------------------------
_PY_TYPE_MAP: Dict[str, Any] = {
    "str": str,
    "int": int,
    "float": float,
    "bool": bool,
    "list": list,
    "dict": dict,
    "Any": Any,
}


def extract_pydantic_models(source: str) -> Dict[str, List[Tuple[str, str]]]:
    """Extract BaseModel class names and (field_name, type_str) pairs via AST."""
    models: Dict[str, List[Tuple[str, str]]] = {}
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return models
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        bases = [ast.unparse(b) for b in node.bases] if node.bases else []
        if not any(b.endswith("BaseModel") for b in bases):
            continue
        fields: List[Tuple[str, str]] = []
        for stmt in node.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                type_str = ast.unparse(stmt.annotation) if stmt.annotation else "Any"
                fields.append((stmt.target.id, type_str))
        models[node.name] = fields
    return models


def build_pydantic_model(name: str, fields: List[Tuple[str, str]]):
    """Safely construct a runtime pydantic BaseModel from AST-extracted tuples."""
    from pydantic import create_model

    spec: Dict[str, Any] = {}
    for fname, tstr in fields:
        spec[fname] = (_PY_TYPE_MAP.get(tstr.strip(), Any), ...)
    return create_model(name, **spec)


def json_to_pydantic_code(raw_json: str, root_name: str = "GeneratedModel") -> str:
    """Convert a JSON object string into clean Pydantic v2 BaseModel Python code."""
    data = json.loads(raw_json)
    if isinstance(data, list) and data and isinstance(data[0], dict):
        data = data[0]
    if not isinstance(data, dict):
        raise ValueError('Provide a JSON object (e.g. {"name": "Alice", "age": 30}).')

    classes: List[str] = []

    def py_type(key: str, val: Any) -> str:
        if val is None:
            return "Optional[Any]"
        if isinstance(val, bool):
            return "bool"
        if isinstance(val, int):
            return "int"
        if isinstance(val, float):
            return "float"
        if isinstance(val, str):
            return "str"
        if isinstance(val, list):
            return f"List[{py_type(key, val[0])}]" if val else "List[Any]"
        if isinstance(val, dict):
            sub_name = "".join(p.capitalize() for p in re.split(r"[^a-zA-Z0-9]+", key) if p) or "SubModel"
            emit_class(sub_name, val)
            return sub_name
        return "Any"

    def emit_class(cls_name: str, obj: dict) -> None:
        lines = [f"class {cls_name}(BaseModel):"]
        if not obj:
            lines.append("    pass")
        else:
            for k, v in obj.items():
                field_name = re.sub(r"[^a-zA-Z0-9_]", "_", k)
                if field_name and field_name[0].isdigit():
                    field_name = f"field_{field_name}"
                default = " = None" if v is None else ""
                lines.append(f"    {field_name}: {py_type(k, v)}{default}")
        classes.append("\n".join(lines))

    emit_class(root_name, data)
    header = "from typing import Any, List, Optional\nfrom pydantic import BaseModel\n\n\n"
    return header + "\n\n\n".join(classes) + "\n"


PYDANTIC_AI_TEMPLATE = '''"""Starter Pydantic AI Agent — generated by SmartIDE.

Install: pip install pydantic-ai
Set key: GEMINI_API_KEY (or OPENAI_API_KEY)
"""

from pydantic import BaseModel, Field
from pydantic_ai import Agent


class TaskPlan(BaseModel):
    title: str = Field(description="Short title for the goal")
    steps: list[str] = Field(description="Ordered concrete steps")
    estimated_minutes: int = Field(description="Rough total time in minutes")


agent = Agent(
    "google-gla:gemini-4-hydrogen",
    output_type=TaskPlan,
    system_prompt="You are a concise, practical Python assistant.",
)


@agent.tool_plain
def count_words(text: str) -> int:
    """Count words in a piece of text."""
    return len(text.split())


if __name__ == "__main__":
    result = agent.run_sync("Build a REST API with FastAPI and SQLite")
    print(result.output.model_dump_json(indent=2))
'''


class AIPanelWidget(QWidget):
    """Side panel with multi-turn Gemini/Ollama Copilot, Pydantic AI Lab, and AST Insights."""

    insert_code_requested = Signal(str)
    new_tab_requested = Signal(str, str)
    new_tab_ext_requested = Signal(str, str, str)  # (prefix, content, ext)
    jump_to_line_requested = Signal(int)

    def __init__(self, get_context_callback: Callable[[], dict], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._get_context = get_context_callback
        self._worker: Optional[_AIChatWorker] = None
        self._last_reply: str = ""
        self._history: List[dict] = []
        self._previous_interaction_id: Optional[str] = None
        self._streaming_started: bool = False
        self._has_pydantic = importlib.util.find_spec("pydantic") is not None
        self._has_pydantic_ai = importlib.util.find_spec("pydantic_ai") is not None
        self._init_ui()
        self._refresh_status_badge()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(4)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_chat_tab(), "AI Copilot")
        self.tabs.addTab(self._build_insights_tab(), "Insights")
        root.addWidget(self.tabs)

    # ------------------------------------------------------------------
    # Tab 1: Multi-turn Gemini Interactions / OpenAI-compat AI Copilot
    # ------------------------------------------------------------------
    def _build_chat_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(5)

        # Compact live status bar
        status_row = QHBoxLayout()
        self.lbl_ai_mode = QLabel("● Checking...")
        self.lbl_ai_mode.setStyleSheet("font-size: 11px; font-weight: 600; color: #fbbf24;")
        btn_get_key = QPushButton("Get Gemini Key")
        btn_get_key.setToolTip("Open Google AI Studio to create a free GEMINI_API_KEY")
        btn_get_key.setStyleSheet("padding: 2px 7px; font-size: 10px;")
        btn_get_key.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(AI_STUDIO_KEYS_URL)))
        status_row.addWidget(self.lbl_ai_mode, 1)
        status_row.addWidget(btn_get_key)
        lay.addLayout(status_row)

        self.cmb_provider = QComboBox()
        self.cmb_provider.addItem("Gemini API (Interactions)", ("gemini", "https://generativelanguage.googleapis.com", "gemini-4-hydrogen"))
        self.cmb_provider.addItem("Gemini 4 Neon (Fast Pro)", ("gemini", "https://generativelanguage.googleapis.com", "gemini-4-neon"))
        self.cmb_provider.addItem("Gemini 4 Carbon (Deep Audit)", ("gemini", "https://generativelanguage.googleapis.com", "gemini-4-carbon"))
        self.cmb_provider.addItem("Gemini 3.5 Flash-Lite", ("gemini", "https://generativelanguage.googleapis.com", "gemini-3.5-flash-lite"))
        self.cmb_provider.addItem("Ollama (Local)", ("openai", "http://localhost:11434/v1", "llama3.2"))
        self.cmb_provider.addItem("OpenAI", ("openai", "https://api.openai.com/v1", "gpt-4o-mini"))
        self.cmb_provider.addItem("Groq", ("openai", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"))
        self.cmb_provider.currentIndexChanged.connect(self._on_provider_changed)
        lay.addWidget(self.cmb_provider)

        cfg_row = QHBoxLayout()
        self.txt_model = QLineEdit("gemini-4-hydrogen")
        self.txt_model.setPlaceholderText("Model ID")
        self.txt_api_key = QLineEdit()
        self.txt_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_api_key.setPlaceholderText("Key (or .env / env var)")
        self.txt_api_key.setToolTip("Auto-loads GEMINI_API_KEY / OPENAI_API_KEY / GROQ_API_KEY from env or project .env")
        self.txt_api_key.textChanged.connect(self._refresh_status_badge)
        cfg_row.addWidget(self.txt_model, 1)
        cfg_row.addWidget(self.txt_api_key, 1)
        lay.addLayout(cfg_row)

        ctx_row = QHBoxLayout()
        self.chk_ctx_file = QCheckBox("File")
        self.chk_ctx_file.setChecked(True)
        self.chk_ctx_err = QCheckBox("Terminal Err")
        self.chk_ctx_err.setChecked(True)
        self.chk_ctx_tree = QCheckBox("Project Tree")
        self.chk_ctx_tree.setChecked(False)
        ctx_row.addWidget(self.chk_ctx_file)
        ctx_row.addWidget(self.chk_ctx_err)
        ctx_row.addWidget(self.chk_ctx_tree)
        ctx_row.addStretch()
        lay.addLayout(ctx_row)

        quick = QHBoxLayout()
        quick.setSpacing(3)
        for label, prompt in [
            ("Explain", "Explain this code clearly, covering purpose, flow, and key edge cases."),
            ("Fix Err", "Diagnose the error/bugs in this code and terminal output, then provide the exact corrected code."),
            ("Audit", "Perform a security, performance, and bug audit with line numbers."),
            ("Tests", "Write thorough runnable unit tests covering normal and edge cases."),
        ]:
            btn = QPushButton(label)
            btn.setStyleSheet("padding: 3px 6px; font-size: 11px;")
            btn.clicked.connect(lambda _=False, p=prompt: self._send_chat(p, include_code=True))
            quick.addWidget(btn)
        lay.addLayout(quick)

        self.txt_chat = QTextEdit()
        self.txt_chat.setReadOnly(True)
        self.txt_chat.setStyleSheet(
            "QTextEdit { background-color: #0f141e; color: #e2e8f0; "
            "font-family: 'Segoe UI', sans-serif; font-size: 12px; border: 1px solid #1e293b; border-radius: 6px; padding: 4px; }"
        )
        self.txt_chat.setPlaceholderText(
            "Ask anything about your code — multi-turn memory enabled.\n"
            "• Set GEMINI_API_KEY (or paste above / put in .env) for live Gemini 4 replies.\n"
            "• Otherwise SmartIDE uses its upgraded AST + Traceback Local Analyzer automatically."
        )
        lay.addWidget(self.txt_chat, 1)

        self.txt_prompt = QTextEdit()
        self.txt_prompt.setMaximumHeight(64)
        self.txt_prompt.setPlaceholderText("Ask a question, paste an error, or request code...")
        lay.addWidget(self.txt_prompt)

        btm = QHBoxLayout()
        btm.setSpacing(4)
        btn_send = QPushButton("Ask AI")
        btn_send.clicked.connect(lambda: self._send_chat(self.txt_prompt.toPlainText().strip(), include_code=True))
        btn_insert = QPushButton("Insert")
        btn_insert.setToolTip("Insert fenced code from last reply at cursor")
        btn_insert.clicked.connect(self._insert_last_reply)
        btn_new_tab = QPushButton("To Tab")
        btn_new_tab.setToolTip("Open fenced code from last reply in a new tab")
        btn_new_tab.clicked.connect(self._open_last_reply_tab)
        btn_reset = QPushButton("New")
        btn_reset.setToolTip("Start a fresh conversation")
        btn_reset.clicked.connect(self.reset_conversation)
        btm.addWidget(btn_send)
        btm.addWidget(btn_insert)
        btm.addWidget(btn_new_tab)
        btm.addWidget(btn_reset)
        lay.addLayout(btm)
        return w

    def _on_provider_changed(self) -> None:
        _, _, default_model = self.cmb_provider.currentData()
        self.txt_model.setText(default_model)
        self._previous_interaction_id = None
        self._refresh_status_badge()

    def _refresh_status_badge(self) -> None:
        kind, base_url, _ = self.cmb_provider.currentData()
        ctx = self._get_context()
        proj = ctx.get("project_path")
        key = self.txt_api_key.text().strip() or _detect_env_key(kind, base_url, proj)
        is_local = "localhost" in base_url or "127.0.0.1" in base_url
        if kind == "gemini" and key and key != DEFAULT_API_KEY:
            sdk_tag = "SDK" if importlib.util.find_spec("google.genai") else "REST"
            self.lbl_ai_mode.setText(f"● Gemini Live ({sdk_tag})")
            self.lbl_ai_mode.setStyleSheet("font-size: 11px; font-weight: 600; color: #34d399;")
        elif is_local:
            self.lbl_ai_mode.setText("● Ollama Local Ready")
            self.lbl_ai_mode.setStyleSheet("font-size: 11px; font-weight: 600; color: #38bdf8;")
        elif key and key != DEFAULT_API_KEY:
            self.lbl_ai_mode.setText("● Cloud LLM Live")
            self.lbl_ai_mode.setStyleSheet("font-size: 11px; font-weight: 600; color: #34d399;")
        else:
            self.lbl_ai_mode.setText("● Local AST Analyzer")
            self.lbl_ai_mode.setStyleSheet("font-size: 11px; font-weight: 600; color: #fbbf24;")

    def reset_conversation(self) -> None:
        self._history.clear()
        self._previous_interaction_id = None
        self._last_reply = ""
        self.txt_chat.clear()

    def _build_rich_prompt(self, prompt: str, ctx: dict) -> tuple[str, int]:
        """Build context-aware prompt and redact secrets before any cloud LLM call."""
        # Do NOT dump open file/terminal into simple general questions like "What is Python?"
        if is_general_question(prompt):
            return prompt, 0

        sections = [prompt]
        redacted_count = 0
        if self.chk_ctx_file.isChecked():
            snippet = ctx.get("selection") or ctx.get("content", "")
            if snippet:
                snippet, n = redact_secrets(snippet)
                redacted_count += n
                numbered = "\n".join(f"{i:4d} | {ln}" for i, ln in enumerate(snippet.splitlines()[:350], 1))
                sections.append(f"Active File: `{ctx.get('filename', 'Untitled.py')}`\n```python\n{numbered}\n```")
        if self.chk_ctx_err.isChecked():
            term = (ctx.get("terminal_output") or "").strip()
            if term:
                term, n = redact_secrets(term[-2500:])
                redacted_count += n
                sections.append(f"Latest SmartShell Output (tail):\n```\n{term}\n```")
        if self.chk_ctx_tree.isChecked():
            tree = (ctx.get("project_tree") or "").strip()
            if tree:
                sections.append(f"Project Structure:\n```\n{tree[:1500]}\n```")
        return "\n\n".join(sections), redacted_count

    def _send_chat(self, prompt: str, include_code: bool = False, json_mode: bool = False, on_done=None) -> None:
        if not prompt or (self._worker and self._worker.isRunning()):
            return

        kind, base_url, _ = self.cmb_provider.currentData()
        ctx = self._get_context()
        proj = ctx.get("project_path")
        api_key = self.txt_api_key.text().strip() or _detect_env_key(kind, base_url, proj)
        is_local = "localhost" in base_url or "127.0.0.1" in base_url
        self._refresh_status_badge()

        # No popup dialogs: if no key is configured for cloud API, run concise Q&A / AST analyzer
        if not is_local and (not api_key or api_key == DEFAULT_API_KEY):
            reply = rich_local_reply(prompt, ctx)
            if json_mode:
                self.txt_pai_out.setPlainText(reply)
            else:
                self.txt_prompt.clear()
                self.txt_chat.append(f"\nYou: {prompt}")
                self._last_reply = reply
                self.txt_chat.append(f"SmartIDE: {reply}\n")
            return

        if include_code:
            full_prompt, redacted = self._build_rich_prompt(prompt, ctx)
        else:
            full_prompt, redacted = redact_secrets(prompt)
        model = self.txt_model.text().strip()

        if json_mode:
            msgs = [{"role": "user", "content": full_prompt}]
        else:
            self.txt_prompt.clear()
            note = f"  [shield: {redacted} secret(s) redacted]" if redacted else ""
            self.txt_chat.append(f"\nYou: {prompt}{note}")
            self.txt_chat.append(f"{model}: ")
            self._history.append({"role": "user", "content": full_prompt})
            msgs = self._history[-10:]

        self._last_fallback_ctx = (prompt, ctx)
        self._streaming_started = False
        self._worker = _AIChatWorker(
            kind,
            base_url,
            api_key,
            model,
            msgs,
            previous_interaction_id=None if json_mode else self._previous_interaction_id,
            json_mode=json_mode,
        )
        if on_done:
            self._worker.finished_ok.connect(lambda text, _id: on_done(text))
            self._worker.finished_err.connect(lambda e: self.txt_pai_out.setPlainText(f"Error: {e}"))
        else:
            self._worker.delta_text.connect(self._on_stream_delta)
            self._worker.finished_ok.connect(self._on_chat_ok)
            self._worker.finished_err.connect(self._on_chat_err)
        self._worker.start()

    def _on_stream_delta(self, chunk: str) -> None:
        self._streaming_started = True
        cursor = self.txt_chat.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(chunk)
        self.txt_chat.setTextCursor(cursor)
        self.txt_chat.ensureCursorVisible()

    def _on_chat_ok(self, reply: str, interaction_id: str) -> None:
        if interaction_id:
            self._previous_interaction_id = interaction_id
        self._last_reply = reply
        self._history.append({"role": "assistant", "content": reply})
        if not self._streaming_started:
            self.txt_chat.append(reply)
        self.txt_chat.append("")

    def _on_chat_err(self, err: str) -> None:
        prompt, ctx = getattr(self, "_last_fallback_ctx", ("", {}))
        fallback = rich_local_reply(prompt, ctx)
        self._last_reply = fallback
        self.txt_chat.append(f"\n[Live API unavailable: {err}]\n🤖 Local Analyzer:\n{fallback}\n")

    def _extract_last_code(self) -> str:
        if not self._last_reply:
            return ""
        match = re.search(r"```(?:python|sql|json)?\s*\n(.*?)```", self._last_reply, re.DOTALL)
        return match.group(1) if match else self._last_reply

    def _insert_last_reply(self) -> None:
        text = self._extract_last_code()
        if text:
            self.insert_code_requested.emit(text)

    def _open_last_reply_tab(self) -> None:
        text = self._extract_last_code()
        if text:
            self.new_tab_requested.emit("ai_code", text)

    # ------------------------------------------------------------------
    # Tab 2: Pydantic AI Lab
    # ------------------------------------------------------------------
    def _build_pydantic_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(5)

        p_status = "✓" if self._has_pydantic else "✗"
        pai_status = "✓" if self._has_pydantic_ai else "optional"
        lbl = QLabel(f"pydantic: {p_status}  |  pydantic-ai: {pai_status}")
        lbl.setStyleSheet("color: #4ec9b0; font-size: 11px;")
        lay.addWidget(lbl)

        gen_row = QHBoxLayout()
        btn_agent = QPushButton("Scaffold Agent")
        btn_agent.clicked.connect(lambda: self.new_tab_requested.emit("pydantic_agent", PYDANTIC_AI_TEMPLATE))
        btn_scan = QPushButton("Scan Models")
        btn_scan.clicked.connect(self._scan_models)
        gen_row.addWidget(btn_agent)
        gen_row.addWidget(btn_scan)
        lay.addLayout(gen_row)

        self.cmb_models = QComboBox()
        self.cmb_models.setPlaceholderText("Active file BaseModels...")
        lay.addWidget(self.cmb_models)

        lay.addWidget(QLabel("Sample JSON (validate or convert → BaseModel):"))
        self.txt_json_in = QTextEdit()
        self.txt_json_in.setMaximumHeight(110)
        self.txt_json_in.setPlainText('{\n  "name": "Alice",\n  "age": 28,\n  "skills": ["python", "sql"]\n}')
        self.txt_json_in.setStyleSheet(
            "QTextEdit { background-color: #0f141e; color: #e2e8f0; "
            "font-family: 'Consolas', monospace; font-size: 11px; border: 1px solid #1e293b; }"
        )
        lay.addWidget(self.txt_json_in)

        pai_btns = QHBoxLayout()
        btn_to_model = QPushButton("JSON → Model")
        btn_to_model.clicked.connect(self._convert_json_to_model)
        btn_schema = QPushButton("Schema")
        btn_schema.clicked.connect(self._show_schema)
        btn_validate = QPushButton("Validate")
        btn_validate.clicked.connect(self._validate_json)
        pai_btns.addWidget(btn_to_model)
        pai_btns.addWidget(btn_schema)
        pai_btns.addWidget(btn_validate)
        lay.addLayout(pai_btns)

        self.txt_struct_prompt = QLineEdit()
        self.txt_struct_prompt.setPlaceholderText("Prompt for validated structured JSON output...")
        lay.addWidget(self.txt_struct_prompt)
        btn_struct = QPushButton("Generate Validated Output (AI)")
        btn_struct.clicked.connect(self._run_structured_ai)
        lay.addWidget(btn_struct)

        self.txt_pai_out = QTextEdit()
        self.txt_pai_out.setReadOnly(True)
        self.txt_pai_out.setStyleSheet(
            "QTextEdit { background-color: #0f141e; color: #e2e8f0; "
            "font-family: 'Consolas', monospace; font-size: 11px; border: 1px solid #1e293b; }"
        )
        lay.addWidget(self.txt_pai_out, 1)

        self._scanned_models: Dict[str, List[Tuple[str, str]]] = {}
        return w

    def _scan_models(self) -> None:
        ctx = self._get_context()
        self._scanned_models = extract_pydantic_models(ctx.get("content", ""))
        self.cmb_models.clear()
        for name, fields in self._scanned_models.items():
            self.cmb_models.addItem(f"{name} ({len(fields)} fields)", name)
        self.txt_pai_out.setPlainText(
            f"Found models: {', '.join(self._scanned_models.keys())}"
            if self._scanned_models
            else "No BaseModel subclasses found in the active file."
        )

    def _convert_json_to_model(self) -> None:
        try:
            code = json_to_pydantic_code(self.txt_json_in.toPlainText())
            self.new_tab_requested.emit("models", code)
            self.txt_pai_out.setPlainText("Generated Pydantic BaseModel in a new tab ✓")
        except Exception as e:
            self.txt_pai_out.setPlainText(f"JSON Error: {e}")

    def _current_model(self):
        if not self._has_pydantic:
            self.txt_pai_out.setPlainText("pydantic is not installed. Run: pip install pydantic")
            return None
        name = self.cmb_models.currentData()
        if not name or name not in self._scanned_models:
            self._scan_models()
            name = self.cmb_models.currentData()
        if not name or name not in self._scanned_models:
            return None
        return build_pydantic_model(name, self._scanned_models[name])

    def _show_schema(self) -> None:
        model = self._current_model()
        if model:
            self.txt_pai_out.setPlainText(json.dumps(model.model_json_schema(), indent=2))

    def _validate_json(self) -> None:
        model = self._current_model()
        if not model:
            return
        try:
            obj = model.model_validate_json(self.txt_json_in.toPlainText())
            self.txt_pai_out.setPlainText(f"✓ Valid {model.__name__}:\n{obj.model_dump_json(indent=2)}")
        except Exception as e:
            self.txt_pai_out.setPlainText(f"✗ Validation failed:\n{e}")

    def _run_structured_ai(self) -> None:
        model = self._current_model()
        prompt = self.txt_struct_prompt.text().strip()
        if not model or not prompt:
            self.txt_pai_out.setPlainText("Scan a BaseModel and enter a prompt first.")
            return
        schema = json.dumps(model.model_json_schema())
        full = f"Return ONLY valid JSON matching this JSON Schema:\n{schema}\n\nRequest: {prompt}"
        self.txt_pai_out.setPlainText("Generating structured output...")

        def on_ok(reply: str) -> None:
            try:
                validated = model.model_validate_json(reply)
                self.txt_pai_out.setPlainText(f"✓ Validated {model.__name__}:\n{validated.model_dump_json(indent=2)}")
            except Exception as e:
                self.txt_pai_out.setPlainText(f"Raw output:\n{reply}\n\nValidation warning:\n{e}")

        self._send_chat(full, include_code=False, json_mode=True, on_done=on_ok)

    # ------------------------------------------------------------------
    # Tab 3: Offline AST Code Insights & Outline
    # ------------------------------------------------------------------
    def _build_insights_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(5)

        btn_analyze = QPushButton("↻ Analyze Active Python File")
        btn_analyze.clicked.connect(self.analyze_active_file)
        lay.addWidget(btn_analyze)

        self.lbl_health = QLabel("100% offline syntax, outline & TODO check.")
        self.lbl_health.setStyleSheet("color: #4ec9b0; font-size: 11px;")
        self.lbl_health.setWordWrap(True)
        lay.addWidget(self.lbl_health)

        self.list_outline = QListWidget()
        self.list_outline.itemDoubleClicked.connect(self._on_outline_jump)
        self.list_outline.itemClicked.connect(self._on_outline_jump)
        lay.addWidget(self.list_outline, 1)
        return w

    def analyze_active_file(self) -> None:
        self.list_outline.clear()
        ctx = self._get_context()
        source = ctx.get("content", "")
        lines = source.splitlines()
        try:
            tree = ast.parse(source)
        except SyntaxError as e:
            self.lbl_health.setText(f"✗ SyntaxError on line {e.lineno}: {e.msg}")
            self.lbl_health.setStyleSheet("color: #f14c4c; font-size: 11px;")
            it = QListWidgetItem(f"✗ L{e.lineno}: {e.msg}")
            it.setData(Qt.ItemDataRole.UserRole, e.lineno or 1)
            self.list_outline.addItem(it)
            return

        classes = 0
        funcs = 0
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                classes += 1
                it = QListWidgetItem(f"◆ class {node.name}  (L{node.lineno})")
                it.setData(Qt.ItemDataRole.UserRole, node.lineno)
                self.list_outline.addItem(it)
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        funcs += 1
                        mit = QListWidgetItem(f"   • {sub.name}()  (L{sub.lineno})")
                        mit.setData(Qt.ItemDataRole.UserRole, sub.lineno)
                        self.list_outline.addItem(mit)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funcs += 1
                it = QListWidgetItem(f"▸ def {node.name}()  (L{node.lineno})")
                it.setData(Qt.ItemDataRole.UserRole, node.lineno)
                self.list_outline.addItem(it)

        todos = 0
        for idx, line in enumerate(lines, 1):
            if any(tag in line for tag in ("TODO", "FIXME", "NOTE")):
                todos += 1
                it = QListWidgetItem(f"• L{idx}: {line.strip()[:60]}")
                it.setData(Qt.ItemDataRole.UserRole, idx)
                self.list_outline.addItem(it)

        self.lbl_health.setStyleSheet("color: #4ec9b0; font-size: 11px;")
        self.lbl_health.setText(f"✓ Syntax OK  |  {len(lines)} lines, {classes} classes, {funcs} funcs, {todos} notes")

    def _on_outline_jump(self, item: QListWidgetItem) -> None:
        ln = item.data(Qt.ItemDataRole.UserRole)
        if ln:
            self.jump_to_line_requested.emit(int(ln))
