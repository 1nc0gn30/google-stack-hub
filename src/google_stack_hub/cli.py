"""Command-line interface for Google Stack Hub."""

from __future__ import annotations

import argparse
import json
import sys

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
from .mcp_server import run_mcp_stdio
from .server import run_server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="google-stack",
        description="Google Stack Hub — Daily & Weekly Google AI Subscription Cockpit, CLI & MCP Server",
    )
    parser.add_argument("--version", action="version", version=f"google-stack {__version__}")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("doctor", help="Audit local Google CLIs, MCP servers, and auth readiness")

    p_brief = sub.add_parser("brief", help="Generate today's Google subscription execution brief")
    p_brief.add_argument("--no-oss", action="store_true", help="Skip live GitHub OSS issue lookup")

    p_log = sub.add_parser("log", help="Log a completed Google tool session")
    p_log.add_argument("tool_id", help="Pillar ID (e.g. antigravity, colab-gpu, workspace-gws, notebooklm, google-oss-pr)")
    p_log.add_argument("note", help="Concrete deliverable or work completed")
    p_log.add_argument("--ref", default="", help="Optional PR URL or output file path")

    p_oss = sub.add_parser("oss-scout", help="Scout live open issues across official Google AI OSS repos")
    p_oss.add_argument("--limit", type=int, default=10)
    p_oss.add_argument("--refresh", action="store_true")

    p_nb = sub.add_parser("notebooklm-pack", help="Pack a local repo into a clean Markdown bundle for NotebookLM")
    p_nb.add_argument("repo_path", nargs="?", default=".", help="Repository path to pack")
    p_nb.add_argument("--out", default=None, help="Output Markdown path")
    p_nb.add_argument("--max-kb", type=int, default=400, help="Bundle size cap in KB")

    p_colab = sub.add_parser("colab-template", help="Generate a ready-to-run .ipynb notebook for Google Colab GPU/TPU")
    p_colab.add_argument("preset", choices=["embeddinggemma2-index", "gemma-eval", "vr-asset-pipeline", "audio-synth-batch"])
    p_colab.add_argument("--out-dir", default=None, help="Directory to save .ipynb")

    sub.add_parser("catalog", help="Show all 12 Google pillars and 31 official Google AI repos")

    p_srv = sub.add_parser("serve", help="Run local Google Stack Hub web workstation")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8194)

    sub.add_parser("mcp", help="Run JSON-RPC 2.0 stdio MCP server")

    args = parser.parse_args(argv)
    store = StackStore()

    if args.cmd == "mcp":
        run_mcp_stdio()
        return 0

    if args.cmd == "serve":
        run_server(host=args.host, port=args.port)
        return 0

    if args.cmd == "doctor":
        data = run_doctor()
        if args.as_json:
            print(json.dumps(data, indent=2))
            return 0
        s = data["summary"]
        print(f"Google Stack Doctor — CLIs {s['clis_installed']}/{s['clis_total']} | Auth {s['auth_ready']}/{s['auth_total']} | MCPs {s['mcps_configured']}/{s['mcps_total']}")
        print("\nCLIs:")
        for c in data["clis"]:
            mark = "[OK]" if c["installed"] else "[--]"
            detail = c["version"] if c["installed"] else c["install_hint"]
            print(f"  {mark} {c['id']:14s} {detail}")
        print("\nAuth Readiness:")
        for a in data["auth"]:
            mark = "[OK]" if a["ready"] else "[!!]"
            print(f"  {mark} {a['label']}" + ("" if a["ready"] else f" -> {a['fix']}"))
        print("\nMCP Servers:")
        for m in data["mcps"]:
            mark = "[OK]" if m["configured"] else "[--]"
            print(f"  {mark} {m['id']:18s} {m['purpose']}")
        return 0

    if args.cmd in ("brief", None):
        include_oss = not getattr(args, "no_oss", False)
        data = build_daily_brief(store, include_oss=include_oss)
        if args.as_json:
            print(json.dumps(data, indent=2))
            return 0
        print(f"Google Stack Daily Brief ({data['date']})")
        print(f"Weekly Utilization: {data['utilization_score']}% | Streak: {data['streak_days']}d | CLIs: {data['doctor_summary']['clis_installed']}/{data['doctor_summary']['clis_total']} | Auth: {data['doctor_summary']['auth_ready']}/{data['doctor_summary']['auth_total']}")
        if data["auth_gaps"]:
            print("\nAuth Gaps:")
            for g in data["auth_gaps"]:
                print(f"  [!] {g['label']} -> {g['fix']}")
        print("\nPriority Actions Due:")
        for act in data["priority_actions"]:
            print(f"  - [{act['cadence']}] {act['name']} ({act['runs_7d']} this week)")
            print(f"    Goal: {act['deliverable']}")
            print(f"    Cmd : {act['command']}")
        if data["oss_opportunities"]:
            print("\nLive Google AI OSS Issues:")
            for iss in data["oss_opportunities"]:
                print(f"  - {iss['repo']}#{iss['number']}: {iss['title']}")
                print(f"    {iss['url']}")
        return 0

    if args.cmd == "log":
        entry = store.log_usage(args.tool_id, args.note, args.ref)
        snap = store.get_cadence_snapshot()
        out = {"logged": entry, "utilization_score": snap["utilization_score"], "streak_days": snap["streak_days"]}
        if args.as_json:
            print(json.dumps(out, indent=2))
        else:
            print(f"[OK] Logged {entry['tool_id']}: {entry['note']} | Weekly Utilization: {snap['utilization_score']}% (streak {snap['streak_days']}d)")
        return 0

    if args.cmd == "oss-scout":
        data = scout_google_oss(store, limit=args.limit, force_refresh=args.refresh)
        if args.as_json:
            print(json.dumps(data, indent=2))
            return 0
        print(f"Google AI OSS Scout ({data['count']} open issues):")
        for iss in data["issues"]:
            lbl = f" [{', '.join(iss['labels'])}]" if iss["labels"] else ""
            print(f"  - {iss['repo']}#{iss['number']}{lbl}: {iss['title']}")
            print(f"    {iss['url']}")
        return 0

    if args.cmd == "notebooklm-pack":
        res = pack_for_notebooklm(args.repo_path, out_path=args.out, max_kb=args.max_kb)
        if args.as_json:
            print(json.dumps(res, indent=2))
        else:
            print(f"[OK] Packed {res['files_packed']} files ({res['size_kb']} KB) -> {res['output_path']}")
            print(f"Next: {res['next_step']}")
        return 0

    if args.cmd == "colab-template":
        res = generate_colab_notebook(args.preset, out_dir=args.out_dir)
        out = {k: v for k, v in res.items() if k != "notebook_json"}
        if args.as_json:
            print(json.dumps(out, indent=2))
        else:
            print(f"[OK] Wrote {out['output_path']} ({out['title']} — {out['runtime']})")
            print(f"Next: {out['run_hint']}")
        return 0

    if args.cmd == "catalog":
        data = get_catalog()
        if args.as_json:
            print(json.dumps(data, indent=2))
            return 0
        print(f"Google Stack Catalog: {len(data['pillars'])} pillars | {len(data['google_ai_repos'])} official repos | {len(data['colab_templates'])} Colab templates")
        for p in data["pillars"]:
            print(f"  [{p['cadence']:11s}] {p['id']:16s} — {p['name']} ({p['target_per_week']}x/wk)")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
