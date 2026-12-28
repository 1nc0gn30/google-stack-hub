"""Local HTTP server + REST API for Google Stack Hub."""

from __future__ import annotations

import json
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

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
from .gsc import (
    gsc_inspect_url,
    gsc_list_sitemaps,
    gsc_list_sites,
    gsc_search_analytics,
    gsc_site_audit,
    gsc_status,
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

PUBLIC_DIR = Path(__file__).resolve().parents[2] / "public"


def make_handler(store: StackStore):
    class HubHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def _send_json(self, payload: dict, status: int = 200) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0 or length > 2_000_000:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8", errors="ignore"))

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            if path == "/health":
                return self._send_json({"ok": True, "service": "google-stack-hub", "version": __version__})
            if path == "/api/doctor":
                refresh = qs.get("refresh", ["0"])[0] == "1"
                return self._send_json(run_doctor(force_refresh=refresh))
            if path == "/api/cadence":
                return self._send_json(store.get_cadence_snapshot())
            if path == "/api/brief":
                include_oss = qs.get("oss", ["1"])[0] != "0"
                return self._send_json(build_daily_brief(store, include_oss=include_oss))
            if path == "/api/oss-scout":
                limit = int(qs.get("limit", ["12"])[0])
                refresh = qs.get("refresh", ["0"])[0] == "1"
                return self._send_json(scout_google_oss(store, limit=limit, force_refresh=refresh))
            if path == "/api/catalog":
                return self._send_json(get_catalog())
            if path == "/api/gsc/status":
                return self._send_json(gsc_status())
            if path == "/api/gsc/sites":
                try:
                    return self._send_json({"ok": True, **gsc_list_sites()})
                except Exception as exc:
                    return self._send_json({"ok": False, "error": str(exc)}, status=400)
            if path == "/api/gsc/audit":
                site_url = qs.get("site", [""])[0]
                days = int(qs.get("days", ["28"])[0])
                try:
                    return self._send_json({"ok": True, **gsc_site_audit(site_url, days=days)})
                except Exception as exc:
                    return self._send_json({"ok": False, "error": str(exc)}, status=400)
            if path == "/api/foundfast/leads":
                all_sites = qs.get("all", ["0"])[0] == "1"
                limit = int(qs.get("limit", ["25"])[0])
                return self._send_json(fetch_foundfast_leads(include_all_sites=all_sites, limit=limit))
            if path == "/api/foundfast/competitors":
                target = qs.get("url", [""])[0]
                limit = int(qs.get("limit", ["5"])[0])
                return self._send_json(discover_competitors(target, max_results=limit))
            if path == "/api/foundfast/audits":
                domain = qs.get("domain", [""])[0]
                status_f = qs.get("status", [""])[0]
                limit = int(qs.get("limit", ["40"])[0])
                return self._send_json(AuditStore().list_audits(domain=domain, status=status_f, limit=limit))
            if path.startswith("/api/foundfast/audits/") and (path.endswith("/pdf") or path.endswith("/html") or path.endswith("/json")):
                parts = path.strip("/").split("/")
                try:
                    aid = int(parts[3])
                    kind = parts[4]
                except Exception:
                    return self._send_json({"error": "Invalid audit path"}, status=400)
                rec = AuditStore().get_audit(aid)
                if not rec:
                    return self._send_json({"error": "Audit not found"}, status=404)
                fp_str = rec.get(f"{kind}_path", "")
                fp_file = Path(fp_str) if fp_str else None
                if not fp_file or not fp_file.is_file():
                    return self._send_json({"error": f"{kind.upper()} file missing on disk"}, status=404)
                raw = fp_file.read_bytes()
                ctype = {"pdf": "application/pdf", "html": "text/html; charset=utf-8", "json": "application/json; charset=utf-8"}[kind]
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Content-Disposition", f'inline; filename="{fp_file.name}"')
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/pr/overview":
                pr_store = PRStore()
                ap_store = PRAutopilotStore()
                tb_boxes = [str(p) for p in find_thunderbird_inboxes()]
                return self._send_json({
                    "ok": True,
                    "platforms": PR_PLATFORMS,
                    "bios": BRAND_EXPERT_BIOS,
                    "mail": load_mail_config(mask_secret=True),
                    "thunderbird_inboxes": tb_boxes,
                    "mail_presets": MAIL_PROVIDER_PRESETS,
                    "queue": ap_store.list_queries(limit=40),
                    **pr_store.list_pitches(),
                })

            # Serve static files from public/
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            fp = (PUBLIC_DIR / rel).resolve()
            if not str(fp).startswith(str(PUBLIC_DIR.resolve())) or not fp.is_file():
                fp = PUBLIC_DIR / "index.html"
            if not fp.is_file():
                return self._send_json({"error": "Not found"}, status=404)

            ctype, _ = mimetypes.guess_type(str(fp))
            raw = fp.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8" if (ctype or "").startswith("text/") or ctype in ("application/javascript", "application/json", "application/xml") else (ctype or "application/octet-stream"))
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
                if path == "/api/log":
                    res = store.log_usage(
                        tool_id=str(body.get("tool_id", "")),
                        note=str(body.get("note", "")),
                        artifact_ref=str(body.get("artifact_ref", "")),
                    )
                    return self._send_json({"ok": True, "entry": res, "cadence": store.get_cadence_snapshot()})
                if path == "/api/notebooklm-pack":
                    res = pack_for_notebooklm(
                        repo_path=str(body.get("repo_path", ".")),
                        max_kb=int(body.get("max_kb", 400)),
                    )
                    return self._send_json({"ok": True, **res})
                if path == "/api/colab-template":
                    res = generate_colab_notebook(preset_id=str(body.get("preset", "embeddinggemma2-index")))
                    return self._send_json({"ok": True, **res})
                if path == "/api/gsc/inspect":
                    res = gsc_inspect_url(
                        site_url=str(body.get("site_url", "")),
                        inspection_url=str(body.get("inspection_url", "")),
                    )
                    return self._send_json({"ok": True, **res})
                if path == "/api/audit-pdf":
                    res = generate_client_audit_pdf(
                        url=str(body.get("url", "")),
                        gsc_site=str(body.get("gsc_site", "")),
                        out_dir=body.get("out_dir") or None,
                        days=int(body.get("days", 90)),
                        skip_lighthouse=bool(body.get("skip_lighthouse", False)),
                        brand=str(body.get("brand", "foundfast")),
                        competitor_url=str(body.get("competitor_url", "")),
                        compare_before=str(body.get("compare_before", "")),
                        client_email=str(body.get("client_email", "")),
                    )
                    return self._send_json(res, status=200 if res.get("ok") else 400)
                if path == "/api/foundfast/deliver":
                    res = deliver_audit_thunderbird(
                        int(body.get("audit_id", 0)),
                        to_email=str(body.get("to_email", "")),
                        recipient_name=str(body.get("recipient_name", "")),
                        custom_note=str(body.get("custom_note", "")),
                        dry_run=bool(body.get("dry_run", False)),
                    )
                    return self._send_json(res, status=200 if res.get("ok") else 400)
                if path == "/api/foundfast/onboarding":
                    res = generate_client_onboarding(
                        str(body.get("domain", "")),
                        client_name=str(body.get("client_name", "")),
                        tier=str(body.get("tier", "deep")),
                    )
                    return self._send_json(res)
                if path == "/api/foundfast/audit-status":
                    rec = AuditStore().update_audit(
                        int(body.get("audit_id", 0)),
                        status=body.get("status"),
                        client_email=body.get("client_email"),
                        notes=body.get("notes"),
                    )
                    return self._send_json({"ok": True, "audit": rec})
                if path == "/api/foundfast/sprint-kit":
                    res = generate_sprint_kit(
                        url=str(body.get("url", "")),
                        business_name=str(body.get("business_name", "Client Business")),
                        city=str(body.get("city", "United States")),
                        phone=str(body.get("phone", "")),
                        services=body.get("services") or [],
                    )
                    return self._send_json(res)
                if path == "/api/pr/draft":
                    res = draft_journalist_pitch(
                        query=str(body.get("query", "")),
                        brand=str(body.get("brand", "foundfast")),
                        platform=str(body.get("platform", "sos")),
                        journalist=str(body.get("journalist", "")),
                        outlet=str(body.get("outlet", "")),
                    )
                    return self._send_json({"ok": True, **res})
                if path == "/api/pr/pitches":
                    pr_store = PRStore()
                    res = pr_store.add_pitch(
                        platform=str(body.get("platform", "sos")),
                        brand=str(body.get("brand", "foundfast")),
                        topic=str(body.get("topic", "")),
                        target_url=str(body.get("target_url", "https://foundfast.online/")),
                        outlet=str(body.get("outlet", "")),
                        journalist=str(body.get("journalist", "")),
                        notes=str(body.get("notes", "")),
                    )
                    return self._send_json({"ok": True, "pitch": res, **pr_store.list_pitches()})
                if path == "/api/pr/mail-config":
                    cfg = save_mail_config(
                        email_addr=str(body.get("email", "")),
                        password=str(body.get("password", "")),
                        provider=str(body.get("provider", "gmail")),
                        from_name=str(body.get("from_name", "FoundFast Performance Team")),
                        reply_to=str(body.get("reply_to", "")),
                        imap_host=str(body.get("imap_host", "")),
                        imap_port=int(body.get("imap_port", 0) or 0),
                        smtp_host=str(body.get("smtp_host", "")),
                        smtp_port=int(body.get("smtp_port", 0) or 0),
                        daily_send_cap=int(body.get("daily_send_cap", 6) or 6),
                        min_score=int(body.get("min_score", 55) or 55),
                    )
                    return self._send_json({"ok": True, "mail": cfg})
                if path == "/api/pr/mail-test":
                    res = test_mail_connection()
                    return self._send_json(res, status=200 if res.get("ok") else 400)
                if path == "/api/pr/scan":
                    raw_text = str(body.get("raw_text", "") or "").strip()
                    min_score = int(body.get("min_score", 55) or 55)
                    notify_sig = bool(body.get("notify_signal", False))
                    source = str(body.get("source", "auto") or "auto").lower()
                    if raw_text:
                        res = scan_raw_digest(
                            raw_text=raw_text,
                            platform_hint=str(body.get("platform", "")),
                            min_score=min_score,
                            notify_signal=notify_sig,
                        )
                    elif source == "thunderbird" or (source == "auto" and not load_mail_config(mask_secret=True).get("configured") and find_thunderbird_inboxes()):
                        res = scan_thunderbird_digests(
                            min_score=min_score,
                            notify_signal=notify_sig,
                        )
                    else:
                        res = scan_imap_digests(
                            since_days=int(body.get("since_days", 2) or 2),
                            min_score=min_score,
                            notify_signal=notify_sig,
                        )
                    return self._send_json(res, status=200 if res.get("ok") else 400)
                if path == "/api/pr/compose":
                    res = compose_in_thunderbird(
                        query_id=int(body.get("query_id", 0)),
                        custom_subject=body.get("subject"),
                        custom_body=body.get("body"),
                    )
                    return self._send_json(res, status=200 if res.get("ok") else 400)
                if path == "/api/pr/send":
                    res = send_pr_pitch(
                        query_id=int(body.get("query_id", 0)),
                        dry_run=bool(body.get("dry_run", False)),
                        custom_subject=body.get("subject"),
                        custom_body=body.get("body"),
                    )
                    return self._send_json(res, status=200 if res.get("ok") else 400)
                if path == "/api/pr/dismiss":
                    ap_store = PRAutopilotStore()
                    rec = ap_store.mark_status(int(body.get("query_id", 0)), "dismissed")
                    return self._send_json({"ok": True, "query": rec})
                if path == "/api/pr/install-timer":
                    res = install_pr_timer(enable=bool(body.get("enable", True)))
                    return self._send_json(res)
                return self._send_json({"error": "Unknown API endpoint"}, status=404)
            except Exception as exc:
                return self._send_json({"ok": False, "error": str(exc)}, status=400)

    return HubHandler


def run_server(host: str = "127.0.0.1", port: int = 8194) -> None:
    store = StackStore()
    srv = ThreadingHTTPServer((host, port), make_handler(store))
    print(f"[google-stack-hub] Listening on http://{host}:{port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
