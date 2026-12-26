"""Curated, up-to-date code templates and rich offline AST analyzer for SmartIDE.

Templates follow current SDK conventions:
- Gemini API: `google-genai` Interactions API, `gemini-4-hydrogen` / `gemini-4-carbon`,
  `gemini-decision-2` (v1beta), `deep-research-preview-04-2026` (v1beta).
- Google Antigravity SDK: `google.antigravity` `Agent`, `LocalAgentConfig`, MCP servers.
- Supabase: `supabase-py`, RLS with `TO authenticated` + `USING`/`WITH CHECK`.
- n8n: importable webhook workflow JSON without hardcoded secrets.
- MCP: project `.mcp.json` presets and a runnable Python MCP server starter.
"""

from __future__ import annotations

import ast
import os
import re
from typing import Dict, List


# ---------------------------------------------------------------------------
# .env loader (safe read-only; never prints or writes secrets)
# ---------------------------------------------------------------------------
def load_dotenv_dict(project_path: str | None) -> Dict[str, str]:
    """Parse key=value pairs from <project>/.env without mutating global state."""
    values: Dict[str, str] = {}
    if not project_path:
        return values
    env_file = os.path.join(project_path, ".env")
    if not os.path.isfile(env_file):
        return values
    try:
        with open(env_file, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return values


def resolve_secret(name: str, project_path: str | None = None) -> str:
    """Resolve an env var from process environment or <project>/.env."""
    val = os.environ.get(name, "")
    if val:
        return val
    return load_dotenv_dict(project_path).get(name, "")


# ---------------------------------------------------------------------------
# Privacy Shield: Outbound Secret Redaction (prevents leaking keys to AI)
# ---------------------------------------------------------------------------
_SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
    re.compile(r"\bghp_[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bgsk_[0-9A-Za-z]{20,}\b"),
    re.compile(r"(?i)(api[_-]?key|secret|password|token|service_role)\s*([:=])\s*['\"][^'\"]{8,}['\"]"),
]


def redact_secrets(text: str) -> tuple[str, int]:
    """Replace likely secrets/API keys with [REDACTED_SECRET]. Returns (clean_text, count)."""
    total = 0
    cleaned = text
    for pat in _SECRET_PATTERNS:
        if pat.groups >= 2:
            cleaned, n = pat.subn(lambda m: f'{m.group(1)}{m.group(2)}"[REDACTED_SECRET]"', cleaned)
        else:
            cleaned, n = pat.subn("[REDACTED_SECRET]", cleaned)
        total += n
    return cleaned, total


# ---------------------------------------------------------------------------
# Concise Intent Detection & Built-in Offline Q&A Knowledge Base
# ---------------------------------------------------------------------------
_GENERAL_KB: List[tuple[tuple[str, ...], str]] = [
    (("what is python", "about python", "define python"),
     "**Python** is a high-level, interpreted programming language known for clean, readable syntax and a huge ecosystem.\n"
     "It is widely used for web apps, automation, data science, AI/ML, and scripting."),
    (("list vs tuple", "list and tuple", "difference between list and tuple"),
     "- **`list`** `[1, 2]`: mutable (can add/remove/change items), slightly more memory.\n"
     "- **`tuple`** `(1, 2)`: immutable (fixed after creation), safer for constants and usable as dict keys."),
    (("what is git", "explain git", "git vs github"),
     "**Git** is a local version control tool that tracks changes to your code using commits and branches. "
     "**GitHub** is a cloud service that hosts Git repositories for backup and collaboration."),
    (("what is api", "what is rest", "rest api"),
     "An **API** lets two programs talk over a defined contract. A **REST API** uses HTTP methods "
     "(`GET`, `POST`, `PUT`, `DELETE`) and JSON payloads over URLs."),
    (("what is sql", "what is sqlite", "what is database"),
     "**SQL** is the language used to query and manage relational tables. "
     "**SQLite** is a lightweight, file-based SQL database built right into Python (`sqlite3`)."),
    (("what is pydantic", "pydantic ai"),
     "**Pydantic** validates and parses Python data using type hints (`BaseModel`). "
     "**Pydantic AI** builds on it to give LLM agents type-safe structured outputs and tools."),
    (("what is mcp", "model context protocol"),
     "**MCP (Model Context Protocol)** is an open standard that connects AI assistants safely to external tools, "
     "files, and databases (like Supabase or custom Python tool servers)."),
    (("what is supabase",),
     "**Supabase** is an open-source Postgres platform providing a database, Auth, Storage, Realtime, "
     "and auto-generated APIs protected by **Row Level Security (RLS)**."),
    (("what is n8n",),
     "**n8n** is a workflow automation tool that connects webhooks, APIs, databases, and AI nodes "
     "so events (like IDE errors) can trigger Slack, email, or CI actions automatically."),
    (("virtual environment", "what is venv", "why venv"),
     "A **virtual environment (`venv`)** is an isolated Python folder for one project's packages, "
     "preventing version conflicts between projects. Create one with: `python -m venv .venv`."),
    (("async", "await", "asyncio"),
     "`async`/`await` lets Python handle waiting tasks (like API calls or file I/O) concurrently "
     "without blocking the whole program, using `asyncio`."),
    (("decorator", "what is a decorator"),
     "A **decorator** (`@name`) wraps a function to add behavior (like logging, caching, or auth) "
     "without modifying the function's body."),
    (("sql injection",),
     "**SQL injection** happens when user input is concatenated into SQL strings (e.g., f-strings). "
     "Always use **parameterized queries** (`cursor.execute('SELECT * FROM u WHERE id=?', (uid,))`)."),
    (("rls", "row level security"),
     "**Row Level Security (RLS)** is a Postgres rule that restricts which rows each user can read or modify. "
     "Always enable it on exposed Supabase tables and filter using `(select auth.uid()) = user_id`."),
    (("docker", "what is dockerfile"),
     "**Docker** packages your app and its exact dependencies into a portable container so it runs "
     "the same on your laptop and in production."),
    (("how to deploy", "deploy python"),
     "1. Run tests & check secrets (SmartIDE **Ship & Shield** tab).\n"
     "2. Pin packages in `requirements.txt`.\n"
     "3. Run with a production server (e.g., `gunicorn` / `uvicorn`) or generate a `Dockerfile`."),
    (("what is gemini", "gemini api"),
     "**Gemini** is Google's family of multimodal AI models. SmartIDE supports the current **`google-genai` Interactions API** "
     "(`gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-carbon`) when you set `GEMINI_API_KEY`."),
]

_CODE_INTENT_WORDS = (
    "this file", "this code", "my code", "active file", "fix", "bug", "error", "trace",
    "crash", "audit", "security", "review", "refactor", "test", "line ", "function", "class",
)


def is_general_question(prompt: str) -> bool:
    """Return True for short conceptual questions that should NOT dump the open file."""
    low = prompt.strip().lower()
    if any(w in low for w in _CODE_INTENT_WORDS):
        return False
    return (
        low.startswith(("what is", "what are", "what's", "define ", "how do ", "how to ", "why ", "difference between", "explain "))
        and len(low.split()) <= 16
    )


def answer_general_question(prompt: str) -> str:
    """Return a crisp, accurate offline answer for common developer questions, or ''."""
    low = prompt.strip().lower()
    for triggers, answer in _GENERAL_KB:
        if any(t in low for t in triggers):
            return answer
    return ""


DEPLOY_TEMPLATES: Dict[str, str] = {
    "gitignore": """# Python
__pycache__/
*.py[cod]
.venv/
venv/
dist/
build/

# Secrets & local DB (NEVER commit!)
.env
*.env
*.db
*.sqlite
*.sqlite3

# IDE
.vscode/
.smartide/
""",
    "env_example": """# Copy to .env and fill in your real keys (never commit .env!)
GEMINI_API_KEY=your_gemini_api_key_here
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_PUBLISHABLE_KEY=your_publishable_key_here
N8N_WEBHOOK_URL=https://your-n8n-host/webhook/smartide-events
""",
    "dockerfile": """# Production-ready minimal Python container generated by SmartIDE
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as non-root user for security
RUN useradd -m appuser && chown -R appuser /app
USER appuser

CMD ["python", "main.py"]
""",
}


# ---------------------------------------------------------------------------
# Rich Offline AST Code Analyzer & Traceback Diagnoser
# ---------------------------------------------------------------------------
TRACEBACK_HINTS: Dict[str, str] = {
    "ModuleNotFoundError": "Install the missing package in SmartShell: `pip install <package>` (check active Python interpreter).",
    "ImportError": "Verify the imported symbol exists in the installed version and check for circular imports or shadowed filenames.",
    "NameError": "Variable or function is referenced before definition — check spelling, scope, or missing imports.",
    "TypeError": "Check argument count/types passed to the function call or unsupported operand types (e.g., `str + int`).",
    "AttributeError": "The object does not have that attribute/method (often `None` returned unexpectedly — guard with `if obj is not None:`).",
    "KeyError": "Dictionary key is missing — use `d.get('key', default)` or check `if 'key' in d:`.",
    "IndexError": "List/sequence index is out of range — check `len(seq)` before indexing.",
    "ValueError": "Input value has the right type but invalid content (e.g., `int('abc')` or bad unpack count).",
    "SyntaxError": "Fix missing colon `:`, unmatched parenthesis/quote, or invalid expression on the indicated line.",
    "IndentationError": "Use consistent 4-space indentation across blocks (avoid mixing tabs and spaces).",
    "ZeroDivisionError": "Guard divisor before dividing: `if denom != 0:`.",
    "FileNotFoundError": "Check working directory and relative path; prefer `Path(__file__).parent / 'file'`.",
    "PermissionError": "File may be open in another program or protected by OS permissions.",
}


def diagnose_traceback(terminal_text: str) -> str:
    """Extract exception type, line, and concrete fix hint from a Python traceback."""
    if not terminal_text.strip():
        return ""
    lines = [l.rstrip() for l in terminal_text.splitlines() if l.strip()]
    err_line = ""
    loc_line = ""
    for line in reversed(lines):
        if not err_line and re.match(r"^[A-Za-z_][A-Za-z0-9_.]*Error:|^SyntaxError:|^Exception:", line.strip()):
            err_line = line.strip()
        elif not loc_line and 'File "' in line and ", line " in line:
            loc_line = line.strip()
        if err_line and loc_line:
            break
    if not err_line:
        return ""

    exc_type = err_line.split(":", 1)[0].split(".")[-1]
    hint = TRACEBACK_HINTS.get(exc_type, "Inspect the highlighted line and variable types just before the failure.")

    extra = ""
    if exc_type == "ModuleNotFoundError":
        m = re.search(r"No module named ['\"]([^'\"]+)['\"]", err_line)
        if m:
            pkg = m.group(1).split(".")[0]
            extra = f"\nSuggested command: `pip install {pkg}`"

    parts = [f"### Traceback Diagnosis: `{err_line}`"]
    if loc_line:
        parts.append(f"- **Location**: `{loc_line}`")
    parts.append(f"- **Likely Fix**: {hint}{extra}")
    return "\n".join(parts)


def _audit_ast(tree: ast.AST, source: str) -> List[str]:
    """Return concrete, line-numbered quality/security/bug findings via AST."""
    findings: List[str] = []
    lines = source.splitlines()

    # Track imports and names used
    imported: Dict[str, int] = {}
    used_names: set[str] = set()
    builtins_shadow = {"list", "dict", "set", "str", "int", "id", "type", "input", "file", "filter", "map", "open", "sum", "min", "max"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used_names.add(node.id)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                name = (alias.asname or alias.name.split(".")[0])
                imported[name] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            for alias in node.names:
                if alias.name != "*":
                    imported[alias.asname or alias.name] = node.lineno
        elif isinstance(node, ast.ExceptHandler):
            if node.type is None:
                findings.append(f"- **L{node.lineno} [Bug]**: Bare `except:` catches `SystemExit`/`KeyboardInterrupt`. Use `except Exception as e:`.")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Mutable default args
            for default in list(node.args.defaults) + [d for d in node.args.kw_defaults if d]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    findings.append(f"- **L{node.lineno} [Bug]**: `{node.name}()` has a mutable default argument (`[]`/`{{}}`/`set()`). Default to `None` and initialize inside.")
                    break
            # Long function check
            span = (node.end_lineno or node.lineno) - node.lineno + 1
            if span > 50:
                findings.append(f"- **L{node.lineno} [Refactor]**: `{node.name}()` is {span} lines long — consider splitting into focused helpers.")
            # Deep nesting check
            nested_loops = sum(1 for sub in ast.walk(node) if isinstance(sub, (ast.For, ast.While)))
            if nested_loops >= 3:
                findings.append(f"- **L{node.lineno} [Perf]**: `{node.name}()` contains {nested_loops} loops — watch for O(n²) / O(n³) complexity.")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
                findings.append(f"- **L{node.lineno} [Security]**: Avoid `{node.func.id}()` on untrusted input — prefer `ast.literal_eval()` or explicit dispatch.")
            if isinstance(node.func, ast.Attribute) and node.func.attr == "execute" and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.JoinedStr):
                    findings.append(f"- **L{node.lineno} [Security]**: Possible SQL injection via f-string in `.execute()`. Use parameterized `?` placeholders.")
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in builtins_shadow:
                    findings.append(f"- **L{node.lineno} [Style]**: Variable `{t.id}` shadows Python built-in `{t.id}`.")

    # Unused imports (skip __init__.py)
    for name, ln in sorted(imported.items(), key=lambda x: x[1]):
        if name not in used_names and not name.startswith("_"):
            findings.append(f"- **L{ln} [Cleanup]**: Imported name `{name}` appears unused.")

    # Hardcoded secret scan
    secret_re = re.compile(r"(api[_-]?key|secret|password|token)\s*=\s*['\"][A-Za-z0-9_\-]{12,}['\"]", re.I)
    for idx, line in enumerate(lines, 1):
        if secret_re.search(line) and "example" not in line.lower() and "your_" not in line.lower():
            findings.append(f"- **L{idx} [Security]**: Possible hardcoded credential/secret — move to `.env` or environment variables.")

    # Long lines & TODOs
    long_lines = [str(i) for i, l in enumerate(lines, 1) if len(l) > 120]
    if long_lines:
        findings.append(f"- **Style**: Lines over 120 chars: {', '.join(long_lines[:10])}{'...' if len(long_lines) > 10 else ''}.")

    return findings


def generate_smart_tests(source: str, filename: str) -> str:
    """Generate realistic unittest starter code inspecting actual function signatures."""
    tree = ast.parse(source)
    mod_name = os.path.splitext(os.path.basename(filename))[0]
    lines = [
        f'"""Unit tests generated by SmartIDE for {os.path.basename(filename)}."""',
        "import unittest",
        f"# from {mod_name} import ...",
        "",
        "",
        f"class Test{mod_name.title().replace('_', '')}(unittest.TestCase):",
    ]
    count = 0
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
            args = [a.arg for a in node.args.args if a.arg not in ("self", "cls")]
            sample_args = ", ".join(f"{a}=None" for a in args)
            lines.append(f"    def test_{node.name}_basic(self):")
            lines.append(f"        # Signature: {node.name}({', '.join(args)})")
            lines.append(f"        # result = {node.name}({sample_args})")
            lines.append("        # self.assertIsNotNone(result)")
            lines.append("        self.fail('Fill in expected input and assertion')")
            lines.append("")
            count += 1
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            init_args: List[str] = []
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name == "__init__":
                    init_args = [a.arg for a in sub.args.args if a.arg != "self"]
            lines.append(f"    def test_{node.name.lower()}_init(self):")
            lines.append(f"        # obj = {node.name}({', '.join(f'{a}=None' for a in init_args)})")
            lines.append("        self.fail('Fill in constructor args and assertion')")
            lines.append("")
            count += 1

    if count == 0:
        lines.append("    def test_placeholder(self):")
        lines.append("        self.assertTrue(True)")
    lines.append("")
    lines.append('if __name__ == "__main__":')
    lines.append("    unittest.main()")
    return "```python\n" + "\n".join(lines) + "\n```"


def rich_local_reply(prompt: str, ctx: dict) -> str:
    """Concise offline answers for general questions; deep AST/traceback review for code."""
    # 1. General conceptual questions -> short, direct answer (never dump open file!)
    kb_ans = answer_general_question(prompt)
    if kb_ans:
        return kb_ans

    if is_general_question(prompt):
        return (
            f"I don't have a built-in entry for _{prompt.strip()}_ yet.\n"
            "Set `GEMINI_API_KEY` (or run Ollama locally) for accurate live answers to any open-ended question."
        )

    source = ctx.get("selection") or ctx.get("content", "")
    filename = ctx.get("filename", "Untitled.py")
    term_out = ctx.get("terminal_output", "")
    low = prompt.lower()

    # Check traceback diagnosis first when user asks to fix/debug
    tb_diag = diagnose_traceback(term_out) if any(k in low for k in ("fix", "error", "bug", "crash", "trace", "fail")) else ""

    if not source.strip():
        msg = tb_diag + "\n\n" if tb_diag else ""
        return (
            msg
            + "Open a Python file (or highlight code) for deep AST review, bug checks, security scan, or test generation.\n"
            + "_For full conversational AI coding answers, connect Gemini API (`GEMINI_API_KEY`) or local Ollama in the panel above._"
        )

    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        snippet = (e.text or "").rstrip()
        pointer = (" " * max(0, (e.offset or 1) - 1)) + "^" if snippet else ""
        return (
            f"### SyntaxError in `{os.path.basename(filename)}` (Line {e.lineno})\n"
            f"- **Message**: {e.msg}\n"
            f"```python\n{snippet}\n{pointer}\n```\n"
            "- **Fix**: Check colons `:`, brackets `()[]{}`, quotes, and indentation on or just before this line."
        )

    if "test" in low:
        return generate_smart_tests(source, filename)

    findings = _audit_ast(tree, source)
    if any(k in low for k in ("fix", "bug", "error", "audit", "security", "review")):
        out = []
        if tb_diag:
            out.append(tb_diag)
        out.append(f"### Code & Security Audit — `{os.path.basename(filename)}`")
        if findings:
            out.extend(findings)
        else:
            out.append("✓ Zero syntax errors, bare excepts, mutable defaults, SQL f-strings, unused imports, or hardcoded secrets found.")
        out.append("\n_Tip: Add `GEMINI_API_KEY` (or run Ollama) for AI-rewritten patches and full explanations._")
        return "\n".join(out)

    # Detailed Explain / Refactor / Default
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    parts = [f"### Deep Analysis — `{os.path.basename(filename)}` ({len(source.splitlines())} lines)"]
    if imports:
        mod_names = []
        for imp in imports[:12]:
            if isinstance(imp, ast.Import):
                mod_names.extend(a.name for a in imp.names)
            else:
                mod_names.append(imp.module or ".")
        parts.append(f"- **Dependencies ({len(imports)})**: `{'`, `'.join(mod_names)}`")

    if classes:
        parts.append("- **Classes**:")
        for c in classes:
            doc = (ast.get_docstring(c) or "").splitlines()[0:1]
            methods = [m.name for m in c.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
            parts.append(f"  - `class {c.name}` (L{c.lineno}) — {len(methods)} methods: `{', '.join(methods[:8])}`" + (f" — _{doc[0]}_" if doc else ""))

    if funcs:
        parts.append("- **Functions**:")
        for f in funcs:
            args = [a.arg for a in f.args.args]
            ret = f" -> {ast.unparse(f.returns)}" if f.returns else ""
            doc = (ast.get_docstring(f) or "").splitlines()[0:1]
            parts.append(f"  - `def {f.name}({', '.join(args)}){ret}` (L{f.lineno})" + (f" — _{doc[0]}_" if doc else ""))

    if findings:
        parts.append("\n**Actionable Findings**:")
        parts.extend(findings[:8])
    elif tb_diag:
        parts.append("\n" + tb_diag)

    parts.append("\n_Offline Local Analyzer mode. Set `GEMINI_API_KEY` (Google AI Studio) or start Ollama for full LLM answers._")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Up-to-date Plugin Templates (Gemini API, Google Antigravity SDK, Supabase, n8n, MCP)
# ---------------------------------------------------------------------------
TEMPLATES: Dict[str, str] = {
    "gemini_interactions": '''"""Gemini API — Stateful Multi-Turn Streaming (google-genai SDK >= 3.8.0).

Install: pip install -U google-genai
Set env: GEMINI_API_KEY (from https://aistudio.google.com/app/api-keys)
"""

from google import genai

client = genai.Client()

# Turn 1: Streaming with current gemini-4-hydrogen model
stream = client.interactions.create(
    model="gemini-4-hydrogen",
    input="Explain Python async/await with one concise runnable example.",
    stream=True,
)
interaction_id = None
for event in stream:
    if event.event_type == "interaction.created":
        interaction_id = event.interaction.id
    elif event.event_type == "step.delta" and event.delta.type == "text":
        print(event.delta.text, end="", flush=True)
    elif event.event_type == "interaction.completed":
        print(f"\\n\\n[Tokens: {event.interaction.usage.total_tokens}]")

# Turn 2: Server remembers prior context via previous_interaction_id
followup = client.interactions.create(
    model="gemini-4-hydrogen",
    previous_interaction_id=interaction_id,
    input="Now add timeout handling and unit tests to that example.",
)
print(followup.output_text)
''',
    "gemini_decisions": '''"""Gemini Decisions API — Calibrated yes/no, choice, and score (v1beta).

Install: pip install -U google-genai
Uses gemini-decision-2 (0 output tokens, fast classification/rubric scoring).
"""

from google import genai

client = genai.Client(http_options={"api_version": "v1beta"})

result = client.decisions.create(
    model="gemini-decision-2",
    input="def run(q): return cursor.execute(f'SELECT * FROM users WHERE name={q}')",
    questions={
        "has_sql_injection": {
            "type": "noul",
            "instructions": "Does this code contain a SQL injection vulnerability?",
        },
    },
)

ans = result.answers["has_sql_injection"]
print(f"P(SQLi) = {ans.noul:.3f}, confidence = {ans.confidence:.3f}")
''',
    "gemini_deep_research": '''"""Gemini Deep Research Agent (v1beta, background=True).

Install: pip install -U google-genai
"""

import time
from google import genai

client = genai.Client(http_options={"api_version": "v1beta"})

job = client.interactions.create(
    agent="deep-research-preview-04-2026",
    input="Compare FastAPI, Litestar, and Django Ninja for Python AI APIs in 2026.",
    background=True,
)
print(f"Started research job: {job.id}")

while True:
    job = client.interactions.get(job.id)
    if job.status == "completed":
        print(job.output_text)
        break
    if job.status in ("failed", "cancelled"):
        print(f"Stopped ({job.status}): {getattr(job, 'error', '')}")
        break
    time.sleep(10)
''',
    "agy_agent": '''"""Google Antigravity SDK — Autonomous Agent with Custom Tool.

Install: pip install google-antigravity
Set env: GEMINI_API_KEY (https://aistudio.google.com/app/api-keys)
"""

import asyncio
from pathlib import Path
from google.antigravity import Agent, LocalAgentConfig


def count_python_lines(folder: str = ".") -> dict:
    """Count total lines across all .py files in a folder."""
    total = 0
    files = 0
    for p in Path(folder).rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        files += 1
        total += len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
    return {"files": files, "lines": total}


async def main() -> None:
    config = LocalAgentConfig(
        system_instructions="You are a sharp Python engineering assistant.",
        tools=[count_python_lines],
    )
    async with Agent(config) as agent:
        resp = await agent.chat("Count Python lines in the current workspace and summarize.")
        print(await resp.text())


if __name__ == "__main__":
    asyncio.run(main())
''',
    "agy_mcp_agent": '''"""Google Antigravity SDK — Agent connected to an MCP Server.

Install: pip install google-antigravity
"""

import asyncio
from google.antigravity import Agent, LocalAgentConfig, types
from google.antigravity.hooks import policy


async def main() -> None:
    mcp_server = types.McpStdioServer(
        name="smartide_local",
        command="python",
        args=["mcp_server.py"],
    )
    config = LocalAgentConfig(
        mcp_servers=[mcp_server],
        policies=[policy.deny_all(), policy.allow(mcp_server)],
    )
    async with Agent(config) as agent:
        resp = await agent.chat("List available tools from the MCP server and summarize this project.")
        print(await resp.text())


if __name__ == "__main__":
    asyncio.run(main())
''',
    "agy_local_ollama": '''"""Google Antigravity SDK — Local OpenAI-Compatible Model (Ollama / LM Studio).

No cloud API key needed. Ensure Ollama is running locally (e.g. `ollama serve`).
"""

import asyncio
from google.antigravity import Agent, LocalOpenAIAgentConfig


async def main() -> None:
    config = LocalOpenAIAgentConfig(
        base_url="http://localhost:11434/v1",
        model="llama3.2",
    ).lightweight()
    async with Agent(config) as agent:
        resp = await agent.chat("Write a concise Python dataclass for a Task item.")
        print(await resp.text())


if __name__ == "__main__":
    asyncio.run(main())
''',
    "supabase_client": '''"""Supabase Python Client — Env-driven CRUD (no service_role keys in client code!).

Install: pip install supabase python-dotenv
Set in .env:
  SUPABASE_URL=https://<project-ref>.supabase.co
  SUPABASE_PUBLISHABLE_KEY=<your-publishable-key>
"""

import os
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

url = os.environ["SUPABASE_URL"]
key = os.environ["SUPABASE_PUBLISHABLE_KEY"]
supabase: Client = create_client(url, key)


def fetch_items(table: str = "notes", limit: int = 20):
    res = supabase.table(table).select("*").limit(limit).execute()
    return res.data


def add_item(table: str, payload: dict):
    res = supabase.table(table).insert(payload).execute()
    return res.data


if __name__ == "__main__":
    print(fetch_items())
''',
    "supabase_rls_sql": '''-- Secure Supabase table + RLS policies generated by SmartIDE.
-- Follows current Supabase best practices:
--   * Explicit RLS enabled on exposed schema (`public`)
--   * Uses `TO authenticated` (NOT deprecated `auth.role()`)
--   * Uses `(select auth.uid()) = user_id` ownership predicate
--   * UPDATE includes both USING and WITH CHECK

create table if not exists public.notes (
    id bigint generated always as identity primary key,
    user_id uuid not null references auth.users(id) on delete cascade,
    title text not null,
    content text default '',
    created_at timestamptz not null default now()
);

alter table public.notes enable row level security;

create policy "notes_select_own" on public.notes
    for select to authenticated
    using ((select auth.uid()) = user_id);

create policy "notes_insert_own" on public.notes
    for insert to authenticated
    with check ((select auth.uid()) = user_id);

create policy "notes_update_own" on public.notes
    for update to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

create policy "notes_delete_own" on public.notes
    for delete to authenticated
    using ((select auth.uid()) = user_id);

-- Views should enforce invoker's RLS permissions (Postgres 15+)
create or replace view public.notes_summary
with (security_invoker = true) as
    select id, title, created_at from public.notes;
''',
    "n8n_workflow_json": '''{
  "name": "SmartIDE Error & Event Webhook",
  "nodes": [
    {
      "parameters": {
        "httpMethod": "POST",
        "path": "smartide-events",
        "responseMode": "lastNode",
        "options": {}
      },
      "name": "SmartIDE Webhook",
      "type": "n8n-nodes-base.webhook",
      "typeVersion": 2,
      "position": [240, 300]
    },
    {
      "parameters": {
        "assignments": {
          "assignments": [
            { "name": "event", "value": "={{ $json.body.event || 'smartide_ping' }}", "type": "string" },
            { "name": "file", "value": "={{ $json.body.file || 'unknown' }}", "type": "string" },
            { "name": "received_at", "value": "={{ $now.toISO() }}", "type": "string" }
          ]
        },
        "options": {}
      },
      "name": "Normalize Payload",
      "type": "n8n-nodes-base.set",
      "typeVersion": 3.4,
      "position": [480, 300]
    }
  ],
  "connections": {
    "SmartIDE Webhook": {
      "main": [[{ "node": "Normalize Payload", "type": "main", "index": 0 }]]
    }
  },
  "settings": { "executionOrder": "v1" }
}
''',
    "agy_swarm": '''"""Google Antigravity SDK — Multi-Agent Swarm (Hierarchical Subagents).

Install: pip install google-antigravity
Set env: GEMINI_API_KEY (https://aistudio.google.com/app/api-keys)
"""

import asyncio
from google.antigravity import Agent, LocalAgentConfig, types


# Leaf workers: specialized, scoped tools, cannot spawn deeper tiers.
security_auditor = types.SubagentConfig(
    name="security_auditor",
    description="Audits code for injection, secret leaks, and unsafe calls.",
    capabilities=types.SubagentCapabilities(
        agent_behavior=types.AgentBehavior.AUTONOMOUS,
        enabled_tools=[types.BuiltinTools.VIEW_FILE],
    ),
)

test_engineer = types.SubagentConfig(
    name="test_engineer",
    description="Designs thorough edge-case unit tests for Python modules.",
    capabilities=types.SubagentCapabilities(
        agent_behavior=types.AgentBehavior.AUTONOMOUS,
        enabled_tools=[types.BuiltinTools.VIEW_FILE],
    ),
)

# Middle-tier lead: can inspect files and delegate to leaf workers.
lead_reviewer = types.SubagentConfig(
    name="lead_reviewer",
    description="Coordinates security_auditor and test_engineer and synthesizes findings.",
    capabilities=types.SubagentCapabilities(
        agent_behavior=types.AgentBehavior.AUTONOMOUS,
        enabled_tools=[
            types.BuiltinTools.VIEW_FILE,
            types.BuiltinTools.START_SUBAGENT,
        ],
        allowed_subagents=["security_auditor", "test_engineer"],
    ),
)


async def main() -> None:
    config = LocalAgentConfig(
        system_instructions=(
            "You are the Swarm Coordinator. Delegate work to 'lead_reviewer' and return "
            "a prioritized summary of architecture, security, and test recommendations."
        ),
        subagents=[lead_reviewer, security_auditor, test_engineer],
        capabilities=types.CapabilitiesConfig(
            enable_subagents=True,
            max_subagent_depth=3,
            allowed_subagents=["lead_reviewer"],
        ),
        budget_config=types.BudgetConfig(
            max_model_calls=20,
            max_total_tokens=120_000,
        ),
    )
    async with Agent(config) as agent:
        resp = await agent.chat(
            "Run a swarm review of main.py using lead_reviewer, security_auditor, and test_engineer."
        )
        print(await resp.text())


if __name__ == "__main__":
    asyncio.run(main())
''',
    "mcp_server_py": '''"""Starter Python MCP Server for SmartIDE (FastMCP / stdio).

Install: pip install mcp
Add to .mcp.json:
  { "mcpServers": { "smartide_local": { "command": "python", "args": ["mcp_server.py"] } } }
"""

from pathlib import Path
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("SmartIDE Local Tools")


@mcp.tool()
def list_project_files(directory: str = ".") -> list[str]:
    """List Python files inside the given directory."""
    skip = {".git", "__pycache__", ".venv", "venv", "node_modules"}
    root = Path(directory).resolve()
    return [
        str(p.relative_to(root))
        for p in sorted(root.rglob("*.py"))
        if not any(part in skip for part in p.parts)
    ][:100]


@mcp.tool()
def read_code_file(file_path: str) -> str:
    """Read UTF-8 text from a workspace file."""
    return Path(file_path).read_text(encoding="utf-8", errors="replace")[:12000]


if __name__ == "__main__":
    mcp.run()
''',
}
