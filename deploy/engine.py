"""11-stage One-Click Deployment Engine (Module 10).

Pipeline stages:
1. Project detection        7. Build artifact generation
2. Dependency detection     8. Local / Docker / Cloud deploy
3. Build configuration      9. Health check
4. Environment validation  10. Deployment URL & logs
5. Security checks         11. Rollback snapshot
6. Test execution
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from panels.ai_templates import DEPLOY_TEMPLATES
from security.guardian import SmartSecurityGuardian


class DeploymentManager:
    """Detects project type, validates readiness, builds artifacts, runs health checks, and rolls back."""

    def __init__(self, project_root: str | Path):
        self.root = Path(project_root).resolve()
        self.snapshot_dir = self.root / ".smartide" / "deploy_snapshot"

    def detect_project(self) -> Dict[str, str]:
        info = {"type": "Python Script", "entry": "main.py", "run_cmd": "python main.py"}
        for candidate in ("app.py", "main.py", "server.py", "manage.py"):
            fp = self.root / candidate
            if fp.is_file():
                text = fp.read_text(encoding="utf-8", errors="ignore")
                info["entry"] = candidate
                if "FastAPI" in text:
                    info.update({"type": "FastAPI Web API", "run_cmd": f"uvicorn {fp.stem}:app --host 0.0.0.0 --port 8000"})
                elif "Flask" in text:
                    info.update({"type": "Flask Web App", "run_cmd": f"python {candidate}"})
                elif "PySide6" in text or "QApplication" in text:
                    info.update({"type": "Desktop App (PySide6)", "run_cmd": f"python {candidate}"})
                break
        return info

    def plan(self) -> dict:
        proj = self.detect_project()
        has_req = (self.root / "requirements.txt").is_file()
        has_docker = shutil.which("docker") is not None
        has_dockerfile = (self.root / "Dockerfile").is_file()
        return {
            "project": proj,
            "has_requirements": has_req,
            "has_env_file": (self.root / ".env").is_file(),
            "has_dockerfile": has_dockerfile,
            "docker_installed": has_docker,
        }

    def generate_artifacts(self) -> List[str]:
        created: List[str] = []
        for fname, key in [("Dockerfile", "dockerfile"), (".gitignore", "gitignore"), (".env.example", "env_example")]:
            dest = self.root / fname
            if not dest.exists():
                dest.write_text(DEPLOY_TEMPLATES[key], encoding="utf-8")
                created.append(fname)
        return created

    def save_rollback_snapshot(self) -> Path:
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        meta = {"timestamp": time.strftime("%Y-%m-%d %H:%M:%S"), "plan": self.plan()}
        for fn in ("requirements.txt", "Dockerfile", ".env.example"):
            src = self.root / fn
            if src.is_file():
                shutil.copy2(src, self.snapshot_dir / fn)
        (self.snapshot_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return self.snapshot_dir

    def rollback(self) -> Tuple[bool, str]:
        if not self.snapshot_dir.is_dir():
            return False, "No rollback snapshot found."
        restored = []
        for fn in ("requirements.txt", "Dockerfile", ".env.example"):
            src = self.snapshot_dir / fn
            if src.is_file():
                shutil.copy2(src, self.root / fn)
                restored.append(fn)
        return True, f"Restored from snapshot: {', '.join(restored) or 'metadata only'}"

    def health_check(self, url: str = "http://localhost:8000/health") -> Tuple[bool, str]:
        try:
            with urllib.request.urlopen(url, timeout=4) as resp:
                return True, f"Healthy (HTTP {resp.status}) at {url}"
        except Exception as e:
            return False, f"Health check unreachable: {e}"

    def run_pipeline(self, target: str = "local", run_tests: bool = True) -> List[Tuple[str, str, str]]:
        """Execute the 11-stage deployment pipeline returning list of (stage, status, detail)."""
        log: List[Tuple[str, str, str]] = []

        # 1. Project Detection
        proj = self.detect_project()
        log.append(("1. Project Detection", "PASS", f"{proj['type']} (entry: {proj['entry']})"))

        # 2. Dependency Detection
        req = self.root / "requirements.txt"
        if req.is_file():
            deps = [l.strip() for l in req.read_text(encoding="utf-8", errors="ignore").splitlines() if l.strip() and not l.startswith("#")]
            log.append(("2. Dependencies", "PASS", f"{len(deps)} package(s) in requirements.txt"))
        else:
            log.append(("2. Dependencies", "WARN", "No requirements.txt found"))

        # 3. Build Configuration
        log.append(("3. Build Config", "PASS", f"Target={target} | cmd: {proj['run_cmd']}"))

        # 4. Environment Validation
        env_ok = (self.root / ".env.example").is_file() or (self.root / ".env").is_file()
        log.append(("4. Env Validation", "PASS" if env_ok else "WARN", ".env / .env.example present" if env_ok else "Add .env.example for deploy configs"))

        # 5. Security Checks
        findings = SmartSecurityGuardian().scan_builtin(self.root)
        fails = [f for f in findings if f.level == "FAIL"]
        log.append(("5. Security Checks", "FAIL" if fails else "PASS", f"{len(fails)} critical finding(s)" if fails else "No critical security blockers"))

        # 6. Test Execution
        if run_tests:
            try:
                proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-q"], cwd=str(self.root), capture_output=True, text=True, timeout=30)
                ok = proc.returncode == 0
                log.append(("6. Tests", "PASS" if ok else "WARN", "Tests passed" if ok else f"Exit {proc.returncode} (check Testing panel)"))
            except Exception as e:
                log.append(("6. Tests", "WARN", str(e)))
        else:
            log.append(("6. Tests", "SKIP", "Skipped by user"))

        # 7. Artifact Generation & Rollback Snapshot
        self.save_rollback_snapshot()
        created = self.generate_artifacts()
        log.append(("7. Artifacts", "PASS", f"Generated: {', '.join(created)}" if created else "Artifacts already present (snapshot saved)"))

        # 8. Target Adapter Check (Local / Docker / Cloud)
        if target == "docker":
            if shutil.which("docker"):
                log.append(("8. Docker Adapter", "READY", f"Run: docker build -t {self.root.name.lower()} ."))
            else:
                log.append(("8. Docker Adapter", "WARN", "Docker CLI not installed"))
        elif target == "cloud":
            log.append(("8. Cloud Adapter", "READY", "Container artifact ready for Cloud Run / Render / Fly.io / Railway"))
        else:
            log.append(("8. Local Adapter", "READY", f"Launch command: {proj['run_cmd']}"))

        # 9. Health Check (non-blocking info for web apps)
        if "Web" in proj["type"]:
            ok, msg = self.health_check()
            log.append(("9. Health Check", "PASS" if ok else "INFO", msg))
        else:
            log.append(("9. Health Check", "INFO", "N/A for CLI/Desktop app"))

        # 10. URL & Logs
        url_hint = "http://localhost:8000" if "Web" in proj["type"] else str(self.root / proj["entry"])
        log.append(("10. URL & Logs", "PASS", f"Endpoint/Entry: {url_hint}"))

        # 11. Rollback Ready
        log.append(("11. Rollback", "PASS", f"Snapshot saved at .smartide/deploy_snapshot"))
        return log
