"""60-Second Automated Client Website Audit & Branded PDF Generator.

Combines:
- Live HTML / Technical SEO / Schema.org / robots.txt / sitemap.xml crawl
- Real headless Mobile Google Lighthouse audit (Performance, A11y, BP, SEO, CWV)
- Optional live Google Search Console GEO Regex (^(\\S+\\s+){7,}\\S+$) prompt mining
- Print-ready 2-page US Letter PDF rendered via headless Google Chrome
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Any

from .gsc import gsc_list_sitemaps, gsc_long_tail_queries

DEFAULT_AUDIT_OUT_DIR = Path.home() / "NullAITech" / "client-audits"
USER_AGENT = "GoogleStackHub-AuditBot/1.0 (+https://757tech.pro)"

BRAND_PROFILES: dict[str, dict[str, str]] = {
    "757tech": {
        "id": "757tech",
        "mark": "757",
        "name": "Neal Frazier Tech / 757 Tech Pro",
        "subtitle": "Google & AI Search Deep Audit Report",
        "offer_url": "https://www.nealfrazier.tech/offerings",
        "contact_line": "CALL / TEXT: (948) 204-7987 &nbsp;&bull;&nbsp; 757tech.pro &nbsp;&bull;&nbsp; nealfrazier.tech/offerings",
        "foot_left": "NEAL FRAZIER TECH &bull; 757 TECH PRO &bull; VIRGINIA BEACH, VA",
        "foot_left_p2": "DIRECT ENGINEERING BY NEAL FRAZIER &bull; ZERO AGENCY LOCK-IN",
    },
    "foundfast": {
        "id": "foundfast",
        "mark": "FF",
        "name": "FoundFast",
        "subtitle": "Website Speed, Search Console & AI Visibility Audit",
        "offer_url": "https://foundfast.online",
        "contact_line": "contact@foundfast.online &nbsp;&bull;&nbsp; (948) 204-7987 &nbsp;&bull;&nbsp; foundfast.online &nbsp;&bull;&nbsp; @foundfastonline",
        "foot_left": "FOUNDFAST &bull; LOAD IN MILLISECONDS. GET CITED BY EVERY AI. &bull; NATIONWIDE US",
        "foot_left_p2": "FOUNDFAST ENGINEERING &bull; ZERO MONTHLY RETAINERS &bull; 100% CODE OWNERSHIP",
    },
}


def _normalize_url(raw: str) -> str:
    raw = raw.strip()
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    return raw


def _fetch_text(url: str, timeout: int = 15) -> tuple[int, str, dict[str, str], str]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = int(resp.status)
            final_url = resp.geturl()
            headers = {k.lower(): v for k, v in resp.headers.items()}
            body = resp.read().decode("utf-8", errors="replace")
            return status, final_url, headers, body
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        return int(exc.code), url, {k.lower(): v for k, v in (exc.headers or {}).items()}, body
    except Exception as exc:
        return 0, url, {}, str(exc)


def _extract_attr(tag: str, attr: str) -> str:
    m = re.search(rf'\b{attr}\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', tag, re.IGNORECASE)
    if not m:
        return ""
    return html.unescape((m.group(1) or m.group(2) or m.group(3) or "").strip())


def crawl_site_signals(url: str) -> dict[str, Any]:
    """Crawl target URL, robots.txt, and sitemap.xml for real SEO/AEO signals."""
    norm_url = _normalize_url(url)
    parsed = urllib.parse.urlparse(norm_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"

    status, final_url, headers, body = _fetch_text(norm_url)
    html_bytes = len(body.encode("utf-8"))

    # Title
    m_title = re.search(r"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
    title = html.unescape(re.sub(r"\s+", " ", m_title.group(1)).strip()) if m_title else ""

    # Meta tags
    meta_desc = ""
    has_viewport = False
    og_tags: dict[str, str] = {}
    twitter_tags: dict[str, str] = {}
    for m_tag in re.finditer(r"<meta\b[^>]*>", body, re.IGNORECASE):
        tag = m_tag.group(0)
        name = _extract_attr(tag, "name").lower()
        prop = _extract_attr(tag, "property").lower()
        content = _extract_attr(tag, "content")
        if name == "description" and content:
            meta_desc = content
        elif name == "viewport":
            has_viewport = True
        if prop.startswith("og:") and content:
            og_tags[prop] = content
        if name.startswith("twitter:") and content:
            twitter_tags[name] = content

    # Canonical
    canonical = ""
    for m_link in re.finditer(r"<link\b[^>]*>", body, re.IGNORECASE):
        tag = m_link.group(0)
        if _extract_attr(tag, "rel").lower() == "canonical":
            canonical = _extract_attr(tag, "href")
            break

    # H1s
    h1s = [
        html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip()
        for m in re.finditer(r"<h1\b[^>]*>(.*?)</h1>", body, re.IGNORECASE | re.DOTALL)
    ]
    h1s = [re.sub(r"\s+", " ", h) for h in h1s if h.strip()]

    # Images & missing alt
    img_tags = re.findall(r"<img\b[^>]*>", body, re.IGNORECASE)
    imgs_missing_alt = 0
    for tag in img_tags:
        if not re.search(r'\balt\s*=\s*(?:"[^"]+"|\'[^\']+\')', tag, re.IGNORECASE):
            # Allow decorative alt="" only? Flag missing or empty alt for audit visibility
            if not re.search(r'\balt\s*=', tag, re.IGNORECASE):
                imgs_missing_alt += 1

    # Schema.org JSON-LD types
    schema_types: list[str] = []
    for m_ld in re.finditer(
        r'<script[^>]+type\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        body,
        re.IGNORECASE | re.DOTALL,
    ):
        raw_json = m_ld.group(1).strip()
        try:
            obj = json.loads(raw_json)
            stack = obj if isinstance(obj, list) else [obj]
            while stack:
                cur = stack.pop(0)
                if isinstance(cur, dict):
                    t = cur.get("@type")
                    if isinstance(t, str):
                        schema_types.append(t)
                    elif isinstance(t, list):
                        schema_types.extend(str(x) for x in t)
                    if "@graph" in cur and isinstance(cur["@graph"], list):
                        stack.extend(cur["@graph"])
        except Exception:
            schema_types.append("INVALID_JSON_LD")
    schema_types = list(dict.fromkeys(schema_types))

    # robots.txt
    robots_status, _, _, robots_body = _fetch_text(f"{origin}/robots.txt", timeout=10)
    robots_ok = robots_status == 200 and len(robots_body.strip()) > 0
    robots_has_sitemap = bool(re.search(r"^sitemap:\s*https?://", robots_body, re.IGNORECASE | re.MULTILINE))
    ai_bots_blocked = bool(
        re.search(
            r"user-agent:\s*(gptbot|claudebot|perplexitybot)[\s\S]{0,80}?disallow:\s*/\s*$",
            robots_body,
            re.IGNORECASE | re.MULTILINE,
        )
    )

    # sitemap.xml (or sitemap-index.xml — follow sitemapindex children to count real URLs)
    sitemap_url = f"{origin}/sitemap.xml"
    sm_status, _, _, sm_body = _fetch_text(sitemap_url, timeout=10)
    if sm_status != 200 or "<loc>" not in sm_body.lower():
        alt_status, _, _, alt_body = _fetch_text(f"{origin}/sitemap-index.xml", timeout=10)
        if alt_status == 200 and "<loc>" in alt_body.lower():
            sitemap_url = f"{origin}/sitemap-index.xml"
            sm_status, sm_body = alt_status, alt_body
    sitemap_urls = 0
    if sm_status == 200:
        try:
            root = ET.fromstring(sm_body.encode("utf-8"))
            if root.tag.lower().endswith("sitemapindex"):
                child_locs = [el.text.strip() for el in root.iter() if el.tag.endswith("loc") and el.text][:5]
                for child_url in child_locs:
                    c_st, _, _, c_body = _fetch_text(child_url, timeout=10)
                    if c_st == 200:
                        try:
                            c_root = ET.fromstring(c_body.encode("utf-8"))
                            sitemap_urls += sum(1 for el in c_root.iter() if el.tag.endswith("loc") and el.text)
                        except Exception:
                            sitemap_urls += len(re.findall(r"<loc>", c_body, re.IGNORECASE))
            else:
                sitemap_urls = sum(1 for el in root.iter() if el.tag.endswith("loc") and el.text)
        except Exception:
            sitemap_urls = len(re.findall(r"<loc>", sm_body, re.IGNORECASE))

    # llms.txt check (AI answer-engine manifest)
    llms_status, _, _, llms_body = _fetch_text(f"{origin}/llms.txt", timeout=8)
    has_llms_txt = llms_status == 200 and len(llms_body.strip()) > 30 and "<html" not in llms_body[:200].lower()

    local_types = {
        "LocalBusiness", "ProfessionalService", "HomeAndConstructionBusiness",
        "RoofingContractor", "Plumber", "HVACBusiness", "AutoRepair", "Dentist",
        "LegalService", "MedicalBusiness", "Restaurant", "Electrician",
    }
    has_local_schema = any(t in local_types for t in schema_types)

    return {
        "input_url": norm_url,
        "final_url": final_url,
        "origin": origin,
        "host": parsed.netloc,
        "http_status": status,
        "html_bytes": html_bytes,
        "title": title,
        "title_len": len(title),
        "meta_description": meta_desc,
        "meta_description_len": len(meta_desc),
        "canonical": canonical,
        "h1_count": len(h1s),
        "h1_first": h1s[0] if h1s else "",
        "img_count": len(img_tags),
        "imgs_missing_alt": imgs_missing_alt,
        "has_viewport": has_viewport,
        "og_complete": all(k in og_tags for k in ("og:title", "og:description", "og:image")),
        "og_image": og_tags.get("og:image", ""),
        "twitter_card": twitter_tags.get("twitter:card", ""),
        "schema_types": schema_types,
        "has_faq_schema": "FAQPage" in schema_types,
        "has_local_schema": has_local_schema,
        "has_llms_txt": has_llms_txt,
        "robots_ok": robots_ok,
        "robots_has_sitemap": robots_has_sitemap,
        "ai_bots_blocked": ai_bots_blocked,
        "sitemap_url": sitemap_url,
        "sitemap_ok": sm_status == 200 and sitemap_urls > 0,
        "sitemap_url_count": sitemap_urls,
        "security_headers": {
            "hsts": "strict-transport-security" in headers,
            "x_frame_options": "x-frame-options" in headers,
            "x_content_type_options": "x-content-type-options" in headers,
        },
    }


def run_lighthouse_mobile(url: str, timeout: int = 120) -> dict[str, Any]:
    """Run real headless Mobile Google Lighthouse and return scores, CWV, and top issues."""
    norm_url = _normalize_url(url)
    with tempfile.NamedTemporaryFile(suffix=".json", prefix="gsh-lh-", delete=False) as tf:
        out_path = Path(tf.name)
    try:
        cmd = [
            "npx",
            "--yes",
            "lighthouse",
            norm_url,
            "--chrome-flags=--headless=new --no-sandbox --disable-gpu",
            "--only-categories=performance,accessibility,best-practices,seo",
            "--output=json",
            f"--output-path={out_path}",
            "--quiet",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if not out_path.exists() or out_path.stat().st_size == 0:
            return {
                "ok": False,
                "error": (proc.stderr or proc.stdout or "Lighthouse produced no output")[:400],
            }
        data = json.loads(out_path.read_text(encoding="utf-8"))
        cats = data.get("categories", {})
        audits = data.get("audits", {})

        def score(cat_id: str) -> int:
            raw = (cats.get(cat_id) or {}).get("score")
            return int(round(raw * 100)) if isinstance(raw, (int, float)) else 0

        total_bytes = audits.get("total-byte-weight", {}).get("numericValue") or 0
        # Collect concrete failing audits / opportunities
        opportunities: list[dict[str, str]] = []
        check_ids = [
            "render-blocking-resources",
            "unused-javascript",
            "unused-css-rules",
            "modern-image-formats",
            "uses-responsive-images",
            "uses-optimized-images",
            "offscreen-images",
            "unminified-css",
            "unminified-javascript",
            "uses-long-cache-ttl",
            "largest-contentful-paint-element",
            "color-contrast",
            "image-alt",
            "heading-order",
            "button-name",
            "link-name",
            "meta-description",
            "document-title",
            "canonical",
            "crawlable-anchors",
            "errors-in-console",
        ]
        for aid in check_ids:
            a = audits.get(aid)
            if not a:
                continue
            sc = a.get("score")
            if sc is not None and sc < 0.9:
                opportunities.append({
                    "id": aid,
                    "title": a.get("title", aid),
                    "savings": a.get("displayValue", ""),
                    "score": str(int(round(sc * 100))),
                })
        return {
            "ok": True,
            "scores": {
                "performance": score("performance"),
                "accessibility": score("accessibility"),
                "best_practices": score("best-practices"),
                "seo": score("seo"),
            },
            "cwv": {
                "fcp": audits.get("first-contentful-paint", {}).get("displayValue", "—"),
                "lcp": audits.get("largest-contentful-paint", {}).get("displayValue", "—"),
                "tbt": audits.get("total-blocking-time", {}).get("displayValue", "—"),
                "cls": audits.get("cumulative-layout-shift", {}).get("displayValue", "—"),
                "si": audits.get("speed-index", {}).get("displayValue", "—"),
                "transfer_kib": int(round(total_bytes / 1024)),
            },
            "opportunities": opportunities[:8],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    finally:
        out_path.unlink(missing_ok=True)


def fetch_gsc_geo_data(gsc_site: str, days: int = 90) -> dict[str, Any]:
    """Pull real 8+ word and 5+ word GEO prompt queries from Google Search Console."""
    try:
        lt8 = gsc_long_tail_queries(gsc_site, days=days, min_words=8, min_impressions=1, max_ctr_pct=None, row_count=50)
        lt5 = gsc_long_tail_queries(gsc_site, days=days, min_words=5, min_impressions=1, max_ctr_pct=None, row_count=50)
        sitemaps = gsc_list_sitemaps(gsc_site)
        rows8 = lt8.get("questions") or lt8.get("rows") or []
        seen = {(r["query"], r["page"]) for r in rows8}
        rows5 = [r for r in (lt5.get("questions") or lt5.get("rows") or []) if (r["query"], r["page"]) not in seen]
        return {
            "ok": True,
            "site_url": gsc_site,
            "days": days,
            "prompts_8plus": rows8[:10],
            "prompts_5to7": rows5[:8],
            "sitemap_count": sitemaps.get("count", 0),
            "sitemap_errors": sum(s.get("errors", 0) for s in sitemaps.get("sitemaps", [])),
        }
    except Exception as exc:
        return {"ok": False, "site_url": gsc_site, "error": str(exc)}


def build_roadmap(crawl: dict[str, Any], lh: dict[str, Any], gsc: dict[str, Any] | None) -> list[dict[str, str]]:
    """Synthesize concrete, prioritized 30-day actions strictly from observed telemetry."""
    items: list[dict[str, str]] = []
    scores = lh.get("scores", {}) if lh.get("ok") else {}
    cwv = lh.get("cwv", {}) if lh.get("ok") else {}

    # P0 Critical checks
    if crawl["html_bytes"] < 3000:
        items.append({
            "priority": "P0",
            "area": "Indexation",
            "action": f"Expand thin HTML shell ({crawl['html_bytes']:,} B) with crawlable above-the-fold copy to prevent 'Crawled - currently not indexed'.",
        })
    if not crawl["sitemap_ok"] or not crawl["robots_ok"]:
        items.append({
            "priority": "P0",
            "area": "Crawlability",
            "action": "Publish valid XML sitemap.xml and frontier-crawler robots.txt (Googlebot, GPTBot, ClaudeBot, PerplexityBot) and submit in Search Console.",
        })
    if crawl["ai_bots_blocked"]:
        items.append({
            "priority": "P0",
            "area": "AI Search",
            "action": "Unblock AI search crawlers (GPTBot / ClaudeBot / PerplexityBot) in robots.txt so ChatGPT & Perplexity can cite your site.",
        })
    if scores.get("performance", 100) < 90:
        items.append({
            "priority": "P0",
            "area": "Mobile Speed",
            "action": f"Lift Mobile Lighthouse Performance from {scores['performance']} to 90+ (LCP {cwv.get('lcp')}, TBT {cwv.get('tbt')}, payload {cwv.get('transfer_kib', 0):,} KiB) via WebP conversion, non-blocking fonts, and JS splitting.",
        })

    # P1 High-Impact SEO / AEO / A11y
    if not crawl["has_faq_schema"] or len(crawl["schema_types"]) < 2:
        items.append({
            "priority": "P1",
            "area": "Schema / GEO",
            "action": "Add a unified Schema.org @graph (LocalBusiness / Service + FAQPage + BreadcrumbList) so Google AI Overviews extract your exact answers.",
        })
    if crawl["title_len"] == 0 or crawl["title_len"] > 62 or crawl["meta_description_len"] < 110 or crawl["meta_description_len"] > 165:
        items.append({
            "priority": "P1",
            "area": "SERP CTR",
            "action": f"Rewrite <title> ({crawl['title_len']} chars -> target 50-60) and meta description ({crawl['meta_description_len']} chars -> target 140-158) with front-loaded Compact Keywords.",
        })
    if scores.get("accessibility", 100) < 100 or crawl["imgs_missing_alt"] > 0:
        items.append({
            "priority": "P1",
            "area": "Accessibility",
            "action": f"Close Accessibility gaps (score {scores.get('accessibility', '—')}, {crawl['imgs_missing_alt']} images missing alt) for WCAG AA compliance and clean screen-reader structure.",
        })
    if not crawl["og_complete"]:
        items.append({
            "priority": "P1",
            "area": "Social Cards",
            "action": "Add complete OpenGraph (1200x630 og:image) and Twitter summary_large_image headers for rich link previews.",
        })

    # P2 Growth & GEO
    if gsc and gsc.get("ok") and (gsc.get("prompts_8plus") or gsc.get("prompts_5to7")):
        top_q = (gsc.get("prompts_8plus") or gsc.get("prompts_5to7"))[0]
        items.append({
            "priority": "P2",
            "area": "GEO Answers",
            "action": f"Inject direct 2-3 sentence answers onto ranking URLs for 0-click Search Console prompts (starting with \"{top_q['query'][:68]}\").",
        })
    else:
        items.append({
            "priority": "P2",
            "area": "GEO Mining",
            "action": "Connect read-only Google Search Console access to run the ^(\\S+\\s+){7,}\\S+$ AI prompt regex and harvest 0-click buyer questions.",
        })

    items.append({
        "priority": "P2",
        "area": "Authority",
        "action": "Ship 2-3 dedicated Compact Keyword local/service landing pages, cross-link from homepage & footer, and push via IndexNow to Bing & ChatGPT Search.",
    })
    return items[:7]


def _generate_qr_svg(url: str) -> str:
    if shutil.which("qrencode"):
        proc = subprocess.run(
            ["qrencode", "-t", "SVG", "-m", "1", "-l", "M", "--foreground=0B192C", "--background=FFFFFF", url],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0 and "<svg" in proc.stdout:
            return re.sub(r"<\?xml[^>]*\?>", "", proc.stdout).strip()
    return ""


def _score_color(val: int) -> str:
    if val >= 90:
        return "#0F766E"
    if val >= 70:
        return "#B45309"
    return "#B91C1C"


def _render_html(report: dict[str, Any], brand: str = "foundfast", offer_url_override: str = "") -> str:
    crawl = report["crawl"]
    lh = report["lighthouse"]
    gsc = report.get("gsc")
    roadmap = report["roadmap"]
    scores = lh.get("scores", {"performance": 0, "accessibility": 0, "best_practices": 0, "seo": 0})
    cwv = lh.get("cwv", {})
    prof = BRAND_PROFILES.get(brand.lower(), BRAND_PROFILES["foundfast"])
    qr_target = offer_url_override.strip() or prof["offer_url"]
    qr_svg = _generate_qr_svg(qr_target)

    def badge(ok: bool, good: str = "PASS", bad: str = "FIX") -> str:
        cls = "pill-ok" if ok else "pill-warn"
        return f'<span class="{cls}">{good if ok else bad}</span>'

    # Lighthouse opportunity rows
    opp_rows = ""
    opps = lh.get("opportunities", [])[:6]
    if opps:
        for op in opps:
            sav = html.escape(op.get("savings") or f"Score {op.get('score')}/100")
            opp_rows += f"<tr><td>{html.escape(op['title'])}</td><td class='mono right'>{sav}</td></tr>"
    else:
        opp_rows = "<tr><td colspan='2' class='muted'>All core mobile speed &amp; technical audits passed (&ge; 90). Focus shifts to GEO prompt answers &amp; new Compact Keyword landing pages.</td></tr>"

    # GSC prompt rows (Page 2)
    gsc_section = ""
    if gsc and gsc.get("ok") and (gsc.get("prompts_8plus") or gsc.get("prompts_5to7")):
        combined = list(gsc.get("prompts_8plus", []))[:6]
        if len(combined) < 6:
            combined.extend(list(gsc.get("prompts_5to7", []))[: 6 - len(combined)])
        rows_html = ""
        for r in combined:
            q = html.escape(r["query"][:92] + ("…" if len(r["query"]) > 92 else ""))
            pg = html.escape(r["page"].replace("https://", "").replace("http://", "")[:46])
            rows_html += (
                f"<tr>"
                f"<td><strong>&ldquo;{q}&rdquo;</strong><div class='sub-url'>{pg}</div></td>"
                f"<td class='mono right'>{r['impressions']}</td>"
                f"<td class='mono right'>{r['clicks']}</td>"
                f"<td class='mono right'>#{r['position']}</td>"
                f"</tr>"
            )
        gsc_section = f"""
        <div class="card">
          <div class="card-kicker">LIVE GOOGLE SEARCH CONSOLE &bull; REGEX ^(\\S+\\s+){{7,}}\\S+$ ({gsc['days']}-DAY DATA)</div>
          <h3>Hidden AI &amp; Long-Tail Buyer Prompts Your Site Already Appears For</h3>
          <table class="data-table">
            <thead><tr><th>Search Query &amp; Ranking URL</th><th class="right">Impr</th><th class="right">Clicks</th><th class="right">Pos</th></tr></thead>
            <tbody>{rows_html}</tbody>
          </table>
        </div>
        """
    else:
        gsc_section = f"""
        <div class="card">
          <div class="card-kicker">PHASE 1 SEARCH CONSOLE GEO PROTOCOL &bull; REGEX ^(\\S+\\s+){{7,}}\\S+$</div>
          <h3>How We Unlock Your Hidden AI Search &amp; 0-Click Buyer Questions</h3>
          <p class="body-copy">
            Grant read-only Google Search Console viewer access and we run our custom regex filter (<code>^(\\S+\\s+){{7,}}\\S+$</code>) across your last 90–180 days of search data to uncover every 8+ word conversational buyer prompt your site already appears for with 0 clicks. We then inject direct 2–3 sentence answers and synced <code>FAQPage</code> JSON-LD directly onto each ranking page so Google AI Overviews and ChatGPT cite your business first.
          </p>
          <div class="mini-grid">
            <div class="mini-box"><strong>Current Homepage Title ({crawl['title_len']} chars)</strong><span>{html.escape(crawl['title'] or 'Missing <title> tag')}</span></div>
            <div class="mini-box"><strong>Current Primary H1 ({crawl['h1_count']} found)</strong><span>{html.escape(crawl['h1_first'] or 'Missing <h1> heading')}</span></div>
          </div>
        </div>
        """

    # Roadmap rows
    road_html = ""
    for item in roadmap:
        p = item["priority"]
        pcls = "prio-p0" if p == "P0" else ("prio-p1" if p == "P1" else "prio-p2")
        road_html += (
            f"<div class='road-item'>"
            f"<span class='prio {pcls}'>{p}</span>"
            f"<div class='road-body'><strong>{html.escape(item['area'])}:</strong> {html.escape(item['action'])}</div>"
            f"</div>"
        )

    schema_list = ", ".join(crawl["schema_types"][:6]) if crawl["schema_types"] else "None detected"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Google &amp; AI Search Deep Audit — {html.escape(crawl['host'])}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet" />
  <style>
    @page {{ size: 8.5in 11in; margin: 0; }}
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    :root {{
      --paper: #FFFFFF; --white: #F8FAFC; --ink: #05060A; --muted: #334155;
      --soft: #64748B; --rule: #CBD5E1; --emerald: #059669; --emerald-soft: #ECFDF5;
      --gold: #2563EB; --gold-bright: #34D399; --warn: #B45309; --warn-soft: #FEF3C7;
    }}
    html, body {{
      width: 8.5in; background: var(--paper); color: var(--ink);
      font-family: 'Plus Jakarta Sans', -apple-system, sans-serif;
      -webkit-print-color-adjust: exact; print-color-adjust: exact;
    }}
    .page {{
      width: 8.5in; height: 11in; padding: 0.42in 0.48in 0.40in;
      position: relative; display: flex; flex-direction: column; justify-content: space-between;
      background: var(--paper); overflow: hidden; page-break-after: always;
    }}
    .page:last-child {{ page-break-after: auto; }}
    .top-bar {{ position: absolute; top: 0; left: 0; right: 0; height: 5px;
      background: linear-gradient(90deg, #05060A 0%, #2563EB 60%, #10B981 100%); }}
    .header {{ display: flex; justify-content: space-between; align-items: center;
      padding-bottom: 10px; border-bottom: 1px solid var(--rule); margin-bottom: 14px; }}
    .brand {{ display: flex; align-items: center; gap: 10px; }}
    .mark {{ width: 28px; height: 28px; border-radius: 6px; background: var(--ink); color: #34D399;
      display: flex; align-items: center; justify-content: center; font-family: 'JetBrains Mono', monospace; font-weight: 700; font-size: 12px; }}
    .brand-title {{ font-size: 13.5px; font-weight: 800; letter-spacing: -0.02em; }}
    .brand-sub {{ font-family: 'JetBrains Mono', monospace; font-size: 8.5px; letter-spacing: 0.12em; color: var(--soft); text-transform: uppercase; }}
    .meta-pill {{ font-family: 'JetBrains Mono', monospace; font-size: 8.8px; font-weight: 700; color: var(--emerald);
      background: var(--emerald-soft); border: 1px solid rgba(5,150,105,0.28); padding: 4px 10px; border-radius: 6px; }}
    .hero {{ margin-bottom: 14px; }}
    .eyebrow {{ font-family: 'JetBrains Mono', monospace; font-size: 8.8px; font-weight: 700; letter-spacing: 0.16em;
      text-transform: uppercase; color: var(--gold); margin-bottom: 4px; }}
    h1 {{ font-size: 26px; font-weight: 800; letter-spacing: -0.035em; line-height: 1.1; }}
    h1 em {{ font-style: normal; color: #2563EB; }}
    .hero-sub {{ margin-top: 5px; font-size: 11px; color: var(--muted); line-height: 1.42; }}
    .scores-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 12px; }}
    .score-card {{ background: var(--white); border: 1px solid var(--rule); border-radius: 10px; padding: 11px 12px; text-align: center; }}
    .score-val {{ font-size: 30px; font-weight: 800; letter-spacing: -0.04em; line-height: 1; }}
    .score-lbl {{ font-family: 'JetBrains Mono', monospace; font-size: 8.5px; font-weight: 700; text-transform: uppercase;
      letter-spacing: 0.1em; color: var(--soft); margin-top: 5px; }}
    .cwv-strip {{ display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; background: var(--ink); color: var(--paper);
      border-radius: 9px; padding: 9px 12px; margin-bottom: 13px; }}
    .cwv-cell {{ text-align: center; }}
    .cwv-cell strong {{ display: block; font-size: 13.5px; font-weight: 800; color: var(--gold-bright); }}
    .cwv-cell span {{ font-family: 'JetBrains Mono', monospace; font-size: 7.8px; color: #CBD5E1; letter-spacing: 0.08em; text-transform: uppercase; }}
    .card {{ background: var(--white); border: 1px solid var(--rule); border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; }}
    .card-kicker {{ font-family: 'JetBrains Mono', monospace; font-size: 8.2px; font-weight: 700; letter-spacing: 0.14em;
      text-transform: uppercase; color: var(--gold); margin-bottom: 4px; }}
    .card h3 {{ font-size: 13.5px; font-weight: 800; letter-spacing: -0.015em; margin-bottom: 8px; }}
    .body-copy {{ font-size: 10.4px; line-height: 1.46; color: var(--muted); margin-bottom: 9px; }}
    code {{ font-family: 'JetBrains Mono', monospace; font-size: 9.5px; background: var(--paper); padding: 1px 4px; border-radius: 3px; }}
    .hygiene-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 7px 14px; }}
    .h-row {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 4.5px 0; border-bottom: 1px solid #EFECE3; font-size: 10.2px; }}
    .h-row:nth-last-child(-n+2) {{ border-bottom: none; }}
    .h-val {{ color: var(--muted); font-size: 9.6px; }}
    .pill-ok {{ font-family: 'JetBrains Mono', monospace; font-size: 8px; font-weight: 700; color: var(--emerald); background: var(--emerald-soft); padding: 2px 6px; border-radius: 4px; }}
    .pill-warn {{ font-family: 'JetBrains Mono', monospace; font-size: 8px; font-weight: 700; color: var(--warn); background: var(--warn-soft); padding: 2px 6px; border-radius: 4px; }}
    .data-table {{ width: 100%; border-collapse: collapse; font-size: 10px; }}
    .data-table th {{ text-align: left; font-family: 'JetBrains Mono', monospace; font-size: 8px; letter-spacing: 0.1em;
      text-transform: uppercase; color: var(--soft); border-bottom: 1.5px solid var(--rule); padding: 4px 4px 5px; }}
    .data-table td {{ padding: 5.5px 4px; border-bottom: 1px solid #EFECE3; vertical-align: top; color: var(--ink); }}
    .data-table tr:last-child td {{ border-bottom: none; }}
    .sub-url {{ font-family: 'JetBrains Mono', monospace; font-size: 8.2px; color: var(--soft); margin-top: 2px; }}
    .mono {{ font-family: 'JetBrains Mono', monospace; font-size: 9.4px; }}
    .right {{ text-align: right; }}
    .muted {{ color: var(--soft); }}
    .mini-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
    .mini-box {{ background: var(--paper); border: 1px solid var(--rule); border-radius: 7px; padding: 8px 10px; }}
    .mini-box strong {{ display: block; font-family: 'JetBrains Mono', monospace; font-size: 8.2px; text-transform: uppercase; color: var(--soft); margin-bottom: 3px; }}
    .mini-box span {{ font-size: 10px; color: var(--ink); font-weight: 600; }}
    .road-list {{ display: flex; flex-direction: column; gap: 7px; }}
    .road-item {{ display: flex; align-items: flex-start; gap: 9px; font-size: 10.3px; line-height: 1.4; }}
    .prio {{ font-family: 'JetBrains Mono', monospace; font-size: 8.2px; font-weight: 700; padding: 2px 6px; border-radius: 4px; flex-shrink: 0; margin-top: 1px; }}
    .prio-p0 {{ background: #FEE2E2; color: #991B1B; }}
    .prio-p1 {{ background: var(--warn-soft); color: #92400E; }}
    .prio-p2 {{ background: var(--emerald-soft); color: var(--emerald); }}
    .road-body {{ color: var(--muted); }}
    .road-body strong {{ color: var(--ink); }}
    .offer-band {{ background: var(--ink); color: var(--paper); border-radius: 11px; padding: 13px 16px;
      display: flex; align-items: center; justify-content: space-between; gap: 16px; }}
    .offer-left {{ flex: 1; }}
    .offer-eyebrow {{ font-family: 'JetBrains Mono', monospace; font-size: 8.5px; font-weight: 700; letter-spacing: 0.14em; color: var(--gold-bright); text-transform: uppercase; margin-bottom: 4px; }}
    .offer-left h4 {{ font-size: 15.5px; font-weight: 800; letter-spacing: -0.02em; margin-bottom: 4px; }}
    .offer-left p {{ font-size: 10px; line-height: 1.4; color: #CBD5E1; }}
    .offer-contact {{ margin-top: 6px; font-family: 'JetBrains Mono', monospace; font-size: 9.8px; font-weight: 700; color: var(--gold-bright); }}
    .qr-wrap {{ background: var(--white); border-radius: 8px; padding: 6px; width: 78px; height: 78px; flex-shrink: 0; display: flex; align-items: center; justify-content: center; }}
    .qr-wrap svg {{ width: 66px; height: 66px; display: block; }}
    .page-foot {{ display: flex; justify-content: space-between; font-family: 'JetBrains Mono', monospace; font-size: 8px;
      color: var(--soft); border-top: 1px solid var(--rule); padding-top: 7px; }}
  </style>
</head>
<body>
  <!-- PAGE 1: LIVE LIGHTHOUSE & TECHNICAL TELEMETRY -->
  <section class="page">
    <div class="top-bar"></div>
    <div>
      <header class="header">
        <div class="brand">
          <div class="mark">{html.escape(prof['mark'])}</div>
          <div>
            <div class="brand-title">{html.escape(prof['name'])}</div>
            <div class="brand-sub">{html.escape(prof['subtitle'])}</div>
          </div>
        </div>
        <div class="meta-pill">GENERATED {html.escape(report['generated_on'])}</div>
      </header>

      <div class="hero">
        <div class="eyebrow">Live Site Diagnostic &bull; {html.escape(crawl['final_url'])}</div>
        <h1>Search &amp; Speed Audit for <em>{html.escape(crawl['host'])}</em></h1>
        <p class="hero-sub">
          Real measurements captured directly from live Mobile Google Lighthouse, HTML/Schema inspection, crawler hygiene checks, and Search Console GEO analysis.
        </p>
      </div>

      <div class="scores-grid">
        <div class="score-card"><div class="score-val" style="color:{_score_color(scores['performance'])}">{scores['performance']}</div><div class="score-lbl">Mobile Performance</div></div>
        <div class="score-card"><div class="score-val" style="color:{_score_color(scores['accessibility'])}">{scores['accessibility']}</div><div class="score-lbl">Accessibility</div></div>
        <div class="score-card"><div class="score-val" style="color:{_score_color(scores['best_practices'])}">{scores['best_practices']}</div><div class="score-lbl">Best Practices</div></div>
        <div class="score-card"><div class="score-val" style="color:{_score_color(scores['seo'])}">{scores['seo']}</div><div class="score-lbl">Technical SEO</div></div>
      </div>

      <div class="cwv-strip">
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('fcp', '—')))}</strong><span>FCP</span></div>
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('lcp', '—')))}</strong><span>LCP</span></div>
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('tbt', '—')))}</strong><span>TBT</span></div>
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('cls', '—')))}</strong><span>CLS</span></div>
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('si', '—')))}</strong><span>Speed Index</span></div>
        <div class="cwv-cell"><strong>{cwv.get('transfer_kib', 0):,} KiB</strong><span>Payload</span></div>
      </div>

      <div class="card">
        <div class="card-kicker">ON-PAGE SEO, AI CRAWLER &amp; SCHEMA.ORG HYGIENE</div>
        <h3>Live Technical &amp; AEO Checklist</h3>
        <div class="hygiene-grid">
          <div class="h-row"><span>HTTP Status &amp; HTML Size</span><span class="h-val">{crawl['http_status']} &bull; {crawl['html_bytes']:,} B {badge(crawl['http_status'] == 200 and crawl['html_bytes'] >= 3000)}</span></div>
          <div class="h-row"><span>Title Length (50–60 ideal)</span><span class="h-val">{crawl['title_len']} chars {badge(30 <= crawl['title_len'] <= 62)}</span></div>
          <div class="h-row"><span>Meta Description (140–158)</span><span class="h-val">{crawl['meta_description_len']} chars {badge(110 <= crawl['meta_description_len'] <= 165)}</span></div>
          <div class="h-row"><span>Canonical &amp; Viewport</span><span class="h-val">{badge(bool(crawl['canonical']) and crawl['has_viewport'])}</span></div>
          <div class="h-row"><span>Primary H1 Count</span><span class="h-val">{crawl['h1_count']} H1 {badge(crawl['h1_count'] == 1)}</span></div>
          <div class="h-row"><span>Images Missing Alt Text</span><span class="h-val">{crawl['imgs_missing_alt']} / {crawl['img_count']} {badge(crawl['imgs_missing_alt'] == 0)}</span></div>
          <div class="h-row"><span>robots.txt &amp; AI Bots Allowed</span><span class="h-val">{badge(crawl['robots_ok'] and not crawl['ai_bots_blocked'])}</span></div>
          <div class="h-row"><span>XML Sitemap URLs</span><span class="h-val">{crawl['sitemap_url_count']} URLs {badge(crawl['sitemap_ok'])}</span></div>
          <div class="h-row"><span>OpenGraph / Social Image</span><span class="h-val">{badge(crawl['og_complete'])}</span></div>
          <div class="h-row"><span>LocalBusiness &amp; FAQPage Schema</span><span class="h-val">{badge(crawl.get('has_local_schema', False) and crawl['has_faq_schema'])}</span></div>
          <div class="h-row"><span>AI Manifest (/llms.txt)</span><span class="h-val">{badge(crawl.get('has_llms_txt', False))}</span></div>
          <div class="h-row"><span>HTTPS Security Headers</span><span class="h-val">{badge(crawl.get('security_headers', {}).get('x_content_type_options', False))}</span></div>
        </div>
        <div style="margin-top:8px;font-size:9.2px;color:var(--soft);"><strong>Detected JSON-LD Schema Types:</strong> {html.escape(schema_list)}</div>
      </div>

      <div class="card">
        <div class="card-kicker">LIVE SERP SNIPPET &amp; HEADLINE PREVIEW</div>
        <h3>How Google Currently Displays {html.escape(crawl['host'])}</h3>
        <div class="mini-grid">
          <div class="mini-box"><strong>&lt;title&gt; ({crawl['title_len']} chars)</strong><span>{html.escape(crawl['title'] or 'Missing <title> tag')}</span></div>
          <div class="mini-box"><strong>Primary &lt;h1&gt; ({crawl['h1_count']} found)</strong><span>{html.escape(crawl['h1_first'] or 'Missing <h1> heading')}</span></div>
        </div>
        <div style="margin-top:7px;font-size:9.6px;color:var(--muted);line-height:1.4;"><strong>Meta Description ({crawl['meta_description_len']} chars):</strong> {html.escape(crawl['meta_description'] or 'Missing meta description')}</div>
      </div>

      <div class="card" style="margin-bottom:0;">
        <div class="card-kicker">MOBILE LIGHTHOUSE BOTTLENECKS &amp; SAVINGS</div>
        <h3>Top Concrete Technical Findings</h3>
        <table class="data-table">
          <thead><tr><th>Audit Item</th><th class="right">Measured Impact</th></tr></thead>
          <tbody>{opp_rows}</tbody>
        </table>
      </div>
    </div>

    <footer class="page-foot">
      <span>{prof['foot_left']}</span>
      <span>PAGE 1 OF 2 &bull; {html.escape(crawl['host'].upper())}</span>
    </footer>
  </section>

  <!-- PAGE 2: GEO AI PROMPTS + 30-DAY EXECUTION ROADMAP + SPRINT CREDIT -->
  <section class="page">
    <div class="top-bar"></div>
    <div>
      <header class="header">
        <div class="brand">
          <div class="mark">{html.escape(prof['mark'])}</div>
          <div>
            <div class="brand-title">30-Day Search &amp; AI Visibility Roadmap</div>
            <div class="brand-sub">{html.escape(crawl['host'])} &bull; Execution Plan</div>
          </div>
        </div>
        <div class="meta-pill">100% YOURS TO KEEP</div>
      </header>

      {gsc_section}

      <div class="card">
        <div class="card-kicker">PRIORITIZED ACTION CHECKLIST &bull; P0 CRITICAL TO P2 GROWTH</div>
        <h3>Recommended 30-Day Execution Plan</h3>
        <div class="road-list">{road_html}</div>
      </div>

      <div class="offer-band">
        <div class="offer-left">
          <div class="offer-eyebrow">100% Audit Credit Guarantee &bull; Zero Monthly Retainers</div>
          <h4>Want Every Fix Above Implemented Live? $495 Sprint ($346 After Credit)</h4>
          <p>
            Hand this roadmap to your own developer — or apply 100% of your $149 Audit fee toward our Done-For-You Speed &amp; Search Sprint within 30 days. We engineer 90–100 Mobile Lighthouse scores, inject GEO direct answers &amp; FAQPage Schema, ship 2–3 targeted local landing pages, and submit to Google &amp; Bing/ChatGPT IndexNow.
          </p>
          <div class="offer-contact">{prof['contact_line']}</div>
        </div>
        <div class="qr-wrap">{qr_svg}</div>
      </div>
    </div>

    <footer class="page-foot">
      <span>{prof['foot_left_p2']}</span>
      <span>PAGE 2 OF 2 &bull; {html.escape(crawl['host'].upper())}</span>
    </footer>
  </section>
</body>
</html>
"""


def generate_client_audit_pdf(
    url: str,
    gsc_site: str = "",
    out_dir: str | None = None,
    days: int = 90,
    skip_lighthouse: bool = False,
    brand: str = "foundfast",
    offer_url: str = "",
) -> dict[str, Any]:
    """Run live crawl + Lighthouse (+ optional GSC GEO regex) and render a 2-page PDF."""
    crawl = crawl_site_signals(url)
    lh = (
        {"ok": True, "scores": {"performance": 0, "accessibility": 0, "best_practices": 0, "seo": 0}, "cwv": {}, "opportunities": []}
        if skip_lighthouse
        else run_lighthouse_mobile(crawl["final_url"])
    )
    gsc = fetch_gsc_geo_data(gsc_site, days=days) if gsc_site else None
    roadmap = build_roadmap(crawl, lh, gsc)

    today_str = date.today().isoformat()
    report = {
        "generated_on": today_str,
        "brand": brand,
        "crawl": crawl,
        "lighthouse": lh,
        "gsc": gsc,
        "roadmap": roadmap,
    }

    dest_dir = Path(out_dir).expanduser().resolve() if out_dir else DEFAULT_AUDIT_OUT_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9.-]+", "-", crawl["host"].lower()).strip("-") or "site"
    base_name = f"{slug}-audit-{today_str}"
    html_path = dest_dir / f"{base_name}.html"
    pdf_path = dest_dir / f"{base_name}.pdf"
    json_path = dest_dir / f"{base_name}.json"

    html_content = _render_html(report, brand=brand, offer_url_override=offer_url)
    html_path.write_text(html_content, encoding="utf-8")
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    pdf_ok = False
    pdf_error = ""
    if chrome:
        proc = subprocess.run(
            [
                chrome,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                f"--print-to-pdf={pdf_path}",
                "--no-pdf-header-footer",
                "--virtual-time-budget=4000",
                html_path.as_uri(),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        pdf_ok = pdf_path.exists() and pdf_path.stat().st_size > 1000
        if not pdf_ok:
            pdf_error = (proc.stderr or proc.stdout or "Chrome PDF render failed")[:300]
    else:
        pdf_error = "google-chrome / chromium binary not found"

    return {
        "ok": pdf_ok,
        "host": crawl["host"],
        "url": crawl["final_url"],
        "pdf_path": str(pdf_path) if pdf_ok else "",
        "html_path": str(html_path),
        "json_path": str(json_path),
        "lighthouse_scores": lh.get("scores", {}),
        "cwv": lh.get("cwv", {}),
        "roadmap_count": len(roadmap),
        "gsc_prompts_found": len((gsc or {}).get("prompts_8plus", [])) + len((gsc or {}).get("prompts_5to7", [])),
        "error": pdf_error,
    }
