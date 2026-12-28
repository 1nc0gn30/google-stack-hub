"""Core engine for Google Stack Hub: Doctor, SQLite Cadence Tracker, OSS Scout, NotebookLM Packer & Colab Generator."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .catalog import COLAB_TEMPLATES, GOOGLE_AI_REPOS, OSS_SCOUT_REPOS, PILLARS


DEFAULT_DB_PATH = Path(
    os.environ.get(
        "GOOGLE_STACK_DB",
        str(Path.home() / ".local" / "share" / "google-stack-hub" / "stack.db"),
    )
)

DEFAULT_OUTPUT_DIR = Path(
    os.environ.get(
        "GOOGLE_STACK_OUT",
        str(Path.home() / ".local" / "share" / "google-stack-hub" / "exports"),
    )
)

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "dist", "build", "Builds", "Build",
    "Library", "Temp", "Logs", ".utmp", "__pycache__", ".venv", "venv",
    ".next", ".nuxt", "target", "vendor", "obj", "Obj", "UserSettings",
}

SKIP_FILES = {
    "DevAgentSettings.asset", ".env", ".env.local", ".env.production",
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
}

ALLOW_TEXT_EXTS = {
    ".md", ".txt", ".py", ".js", ".ts", ".tsx", ".jsx", ".cs", ".go", ".rs",
    ".java", ".kt", ".sh", ".json", ".yaml", ".yml", ".toml", ".html", ".css",
    ".shader", ".hlsl", ".sql",
}

SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"sk-[0-9A-Za-z_-]{20,}"),
    re.compile(r"gh[opsu]_[0-9A-Za-z]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(keystorePass|keyaliasPass|api_key|secret_key|password)\s*[:=]\s*['\"][^'\"]{4,}['\"]"),
]


class StackStore:
    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS usage_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tool_id TEXT NOT NULL,
                    note TEXT NOT NULL,
                    artifact_ref TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cache (
                    key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                """
            )

    def log_usage(self, tool_id: str, note: str, artifact_ref: str = "") -> dict[str, Any]:
        valid_ids = {p["id"] for p in PILLARS}
        if tool_id not in valid_ids:
            raise ValueError(f"Unknown tool_id '{tool_id}'. Valid IDs: {', '.join(sorted(valid_ids))}")
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as con:
            cur = con.execute(
                "INSERT INTO usage_logs (tool_id, note, artifact_ref, created_at) VALUES (?, ?, ?, ?)",
                (tool_id, note.strip() or "Completed session", artifact_ref.strip(), now),
            )
            row_id = cur.lastrowid
        return {
            "id": row_id,
            "tool_id": tool_id,
            "note": note.strip() or "Completed session",
            "artifact_ref": artifact_ref.strip(),
            "created_at": now,
        }

    def get_cadence_snapshot(self) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        week_ago = (now - timedelta(days=7)).isoformat()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()

        with self._connect() as con:
            rows = con.execute(
                "SELECT id, tool_id, note, artifact_ref, created_at FROM usage_logs ORDER BY id DESC LIMIT 200"
            ).fetchall()

        week_counts: dict[str, int] = {}
        today_counts: dict[str, int] = {}
        last_used: dict[str, str] = {}
        active_days: set[str] = set()

        for r in rows:
            tid = r["tool_id"]
            ts = r["created_at"]
            if tid not in last_used:
                last_used[tid] = ts
            if ts >= week_ago:
                week_counts[tid] = week_counts.get(tid, 0) + 1
                active_days.add(ts[:10])
            if ts >= day_start:
                today_counts[tid] = today_counts.get(tid, 0) + 1

        # Calculate current daily streak
        streak = 0
        cursor = now.date()
        all_days = {r["created_at"][:10] for r in rows}
        while cursor.isoformat() in all_days:
            streak += 1
            cursor -= timedelta(days=1)

        items = []
        total_ratio = 0.0
        due_now = []
        for p in PILLARS:
            tid = p["id"]
            wc = week_counts.get(tid, 0)
            tc = today_counts.get(tid, 0)
            target = p["target_per_week"]
            pct = min(100, round((wc / max(1, target)) * 100))
            total_ratio += min(1.0, wc / max(1, target))
            status = "on-track" if wc >= target else ("due-today" if p["cadence"] == "daily" and tc == 0 else "due-this-week")
            entry = {
                **p,
                "runs_7d": wc,
                "runs_today": tc,
                "completion_pct": pct,
                "last_used": last_used.get(tid),
                "status": status,
            }
            items.append(entry)
            if status != "on-track":
                due_now.append(entry)

        utilization_score = round((total_ratio / len(PILLARS)) * 100)
        recent_logs = [dict(r) for r in rows[:20]]
        return {
            "utilization_score": utilization_score,
            "active_days_7d": len(active_days),
            "streak_days": streak,
            "total_sessions_7d": sum(week_counts.values()),
            "pillars_on_track": sum(1 for i in items if i["status"] == "on-track"),
            "pillars_total": len(PILLARS),
            "pillars": items,
            "due_now": due_now[:6],
            "recent_logs": recent_logs,
            "generated_at": now.isoformat(),
        }

    def get_cache(self, key: str, ttl_seconds: int = 900) -> Any | None:
        with self._connect() as con:
            row = con.execute("SELECT payload, updated_at FROM cache WHERE key = ?", (key,)).fetchone()
        if not row:
            return None
        if (time.time() - float(row["updated_at"])) > ttl_seconds:
            return None
        try:
            return json.loads(row["payload"])
        except Exception:
            return None

    def set_cache(self, key: str, payload: Any) -> None:
        with self._connect() as con:
            con.execute(
                "INSERT INTO cache (key, payload, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at",
                (key, json.dumps(payload), time.time()),
            )


def _run_quick(cmd: list[str], timeout: float = 4.0) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (r.stdout or r.stderr or "").strip()
        return r.returncode, out
    except Exception as exc:
        return 1, str(exc)


def _read_mcp_names() -> set[str]:
    names: set[str] = set()
    candidates = [
        Path.home() / ".gemini" / "config" / "mcp_config.json",
        Path.home() / ".gemini" / "antigravity-cli" / "mcp_config.json",
        Path.home() / ".config" / "claude-code" / "mcp.json",
    ]
    for path in candidates:
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
                servers = data.get("mcpServers", {})
                if isinstance(servers, dict):
                    names.update(servers.keys())
            except Exception:
                pass
    return names


_DOCTOR_CACHE: tuple[float, dict[str, Any]] | None = None


def run_doctor(force_refresh: bool = False) -> dict[str, Any]:
    """Probe local Google CLIs, MCP bindings, and non-secret auth readiness (parallel + 60s cache)."""
    global _DOCTOR_CACHE
    if not force_refresh and _DOCTOR_CACHE is not None and (time.time() - _DOCTOR_CACHE[0]) < 60.0:
        return _DOCTOR_CACHE[1]

    cli_specs = [
        ("agy", "Antigravity CLI", ["agy", "--version"], "Installed via Antigravity CLI"),
        ("gcloud", "Google Cloud SDK", ["gcloud", "--version"], "Install Google Cloud CLI (https://cloud.google.com/sdk)"),
        ("colab", "Google Colab CLI", ["colab", "--help"], "uv tool install google-colab-cli"),
        ("gws", "Google Workspace CLI", ["gws", "--version"], "Install gws CLI for Gmail/Drive/Docs/Sheets/Calendar"),
        ("firebase", "Firebase CLI", ["firebase", "--version"], "npm i -g firebase-tools (or use npx -y firebase-tools)"),
        ("gemini", "Gemini CLI", ["gemini", "--version"], "npm i -g @google/gemini-cli (or use agy)"),
        ("adk", "Google ADK CLI", ["adk", "--version"], "pip install google-adk"),
        ("genkit", "Firebase Genkit CLI", ["genkit", "--version"], "npm i -g genkit-cli"),
        ("google-chrome", "Google Chrome", ["google-chrome", "--version"], "Install Google Chrome for DevTools/Lighthouse audits"),
    ]

    def _probe_cli(spec):
        cmd_name, label, ver_cmd, install_hint = spec
        path = shutil.which(cmd_name)
        installed = bool(path)
        version_line = ""
        if installed:
            rc, out = _run_quick(ver_cmd)
            first = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
            version_line = first[:90] if rc == 0 else "installed"
        return {
            "id": cmd_name,
            "label": label,
            "installed": installed,
            "version": version_line,
            "install_hint": "" if installed else install_hint,
        }

    def _probe_gcloud_auth() -> bool:
        if not shutil.which("gcloud"):
            return False
        rc, out = _run_quick(["gcloud", "auth", "list", "--format=value(account)"])
        return rc == 0 and bool(out.strip())

    with ThreadPoolExecutor(max_workers=6) as pool:
        auth_fut = pool.submit(_probe_gcloud_auth)
        cli_results = list(pool.map(_probe_cli, cli_specs))
        gcloud_authed = auth_fut.result()

    gws_authed = False
    if shutil.which("gws"):
        rc_gws, out_gws = _run_quick(["gws", "auth", "status"], timeout=3.0)
        if rc_gws == 0 and out_gws:
            try:
                gws_st = json.loads(out_gws)
                gws_authed = str(gws_st.get("auth_method", "none")).lower() not in ("", "none")
            except Exception:
                gws_authed = False
    forms_inbox_ok = False
    try:
        with urllib.request.urlopen("http://127.0.0.1:8197/health", timeout=1.5) as resp:
            forms_inbox_ok = resp.status == 200
    except Exception:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8197/api/sites", timeout=1.5) as resp:
                forms_inbox_ok = resp.status == 200
        except Exception:
            forms_inbox_ok = False
    colab_config = (Path.home() / ".config" / "colab-cli").exists() or bool(shutil.which("colab"))
    agy_ready = bool(shutil.which("agy"))

    mcp_names = _read_mcp_names()
    mcp_checks = [
        {
            "id": "colab-mcp",
            "configured": "colab-mcp" in mcp_names,
            "purpose": "Remote Google Colab GPU/TPU sessions",
            "setup_hint": "uvx git+https://github.com/googlecolab/colab-mcp",
        },
        {
            "id": "gcloud-mcp",
            "configured": "gcloud-mcp" in mcp_names,
            "purpose": "Google Cloud CLI operations via MCP",
            "setup_hint": "npx -y @google-cloud/gcloud-mcp",
        },
        {
            "id": "google-stack-hub",
            "configured": "google-stack-hub" in mcp_names,
            "purpose": "Daily/Weekly Google Cadence, OSS Scout, NotebookLM & Colab Hub",
            "setup_hint": "google-stack mcp",
        },
    ]

    gsc_adc = Path(
        os.environ.get(
            "GOOGLE_STACK_GSC_CONFIG",
            str(Path.home() / ".config" / "google-stack-hub" / "gsc-gcloud"),
        )
    ) / "application_default_credentials.json"
    gsc_ready = gsc_adc.exists()

    auth_checks = [
        {
            "id": "agy-auth",
            "label": "Antigravity Subscription Runtime",
            "ready": agy_ready,
            "fix": "Run `agy` to authenticate with Google AI subscription",
        },
        {
            "id": "gsc-auth",
            "label": "Google Search Console (`google-stack gsc`)",
            "ready": gsc_ready,
            "fix": "Run `google-stack gsc login --account your@gmail.com`",
        },
        {
            "id": "gws-auth",
            "label": "Google Workspace (`gws` / OAuth) Credentials",
            "ready": gws_authed,
            "fix": "Run `gws auth login` or configure Desktop OAuth credentials",
        },
        {
            "id": "colab-ready",
            "label": "Google Colab CLI / MCP",
            "ready": colab_config,
            "fix": "Run `colab login` or invoke `colab-mcp` browser connection",
        },
        {
            "id": "foundfast-leads",
            "label": "FoundFast Leads Bridge (netlify-forms-inbox :8197)",
            "ready": forms_inbox_ok,
            "fix": "Start `netlify-inbox serve --port 8197` to stream live foundfast.online leads",
        },
    ]

    installed_count = sum(1 for c in cli_results if c["installed"])
    auth_ready_count = sum(1 for a in auth_checks if a["ready"])
    mcp_ready_count = sum(1 for m in mcp_checks if m["configured"])

    res = {
        "summary": {
            "clis_installed": installed_count,
            "clis_total": len(cli_results),
            "auth_ready": auth_ready_count,
            "auth_total": len(auth_checks),
            "mcps_configured": mcp_ready_count,
            "mcps_total": len(mcp_checks),
        },
        "clis": cli_results,
        "auth": auth_checks,
        "mcps": mcp_checks,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    _DOCTOR_CACHE = (time.time(), res)
    return res


def scout_google_oss(store: StackStore | None = None, limit: int = 12, force_refresh: bool = False) -> dict[str, Any]:
    """Fetch real open good-first-issue / help-wanted issues across official Google AI repos."""
    cache_key = f"oss_scout_{limit}"
    if store and not force_refresh:
        cached = store.get_cache(cache_key, ttl_seconds=900)
        if cached is not None:
            return {**cached, "cached": True}

    issues: list[dict[str, Any]] = []
    errors: list[str] = []
    per_repo = max(2, (limit + len(OSS_SCOUT_REPOS) - 1) // len(OSS_SCOUT_REPOS))

    for repo in OSS_SCOUT_REPOS:
        data = None
        # Prefer GitHub public REST API (works without needing gh auth; uses gh if available for higher rate limit)
        if shutil.which("gh"):
            env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "GH_TOKEN")}
            try:
                r = subprocess.run(
                    [
                        "gh", "api",
                        f"repos/{repo}/issues?state=open&labels=good%20first%20issue&per_page={per_repo}",
                    ],
                    capture_output=True, text=True, timeout=8, env=env,
                )
                if r.returncode == 0 and r.stdout.strip().startswith("["):
                    data = json.loads(r.stdout)
                if not data:
                    r2 = subprocess.run(
                        [
                            "gh", "api",
                            f"repos/{repo}/issues?state=open&per_page={per_repo}",
                        ],
                        capture_output=True, text=True, timeout=8, env=env,
                    )
                    if r2.returncode == 0 and r2.stdout.strip().startswith("["):
                        data = json.loads(r2.stdout)
            except Exception as exc:
                errors.append(f"{repo}: {exc}")

        if data is None:
            url = f"https://api.github.com/repos/{repo}/issues?state=open&per_page={per_repo}"
            req = urllib.request.Request(url, headers={"User-Agent": "google-stack-hub/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            except Exception as exc:
                errors.append(f"{repo}: {exc}")
                data = []

        for item in data or []:
            if "pull_request" in item:
                continue
            labels = [lb.get("name", "") for lb in item.get("labels", []) if isinstance(lb, dict)]
            issues.append({
                "repo": repo,
                "number": item.get("number"),
                "title": item.get("title", ""),
                "url": item.get("html_url", ""),
                "labels": labels[:4],
                "comments": item.get("comments", 0),
                "updated_at": item.get("updated_at", ""),
            })

    issues = issues[:limit]
    result = {
        "repos_scanned": OSS_SCOUT_REPOS,
        "count": len(issues),
        "issues": issues,
        "errors": errors,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "cached": False,
    }
    if store and issues:
        store.set_cache(cache_key, result)
    return result


def _scrub_secrets(text: str) -> str:
    for rx in SECRET_PATTERNS:
        text = rx.sub("[REDACTED_SECRET]", text)
    return text


def pack_for_notebooklm(
    repo_path: str,
    out_path: str | None = None,
    max_kb: int = 400,
) -> dict[str, Any]:
    """Bundle a repository into a single clean, secret-scrubbed Markdown source file for NotebookLM."""
    root = Path(repo_path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Directory not found: {repo_path}")

    max_bytes = max(32, min(max_kb, 4000)) * 1024
    sections: list[str] = [
        f"# NotebookLM Source Bundle — {root.name}",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        "",
        "## Included Files",
    ]

    collected: list[tuple[str, str]] = []
    total_bytes = 0
    prioritized: list[Path] = []
    others: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for fn in sorted(filenames):
            if fn in SKIP_FILES or fn.startswith(".env"):
                continue
            fp = Path(dirpath) / fn
            if fp.suffix.lower() not in ALLOW_TEXT_EXTS:
                continue
            if fn.lower() in ("readme.md", "index.md", "architecture.md", "package.json", "pyproject.toml"):
                prioritized.append(fp)
            else:
                others.append(fp)

    for fp in prioritized + others:
        if total_bytes >= max_bytes:
            break
        try:
            raw = fp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        clean = _scrub_secrets(raw)
        rel = str(fp.relative_to(root))
        if len(clean) > 28000:
            clean = clean[:28000] + "\n... [truncated for NotebookLM source budget]\n"
        encoded_len = len(clean.encode("utf-8"))
        if total_bytes + encoded_len > max_bytes and collected:
            continue
        collected.append((rel, clean))
        total_bytes += encoded_len

    for rel, _ in collected:
        sections.append(f"- `{rel}`")
    sections.append("")

    for rel, clean in collected:
        ext = Path(rel).suffix.lstrip(".") or "txt"
        sections.append(f"## File: `{rel}`")
        sections.append(f"```{ext}")
        sections.append(clean.rstrip())
        sections.append("```")
        sections.append("")

    content = "\n".join(sections)
    DEFAULT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    target = Path(out_path).expanduser().resolve() if out_path else (DEFAULT_OUTPUT_DIR / f"{root.name}-notebooklm-bundle.md")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")

    return {
        "repo_name": root.name,
        "output_path": str(target),
        "files_packed": len(collected),
        "size_kb": round(len(content.encode("utf-8")) / 1024, 1),
        "next_step": "Upload this Markdown file to https://notebooklm.google.com/ to generate an Audio Overview or Architecture Q&A.",
    }


def generate_colab_notebook(preset_id: str, out_dir: str | None = None) -> dict[str, Any]:
    """Generate a valid .ipynb notebook for Google Colab GPU/TPU workflows."""
    if preset_id not in COLAB_TEMPLATES:
        raise ValueError(f"Unknown preset '{preset_id}'. Available: {', '.join(COLAB_TEMPLATES.keys())}")
    tpl = COLAB_TEMPLATES[preset_id]
    nb_cells = []
    for c in tpl["cells"]:
        cell: dict[str, Any] = {
            "cell_type": c["type"],
            "metadata": {},
            "source": [ln + "\n" for ln in c["source"].splitlines()],
        }
        if c["type"] == "code":
            cell["execution_count"] = None
            cell["outputs"] = []
        nb_cells.append(cell)

    notebook = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "colab": {"name": f"{preset_id}.ipynb", "provenance": []},
            "kernelspec": {"display_name": "Python 3", "name": "python3"},
            "language_info": {"name": "python"},
            "accelerator": "GPU",
        },
        "cells": nb_cells,
    }

    dest_dir = Path(out_dir).expanduser().resolve() if out_dir else DEFAULT_OUTPUT_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_file = dest_dir / f"{preset_id}.ipynb"
    out_file.write_text(json.dumps(notebook, indent=2), encoding="utf-8")

    return {
        "preset": preset_id,
        "title": tpl["title"],
        "runtime": tpl["runtime"],
        "output_path": str(out_file),
        "notebook_json": notebook,
        "run_hint": f"Open {out_file} in Google Colab or run via `colab` CLI / `colab-mcp`.",
    }


def build_daily_brief(store: StackStore, include_oss: bool = True) -> dict[str, Any]:
    """Build today's concrete Google Subscription execution brief."""
    doctor = run_doctor()
    cadence = store.get_cadence_snapshot()
    oss = scout_google_oss(store, limit=6) if include_oss else {"count": 0, "issues": []}

    today_actions = []
    for p in cadence["due_now"]:
        today_actions.append({
            "tool_id": p["id"],
            "name": p["name"],
            "cadence": p["cadence"],
            "runs_7d": f"{p['runs_7d']}/{p['target_per_week']}",
            "deliverable": p["deliverable"],
            "command": p["quick_command"],
        })

    return {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "utilization_score": cadence["utilization_score"],
        "streak_days": cadence["streak_days"],
        "doctor_summary": doctor["summary"],
        "auth_gaps": [a for a in doctor["auth"] if not a["ready"]],
        "priority_actions": today_actions,
        "oss_opportunities": oss.get("issues", [])[:4],
    }


def get_catalog() -> dict[str, Any]:
    return {
        "pillars": PILLARS,
        "google_ai_repos": GOOGLE_AI_REPOS,
        "colab_templates": {
            k: {"id": k, "title": v["title"], "runtime": v["runtime"], "description": v["description"]}
            for k, v in COLAB_TEMPLATES.items()
        },
    }
