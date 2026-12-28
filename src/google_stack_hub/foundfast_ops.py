"""FoundFast Client Operations: Live Leads Bridge, SQLite Audit History, Thunderbird Delivery, Onboarding & Sprint Kit Generator."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from .engine import DEFAULT_DB_PATH

DEFAULT_FORMS_INBOX_URL = os.environ.get("NETLIFY_FORMS_INBOX_URL", "http://127.0.0.1:8197")
DEFAULT_AUDIT_OUT_DIR = Path.home() / "NullAITech" / "client-audits"
DEFAULT_GSC_DELEGATE = os.environ.get("FOUNDFAST_GSC_DELEGATE", "br34kth3m4tr1xn30@gmail.com")


class AuditStore:
    """Persistent SQLite audit history & client delivery pipeline for FoundFast."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path or DEFAULT_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS foundfast_audits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    domain TEXT NOT NULL,
                    url TEXT NOT NULL,
                    tier TEXT NOT NULL DEFAULT 'snapshot',
                    brand TEXT NOT NULL DEFAULT 'foundfast',
                    perf INTEGER NOT NULL DEFAULT 0,
                    a11y INTEGER NOT NULL DEFAULT 0,
                    bp INTEGER NOT NULL DEFAULT 0,
                    seo INTEGER NOT NULL DEFAULT 0,
                    ai_score INTEGER NOT NULL DEFAULT 0,
                    lcp TEXT NOT NULL DEFAULT '',
                    tbt TEXT NOT NULL DEFAULT '',
                    cls TEXT NOT NULL DEFAULT '',
                    payload_kib INTEGER NOT NULL DEFAULT 0,
                    pages_crawled INTEGER NOT NULL DEFAULT 1,
                    broken_links INTEGER NOT NULL DEFAULT 0,
                    competitor_host TEXT NOT NULL DEFAULT '',
                    gsc_site TEXT NOT NULL DEFAULT '',
                    pdf_path TEXT NOT NULL DEFAULT '',
                    html_path TEXT NOT NULL DEFAULT '',
                    json_path TEXT NOT NULL DEFAULT '',
                    client_email TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'audited',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def record_audit(
        self,
        *,
        domain: str,
        url: str,
        tier: str = "snapshot",
        brand: str = "foundfast",
        perf: int = 0,
        a11y: int = 0,
        bp: int = 0,
        seo: int = 0,
        ai_score: int = 0,
        lcp: str = "",
        tbt: str = "",
        cls: str = "",
        payload_kib: int = 0,
        pages_crawled: int = 1,
        broken_links: int = 0,
        competitor_host: str = "",
        gsc_site: str = "",
        pdf_path: str = "",
        html_path: str = "",
        json_path: str = "",
        client_email: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO foundfast_audits (
                    domain, url, tier, brand, perf, a11y, bp, seo, ai_score,
                    lcp, tbt, cls, payload_kib, pages_crawled, broken_links,
                    competitor_host, gsc_site, pdf_path, html_path, json_path,
                    client_email, status, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'audited', ?, ?)
                """,
                (
                    domain.lower(),
                    url,
                    tier,
                    brand,
                    int(perf),
                    int(a11y),
                    int(bp),
                    int(seo),
                    int(ai_score),
                    str(lcp),
                    str(tbt),
                    str(cls),
                    int(payload_kib),
                    int(pages_crawled),
                    int(broken_links),
                    competitor_host.lower(),
                    gsc_site,
                    pdf_path,
                    html_path,
                    json_path,
                    client_email.strip(),
                    notes.strip(),
                    now,
                ),
            )
            aid = cur.lastrowid
            row = conn.execute("SELECT * FROM foundfast_audits WHERE id = ?", (aid,)).fetchone()
            conn.commit()
            return dict(row) if row else {"id": aid}

    def list_audits(
        self,
        *,
        domain: str = "",
        status: str = "",
        limit: int = 40,
    ) -> dict[str, Any]:
        clauses: list[str] = []
        params: list[Any] = []
        if domain.strip():
            clauses.append("domain LIKE ?")
            params.append(f"%{domain.strip().lower()}%")
        if status.strip():
            clauses.append("status = ?")
            params.append(status.strip().lower())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM foundfast_audits {where} ORDER BY id DESC LIMIT ?",
                (*params, max(1, min(int(limit), 200))),
            ).fetchall()
            all_rows = conn.execute("SELECT status, perf, ai_score FROM foundfast_audits").fetchall()
        audits = [dict(r) for r in rows]
        total = len(all_rows)
        avg_perf = round(sum(r["perf"] for r in all_rows) / total, 1) if total else 0
        avg_ai = round(sum(r["ai_score"] for r in all_rows) / total, 1) if total else 0
        by_status: dict[str, int] = {}
        for r in all_rows:
            st = r["status"]
            by_status[st] = by_status.get(st, 0) + 1
        return {
            "ok": True,
            "count": len(audits),
            "summary": {
                "total": total,
                "avg_perf": avg_perf,
                "avg_ai_score": avg_ai,
                "by_status": by_status,
            },
            "audits": audits,
        }

    def get_audit(self, audit_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM foundfast_audits WHERE id = ?", (int(audit_id),)).fetchone()
            return dict(row) if row else None

    def update_audit(
        self,
        audit_id: int,
        *,
        status: str | None = None,
        client_email: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        fields: list[str] = []
        params: list[Any] = []
        if status is not None:
            fields.append("status = ?")
            params.append(status.strip().lower())
        if client_email is not None:
            fields.append("client_email = ?")
            params.append(client_email.strip())
        if notes is not None:
            fields.append("notes = ?")
            params.append(notes.strip())
        if not fields:
            rec = self.get_audit(audit_id)
            return rec or {"id": audit_id}
        params.append(int(audit_id))
        with self._connect() as conn:
            conn.execute(f"UPDATE foundfast_audits SET {', '.join(fields)} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM foundfast_audits WHERE id = ?", (int(audit_id),)).fetchone()
            conn.commit()
            return dict(row) if row else {"id": audit_id}


def build_delivery_email(
    audit: dict[str, Any],
    *,
    recipient_name: str = "",
    custom_note: str = "",
) -> dict[str, str]:
    """Build a crisp, strictly FoundFast-branded delivery email with exact live scores & top blockers."""
    domain = audit.get("domain", "your website")
    pdf_path = audit.get("pdf_path", "")
    json_path = audit.get("json_path", "")

    top_findings: list[str] = []
    if json_path and Path(json_path).is_file():
        try:
            report = json.loads(Path(json_path).read_text(encoding="utf-8"))
            for item in (report.get("roadmap") or [])[:3]:
                top_findings.append(f"- [{item.get('priority', 'P1')}] {item.get('area', 'Fix')}: {item.get('action', '')}")
        except Exception:
            pass
    if not top_findings:
        top_findings = [
            f"- Mobile Lighthouse Performance: {audit.get('perf', 0)}/100 (LCP {audit.get('lcp') or 'measured'}, payload {audit.get('payload_kib', 0):,} KiB)",
            f"- AI Search & GEO Readiness: {audit.get('ai_score', 0)}/100 (AI crawler rules, /llms.txt & Schema.org @graph)",
        ]

    greeting = f"Hi {recipient_name.strip()}," if recipient_name.strip() else "Hi there,"
    subject = f"Your FoundFast Speed & AI Search Audit for {domain} (Perf {audit.get('perf', 0)} / AI {audit.get('ai_score', 0)})"
    extra = f"\n{custom_note.strip()}\n" if custom_note.strip() else ""
    body = (
        f"{greeting}\n\n"
        f"Attached is your 2-page FoundFast Speed, Search Console & AI Visibility Audit PDF for {domain}.\n\n"
        f"Live Scorecard Summary:\n"
        f"- Mobile Performance: {audit.get('perf', 0)}/100 (LCP: {audit.get('lcp') or '—'}, TBT: {audit.get('tbt') or '—'}, Payload: {audit.get('payload_kib', 0):,} KiB)\n"
        f"- Accessibility: {audit.get('a11y', 0)}/100 | Best Practices: {audit.get('bp', 0)}/100 | Technical SEO: {audit.get('seo', 0)}/100\n"
        f"- AI Search / GEO Readiness: {audit.get('ai_score', 0)}/100 ({audit.get('pages_crawled', 1)} pages crawled, {audit.get('broken_links', 0)} broken links)\n\n"
        f"Highest-Impact Fixes Flagged:\n"
        + "\n".join(top_findings)
        + f"\n{extra}\n"
        f"Next Options (Zero Monthly Retainers — 100% Yours to Keep):\n"
        f"1. Hand the attached 30-day roadmap straight to your developer.\n"
        f"2. Want deeper Search Console AI prompt mining + competitor gap analysis? Reply with read-only Search Console access for our $149 Deep Audit.\n"
        f"3. Want every P0/P1 fix engineered live (90-100 Mobile Lighthouse, Schema.org @graph, /llms.txt, IndexNow 4-engine fan-out, Before/After Proof PDF)? Book our $495 Implementation Sprint (100% of any $149 Audit fee credits directly toward the sprint).\n\n"
        f"Best,\n"
        f"FoundFast Engineering Team\n"
        f"https://foundfast.online | contact@foundfast.online | (948) 204-7987\n"
    )
    return {"subject": subject, "body": body, "attachment": pdf_path}


def deliver_audit_thunderbird(
    audit_id: int,
    *,
    to_email: str = "",
    recipient_name: str = "",
    custom_note: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Open a pre-filled FoundFast client delivery email in running Thunderbird with the PDF attached."""
    store = AuditStore()
    audit = store.get_audit(audit_id)
    if not audit:
        return {"ok": False, "error": f"Audit #{audit_id} not found in SQLite history."}

    dest = to_email.strip() or audit.get("client_email", "").strip()
    draft = build_delivery_email(audit, recipient_name=recipient_name, custom_note=custom_note)
    pdf_path = draft["attachment"]
    has_pdf = bool(pdf_path and Path(pdf_path).is_file())

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "audit_id": audit_id,
            "to": dest,
            "subject": draft["subject"],
            "body": draft["body"],
            "attachment": pdf_path if has_pdf else "",
        }

    tb_bin = shutil.which("thunderbird")
    if not tb_bin:
        return {"ok": False, "error": "thunderbird binary not found in PATH."}

    def _q(val: str) -> str:
        return val.replace("'", "’").replace("\r\n", "\n")

    parts = [
        f"to='{_q(dest)}'",
        f"subject='{_q(draft['subject'])}'",
        f"body='{_q(draft['body'])}'",
    ]
    if has_pdf:
        parts.append(f"attachment='{Path(pdf_path).resolve().as_uri()}'")

    compose_spec = ",".join(parts)
    env = os.environ.copy()
    env.setdefault("DISPLAY", ":0")
    try:
        subprocess.Popen(
            [tb_bin, "-compose", compose_spec],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
    except Exception as exc:
        return {"ok": False, "error": f"Failed to launch Thunderbird compose: {exc}"}

    store.update_audit(audit_id, status="sent", client_email=dest or None)
    return {
        "ok": True,
        "audit_id": audit_id,
        "to": dest,
        "subject": draft["subject"],
        "attachment": pdf_path if has_pdf else "",
        "status": "sent",
        "message": f"Opened Thunderbird compose window for {dest or '(enter recipient)'} with PDF attached.",
    }


def generate_client_onboarding(
    domain: str,
    *,
    client_name: str = "",
    tier: str = "deep",
    gsc_delegate_email: str = DEFAULT_GSC_DELEGATE,
) -> dict[str, Any]:
    """Generate zero-password client onboarding instructions (GSC viewer access or DNS TXT)."""
    clean_domain = re.sub(r"^https?://", "", domain.strip().lower()).split("/")[0]
    greeting = f"Hi {client_name.strip()}," if client_name.strip() else "Hi there,"
    is_sprint = tier.lower() in ("sprint", "step3", "495")
    perm_level = "Full user" if is_sprint else "Restricted (read-only)"
    purpose = (
        "implement your Speed & AI Visibility fixes, submit your refreshed XML sitemap, and verify Before/After Search Console indexing"
        if is_sprint
        else "mine your last 90-180 days of 8+ word AI/GEO buyer prompts, crawl errors, and striking-distance keyword gaps"
    )

    email_text = (
        f"{greeting}\n\n"
        f"We never ask for your domain registrar or hosting password. To {purpose} for {clean_domain}, choose whichever 2-minute option below is easiest:\n\n"
        f"OPTION A — Already Using Google Search Console (Fastest, 60 seconds)\n"
        f"1. Open https://search.google.com/search-console and select {clean_domain}.\n"
        f"2. Click Settings (bottom-left) -> Users and permissions -> Add user.\n"
        f"3. Enter email: {gsc_delegate_email}\n"
        f"4. Set Permission to: {perm_level} -> click Add.\n\n"
        f"OPTION B — Not Verified in Google Search Console Yet (1 DNS TXT Record)\n"
        f"1. Reply to this email letting us know your DNS host (GoDaddy, Cloudflare, Hostinger, Namecheap, or Squarespace).\n"
        f"2. We will send you one single TXT record (`google-site-verification=...`).\n"
        f"3. Paste it into your DNS zone (Host: `@`, Type: `TXT`) — zero downtime, zero effect on email or your live site.\n\n"
        f"Reply 'Done' once added and we will immediately run your deep Search Console & AI Visibility audit.\n\n"
        f"Best,\n"
        f"FoundFast Engineering Team\n"
        f"https://foundfast.online | contact@foundfast.online | (948) 204-7987\n"
    )
    return {
        "ok": True,
        "domain": clean_domain,
        "tier": "sprint" if is_sprint else "deep",
        "delegate_email": gsc_delegate_email,
        "permission_level": perm_level,
        "subject": f"2-Minute Read-Only Search Console Setup for {clean_domain} (Zero Passwords Needed)",
        "instructions": email_text,
    }


def fetch_foundfast_leads(
    inbox_url: str = DEFAULT_FORMS_INBOX_URL,
    include_all_sites: bool = False,
    limit: int = 25,
) -> dict[str, Any]:
    """Pull live form submissions from the local netlify-forms-inbox daemon (:8197)."""
    base = inbox_url.rstrip("/")
    url = f"{base}/api/submissions?limit={max(1, min(limit, 200))}"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        return {
            "ok": False,
            "inbox_url": base,
            "error": f"Could not reach netlify-forms-inbox at {base}: {exc}",
            "leads": [],
        }

    raw_subs = data.get("submissions", []) if isinstance(data, dict) else []
    leads: list[dict[str, Any]] = []
    for s in raw_subs:
        site_name = str(s.get("site_name", "") or "")
        form_name = str(s.get("form_name", "") or "")
        is_ff = "foundfast" in site_name.lower() or form_name.lower() == "free-snapshot"
        if not include_all_sites and not is_ff:
            continue
        payload = s.get("data") or {}
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except Exception:
                payload = {}
        website = (
            payload.get("website_url")
            or payload.get("website")
            or payload.get("url")
            or ""
        )
        leads.append(
            {
                "submission_id": s.get("submission_id", ""),
                "site_name": site_name,
                "form_name": form_name,
                "created_at": s.get("created_at", ""),
                "website_url": str(website).strip(),
                "email": str(s.get("sender_email") or payload.get("email") or "").strip(),
                "phone": str(s.get("sender_phone") or payload.get("phone") or "").strip(),
                "tier": str(payload.get("tier") or "Step 01 — Free Snapshot ($0)").strip(),
                "location": str(payload.get("location") or "").strip(),
                "goals": str(payload.get("goals") or s.get("summary") or "").strip(),
                "is_foundfast": is_ff,
            }
        )

    return {
        "ok": True,
        "inbox_url": base,
        "scope": "all-sites" if include_all_sites else "foundfast-only",
        "total_scanned": len(raw_subs),
        "count": len(leads),
        "leads": leads,
    }


def generate_sprint_kit(
    url: str,
    business_name: str,
    city: str = "United States",
    phone: str = "",
    services: list[str] | None = None,
    out_dir: str | None = None,
) -> dict[str, Any]:
    """Generate a complete Step 03 ($495) FoundFast Client Delivery Kit ready to drop into any site."""
    norm_url = url.strip()
    if not norm_url.startswith(("http://", "https://")):
        norm_url = "https://" + norm_url
    parsed = urllib.parse.urlparse(norm_url)
    host = parsed.netloc.lower()
    origin = f"{parsed.scheme}://{host}"
    slug = re.sub(r"[^a-z0-9.-]+", "-", host).strip("-") or "client"

    base_out = Path(out_dir).expanduser().resolve() if out_dir else DEFAULT_AUDIT_OUT_DIR
    kit_dir = base_out / f"{slug}-sprint-kit-{date.today().isoformat()}"
    kit_dir.mkdir(parents=True, exist_ok=True)

    svc_list = [s.strip() for s in (services or []) if s.strip()] or [
        "Core Service & Transparent Flat Estimates",
        "Fast Local Dispatch & Direct Support",
    ]
    indexnow_key = secrets.token_hex(16)

    # 1. Verified LocalBusiness + FAQPage JSON-LD @graph
    schema_obj = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "LocalBusiness",
                "name": business_name,
                "url": f"{origin}/",
                "telephone": phone or "UPDATE-PHONE-NUMBER",
                "areaServed": city,
                "knowsAbout": svc_list,
            },
            {
                "@type": "FAQPage",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": f"What services does {business_name} provide in {city}?",
                        "acceptedAnswer": {
                            "@type": "Answer",
                            "text": f"{business_name} provides {', '.join(svc_list)} across {city} with clear written scope and upfront pricing.",
                        },
                    },
                    {
                        "@type": "Question",
                        "name": f"How fast can I schedule service or get an estimate from {business_name}?",
                        "acceptedAnswer": {
                            "@type": "Answer",
                            "text": f"Request an appointment directly at {origin}/" + (f" or call/text {phone}." if phone else "."),
                        },
                    },
                ],
            },
        ],
    }
    schema_html = (
        "<!-- Paste inside <head> on homepage and core service pages -->\n"
        '<script type="application/ld+json">\n'
        + json.dumps(schema_obj, indent=2)
        + "\n</script>\n"
    )
    (kit_dir / "schema-graph.jsonld.html").write_text(schema_html, encoding="utf-8")

    # 2. Production AI-Crawler-Friendly robots.txt
    robots_txt = "\n".join(
        [
            "# FoundFast Production Crawler Configuration",
            "User-agent: *",
            "Allow: /",
            "",
            "User-agent: Googlebot",
            "Allow: /",
            "",
            "User-agent: Google-Extended",
            "Allow: /",
            "",
            "User-agent: GPTBot",
            "Allow: /",
            "",
            "User-agent: OAI-SearchBot",
            "Allow: /",
            "",
            "User-agent: ClaudeBot",
            "Allow: /",
            "",
            "User-agent: PerplexityBot",
            "Allow: /",
            "",
            "User-agent: Bingbot",
            "Allow: /",
            "",
            "User-agent: Applebot",
            "Allow: /",
            "",
            f"Sitemap: {origin}/sitemap.xml",
            "",
        ]
    )
    (kit_dir / "robots.txt").write_text(robots_txt, encoding="utf-8")

    # 3. AI Answer Engine Knowledge Manifest (llms.txt)
    svc_md = "\n".join(f"- {s}" for s in svc_list)
    llms_txt = (
        f"# {business_name}\n\n"
        f"> Serving {city} — official website and verified service information.\n\n"
        f"## Core Services\n{svc_md}\n\n"
        f"## Primary Links\n"
        f"- [Homepage]({origin}/)\n"
        f"- [XML Sitemap]({origin}/sitemap.xml)\n"
        f"- [Crawler Policy]({origin}/robots.txt)\n\n"
        f"## Contact\n"
        f"- Website: {origin}/\n"
        + (f"- Phone: {phone}\n" if phone else "")
        + f"- Service Area: {city}\n"
    )
    (kit_dir / "llms.txt").write_text(llms_txt, encoding="utf-8")

    # 4. IndexNow Key File + 4-Engine Push Script
    key_file = kit_dir / f"{indexnow_key}.txt"
    key_file.write_text(indexnow_key + "\n", encoding="utf-8")

    push_script = f"""#!/usr/bin/env bash
set -euo pipefail
# FoundFast Multi-Engine IndexNow Fan-Out (Bing, ChatGPT Search, Perplexity, DuckDuckGo, Yahoo, Yandex, Seznam)
HOST="{host}"
KEY="{indexnow_key}"
KEY_LOC="{origin}/{indexnow_key}.txt"

python3 - <<'PY'
import json, re, urllib.request, urllib.parse
host = "{host}"
key = "{indexnow_key}"
origin = "{origin}"
urls = [f"{{origin}}/"]
try:
    req = urllib.request.Request(f"{{origin}}/sitemap.xml", headers={{"User-Agent": "FoundFastIndexNow/1.0"}})
    body = urllib.request.urlopen(req, timeout=8).read().decode("utf-8", errors="ignore")
    found = [u for u in dict.fromkeys(re.findall(r"<loc>\\s*([^<\\s]+)\\s*</loc>", body)) if urllib.parse.urlparse(u).netloc.lower() == host]
    if found:
        urls = found[:500]
except Exception as e:
    print("Sitemap fallback to homepage:", e)

payload = json.dumps({{"host": host, "key": key, "keyLocation": f"{{origin}}/{{key}}.txt", "urlList": urls}}).encode("utf-8")
for name, ep in [
    ("indexnow.org", "https://api.indexnow.org/indexnow"),
    ("bing.com", "https://www.bing.com/indexnow"),
    ("yandex.com", "https://yandex.com/indexnow"),
    ("seznam.cz", "https://search.seznam.cz/indexnow"),
]:
    try:
        r = urllib.request.urlopen(urllib.request.Request(ep, data=payload, headers={{"Content-Type": "application/json; charset=utf-8"}}, method="POST"), timeout=8)
        print(f"[OK] {{name}} -> HTTP {{r.status}} ({{len(urls)}} URLs)")
    except Exception as exc:
        print(f"[WARN] {{name}} -> {{exc}}")
PY
"""
    push_path = kit_dir / "push_indexnow.sh"
    push_path.write_text(push_script, encoding="utf-8")
    os.chmod(push_path, 0o755)

    # 5. Client Handoff Checklist (Strictly FoundFast Branded)
    handoff = (
        f"# FoundFast Implementation Sprint Delivery — {business_name}\n\n"
        f"- **Domain**: `{origin}/`\n"
        f"- **Service Area**: {city}\n"
        f"- **Date**: {date.today().isoformat()}\n"
        f"- **Ownership**: 100% client-owned code, structured data, and indexing keys. Zero monthly retainers.\n\n"
        f"## Included Artifacts\n"
        f"1. `schema-graph.jsonld.html` — Verified `LocalBusiness` + `FAQPage` JSON-LD `@graph`.\n"
        f"2. `robots.txt` — Explicitly allows Googlebot, Google-Extended, GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot, Bingbot, and Applebot.\n"
        f"3. `llms.txt` — Direct AI answer-engine summary file (`<link rel=\"alternate\" type=\"text/plain\" href=\"/llms.txt\">`).\n"
        f"4. `{indexnow_key}.txt` — Publish at `{origin}/{indexnow_key}.txt` to verify IndexNow.\n"
        f"5. `push_indexnow.sh` — Run after deployment to push all sitemap URLs across Bing, ChatGPT Search, DuckDuckGo, Yahoo, Perplexity, Yandex, and Seznam.\n\n"
        f"## Verification Steps\n"
        f"- Confirm `200 OK` on `/robots.txt`, `/sitemap.xml`, `/llms.txt`, and `/{indexnow_key}.txt`.\n"
        f"- Run `foundfast audit {origin}/ --compare-before <before.json>` to generate the Before/After Proof PDF.\n"
        f"- Submit `{origin}/sitemap.xml` in Google Search Console and import property into Bing Webmaster Tools.\n\n"
        f"---\nFoundFast · https://foundfast.online · contact@foundfast.online · (948) 204-7987\n"
    )
    (kit_dir / "DELIVERY_HANDOFF.md").write_text(handoff, encoding="utf-8")

    return {
        "ok": True,
        "host": host,
        "business_name": business_name,
        "kit_dir": str(kit_dir),
        "indexnow_key": indexnow_key,
        "files": sorted(p.name for p in kit_dir.iterdir()),
    }
