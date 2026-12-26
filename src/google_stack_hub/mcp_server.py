"""JSON-RPC 2.0 Stdio MCP Server for Google Stack Hub."""

from __future__ import annotations

import json
import sys
from typing import Any

from . import __version__
from .engine import (
    StackStore,
    build_daily_brief,
    generate_colab_notebook,
    get_catalog,
    pack_for_notebooklm,
    run_doctor,
    scout_google_oss,
)

TOOLS = [
    {
        "name": "google_stack_doctor",
        "description": "Audit installed Google CLIs (agy, gcloud, colab, gws, firebase, adk, genkit), MCP servers, and auth readiness.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "google_stack_daily_brief",
        "description": "Generate today's prioritized Google subscription execution brief, utilization score, auth gaps, and due daily/weekly actions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "include_oss": {"type": "boolean", "description": "Include live Google AI OSS contribution issues (default true)."},
            },
        },
    },
    {
        "name": "google_stack_log_usage",
        "description": "Log a completed Google tool session into the local SQLite cadence tracker to update weekly utilization score and streaks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool_id": {"type": "string", "description": "Pillar ID (e.g. antigravity, nano-banana, workspace-gws, jules, colab-gpu, notebooklm, flow-veo-lyria, ai-studio, gcloud-cloudrun, firebase-ai, chrome-devtools, google-oss-pr)."},
                "note": {"type": "string", "description": "Concrete deliverable or outcome completed."},
                "artifact_ref": {"type": "string", "description": "Optional URL, PR link, or output path."},
            },
            "required": ["tool_id", "note"],
        },
    },
    {
        "name": "google_stack_oss_scout",
        "description": "Fetch live open issues from official Google AI repos (adk-python, gemini-cli, cookbook, genkit, adk-js) for weekly upstream contributions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Max issues to return (default 10)."},
                "force_refresh": {"type": "boolean", "description": "Bypass 15-minute cache."},
            },
        },
    },
    {
        "name": "google_stack_notebooklm_pack",
        "description": "Compile a local repository into a clean, secret-scrubbed Markdown bundle ready to upload into Google NotebookLM.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Path to the local repository directory."},
                "max_kb": {"type": "integer", "description": "Maximum bundle size in KB (default 400)."},
            },
            "required": ["repo_path"],
        },
    },
    {
        "name": "google_stack_colab_notebook",
        "description": "Generate a ready-to-run .ipynb notebook for Google Colab GPU/TPU sessions.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "preset": {
                    "type": "string",
                    "enum": ["embeddinggemma2-index", "gemma-eval", "vr-asset-pipeline", "audio-synth-batch"],
                    "description": "Colab notebook template ID.",
                },
            },
            "required": ["preset"],
        },
    },
    {
        "name": "google_stack_catalog",
        "description": "Return the full structured catalog of 12 Google subscription pillars, 31 official Google AI repos, and Colab templates.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


def _handle_tool_call(store: StackStore, name: str, args: dict[str, Any]) -> Any:
    if name == "google_stack_doctor":
        return run_doctor()
    if name == "google_stack_daily_brief":
        return build_daily_brief(store, include_oss=bool(args.get("include_oss", True)))
    if name == "google_stack_log_usage":
        return store.log_usage(
            tool_id=str(args["tool_id"]),
            note=str(args["note"]),
            artifact_ref=str(args.get("artifact_ref", "")),
        )
    if name == "google_stack_oss_scout":
        return scout_google_oss(
            store,
            limit=int(args.get("limit", 10)),
            force_refresh=bool(args.get("force_refresh", False)),
        )
    if name == "google_stack_notebooklm_pack":
        return pack_for_notebooklm(
            repo_path=str(args["repo_path"]),
            max_kb=int(args.get("max_kb", 400)),
        )
    if name == "google_stack_colab_notebook":
        res = generate_colab_notebook(preset_id=str(args["preset"]))
        return {k: v for k, v in res.items() if k != "notebook_json"}
    if name == "google_stack_catalog":
        return get_catalog()
    raise ValueError(f"Unknown MCP tool: {name}")


def run_mcp_stdio() -> None:
    store = StackStore()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req_id = None
        try:
            msg = json.loads(line)
            req_id = msg.get("id")
            method = msg.get("method", "")
            params = msg.get("params") or {}

            if method == "initialize":
                result = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "google-stack-hub", "version": __version__},
                }
            elif method in ("notifications/initialized", "initialized"):
                continue
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                tool_name = params.get("name", "")
                tool_args = params.get("arguments") or {}
                payload = _handle_tool_call(store, tool_name, tool_args)
                result = {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                    "isError": False,
                }
            else:
                if req_id is None:
                    continue
                sys.stdout.write(json.dumps({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }) + "\n")
                sys.stdout.flush()
                continue

            if req_id is not None:
                sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": req_id, "result": result}) + "\n")
                sys.stdout.flush()
        except Exception as exc:
            if req_id is not None:
                sys.stdout.write(json.dumps({
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32000, "message": str(exc)},
                }) + "\n")
                sys.stdout.flush()
