"""Command-line interface for Google Stack Hub."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .client_audit import generate_client_audit_pdf
from .engine import (
    StackStore,
    build_daily_brief,
    generate_colab_notebook,
    get_catalog,
    pack_for_notebooklm,
    run_doctor,
    scout_google_oss,
)
from .gsc import (
    gsc_inspect_url,
    gsc_list_sitemaps,
    gsc_long_tail_queries,
    gsc_list_sites,
    gsc_login,
    gsc_search_analytics,
    gsc_site_audit,
    gsc_status,
    gsc_submit_sitemap,
    gsc_weekly_digest,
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

    p_gsc = sub.add_parser("gsc", help="Google Search Console CLI (sites, queries, pages, sitemaps, inspect, audit)")
    gsc_sub = p_gsc.add_subparsers(dest="gsc_cmd")
    gsc_sub.add_parser("status", help="Check Search Console auth status and quota project")
    p_gsc_login = gsc_sub.add_parser("login", help="Authenticate Google Search Console via official OAuth flow")
    p_gsc_login.add_argument("--account", default="", help="Google account email hint")
    p_gsc_login.add_argument("--project", default="", help="Optional GCP project ID for free Search Console API")
    p_gsc_login.add_argument("--no-browser", action="store_true", help="Print OAuth URL instead of launching browser")
    gsc_sub.add_parser("sites", help="List verified Search Console properties")
    p_gsc_q = gsc_sub.add_parser("queries", help="Top search queries + striking-distance SEO wins")
    p_gsc_q.add_argument("site_url", help="Verified property URL (e.g. sc-domain:nullai.tech or https://nullai.tech/)")
    p_gsc_q.add_argument("--days", type=int, default=28)
    p_gsc_q.add_argument("--limit", type=int, default=25)
    p_gsc_p = gsc_sub.add_parser("pages", help="Top landing pages by clicks & impressions")
    p_gsc_p.add_argument("site_url")
    p_gsc_p.add_argument("--days", type=int, default=28)
    p_gsc_p.add_argument("--limit", type=int, default=25)
    p_gsc_sm = gsc_sub.add_parser("sitemaps", help="List submitted sitemaps and errors")
    p_gsc_sm.add_argument("site_url")
    p_gsc_sub = gsc_sub.add_parser("submit-sitemap", help="Submit a sitemap URL to Search Console")
    p_gsc_sub.add_argument("site_url")
    p_gsc_sub.add_argument("sitemap_url")
    p_gsc_ins = gsc_sub.add_parser("inspect", help="Inspect Googlebot index status for a page URL")
    p_gsc_ins.add_argument("site_url")
    p_gsc_ins.add_argument("page_url")
    p_gsc_aud = gsc_sub.add_parser("audit", help="Full prioritized SEO enhancement audit for a property")
    p_gsc_aud.add_argument("site_url")
    p_gsc_aud.add_argument("--days", type=int, default=28)
    p_gsc_lt = gsc_sub.add_parser(
        "longtail",
        help="Long prompt-style questions (GEO/AEO answer gaps) via custom-regex query filter",
    )
    p_gsc_lt.add_argument("site_url", help="Verified property URL (e.g. sc-domain:nullai.tech)")
    p_gsc_lt.add_argument("--days", type=int, default=28)
    p_gsc_lt.add_argument("--min-words", type=int, default=8, help="Minimum words in the query (default 8, = GSC regex ^(\\S+\\s+){7,}\\S+$)")
    p_gsc_lt.add_argument("--min-impressions", type=int, default=1)
    p_gsc_lt.add_argument("--max-ctr", type=float, default=1.0, help="Only keep queries at or below this CTR %% (default 1.0); use -1 for no cap")
    p_gsc_lt.add_argument("--rows", type=int, default=250, help="Max query+page rows to fetch (default 250)")
    p_gsc_lt.add_argument("--regex", default="", help="Override the query regex sent to the API")
    p_gsc_lt.add_argument("--max-position", type=float, default=-1.0, help="Drop queries worse than this avg position (use 15 to isolate true answer gaps)")
    p_gsc_wd = gsc_sub.add_parser(
        "weekly-digest",
        help="Weekly Search Console clicks/impressions delta, branded-query lift, GEO prompts, and sitemap alerts",
    )
    p_gsc_wd.add_argument("--days", type=int, default=7, help="Window length in days for current vs previous comparison (default 7)")
    p_gsc_wd.add_argument("--send-signal", action="store_true", help="POST concise digest to local Signal HTTP bridge (127.0.0.1:8768/api/signal/send)")
    p_gsc_wd.add_argument("--json", action="store_true", dest="wd_json", help="Emit JSON output")

    p_pdf = sub.add_parser(
        "audit-pdf",
        help="Generate a branded 2-page client Deep Audit PDF (live crawl + Mobile Lighthouse + optional GSC GEO regex)",
    )
    p_pdf.add_argument("url", help="Target website URL (e.g. https://example.com)")
    p_pdf.add_argument("--gsc-site", default="", help="Optional verified Search Console property (e.g. sc-domain:757tech.pro)")
    p_pdf.add_argument("--out-dir", default=None, help="Output directory for PDF/HTML/JSON (default ~/NullAITech/client-audits)")
    p_pdf.add_argument("--days", type=int, default=90, help="GSC lookback window in days (default 90)")
    p_pdf.add_argument("--brand", choices=["foundfast", "757tech"], default="foundfast", help="PDF report branding profile (default: foundfast)")
    p_pdf.add_argument("--offer-url", default="", help="Optional custom QR destination URL")
    p_pdf.add_argument("--skip-lighthouse", action="store_true", help="Skip Lighthouse for quick crawl-only preview")

    args = parser.parse_args(argv)
    store = StackStore()

    if args.cmd == "mcp":
        run_mcp_stdio()
        return 0

    if args.cmd == "gsc":
        gcmd = getattr(args, "gsc_cmd", None) or "status"
        if gcmd == "status":
            data = gsc_status()
        elif gcmd == "login":
            data = gsc_login(account=args.account, project_id=args.project, no_browser=args.no_browser)
        elif gcmd == "sites":
            data = gsc_list_sites()
        elif gcmd == "queries":
            data = gsc_search_analytics(args.site_url, days=args.days, dimension="query", row_limit=args.limit)
        elif gcmd == "pages":
            data = gsc_search_analytics(args.site_url, days=args.days, dimension="page", row_limit=args.limit)
        elif gcmd == "sitemaps":
            data = gsc_list_sitemaps(args.site_url)
        elif gcmd == "submit-sitemap":
            data = gsc_submit_sitemap(args.site_url, args.sitemap_url)
        elif gcmd == "inspect":
            data = gsc_inspect_url(args.site_url, args.page_url)
        elif gcmd == "audit":
            data = gsc_site_audit(args.site_url, days=args.days)
        elif gcmd == "longtail":
            data = gsc_long_tail_queries(
                args.site_url,
                days=args.days,
                min_words=args.min_words,
                min_impressions=args.min_impressions,
                max_ctr_pct=None if args.max_ctr < 0 else args.max_ctr,
                row_count=args.rows,
                query_regex=args.regex,
                max_position=None if args.max_position < 0 else args.max_position,
            )
        elif gcmd == "weekly-digest":
            data = gsc_weekly_digest(days=args.days, send_signal=args.send_signal)
            if args.as_json or getattr(args, "wd_json", False):
                out = {k: v for k, v in data.items() if k != "markdown"}
                print(json.dumps(out, indent=2))
            else:
                print(data["markdown"])
                if "signal_delivery" in data:
                    sd = data["signal_delivery"]
                    status = "DELIVERED" if sd.get("ok") else f"FAILED ({sd.get('error', sd.get('http_status'))})"
                    print(f"\nSignal bridge ({sd.get('url')}): {status}")
            return 0
        else:
            p_gsc.print_help()
            return 0
        print(json.dumps(data, indent=2))
        return 0

    if args.cmd == "audit-pdf":
        res = generate_client_audit_pdf(
            url=args.url,
            gsc_site=args.gsc_site,
            out_dir=args.out_dir,
            days=args.days,
            skip_lighthouse=args.skip_lighthouse,
            brand=args.brand,
            offer_url=args.offer_url,
        )
        if args.as_json:
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1
        if res.get("ok"):
            sc = res.get("lighthouse_scores", {})
            print(f"[OK] Generated 2-page Client Deep Audit PDF -> {res['pdf_path']}")
            print(f"     Host: {res['host']} | Lighthouse: Perf {sc.get('performance', 0)} / A11y {sc.get('accessibility', 0)} / BP {sc.get('best_practices', 0)} / SEO {sc.get('seo', 0)}")
            print(f"     Roadmap Actions: {res['roadmap_count']} | GSC GEO Prompts: {res['gsc_prompts_found']}")
            return 0
        print(f"[ERR] Audit PDF failed: {res.get('error', 'unknown error')}", file=sys.stderr)
        return 1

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
