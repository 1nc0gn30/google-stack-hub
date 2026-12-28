"""Command-line interface for Google Stack Hub."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .client_audit import discover_competitors, generate_client_audit_pdf
from .foundfast_ops import (
    AuditStore,
    deliver_audit_thunderbird,
    fetch_foundfast_leads,
    generate_client_onboarding,
    generate_sprint_kit,
)
from .pr_desk import BRAND_EXPERT_BIOS, PR_PLATFORMS, PRStore, draft_journalist_pitch
from .pr_autopilot import (
    MAIL_PROVIDER_PRESETS,
    PRAutopilotStore,
    compose_in_thunderbird,
    find_thunderbird_inboxes,
    install_pr_timer,
    load_mail_config,
    save_mail_config,
    scan_imap_digests,
    scan_raw_digest,
    scan_thunderbird_digests,
    send_pr_pitch,
    test_mail_connection,
)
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
        help="Generate a branded 2-page client Deep Audit PDF (multi-page crawl + AI score + Lighthouse + GSC + Competitor + Before/After)",
    )
    p_pdf.add_argument("url", help="Target website URL (e.g. https://example.com)")
    p_pdf.add_argument("--gsc-site", default="", help="Verified Search Console property (auto-detected if omitted; pass 'none' to disable)")
    p_pdf.add_argument("--competitor", default="", help="Optional competitor URL for side-by-side Speed & AI Visibility benchmark")
    p_pdf.add_argument("--auto-competitor", action="store_true", help="Auto-discover top organic competitor and benchmark head-to-head")
    p_pdf.add_argument("--compare-before", default="", help="Optional prior FoundFast audit .json path to render Before -> After Sprint Proof")
    p_pdf.add_argument("--client-email", default="", help="Optional client email to save with the audit record")
    p_pdf.add_argument("--out-dir", default=None, help="Output directory for PDF/HTML/JSON (default ~/NullAITech/client-audits)")
    p_pdf.add_argument("--days", type=int, default=90, help="GSC lookback window in days (default 90)")
    p_pdf.add_argument("--brand", choices=["foundfast", "757tech"], default="foundfast", help="PDF report branding profile (default: foundfast)")
    p_pdf.add_argument("--offer-url", default="", help="Optional custom QR destination URL")
    p_pdf.add_argument("--skip-lighthouse", action="store_true", help="Skip Lighthouse for quick crawl-only preview")

    # FoundFast Audit History, Delivery & Client Onboarding
    p_auds = sub.add_parser("audits", help="List stored FoundFast client audits from SQLite history")
    p_auds.add_argument("--domain", default="", help="Filter by domain substring")
    p_auds.add_argument("--status", default="", help="Filter by status (audited | sent | booked_deep | sprint_in_progress | delivered)")
    p_auds.add_argument("--limit", type=int, default=30)

    p_deliv = sub.add_parser("deliver", help="Open a pre-filled Thunderbird delivery email with the client's Audit PDF attached")
    p_deliv.add_argument("audit_id", type=int, help="Audit ID from `google-stack audits`")
    p_deliv.add_argument("--to", default="", help="Recipient email address")
    p_deliv.add_argument("--name", default="", help="Client first name")
    p_deliv.add_argument("--note", default="", help="Optional custom note to insert")
    p_deliv.add_argument("--dry-run", action="store_true", help="Preview email text without opening Thunderbird")

    p_onb = sub.add_parser("onboarding", help="Generate zero-password GSC / DNS TXT client onboarding instructions")
    p_onb.add_argument("domain", help="Client domain (e.g. clientbusiness.com)")
    p_onb.add_argument("--name", default="", help="Client first name")
    p_onb.add_argument("--tier", choices=["deep", "sprint"], default="deep")

    p_comp = sub.add_parser("competitors", help="Auto-discover organic competitor domains for any website URL")
    p_comp.add_argument("url", help="Target website URL")
    p_comp.add_argument("--limit", type=int, default=5)

    # FoundFast Live Leads Bridge (netlify-forms-inbox :8197)
    p_leads = sub.add_parser("leads", help="Pull live FoundFast snapshot leads from netlify-forms-inbox (:8197)")
    p_leads.add_argument("--all", action="store_true", dest="all_sites", help="Show recent leads across all 51 Netlify sites")
    p_leads.add_argument("--limit", type=int, default=20)
    p_leads.add_argument("--run-next", action="store_true", help="Automatically run FoundFast audit-pdf on the newest lead URL")

    # Step 03 ($495) FoundFast Sprint Delivery Kit Generator
    p_kit = sub.add_parser("sprint-kit", help="Generate a complete Step 03 ($495) FoundFast Client Delivery Kit (JSON-LD, robots.txt, llms.txt, IndexNow)")
    p_kit.add_argument("url", help="Client website URL (e.g. https://clientdomain.com)")
    p_kit.add_argument("--biz", required=True, help="Client business name")
    p_kit.add_argument("--city", default="United States", help="Primary service area (e.g. Austin, TX)")
    p_kit.add_argument("--phone", default="", help="Client business phone")
    p_kit.add_argument("--service", action="append", default=[], help="Core service (repeatable)")
    p_kit.add_argument("--out-dir", default=None, help="Output base directory")

    # Digital PR & Backlink Desk (Source of Sources + HARO + Featured + Qwoted)
    p_pr = sub.add_parser("pr", help="Digital PR & Backlink Desk (Source of Sources, HARO, Featured, Qwoted)")
    pr_sub = p_pr.add_subparsers(dest="pr_cmd")
    pr_sub.add_parser("platforms", help="List active press & journalist-query platforms (SOS, HARO, Featured, Qwoted)")
    pr_sub.add_parser("bios", help="Show brand-pure spokesperson bios and verified proof stats")
    p_prd = pr_sub.add_parser("draft", help="Draft a quote-ready human journalist pitch backed by first-party data")
    p_prd.add_argument("--query", required=True, help="Journalist query text from SOS/HARO email")
    p_prd.add_argument("--brand", choices=sorted(BRAND_EXPERT_BIOS.keys()), default="foundfast")
    p_prd.add_argument("--platform", default="sos", help="sos | haro | featured | qwoted | b2bwriter")
    p_prd.add_argument("--journalist", default="", help="Journalist first name")
    p_prd.add_argument("--outlet", default="", help="Publication / outlet name")
    p_pra = pr_sub.add_parser("add", help="Log a sent press pitch into the SQLite backlink tracker")
    p_pra.add_argument("--platform", default="sos")
    p_pra.add_argument("--brand", default="foundfast")
    p_pra.add_argument("--topic", required=True)
    p_pra.add_argument("--target-url", required=True)
    p_pra.add_argument("--outlet", default="")
    p_pra.add_argument("--journalist", default="")
    p_pra.add_argument("--notes", default="")
    p_prl = pr_sub.add_parser("list", help="List tracked PR pitches and placement conversion rate")
    p_prl.add_argument("--status", default="")
    p_prl.add_argument("--brand", default="")
    p_pru = pr_sub.add_parser("update", help="Update pitch status (replied/published/backlink_live) and live URL")
    p_pru.add_argument("id", type=int)
    p_pru.add_argument("--status", choices=["pitched", "replied", "published", "backlink_live", "declined"])
    p_pru.add_argument("--published-url", default=None)
    p_pru.add_argument("--dr", type=int, default=None)
    p_pru.add_argument("--notes", default=None)

    p_prmc = pr_sub.add_parser("mail-config", help="Configure local IMAP/SMTP mailbox for SOS & HARO automation (stored chmod 600)")
    p_prmc.add_argument("--provider", choices=list(MAIL_PROVIDER_PRESETS.keys()) + ["custom"], default="gmail")
    p_prmc.add_argument("--email", required=True, help="Real sender/receiver email subscribed to SOS & HARO")
    p_prmc.add_argument("--password", required=True, help="Mailbox password or Gmail App Password")
    p_prmc.add_argument("--from-name", default="FoundFast Performance Team")
    p_prmc.add_argument("--reply-to", default="")
    p_prmc.add_argument("--imap-host", default="")
    p_prmc.add_argument("--imap-port", type=int, default=0)
    p_prmc.add_argument("--smtp-host", default="")
    p_prmc.add_argument("--smtp-port", type=int, default=0)
    p_prmc.add_argument("--daily-cap", type=int, default=6)
    p_prmc.add_argument("--min-score", type=int, default=55)

    pr_sub.add_parser("mail-test", help="Test configured IMAP & SMTP credentials")

    p_prsc = pr_sub.add_parser("scan", help="Scan SOS & HARO digests from Thunderbird, IMAP inbox, or local file, score relevance, and draft replies")
    p_prsc.add_argument("--auto", action="store_true", help="Auto-select IMAP if configured, otherwise scan local Thunderbird INBOX")
    p_prsc.add_argument("--thunderbird", action="store_true", help="Scan local Thunderbird synced IMAP INBOX mbox")
    p_prsc.add_argument("--imap", action="store_true", help="Scan configured IMAP inbox")
    p_prsc.add_argument("--file", default="", help="Scan a local .eml or .txt digest file instead")
    p_prsc.add_argument("--platform", default="", help="Optional hint: sos | haro | b2bwriter")
    p_prsc.add_argument("--since-days", type=int, default=2, help="IMAP lookback window in days (default 2)")
    p_prsc.add_argument("--min-score", type=int, default=55, help="Minimum relevance score 0-100 (default 55)")
    p_prsc.add_argument("--notify-signal", action="store_true", help="Push high-match alerts to Signal bridge (:8768)")

    p_prcmp = pr_sub.add_parser("compose", help="Open a pre-filled pitch draft in Neal's running Thunderbird compose window")
    p_prcmp.add_argument("id", type=int, help="Query ID from `google-stack pr queue`")
    p_prcmp.add_argument("--subject", default=None)
    p_prcmp.add_argument("--body", default=None)

    p_prq = pr_sub.add_parser("queue", help="List scored & drafted journalist queries awaiting review or already sent")
    p_prq.add_argument("--status", default="", help="draft_ready | sent | skipped | dismissed")
    p_prq.add_argument("--min-score", type=int, default=0)
    p_prq.add_argument("--limit", type=int, default=30)

    p_prsnd = pr_sub.add_parser("send", help="Send a reviewed journalist pitch via SMTP and log to backlink tracker")
    p_prsnd.add_argument("id", type=int, help="Query ID from `google-stack pr queue`")
    p_prsnd.add_argument("--dry-run", action="store_true", help="Preview exact RFC-2822 email without sending")
    p_prsnd.add_argument("--subject", default=None, help="Optional subject override")
    p_prsnd.add_argument("--body", default=None, help="Optional body override")

    p_prdis = pr_sub.add_parser("dismiss", help="Dismiss a queued journalist query so it won't be pitched")
    p_prdis.add_argument("id", type=int)

    p_prtm = pr_sub.add_parser("install-timer", help="Install 3x/day systemd user timer (6 AM, 1 PM, 6 PM) for SOS/HARO inbox scans")
    p_prtm.add_argument("--no-enable", action="store_true", help="Write unit files without enabling timer")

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
            competitor_url=args.competitor,
            auto_competitor=args.auto_competitor,
            compare_before=args.compare_before,
            client_email=args.client_email,
        )
        if args.as_json:
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1
        if res.get("ok"):
            sc = res.get("lighthouse_scores", {})
            ai = res.get("ai_readiness") or {}
            subp = res.get("subpages") or {}
            print(f"[OK] Audit #{res.get('audit_id')} -> {res['pdf_path']}")
            print(
                f"     Host: {res['host']} | Tier: {res.get('tier')} | GSC: {res.get('gsc_site') or 'none'}"
            )
            print(
                f"     Scores: Perf {sc.get('performance', 0)} / A11y {sc.get('accessibility', 0)} / "
                f"BP {sc.get('best_practices', 0)} / SEO {sc.get('seo', 0)} / AI {ai.get('score', 0)} ({ai.get('grade', '-')})"
            )
            print(
                f"     Crawl: {subp.get('pages_crawled', 1)} pages | {subp.get('broken_count', 0)} broken | "
                f"Roadmap: {res['roadmap_count']} | GSC Prompts: {res['gsc_prompts_found']}"
            )
            if res.get("competitor"):
                cp = res["competitor"]
                print(f"     Competitor: {cp['host']} (Perf {cp['scores'].get('performance', 0)} / AI {cp['ai_score']})")
            return 0
        print(f"[ERR] Audit PDF failed: {res.get('error', 'unknown error')}", file=sys.stderr)
        return 1

    if args.cmd == "audits":
        data = AuditStore().list_audits(domain=args.domain, status=args.status, limit=args.limit)
        if args.as_json:
            print(json.dumps(data, indent=2))
            return 0
        sm = data["summary"]
        print(f"FoundFast Audit History: {sm['total']} audits | Avg Perf {sm['avg_perf']} | Avg AI Readiness {sm['avg_ai_score']}")
        for a in data["audits"]:
            print(
                f"  #{a['id']:<3d} [{a['status']:<10s}] {a['domain']:<28s} "
                f"Perf {a['perf']:>3d} | SEO {a['seo']:>3d} | AI {a['ai_score']:>3d} | "
                f"Pages {a['pages_crawled']} | {a['created_at'][:10]}"
            )
        return 0

    if args.cmd == "deliver":
        res = deliver_audit_thunderbird(
            args.audit_id,
            to_email=args.to,
            recipient_name=args.name,
            custom_note=args.note,
            dry_run=args.dry_run,
        )
        if args.as_json:
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1
        if not res.get("ok"):
            print(f"[ERR] {res.get('error')}", file=sys.stderr)
            return 1
        if res.get("dry_run"):
            print(f"[DRY-RUN] To: {res['to'] or '(none)'}\nSubject: {res['subject']}\nAttachment: {res['attachment']}\n\n{res['body']}")
        else:
            print(f"[OK] {res['message']}")
        return 0

    if args.cmd == "onboarding":
        res = generate_client_onboarding(args.domain, client_name=args.name, tier=args.tier)
        if args.as_json:
            print(json.dumps(res, indent=2))
            return 0
        print(f"Subject: {res['subject']}\n\n{res['instructions']}")
        return 0

    if args.cmd == "competitors":
        res = discover_competitors(args.url, max_results=args.limit)
        if args.as_json:
            print(json.dumps(res, indent=2))
            return 0
        print(f"Organic Competitors for {res.get('target')} (query: \"{res.get('query')}\"):")
        for c in res.get("competitors", []):
            print(f"  - {c['host']:<28s} {c['url']} | {c['title']}")
        return 0

    if args.cmd == "leads":
        res = fetch_foundfast_leads(include_all_sites=args.all_sites, limit=args.limit)
        if args.run_next and res.get("ok") and res.get("leads"):
            first = next((l for l in res["leads"] if l.get("website_url")), None)
            if first:
                res["auto_audit"] = generate_client_audit_pdf(url=first["website_url"], brand="foundfast")
        if args.as_json:
            print(json.dumps(res, indent=2))
            return 0 if res.get("ok") else 1
        if not res.get("ok"):
            print(f"[ERR] {res.get('error')}", file=sys.stderr)
            return 1
        print(f"FoundFast Leads ({res['scope']}) — {res['count']} matching / {res['total_scanned']} recent submissions")
        for ld in res["leads"]:
            print(f"  - [{ld['created_at'][:16]}] {ld['site_name']} / {ld['form_name']} | URL: {ld['website_url'] or '(none)'} | Email: {ld['email']} | {ld['tier']}")
        if not res["leads"]:
            print("  (No FoundFast free-snapshot leads yet — form is live at https://foundfast.online/#request-audit)")
        if "auto_audit" in res:
            aa = res["auto_audit"]
            print(f"\n[AUTO-AUDIT] {'OK -> ' + aa['pdf_path'] if aa.get('ok') else 'ERR: ' + aa.get('error', '')}")
        return 0

    if args.cmd == "sprint-kit":
        res = generate_sprint_kit(
            url=args.url,
            business_name=args.biz,
            city=args.city,
            phone=args.phone,
            services=args.service,
            out_dir=args.out_dir,
        )
        if args.as_json:
            print(json.dumps(res, indent=2))
            return 0
        print(f"[OK] Built FoundFast Step 03 Sprint Delivery Kit -> {res['kit_dir']}")
        print(f"     IndexNow Key: {res['indexnow_key']}")
        print(f"     Files: {', '.join(res['files'])}")
        return 0

    if args.cmd == "pr":
        pcmd = getattr(args, "pr_cmd", None) or "platforms"
        pr_store = PRStore()
        if pcmd == "platforms":
            if args.as_json:
                print(json.dumps({"platforms": PR_PLATFORMS}, indent=2))
            else:
                print("Digital PR & High-Authority Backlink Platforms:")
                for p in PR_PLATFORMS:
                    print(f"  - {p['name']} ({p['url']}) — {p['cost']} | {p['cadence']}")
                    print(f"    Rule: {p['strict_rule']}")
            return 0
        if pcmd == "bios":
            if args.as_json:
                print(json.dumps({"bios": BRAND_EXPERT_BIOS}, indent=2))
            else:
                for bid, b in BRAND_EXPERT_BIOS.items():
                    print(f"\n[{bid}] {b['title']} — {b['url']}")
                    print(f"  Bio: {b['bio']}")
                    for st in b["proof_stats"]:
                        print(f"  * {st}")
            return 0
        if pcmd == "draft":
            draft = draft_journalist_pitch(
                query=args.query,
                brand=args.brand,
                platform=args.platform,
                journalist=args.journalist,
                outlet=args.outlet,
            )
            if args.as_json:
                print(json.dumps(draft, indent=2))
            else:
                print(f"Subject: {draft['subject']}\n")
                print(draft["pitch_text"])
                print(f"({draft['word_count']} words — ready to personalize 1 line & send)")
            return 0
        if pcmd == "add":
            rec = pr_store.add_pitch(
                platform=args.platform,
                brand=args.brand,
                topic=args.topic,
                target_url=args.target_url,
                outlet=args.outlet,
                journalist=args.journalist,
                notes=args.notes,
            )
            print(json.dumps(rec, indent=2) if args.as_json else f"[OK] Logged PR pitch #{rec['id']} ({rec['platform']} · {rec['brand']} -> {rec['target_url']})")
            return 0
        if pcmd == "list":
            data = pr_store.list_pitches(status=args.status, brand=args.brand)
            if args.as_json:
                print(json.dumps(data, indent=2))
            else:
                sm = data["summary"]
                print(f"PR & Backlink Tracker: {sm['total']} pitched | {sm['published']} published | {sm['backlinks_live']} live backlinks ({sm['placement_rate_pct']}% rate)")
                for r in data["pitches"]:
                    print(f"  #{r['id']} [{r['status']}] {r['platform']}/{r['brand']} — {r['outlet'] or 'outlet TBD'}: {r['topic']} -> {r['published_url'] or r['target_url']}")
            return 0
        if pcmd == "update":
            rec = pr_store.update_pitch(
                pitch_id=args.id,
                status=args.status,
                published_url=args.published_url,
                dr_estimate=args.dr,
                notes=args.notes,
            )
            print(json.dumps(rec, indent=2) if args.as_json else f"[OK] Updated pitch #{rec['id']} -> {rec['status']} ({rec['published_url'] or rec['target_url']})")
            return 0
        if pcmd == "mail-config":
            cfg = save_mail_config(
                email_addr=args.email,
                password=args.password,
                provider=args.provider,
                from_name=args.from_name,
                reply_to=args.reply_to,
                imap_host=args.imap_host,
                imap_port=args.imap_port,
                smtp_host=args.smtp_host,
                smtp_port=args.smtp_port,
                daily_send_cap=args.daily_cap,
                min_score=args.min_score,
            )
            print(json.dumps(cfg, indent=2) if args.as_json else f"[OK] Saved PR mailbox ({cfg['email']} via {cfg['provider']}) -> {cfg['path']} (chmod 600)")
            return 0
        if pcmd == "mail-test":
            res = test_mail_connection()
            if args.as_json:
                print(json.dumps(res, indent=2))
            elif res.get("ok"):
                print(f"[OK] PR Mailbox Connected ({res['email']}) | IMAP OK ({res['imap_messages']} inbox msgs) | SMTP OK")
            else:
                print(f"[ERR] PR Mailbox Test Failed: {res.get('error') or res.get('imap_error') or res.get('smtp_error')}", file=sys.stderr)
            return 0 if res.get("ok") else 1
        if pcmd == "scan":
            if args.file:
                from pathlib import Path as _Path
                raw_txt = _Path(args.file).expanduser().read_text(encoding="utf-8", errors="ignore")
                res = scan_raw_digest(
                    raw_txt,
                    platform_hint=args.platform,
                    min_score=args.min_score,
                    notify_signal=args.notify_signal,
                )
            elif args.thunderbird or (not args.imap and (args.auto or not load_mail_config(mask_secret=True).get("configured")) and find_thunderbird_inboxes()):
                res = scan_thunderbird_digests(
                    min_score=args.min_score,
                    notify_signal=args.notify_signal,
                )
            else:
                res = scan_imap_digests(
                    since_days=args.since_days,
                    min_score=args.min_score,
                    notify_signal=args.notify_signal,
                )
            if args.as_json:
                print(json.dumps(res, indent=2))
            elif not res.get("ok"):
                print(f"[ERR] {res.get('error')}", file=sys.stderr)
                return 1
            else:
                print(
                    f"[OK] PR Digest Scan: parsed={res['parsed']} | new_matches={res['matched_count']} | "
                    f"skipped_offtopic={res['skipped_count']} | dupes={res['duplicates']}"
                )
                for q in res.get("matched", []):
                    print(f"  #{q['id']} [{q['platform'].upper()} · {q['brand']} · {q['score']}/100] {q['outlet'] or 'Outlet TBD'} — {q['summary']}")
                    print(f"      To: {q['reply_email'] or '(check digest)'} | Deadline: {q['deadline'] or 'ASAP'}")
                    print(f"      Cmd: google-stack pr send {q['id']} --dry-run")
            return 0
        if pcmd == "queue":
            ap_store = PRAutopilotStore()
            data = ap_store.list_queries(status=args.status, min_score=args.min_score, limit=args.limit)
            if args.as_json:
                print(json.dumps(data, indent=2))
            else:
                sm = data["summary"]
                print(f"PR Query Queue: {sm['draft_ready']} ready | {sm['sent']} sent | {sm['skipped']} skipped ({sm['total']} total)")
                for q in data["queries"]:
                    print(f"  #{q['id']} [{q['status']} · {q['score']}/100 · {q['platform']}/{q['brand']}] {q['outlet'] or 'TBD'}: {q['summary']}")
                    if q["status"] == "draft_ready":
                        print(f"      To: {q['reply_email']} | Deadline: {q['deadline'] or 'ASAP'} | Keywords: {q['matched_keywords']}")
            return 0
        if pcmd == "send":
            res = send_pr_pitch(
                query_id=args.id,
                dry_run=args.dry_run,
                custom_subject=args.subject,
                custom_body=args.body,
            )
            if args.as_json:
                print(json.dumps(res, indent=2))
            elif not res.get("ok"):
                print(f"[ERR] {res.get('error')}", file=sys.stderr)
                return 1
            elif res.get("dry_run"):
                print(f"[DRY-RUN] Query #{res['query_id']} ({res['word_count']} words)")
                print(f"From:    {res['from']}")
                print(f"To:      {res['to']}")
                print(f"Subject: {res['subject']}\n")
                print(res["body"])
            else:
                print(f"[OK] Sent PR pitch for Query #{res['query_id']} -> {res['to']} (logged as Pitch #{res['pitch_id']})")
            return 0
        if pcmd == "compose":
            res = compose_in_thunderbird(
                query_id=args.id,
                custom_subject=args.subject,
                custom_body=args.body,
            )
            print(json.dumps(res, indent=2) if args.as_json else (f"[OK] Opened Thunderbird compose for Query #{res['query_id']} -> {res['to']}" if res.get("ok") else f"[ERR] {res.get('error')}"))
            return 0 if res.get("ok") else 1
        if pcmd == "dismiss":
            ap_store = PRAutopilotStore()
            rec = ap_store.mark_status(args.id, "dismissed")
            print(json.dumps(rec, indent=2) if args.as_json else f"[OK] Dismissed PR query #{rec['id']}")
            return 0
        if pcmd == "install-timer":
            res = install_pr_timer(enable=not args.no_enable)
            print(json.dumps(res, indent=2) if args.as_json else f"[OK] {res['message']} ({res['timer_path']})")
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
