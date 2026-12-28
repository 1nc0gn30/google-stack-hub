"""FoundFast Client Operations: Live Leads Bridge + Step 03 Sprint Delivery Kit Generator."""

from __future__ import annotations

import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

DEFAULT_FORMS_INBOX_URL = os.environ.get("NETLIFY_FORMS_INBOX_URL", "http://127.0.0.1:8197")
DEFAULT_AUDIT_OUT_DIR = Path.home() / "NullAITech" / "client-audits"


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
        f"- Run `google-stack audit-pdf {origin}/ --tier deep` to generate the Before/After Lighthouse Proof PDF.\n"
        f"- Submit `{origin}/sitemap.xml` in Google Search Console and import property into Bing Webmaster Tools.\n\n"
        f"---\nFoundFast · https://foundfast.online · (948) 204-7987\n"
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
