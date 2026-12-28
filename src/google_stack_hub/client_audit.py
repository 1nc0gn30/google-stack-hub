"""FoundFast v2.0 Client Website Deep Audit & Branded PDF Generator.

Combines:
- Live HTML / Technical SEO / Schema.org / robots.txt / sitemap.xml / llms.txt crawl
- Multi-page internal crawl (up to 10 pages): broken links, redirect chains, duplicate titles, thin pages
- Per-bot AI Search & GEO Readiness Score (0-100): GPTBot, OAI-SearchBot, ClaudeBot, PerplexityBot, Google-Extended, Applebot
- Real headless Mobile Google Lighthouse audit (Performance, A11y, BP, SEO, CWV, Opportunities)
- Auto-matched or explicit Google Search Console GEO Regex (^(\\S+\\s+){7,}\\S+$) prompt mining
- Optional Head-to-Head Competitor Benchmark (--competitor)
- Optional Before vs. After Sprint Proof Banner (--compare-before)
- Persistent SQLite Audit History auto-logging + print-ready 2-page US Letter PDF
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

from .foundfast_ops import AuditStore
from .gsc import gsc_list_sitemaps, gsc_list_sites, gsc_long_tail_queries

DEFAULT_AUDIT_OUT_DIR = Path.home() / "NullAITech" / "client-audits"
USER_AGENT = "FoundFast-AuditBot/2.0 (+https://foundfast.online)"

AI_BOTS = [
    "GPTBot",
    "OAI-SearchBot",
    "ClaudeBot",
    "PerplexityBot",
    "Google-Extended",
    "Applebot",
    "Bingbot",
]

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


def _fetch_text(url: str, timeout: int = 12) -> tuple[int, str, dict[str, str], str]:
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


def _visible_word_count(html_body: str) -> int:
    cleaned = re.sub(r"<(script|style|noscript|svg)[^>]*>[\s\S]*?</\1>", " ", html_body, flags=re.IGNORECASE)
    text = html.unescape(re.sub(r"<[^>]+>", " ", cleaned))
    return len(re.findall(r"\b[A-Za-z0-9]{2,}\b", text))


def _parse_robots_matrix(robots_body: str) -> dict[str, str]:
    """Parse robots.txt rules per AI & search crawler: 'allowed', 'blocked', or 'implicit'."""
    if not robots_body.strip():
        return {bot: "implicit" for bot in AI_BOTS}

    blocks: list[tuple[list[str], list[tuple[str, str]]]] = []
    cur_agents: list[str] = []
    cur_rules: list[tuple[str, str]] = []
    for raw_line in robots_body.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        k, v = [p.strip() for p in line.split(":", 1)]
        kl = k.lower()
        if kl == "user-agent":
            if cur_rules and cur_agents:
                blocks.append((cur_agents, cur_rules))
                cur_agents = []
                cur_rules = []
            cur_agents.append(v.lower())
        elif kl in ("allow", "disallow"):
            cur_rules.append((kl, v))
    if cur_agents:
        blocks.append((cur_agents, cur_rules))

    def eval_rules(rules: list[tuple[str, str]]) -> str | None:
        root_disallowed = any(act == "disallow" and val == "/" for act, val in rules)
        root_allowed = any(act == "allow" and val == "/" for act, val in rules)
        if root_disallowed and not root_allowed:
            return "blocked"
        if root_allowed or any(act == "disallow" and val == "" for act, val in rules):
            return "allowed"
        return None

    wildcard_state = "implicit"
    for agents, rules in blocks:
        if "*" in agents:
            st = eval_rules(rules)
            if st:
                wildcard_state = st

    matrix: dict[str, str] = {}
    for bot in AI_BOTS:
        bl = bot.lower()
        matched = None
        for agents, rules in blocks:
            if bl in agents:
                matched = eval_rules(rules) or "allowed"
        matrix[bot] = matched if matched is not None else wildcard_state
    return matrix


def _crawl_single_subpage(url: str) -> dict[str, Any]:
    status, final_url, _, body = _fetch_text(url, timeout=8)
    m_title = re.search(r"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
    title = html.unescape(re.sub(r"\s+", " ", m_title.group(1)).strip()) if m_title else ""
    has_desc = bool(re.search(r'<meta[^>]+name\s*=\s*["\']description["\'][^>]+content\s*=\s*["\'][^"\']+', body, re.IGNORECASE))
    h1_count = len(re.findall(r"<h1\b[^>]*>", body, re.IGNORECASE))
    words = _visible_word_count(body) if status == 200 else 0
    redirected = final_url.rstrip("/") != url.rstrip("/") and status == 200
    return {
        "url": url,
        "final_url": final_url,
        "status": status,
        "title": title,
        "has_meta_desc": has_desc,
        "h1_count": h1_count,
        "words": words,
        "redirected": redirected,
    }


def crawl_subpages(origin: str, homepage_url: str, homepage_title: str, sitemap_locs: list[str], homepage_body: str, max_pages: int = 10) -> dict[str, Any]:
    """Concurrently audit up to 10 internal sitemap/nav pages for broken links, duplicates & thin pages."""
    host = urllib.parse.urlparse(origin).netloc.lower()
    candidates: list[str] = []
    seen = {homepage_url.rstrip("/")}

    def _add(u: str) -> None:
        if not u:
            return
        full = urllib.parse.urljoin(origin + "/", u)
        p = urllib.parse.urlparse(full)
        if p.scheme not in ("http", "https") or p.netloc.lower() != host:
            return
        if re.search(r"\.(png|jpe?g|webp|gif|svg|pdf|xml|txt|zip|mp4|webm|css|js|ico|woff2?)$", p.path, re.IGNORECASE):
            return
        clean = f"{p.scheme}://{p.netloc}{p.path or '/'}"
        key = clean.rstrip("/")
        if key not in seen:
            seen.add(key)
            candidates.append(clean)

    for loc in sitemap_locs:
        _add(loc)
    for m in re.finditer(r'<a\b[^>]+href\s*=\s*(?:"([^"#?]+)"|\'([^\'#?]+)\')', homepage_body, re.IGNORECASE):
        _add(m.group(1) or m.group(2) or "")

    targets = candidates[: max(0, max_pages - 1)]
    results: list[dict[str, Any]] = []
    if targets:
        with ThreadPoolExecutor(max_workers=5) as ex:
            results = list(ex.map(_crawl_single_subpage, targets))

    broken = [r for r in results if r["status"] == 0 or r["status"] >= 400]
    redirects = [r for r in results if r["redirected"]]
    missing_desc = [r for r in results if r["status"] == 200 and not r["has_meta_desc"]]
    missing_h1 = [r for r in results if r["status"] == 200 and r["h1_count"] == 0]
    thin = [r for r in results if r["status"] == 200 and r["words"] < 180]

    title_counts: dict[str, int] = {}
    if homepage_title:
        title_counts[homepage_title.lower()] = 1
    for r in results:
        if r["status"] == 200 and r["title"]:
            k = r["title"].lower()
            title_counts[k] = title_counts.get(k, 0) + 1
    duplicate_titles = [t for t, cnt in title_counts.items() if cnt > 1]

    return {
        "pages_crawled": 1 + len(results),
        "broken_count": len(broken),
        "broken_urls": [f"{r['url']} ({r['status']})" for r in broken[:5]],
        "redirect_count": len(redirects),
        "duplicate_title_count": len(duplicate_titles),
        "missing_meta_desc_count": len(missing_desc),
        "missing_h1_count": len(missing_h1),
        "thin_page_count": len(thin),
        "sample_pages": results[:8],
    }


def compute_ai_readiness(crawl: dict[str, Any]) -> dict[str, Any]:
    """Deterministic 0-100 AI Search & GEO Citation Readiness Score."""
    bot_matrix = crawl.get("ai_bot_matrix") or {}
    blocked_bots = [b for b, st in bot_matrix.items() if st == "blocked"]
    explicit_allowed = sum(1 for b in ("GPTBot", "OAI-SearchBot", "ClaudeBot", "PerplexityBot", "Google-Extended") if bot_matrix.get(b) == "allowed")

    # 1. AI Bot Access (25 pts)
    if blocked_bots:
        bot_pts = max(0, 10 - 4 * len(blocked_bots))
    elif explicit_allowed >= 4:
        bot_pts = 25
    elif crawl.get("robots_ok"):
        bot_pts = 18
    else:
        bot_pts = 10

    # 2. /llms.txt AI Knowledge Manifest (18 pts)
    llms_pts = 18 if crawl.get("has_llms_txt") else 0

    # 3. Schema.org JSON-LD Graph (22 pts)
    types = set(crawl.get("schema_types") or [])
    schema_pts = 0
    if crawl.get("has_local_schema") or any(t in types for t in ("Organization", "WebApplication", "SoftwareApplication", "Service", "WebSite")):
        schema_pts += 10
    if "FAQPage" in types:
        schema_pts += 8
    if len(types) >= 3:
        schema_pts += 4

    # 4. XML Sitemap & IndexNow / Freshness (15 pts)
    sm_pts = 10 if crawl.get("sitemap_ok") else 0
    if crawl.get("robots_has_sitemap"):
        sm_pts += 5

    # 5. Direct-Answer Content Clarity & Meta (20 pts)
    clarity_pts = 0
    if 30 <= crawl.get("title_len", 0) <= 65:
        clarity_pts += 5
    if 110 <= crawl.get("meta_description_len", 0) <= 165:
        clarity_pts += 5
    if crawl.get("h1_count") == 1 and crawl.get("word_count", 0) >= 250:
        clarity_pts += 5
    if crawl.get("canonical") and crawl.get("og_complete"):
        clarity_pts += 5

    total = min(100, bot_pts + llms_pts + schema_pts + sm_pts + clarity_pts)
    grade = "A+" if total >= 95 else ("A" if total >= 88 else ("B" if total >= 74 else ("C" if total >= 55 else "D")))
    return {
        "score": total,
        "grade": grade,
        "blocked_bots": blocked_bots,
        "explicit_ai_bots_allowed": explicit_allowed,
        "breakdown": {
            "ai_crawlers": bot_pts,
            "llms_txt": llms_pts,
            "schema_graph": schema_pts,
            "sitemap_indexing": sm_pts,
            "answer_clarity": clarity_pts,
        },
    }


def crawl_site_signals(url: str, crawl_internal: bool = True) -> dict[str, Any]:
    """Crawl target URL, robots.txt, sitemap.xml, llms.txt, and up to 10 internal pages."""
    norm_url = _normalize_url(url)
    parsed = urllib.parse.urlparse(norm_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"

    status, final_url, headers, body = _fetch_text(norm_url)
    html_bytes = len(body.encode("utf-8"))
    word_count = _visible_word_count(body) if status == 200 else 0

    m_title = re.search(r"<title[^>]*>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
    title = html.unescape(re.sub(r"\s+", " ", m_title.group(1)).strip()) if m_title else ""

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

    canonical = ""
    for m_link in re.finditer(r"<link\b[^>]*>", body, re.IGNORECASE):
        tag = m_link.group(0)
        if _extract_attr(tag, "rel").lower() == "canonical":
            canonical = _extract_attr(tag, "href")
            break

    h1s = [
        html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).strip()
        for m in re.finditer(r"<h1\b[^>]*>(.*?)</h1>", body, re.IGNORECASE | re.DOTALL)
    ]
    h1s = [re.sub(r"\s+", " ", h) for h in h1s if h.strip()]

    img_tags = re.findall(r"<img\b[^>]*>", body, re.IGNORECASE)
    imgs_missing_alt = sum(
        1 for tag in img_tags if not re.search(r"\balt\s*=", tag, re.IGNORECASE)
    )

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

    robots_status, _, _, robots_body = _fetch_text(f"{origin}/robots.txt", timeout=10)
    robots_ok = robots_status == 200 and len(robots_body.strip()) > 0
    robots_has_sitemap = bool(re.search(r"^sitemap:\s*https?://", robots_body, re.IGNORECASE | re.MULTILINE))
    ai_bot_matrix = _parse_robots_matrix(robots_body if robots_ok else "")
    ai_bots_blocked = any(st == "blocked" for st in ai_bot_matrix.values())

    sitemap_url = f"{origin}/sitemap.xml"
    sm_status, _, _, sm_body = _fetch_text(sitemap_url, timeout=10)
    if sm_status != 200 or "<loc>" not in sm_body.lower():
        alt_status, _, _, alt_body = _fetch_text(f"{origin}/sitemap-index.xml", timeout=10)
        if alt_status == 200 and "<loc>" in alt_body.lower():
            sitemap_url = f"{origin}/sitemap-index.xml"
            sm_status, sm_body = alt_status, alt_body
    sitemap_locs: list[str] = []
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
                            sitemap_locs.extend(el.text.strip() for el in c_root.iter() if el.tag.endswith("loc") and el.text)
                        except Exception:
                            sitemap_locs.extend(re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", c_body, re.IGNORECASE))
            else:
                sitemap_locs = [el.text.strip() for el in root.iter() if el.tag.endswith("loc") and el.text]
        except Exception:
            sitemap_locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sm_body, re.IGNORECASE)
    sitemap_urls = len(sitemap_locs)

    llms_status, _, _, llms_body = _fetch_text(f"{origin}/llms.txt", timeout=8)
    has_llms_txt = llms_status == 200 and len(llms_body.strip()) > 30 and "<html" not in llms_body[:200].lower()

    local_types = {
        "LocalBusiness", "ProfessionalService", "HomeAndConstructionBusiness",
        "RoofingContractor", "Plumber", "HVACBusiness", "AutoRepair", "Dentist",
        "LegalService", "MedicalBusiness", "Restaurant", "Electrician",
    }
    has_local_schema = any(t in local_types for t in schema_types)

    subpages = (
        crawl_subpages(origin, final_url, title, sitemap_locs, body, max_pages=10)
        if crawl_internal and status == 200
        else {
            "pages_crawled": 1,
            "broken_count": 0,
            "broken_urls": [],
            "redirect_count": 0,
            "duplicate_title_count": 0,
            "missing_meta_desc_count": 0,
            "missing_h1_count": 0,
            "thin_page_count": 0,
            "sample_pages": [],
        }
    )

    result: dict[str, Any] = {
        "input_url": norm_url,
        "final_url": final_url,
        "origin": origin,
        "host": parsed.netloc,
        "http_status": status,
        "html_bytes": html_bytes,
        "word_count": word_count,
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
        "ai_bot_matrix": ai_bot_matrix,
        "sitemap_url": sitemap_url,
        "sitemap_ok": sm_status == 200 and sitemap_urls > 0,
        "sitemap_url_count": sitemap_urls,
        "security_headers": {
            "hsts": "strict-transport-security" in headers,
            "x_frame_options": "x-frame-options" in headers,
            "x_content_type_options": "x-content-type-options" in headers,
        },
        "subpages": subpages,
    }
    result["ai_readiness"] = compute_ai_readiness(result)
    return result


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


def auto_detect_gsc_site(host: str) -> str:
    """Match target domain against locally verified Google Search Console properties."""
    clean = host.lower().removeprefix("www.")
    try:
        res = gsc_list_sites()
        sites = [s.get("siteUrl", "") for s in (res.get("sites") or [])]
    except Exception:
        return ""
    if f"sc-domain:{clean}" in sites:
        return f"sc-domain:{clean}"
    for candidate in (f"https://{host.lower()}/", f"https://{clean}/", f"https://www.{clean}/"):
        if candidate in sites:
            return candidate
    parts = clean.split(".")
    if len(parts) > 2:
        apex = ".".join(parts[-2:])
        if f"sc-domain:{apex}" in sites:
            return f"sc-domain:{apex}"
    return ""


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


def compute_before_after_diff(before_json_path: str, current_crawl: dict[str, Any], current_lh: dict[str, Any]) -> dict[str, Any] | None:
    """Load an earlier FoundFast audit JSON and compute exact Before -> After lift."""
    p = Path(before_json_path).expanduser()
    if not p.is_file():
        return None
    try:
        prev = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None

    prev_sc = (prev.get("lighthouse") or {}).get("scores") or {}
    cur_sc = (current_lh or {}).get("scores") or {}
    prev_cwv = (prev.get("lighthouse") or {}).get("cwv") or {}
    cur_cwv = (current_lh or {}).get("cwv") or {}
    prev_ai = ((prev.get("crawl") or {}).get("ai_readiness") or {}).get("score")
    if prev_ai is None:
        prev_ai = compute_ai_readiness(prev.get("crawl") or {}).get("score", 0)
    cur_ai = (current_crawl.get("ai_readiness") or {}).get("score", 0)

    return {
        "before_date": prev.get("generated_on", "Prior"),
        "perf_before": int(prev_sc.get("performance", 0)),
        "perf_after": int(cur_sc.get("performance", 0)),
        "perf_delta": int(cur_sc.get("performance", 0)) - int(prev_sc.get("performance", 0)),
        "a11y_before": int(prev_sc.get("accessibility", 0)),
        "a11y_after": int(cur_sc.get("accessibility", 0)),
        "a11y_delta": int(cur_sc.get("accessibility", 0)) - int(prev_sc.get("accessibility", 0)),
        "seo_before": int(prev_sc.get("seo", 0)),
        "seo_after": int(cur_sc.get("seo", 0)),
        "seo_delta": int(cur_sc.get("seo", 0)) - int(prev_sc.get("seo", 0)),
        "ai_before": int(prev_ai),
        "ai_after": int(cur_ai),
        "ai_delta": int(cur_ai) - int(prev_ai),
        "lcp_before": str(prev_cwv.get("lcp", "—")),
        "lcp_after": str(cur_cwv.get("lcp", "—")),
        "payload_before_kib": int(prev_cwv.get("transfer_kib", 0)),
        "payload_after_kib": int(cur_cwv.get("transfer_kib", 0)),
        "payload_delta_kib": int(cur_cwv.get("transfer_kib", 0)) - int(prev_cwv.get("transfer_kib", 0)),
    }


def build_roadmap(crawl: dict[str, Any], lh: dict[str, Any], gsc: dict[str, Any] | None) -> list[dict[str, str]]:
    """Synthesize concrete, prioritized 30-day actions strictly from observed telemetry."""
    items: list[dict[str, str]] = []
    scores = lh.get("scores", {}) if lh.get("ok") else {}
    cwv = lh.get("cwv", {}) if lh.get("ok") else {}
    sub = crawl.get("subpages") or {}
    ai = crawl.get("ai_readiness") or {}

    if crawl["html_bytes"] < 3000:
        items.append({
            "priority": "P0",
            "area": "Indexation",
            "action": f"Expand thin HTML shell ({crawl['html_bytes']:,} B) with crawlable above-the-fold copy to prevent 'Crawled - currently not indexed'.",
        })
    if sub.get("broken_count", 0) > 0:
        items.append({
            "priority": "P0",
            "area": "Broken Pages",
            "action": f"Fix {sub['broken_count']} broken internal URL(s) detected in multi-page crawl ({', '.join(sub.get('broken_urls', [])[:2])}).",
        })
    if not crawl["sitemap_ok"] or not crawl["robots_ok"]:
        items.append({
            "priority": "P0",
            "area": "Crawlability",
            "action": "Publish valid XML sitemap.xml and frontier-crawler robots.txt (Googlebot, GPTBot, ClaudeBot, PerplexityBot) and submit in Search Console.",
        })
    if crawl["ai_bots_blocked"]:
        blocked = ", ".join(ai.get("blocked_bots") or ["AI bots"])
        items.append({
            "priority": "P0",
            "area": "AI Search",
            "action": f"Unblock {blocked} in robots.txt so ChatGPT Search, Claude, and Perplexity can crawl and cite your pages.",
        })
    if scores.get("performance", 100) < 90:
        items.append({
            "priority": "P0",
            "area": "Mobile Speed",
            "action": f"Lift Mobile Lighthouse Performance from {scores['performance']} to 90+ (LCP {cwv.get('lcp')}, TBT {cwv.get('tbt')}, payload {cwv.get('transfer_kib', 0):,} KiB) via WebP conversion, non-blocking fonts, and JS splitting.",
        })

    if not crawl["has_llms_txt"]:
        items.append({
            "priority": "P1",
            "area": "AI Manifest",
            "action": "Publish /llms.txt summarizing core services, pricing structure, service area, and canonical URLs for AI answer engines.",
        })
    if not crawl["has_faq_schema"] or len(crawl["schema_types"]) < 2:
        items.append({
            "priority": "P1",
            "area": "Schema / GEO",
            "action": "Add a unified Schema.org @graph (LocalBusiness / Service + FAQPage + BreadcrumbList) so Google AI Overviews extract your exact answers.",
        })
    if sub.get("duplicate_title_count", 0) > 0 or sub.get("missing_meta_desc_count", 0) > 0:
        items.append({
            "priority": "P1",
            "area": "Multi-Page SEO",
            "action": f"Resolve {sub.get('duplicate_title_count', 0)} duplicate title(s) and {sub.get('missing_meta_desc_count', 0)} page(s) missing meta descriptions across crawled URLs.",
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
            "action": f"Close Accessibility gaps (score {scores.get('accessibility', '—')}, {crawl['imgs_missing_alt']} images missing alt) for WCAG AA compliance.",
        })
    if not crawl["og_complete"]:
        items.append({
            "priority": "P1",
            "area": "Social Cards",
            "action": "Add complete OpenGraph (1200x630 og:image) and Twitter summary_large_image headers for rich link previews.",
        })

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
        "action": "Ship 2-3 dedicated Compact Keyword service pages, cross-link from homepage & footer, and fan out via IndexNow to Bing, ChatGPT Search & Perplexity.",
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
        return "#059669"
    if val >= 70:
        return "#B45309"
    return "#B91C1C"


def _fmt_delta(delta: int, invert: bool = False) -> str:
    good = (delta < 0) if invert else (delta > 0)
    sign = "+" if delta > 0 else ""
    color = "#34D399" if good else ("#F87171" if delta != 0 else "#94A3B8")
    return f'<span style="color:{color};font-weight:700">{sign}{delta}</span>'


def _render_html(report: dict[str, Any], brand: str = "foundfast", offer_url_override: str = "") -> str:
    crawl = report["crawl"]
    lh = report["lighthouse"]
    gsc = report.get("gsc")
    comp = report.get("competitor")
    diff = report.get("comparison")
    roadmap = report["roadmap"]
    scores = lh.get("scores", {"performance": 0, "accessibility": 0, "best_practices": 0, "seo": 0})
    cwv = lh.get("cwv", {})
    ai = crawl.get("ai_readiness") or {"score": 0, "grade": "—", "blocked_bots": []}
    sub = crawl.get("subpages") or {"pages_crawled": 1, "broken_count": 0, "duplicate_title_count": 0, "missing_meta_desc_count": 0}
    prof = BRAND_PROFILES.get(brand.lower(), BRAND_PROFILES["foundfast"])
    qr_target = offer_url_override.strip() or prof["offer_url"]
    qr_svg = _generate_qr_svg(qr_target)

    def badge(ok: bool, good: str = "PASS", bad: str = "FIX") -> str:
        cls = "pill-ok" if ok else "pill-warn"
        return f'<span class="{cls}">{good if ok else bad}</span>'

    # Optional Before -> After Proof Strip on Page 1
    diff_strip = ""
    if diff:
        diff_strip = f"""
        <div class="proof-strip">
          <div><span class="proof-kicker">BEFORE &rarr; AFTER SPRINT PROOF ({html.escape(diff['before_date'])} &rarr; {html.escape(report['generated_on'])})</span></div>
          <div class="proof-metrics">
            <span>Perf: {diff['perf_before']}&rarr;<strong>{diff['perf_after']}</strong> ({_fmt_delta(diff['perf_delta'])})</span>
            <span>SEO: {diff['seo_before']}&rarr;<strong>{diff['seo_after']}</strong> ({_fmt_delta(diff['seo_delta'])})</span>
            <span>AI: {diff['ai_before']}&rarr;<strong>{diff['ai_after']}</strong> ({_fmt_delta(diff['ai_delta'])})</span>
            <span>LCP: {html.escape(diff['lcp_before'])}&rarr;<strong>{html.escape(diff['lcp_after'])}</strong></span>
            <span>Payload: {diff['payload_before_kib']:,}&rarr;<strong>{diff['payload_after_kib']:,} KiB</strong></span>
          </div>
        </div>
        """

    # Lighthouse opportunity rows
    opp_rows = ""
    opps = lh.get("opportunities", [])[:5]
    if opps:
        for op in opps:
            sav = html.escape(op.get("savings") or f"Score {op.get('score')}/100")
            opp_rows += f"<tr><td>{html.escape(op['title'])}</td><td class='mono right'>{sav}</td></tr>"
    else:
        opp_rows = "<tr><td colspan='2' class='muted'>All core mobile speed &amp; technical audits passed (&ge; 90). Focus shifts to GEO prompt answers &amp; new Compact Keyword landing pages.</td></tr>"

    # AI Bot chips
    bot_matrix = crawl.get("ai_bot_matrix") or {}
    bot_chips = " ".join(
        f'<span class="{"pill-warn" if bot_matrix.get(b) == "blocked" else "pill-ok"}" style="margin-right:3px">{html.escape(b)}: {("BLOCKED" if bot_matrix.get(b) == "blocked" else "OK")}</span>'
        for b in AI_BOTS[:6]
    )

    # Optional Competitor Benchmark Card (Page 2)
    comp_section = ""
    if comp and comp.get("crawl"):
        cc = comp["crawl"]
        clh = comp.get("lighthouse") or {}
        csc = clh.get("scores") or {}
        ccwv = clh.get("cwv") or {}
        cai = (cc.get("ai_readiness") or {}).get("score", 0)
        comp_section = f"""
        <div class="card">
          <div class="card-kicker">HEAD-TO-HEAD COMPETITOR BENCHMARK &bull; LIVE LIGHTHOUSE &amp; AI VISIBILITY</div>
          <h3>{html.escape(crawl['host'])} vs. {html.escape(cc['host'])}</h3>
          <table class="data-table">
            <thead>
              <tr><th>Metric</th><th class="right">{html.escape(crawl['host'])}</th><th class="right">{html.escape(cc['host'])}</th><th class="right">Edge</th></tr>
            </thead>
            <tbody>
              <tr><td>Mobile Performance</td><td class="mono right">{scores['performance']}</td><td class="mono right">{csc.get('performance', 0)}</td><td class="mono right">{scores['performance'] - csc.get('performance', 0):+d}</td></tr>
              <tr><td>Technical SEO</td><td class="mono right">{scores['seo']}</td><td class="mono right">{csc.get('seo', 0)}</td><td class="mono right">{scores['seo'] - csc.get('seo', 0):+d}</td></tr>
              <tr><td>AI / GEO Readiness</td><td class="mono right">{ai['score']}</td><td class="mono right">{cai}</td><td class="mono right">{ai['score'] - cai:+d}</td></tr>
              <tr><td>LCP / Payload</td><td class="mono right">{html.escape(str(cwv.get('lcp', '—')))} / {cwv.get('transfer_kib', 0):,} KiB</td><td class="mono right">{html.escape(str(ccwv.get('lcp', '—')))} / {ccwv.get('transfer_kib', 0):,} KiB</td><td class="mono right">{'FASTER' if cwv.get('transfer_kib', 0) <= ccwv.get('transfer_kib', 0) else 'HEAVIER'}</td></tr>
              <tr><td>Sitemap URLs &amp; /llms.txt</td><td class="mono right">{crawl['sitemap_url_count']} / {'YES' if crawl['has_llms_txt'] else 'NO'}</td><td class="mono right">{cc['sitemap_url_count']} / {'YES' if cc['has_llms_txt'] else 'NO'}</td><td class="mono right">{'AHEAD' if ai['score'] >= cai else 'BEHIND'}</td></tr>
            </tbody>
          </table>
        </div>
        """

    # GSC prompt rows (Page 2)
    gsc_section = ""
    if gsc and gsc.get("ok") and (gsc.get("prompts_8plus") or gsc.get("prompts_5to7")):
        max_rows = 4 if comp_section else 6
        combined = list(gsc.get("prompts_8plus", []))[:max_rows]
        if len(combined) < max_rows:
            combined.extend(list(gsc.get("prompts_5to7", []))[: max_rows - len(combined)])
        rows_html = ""
        for r in combined:
            q = html.escape(r["query"][:88] + ("…" if len(r["query"]) > 88 else ""))
            pg = html.escape(r["page"].replace("https://", "").replace("http://", "")[:44])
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
    elif not comp_section:
        gsc_section = f"""
        <div class="card">
          <div class="card-kicker">PHASE 1 SEARCH CONSOLE GEO PROTOCOL &bull; REGEX ^(\\S+\\s+){{7,}}\\S+$</div>
          <h3>How We Unlock Your Hidden AI Search &amp; 0-Click Buyer Questions</h3>
          <p class="body-copy">
            Grant read-only Google Search Console viewer access (zero passwords required) and we run our custom regex filter (<code>^(\\S+\\s+){{7,}}\\S+$</code>) across 90–180 days of search telemetry to harvest every 8+ word buyer question your site already ranks for with 0 clicks — then inject direct 2–3 sentence answers and synced <code>FAQPage</code> JSON-LD onto each page.
          </p>
          <div class="mini-grid">
            <div class="mini-box"><strong>Current Homepage Title ({crawl['title_len']} chars)</strong><span>{html.escape(crawl['title'] or 'Missing <title> tag')}</span></div>
            <div class="mini-box"><strong>Current Primary H1 ({crawl['h1_count']} found)</strong><span>{html.escape(crawl['h1_first'] or 'Missing <h1> heading')}</span></div>
          </div>
        </div>
        """

    road_html = ""
    for item in roadmap[: (5 if comp_section else 7)]:
        p = item["priority"]
        pcls = "prio-p0" if p == "P0" else ("prio-p1" if p == "P1" else "prio-p2")
        road_html += (
            f"<div class='road-item'>"
            f"<span class='prio {pcls}'>{p}</span>"
            f"<div class='road-body'><strong>{html.escape(item['area'])}:</strong> {html.escape(item['action'])}</div>"
            f"</div>"
        )

    schema_list = ", ".join(crawl["schema_types"][:6]) if crawl["schema_types"] else "None detected"
    tier_label = "DEEP GSC + LIGHTHOUSE AUDIT" if (gsc and gsc.get("ok")) else "PUBLIC SNAPSHOT DIAGNOSTIC"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>FoundFast Audit — {html.escape(crawl['host'])}</title>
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
      width: 8.5in; height: 11in; padding: 0.40in 0.46in 0.36in;
      position: relative; display: flex; flex-direction: column; justify-content: space-between;
      background: var(--paper); overflow: hidden; page-break-after: always;
    }}
    .page:last-child {{ page-break-after: auto; }}
    .top-bar {{ position: absolute; top: 0; left: 0; right: 0; height: 5px;
      background: linear-gradient(90deg, #05060A 0%, #2563EB 60%, #10B981 100%); }}
    .header {{ display: flex; justify-content: space-between; align-items: center;
      padding-bottom: 9px; border-bottom: 1px solid var(--rule); margin-bottom: 12px; }}
    .brand {{ display: flex; align-items: center; gap: 10px; }}
    .mark {{ width: 28px; height: 28px; border-radius: 6px; background: var(--ink); color: #34D399;
      display: flex; align-items: center; justify-content: center; font-family: 'JetBrains Mono', monospace; font-weight: 700; font-size: 12px; }}
    .brand-title {{ font-size: 13.5px; font-weight: 800; letter-spacing: -0.02em; }}
    .brand-sub {{ font-family: 'JetBrains Mono', monospace; font-size: 8.3px; letter-spacing: 0.11em; color: var(--soft); text-transform: uppercase; }}
    .meta-pill {{ font-family: 'JetBrains Mono', monospace; font-size: 8.4px; font-weight: 700; color: var(--emerald);
      background: var(--emerald-soft); border: 1px solid rgba(5,150,105,0.28); padding: 4px 9px; border-radius: 6px; }}
    .hero {{ margin-bottom: 11px; }}
    .eyebrow {{ font-family: 'JetBrains Mono', monospace; font-size: 8.5px; font-weight: 700; letter-spacing: 0.14em;
      text-transform: uppercase; color: var(--gold); margin-bottom: 3px; }}
    h1 {{ font-size: 24px; font-weight: 800; letter-spacing: -0.035em; line-height: 1.1; }}
    h1 em {{ font-style: normal; color: #2563EB; }}
    .hero-sub {{ margin-top: 4px; font-size: 10.5px; color: var(--muted); line-height: 1.38; }}
    .scores-grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; margin-bottom: 10px; }}
    .score-card {{ background: var(--white); border: 1px solid var(--rule); border-radius: 9px; padding: 9px 8px; text-align: center; }}
    .score-val {{ font-size: 26px; font-weight: 800; letter-spacing: -0.04em; line-height: 1; }}
    .score-lbl {{ font-family: 'JetBrains Mono', monospace; font-size: 7.8px; font-weight: 700; text-transform: uppercase;
      letter-spacing: 0.08em; color: var(--soft); margin-top: 5px; }}
    .cwv-strip {{ display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; background: var(--ink); color: var(--paper);
      border-radius: 9px; padding: 8px 10px; margin-bottom: 10px; }}
    .cwv-cell {{ text-align: center; }}
    .cwv-cell strong {{ display: block; font-size: 12.8px; font-weight: 800; color: var(--gold-bright); }}
    .cwv-cell span {{ font-family: 'JetBrains Mono', monospace; font-size: 7.5px; color: #CBD5E1; letter-spacing: 0.08em; text-transform: uppercase; }}
    .proof-strip {{ background: #0B192C; color: #F8FAFC; border-radius: 8px; padding: 7px 12px; margin-bottom: 10px; border-left: 4px solid #34D399; }}
    .proof-kicker {{ font-family: 'JetBrains Mono', monospace; font-size: 7.8px; font-weight: 700; letter-spacing: 0.12em; color: #34D399; }}
    .proof-metrics {{ display: flex; justify-content: space-between; gap: 8px; margin-top: 3px; font-family: 'JetBrains Mono', monospace; font-size: 9px; }}
    .card {{ background: var(--white); border: 1px solid var(--rule); border-radius: 10px; padding: 10px 13px; margin-bottom: 10px; }}
    .card-kicker {{ font-family: 'JetBrains Mono', monospace; font-size: 8px; font-weight: 700; letter-spacing: 0.13em;
      text-transform: uppercase; color: var(--gold); margin-bottom: 3px; }}
    .card h3 {{ font-size: 13px; font-weight: 800; letter-spacing: -0.015em; margin-bottom: 7px; }}
    .body-copy {{ font-size: 10px; line-height: 1.44; color: var(--muted); margin-bottom: 8px; }}
    code {{ font-family: 'JetBrains Mono', monospace; font-size: 9.2px; background: var(--paper); padding: 1px 4px; border-radius: 3px; }}
    .hygiene-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 5px 14px; }}
    .h-row {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 3.5px 0; border-bottom: 1px solid #EFECE3; font-size: 9.8px; }}
    .h-row:nth-last-child(-n+2) {{ border-bottom: none; }}
    .h-val {{ color: var(--muted); font-size: 9.2px; }}
    .pill-ok {{ font-family: 'JetBrains Mono', monospace; font-size: 7.6px; font-weight: 700; color: var(--emerald); background: var(--emerald-soft); padding: 2px 5px; border-radius: 4px; display: inline-block; }}
    .pill-warn {{ font-family: 'JetBrains Mono', monospace; font-size: 7.6px; font-weight: 700; color: var(--warn); background: var(--warn-soft); padding: 2px 5px; border-radius: 4px; display: inline-block; }}
    .data-table {{ width: 100%; border-collapse: collapse; font-size: 9.6px; }}
    .data-table th {{ text-align: left; font-family: 'JetBrains Mono', monospace; font-size: 7.8px; letter-spacing: 0.09em;
      text-transform: uppercase; color: var(--soft); border-bottom: 1.5px solid var(--rule); padding: 3px 4px 4px; }}
    .data-table td {{ padding: 4.5px 4px; border-bottom: 1px solid #EFECE3; vertical-align: top; color: var(--ink); }}
    .data-table tr:last-child td {{ border-bottom: none; }}
    .sub-url {{ font-family: 'JetBrains Mono', monospace; font-size: 7.8px; color: var(--soft); margin-top: 1px; }}
    .mono {{ font-family: 'JetBrains Mono', monospace; font-size: 9px; }}
    .right {{ text-align: right; }}
    .muted {{ color: var(--soft); }}
    .mini-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
    .mini-box {{ background: var(--paper); border: 1px solid var(--rule); border-radius: 7px; padding: 7px 9px; }}
    .mini-box strong {{ display: block; font-family: 'JetBrains Mono', monospace; font-size: 7.8px; text-transform: uppercase; color: var(--soft); margin-bottom: 2px; }}
    .mini-box span {{ font-size: 9.6px; color: var(--ink); font-weight: 600; }}
    .road-list {{ display: flex; flex-direction: column; gap: 6px; }}
    .road-item {{ display: flex; align-items: flex-start; gap: 8px; font-size: 9.9px; line-height: 1.38; }}
    .prio {{ font-family: 'JetBrains Mono', monospace; font-size: 7.8px; font-weight: 700; padding: 2px 6px; border-radius: 4px; flex-shrink: 0; margin-top: 1px; }}
    .prio-p0 {{ background: #FEE2E2; color: #991B1B; }}
    .prio-p1 {{ background: var(--warn-soft); color: #92400E; }}
    .prio-p2 {{ background: var(--emerald-soft); color: var(--emerald); }}
    .road-body {{ color: var(--muted); }}
    .road-body strong {{ color: var(--ink); }}
    .offer-band {{ background: var(--ink); color: var(--paper); border-radius: 10px; padding: 12px 15px;
      display: flex; align-items: center; justify-content: space-between; gap: 14px; }}
    .offer-left {{ flex: 1; }}
    .offer-eyebrow {{ font-family: 'JetBrains Mono', monospace; font-size: 8.2px; font-weight: 700; letter-spacing: 0.13em; color: var(--gold-bright); text-transform: uppercase; margin-bottom: 3px; }}
    .offer-left h4 {{ font-size: 14.5px; font-weight: 800; letter-spacing: -0.02em; margin-bottom: 3px; }}
    .offer-left p {{ font-size: 9.6px; line-height: 1.38; color: #CBD5E1; }}
    .offer-contact {{ margin-top: 5px; font-family: 'JetBrains Mono', monospace; font-size: 9.3px; font-weight: 700; color: var(--gold-bright); }}
    .qr-wrap {{ background: var(--white); border-radius: 8px; padding: 5px; width: 74px; height: 74px; flex-shrink: 0; display: flex; align-items: center; justify-content: center; }}
    .qr-wrap svg {{ width: 64px; height: 64px; display: block; }}
    .page-foot {{ display: flex; justify-content: space-between; font-family: 'JetBrains Mono', monospace; font-size: 7.8px;
      color: var(--soft); border-top: 1px solid var(--rule); padding-top: 6px; }}
  </style>
</head>
<body>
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
        <div class="meta-pill">{tier_label} &bull; {html.escape(report['generated_on'])}</div>
      </header>

      <div class="hero">
        <div class="eyebrow">Live Site Diagnostic &bull; {html.escape(crawl['final_url'])}</div>
        <h1>Speed &amp; AI Visibility Audit for <em>{html.escape(crawl['host'])}</em></h1>
        <p class="hero-sub">
          Live measurements from Mobile Google Lighthouse, {sub['pages_crawled']}-page internal crawl, AI bot crawler rules, Schema.org graph inspection, and Search Console telemetry.
        </p>
      </div>

      <div class="scores-grid">
        <div class="score-card"><div class="score-val" style="color:{_score_color(scores['performance'])}">{scores['performance']}</div><div class="score-lbl">Mobile Perf</div></div>
        <div class="score-card"><div class="score-val" style="color:{_score_color(scores['accessibility'])}">{scores['accessibility']}</div><div class="score-lbl">Accessibility</div></div>
        <div class="score-card"><div class="score-val" style="color:{_score_color(scores['best_practices'])}">{scores['best_practices']}</div><div class="score-lbl">Best Practices</div></div>
        <div class="score-card"><div class="score-val" style="color:{_score_color(scores['seo'])}">{scores['seo']}</div><div class="score-lbl">Technical SEO</div></div>
        <div class="score-card"><div class="score-val" style="color:{_score_color(ai['score'])}">{ai['score']}</div><div class="score-lbl">AI Readiness ({html.escape(ai['grade'])})</div></div>
      </div>

      <div class="cwv-strip">
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('fcp', '—')))}</strong><span>FCP</span></div>
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('lcp', '—')))}</strong><span>LCP</span></div>
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('tbt', '—')))}</strong><span>TBT</span></div>
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('cls', '—')))}</strong><span>CLS</span></div>
        <div class="cwv-cell"><strong>{html.escape(str(cwv.get('si', '—')))}</strong><span>Speed Index</span></div>
        <div class="cwv-cell"><strong>{cwv.get('transfer_kib', 0):,} KiB</strong><span>Payload</span></div>
      </div>

      {diff_strip}

      <div class="card">
        <div class="card-kicker">MULTI-PAGE CRAWL ({sub['pages_crawled']} URLS), AI CRAWLER MATRIX &amp; SCHEMA.ORG</div>
        <h3>Technical SEO &amp; AI Citation Hygiene</h3>
        <div class="hygiene-grid">
          <div class="h-row"><span>HTTP Status &amp; Copy Depth</span><span class="h-val">{crawl['http_status']} &bull; {crawl.get('word_count', 0):,} words {badge(crawl['http_status'] == 200 and crawl['html_bytes'] >= 3000)}</span></div>
          <div class="h-row"><span>Broken Links / Redirects</span><span class="h-val">{sub['broken_count']} broken &bull; {sub['redirect_count']} redir {badge(sub['broken_count'] == 0)}</span></div>
          <div class="h-row"><span>Title &amp; Meta Description</span><span class="h-val">{crawl['title_len']}c / {crawl['meta_description_len']}c {badge(30 <= crawl['title_len'] <= 62 and 110 <= crawl['meta_description_len'] <= 165)}</span></div>
          <div class="h-row"><span>Duplicate Titles / Thin Pages</span><span class="h-val">{sub['duplicate_title_count']} dup &bull; {sub['thin_page_count']} thin {badge(sub['duplicate_title_count'] == 0)}</span></div>
          <div class="h-row"><span>Primary H1 &amp; Missing Alt</span><span class="h-val">{crawl['h1_count']} H1 &bull; {crawl['imgs_missing_alt']} no-alt {badge(crawl['h1_count'] == 1 and crawl['imgs_missing_alt'] == 0)}</span></div>
          <div class="h-row"><span>XML Sitemap &amp; Canonical</span><span class="h-val">{crawl['sitemap_url_count']} URLs {badge(crawl['sitemap_ok'] and bool(crawl['canonical']))}</span></div>
          <div class="h-row"><span>AI Manifest (/llms.txt)</span><span class="h-val">{badge(crawl.get('has_llms_txt', False))}</span></div>
          <div class="h-row"><span>FAQPage &amp; Entity Schema</span><span class="h-val">{badge(crawl['has_faq_schema'] and len(crawl['schema_types']) >= 2)}</span></div>
        </div>
        <div style="margin-top:7px;font-size:8.6px;color:var(--soft);line-height:1.5">
          <strong>AI Bots:</strong> {bot_chips}<br />
          <strong>JSON-LD Schema Types:</strong> {html.escape(schema_list)}
        </div>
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

      {comp_section}
      {gsc_section}

      <div class="card">
        <div class="card-kicker">PRIORITIZED ACTION CHECKLIST &bull; P0 CRITICAL TO P2 GROWTH</div>
        <h3>Recommended 30-Day Execution Plan</h3>
        <div class="road-list">{road_html}</div>
      </div>

      <div class="offer-band">
        <div class="offer-left">
          <div class="offer-eyebrow">100% Audit Credit Guarantee &bull; Zero Monthly Retainers</div>
          <h4>Want Every Fix Implemented Live? $495 Sprint ($346 After Credit)</h4>
          <p>
            Hand this roadmap straight to your developer — or apply 100% of your $149 Audit fee toward our Done-For-You Speed &amp; Search Sprint within 30 days. We engineer 90–100 Mobile Lighthouse scores, deploy Schema.org @graph &amp; /llms.txt, fan out to Google + Bing/ChatGPT IndexNow, and deliver a verified Before/After Proof PDF.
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


def discover_competitors(url: str, max_results: int = 5) -> dict[str, Any]:
    """Auto-discover organic competing domains from a target site's title/H1 via DuckDuckGo HTML lite."""
    crawl = crawl_site_signals(url, crawl_internal=False)
    target_host = crawl["host"].lower().removeprefix("www.")
    raw_seed = f"{crawl.get('h1_first', '')} {crawl.get('title', '')}"
    brand_tokens = {p for p in re.split(r"[^a-z0-9]+", target_host.split(".")[0]) if len(p) > 2}
    stop = {
        "the", "and", "for", "with", "your", "our", "from", "that", "this", "get", "free",
        "best", "top", "home", "welcome", "official", "site", "online", "all", "into", "more",
        "load", "every", "cited", "milliseconds",
    }
    words = [
        w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", raw_seed)
        if w.lower() not in stop and w.lower() not in brand_tokens
    ]
    seen_w: set[str] = set()
    query_terms: list[str] = []
    for w in words:
        if w not in seen_w:
            seen_w.add(w)
            query_terms.append(w)
        if len(query_terms) >= 6:
            break
    query = " ".join(query_terms) or target_host

    skip_domains = {
        "duckduckgo.com", "google.com", "youtube.com", "facebook.com", "instagram.com",
        "linkedin.com", "twitter.com", "x.com", "yelp.com", "reddit.com", "wikipedia.org",
        "amazon.com", "tiktok.com", "pinterest.com", "bbb.org", "angi.com", "thumbtack.com",
        "clutch.co", "g2.com", "trustpilot.com", "github.com", "medium.com", "forbes.com",
    }
    found: list[dict[str, str]] = []
    seen_hosts = {target_host}
    try:
        q_enc = urllib.parse.urlencode({"q": query})
        req = urllib.request.Request(
            f"https://html.duckduckgo.com/html/?{q_enc}",
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            page = resp.read().decode("utf-8", errors="replace")
        for m in re.finditer(r'class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page, re.IGNORECASE | re.DOTALL):
            href = html.unescape(m.group(1))
            title_txt = html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))).strip()
            if "uddg=" in href:
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                href = qs.get("uddg", [href])[0]
            p = urllib.parse.urlparse(href)
            h = p.netloc.lower().removeprefix("www.")
            if not h or h in seen_hosts or any(h == sd or h.endswith("." + sd) for sd in skip_domains):
                continue
            seen_hosts.add(h)
            found.append({"host": h, "url": f"{p.scheme or 'https'}://{p.netloc}/", "title": re.sub(r"\s+", " ", title_txt)[:90]})
            if len(found) >= max_results:
                break
    except Exception as exc:
        return {"ok": False, "target": target_host, "query": query, "competitors": [], "error": str(exc)}

    return {"ok": True, "target": target_host, "query": query, "count": len(found), "competitors": found}


def generate_client_audit_pdf(
    url: str,
    gsc_site: str = "",
    out_dir: str | None = None,
    days: int = 90,
    skip_lighthouse: bool = False,
    brand: str = "foundfast",
    offer_url: str = "",
    competitor_url: str = "",
    auto_competitor: bool = False,
    compare_before: str = "",
    client_email: str = "",
    tier: str = "",
    auto_gsc: bool = True,
) -> dict[str, Any]:
    """Run live multi-page crawl + sequential Lighthouse (+ optional GSC, Competitor, Before/After) and render a 2-page PDF."""
    crawl = crawl_site_signals(url, crawl_internal=True)

    resolved_comp = competitor_url.strip()
    if not resolved_comp and auto_competitor:
        disc = discover_competitors(crawl["final_url"], max_results=3)
        if disc.get("competitors"):
            resolved_comp = disc["competitors"][0]["url"]

    # Run Mobile Lighthouse sequentially (never parallel Chrome instances) to eliminate CPU throttling noise
    lh = (
        {"ok": True, "scores": {"performance": 0, "accessibility": 0, "best_practices": 0, "seo": 0}, "cwv": {}, "opportunities": []}
        if skip_lighthouse
        else run_lighthouse_mobile(crawl["final_url"])
    )

    comp_data: dict[str, Any] | None = None
    if resolved_comp:
        cc = crawl_site_signals(resolved_comp, crawl_internal=False)
        clh = (
            {"ok": True, "scores": {"performance": 0, "accessibility": 0, "best_practices": 0, "seo": 0}, "cwv": {}, "opportunities": []}
            if skip_lighthouse
            else run_lighthouse_mobile(cc["final_url"])
        )
        comp_data = {"crawl": cc, "lighthouse": clh}

    resolved_gsc = gsc_site.strip()
    if resolved_gsc.lower() == "none":
        resolved_gsc = ""
    elif not resolved_gsc and auto_gsc:
        resolved_gsc = auto_detect_gsc_site(crawl["host"])

    gsc = fetch_gsc_geo_data(resolved_gsc, days=days) if resolved_gsc else None
    comparison = compute_before_after_diff(compare_before, crawl, lh) if compare_before.strip() else None
    roadmap = build_roadmap(crawl, lh, gsc)

    resolved_tier = tier.strip().lower() or (
        "sprint_after" if comparison else ("deep" if (gsc and gsc.get("ok")) else "snapshot")
    )

    today_str = date.today().isoformat()
    report = {
        "generated_on": today_str,
        "brand": brand,
        "tier": resolved_tier,
        "crawl": crawl,
        "lighthouse": lh,
        "gsc": gsc,
        "competitor": comp_data,
        "comparison": comparison,
        "roadmap": roadmap,
    }

    dest_dir = Path(out_dir).expanduser().resolve() if out_dir else DEFAULT_AUDIT_OUT_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9.-]+", "-", crawl["host"].lower()).strip("-") or "site"
    suffix = "-proof" if comparison else ("-vs" if comp_data else "")
    base_name = f"{slug}-audit-{today_str}{suffix}"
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

    scores = lh.get("scores", {})
    cwv = lh.get("cwv", {})
    ai_score = (crawl.get("ai_readiness") or {}).get("score", 0)
    sub = crawl.get("subpages") or {}

    audit_rec = AuditStore().record_audit(
        domain=crawl["host"],
        url=crawl["final_url"],
        tier=resolved_tier,
        brand=brand,
        perf=scores.get("performance", 0),
        a11y=scores.get("accessibility", 0),
        bp=scores.get("best_practices", 0),
        seo=scores.get("seo", 0),
        ai_score=ai_score,
        lcp=str(cwv.get("lcp", "")),
        tbt=str(cwv.get("tbt", "")),
        cls=str(cwv.get("cls", "")),
        payload_kib=int(cwv.get("transfer_kib", 0) or 0),
        pages_crawled=int(sub.get("pages_crawled", 1) or 1),
        broken_links=int(sub.get("broken_count", 0) or 0),
        competitor_host=(comp_data["crawl"]["host"] if comp_data else ""),
        gsc_site=resolved_gsc,
        pdf_path=str(pdf_path) if pdf_ok else "",
        html_path=str(html_path),
        json_path=str(json_path),
        client_email=client_email,
    )

    return {
        "ok": pdf_ok,
        "audit_id": audit_rec.get("id"),
        "host": crawl["host"],
        "url": crawl["final_url"],
        "tier": resolved_tier,
        "gsc_site": resolved_gsc,
        "pdf_path": str(pdf_path) if pdf_ok else "",
        "html_path": str(html_path),
        "json_path": str(json_path),
        "lighthouse_scores": scores,
        "ai_readiness": crawl.get("ai_readiness"),
        "subpages": {k: v for k, v in sub.items() if k != "sample_pages"},
        "cwv": cwv,
        "competitor": (
            {
                "host": comp_data["crawl"]["host"],
                "scores": (comp_data["lighthouse"] or {}).get("scores", {}),
                "ai_score": (comp_data["crawl"].get("ai_readiness") or {}).get("score", 0),
            }
            if comp_data
            else None
        ),
        "comparison": comparison,
        "roadmap_count": len(roadmap),
        "gsc_prompts_found": len((gsc or {}).get("prompts_8plus", [])) + len((gsc or {}).get("prompts_5to7", [])),
        "error": pdf_error,
    }
