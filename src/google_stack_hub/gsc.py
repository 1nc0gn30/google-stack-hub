"""Google Search Console API client & isolated OAuth helper for Google Stack Hub."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Any

GSC_CONFIG_DIR = Path(
    os.environ.get(
        "GOOGLE_STACK_GSC_CONFIG",
        str(Path.home() / ".config" / "google-stack-hub" / "gsc-gcloud"),
    )
)
GSC_SCOPES = ",".join([
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/webmasters",
])
GSC_BASE = "https://searchconsole.googleapis.com"


def _gsc_env() -> dict[str, str]:
    env = dict(os.environ)
    GSC_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    env["CLOUDSDK_CONFIG"] = str(GSC_CONFIG_DIR)
    adc_path = GSC_CONFIG_DIR / "application_default_credentials.json"
    if adc_path.exists():
        env["GOOGLE_APPLICATION_CREDENTIALS"] = str(adc_path)
    return env


def _adc_metadata() -> dict[str, Any]:
    adc_path = GSC_CONFIG_DIR / "application_default_credentials.json"
    if not adc_path.exists():
        return {"exists": False, "quota_project_id": None}
    try:
        data = json.loads(adc_path.read_text(encoding="utf-8"))
        return {
            "exists": True,
            "type": data.get("type"),
            "quota_project_id": data.get("quota_project_id"),
        }
    except Exception:
        return {"exists": True, "quota_project_id": None}


def _get_access_token() -> tuple[str, str | None]:
    """Return (access_token, quota_project_id) from isolated GSC gcloud config."""
    if not shutil.which("gcloud"):
        raise RuntimeError("gcloud CLI not found. Install Google Cloud SDK first.")
    adc_path = GSC_CONFIG_DIR / "application_default_credentials.json"
    if not adc_path.exists():
        raise RuntimeError(
            "Google Search Console is not authenticated yet. Run: google-stack gsc login"
        )
    r = subprocess.run(
        ["gcloud", "auth", "application-default", "print-access-token"],
        capture_output=True, text=True, timeout=15, env=_gsc_env(),
    )
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f"Failed to get Search Console access token: {(r.stderr or r.stdout).strip()}")
    meta = _adc_metadata()
    quota_proj = meta.get("quota_project_id")
    if not quota_proj:
        r2 = subprocess.run(
            ["gcloud", "config", "get-value", "project"],
            capture_output=True, text=True, timeout=10, env=_gsc_env(),
        )
        val = (r2.stdout or "").strip()
        if val and val != "(unset)":
            quota_proj = val
    return r.stdout.strip(), quota_proj


def _gsc_request(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    token, quota_proj = _get_access_token()
    url = path if path.startswith("http") else f"{GSC_BASE}{path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    if quota_proj:
        headers["X-Goog-User-Project"] = quota_proj
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            return json.loads(raw) if raw.strip() else {"ok": True}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        try:
            err_json = json.loads(err_body)
            msg = err_json.get("error", {}).get("message", err_body)
        except Exception:
            msg = err_body
        raise RuntimeError(f"Search Console API HTTP {exc.code}: {msg}") from exc


def gsc_status() -> dict[str, Any]:
    """Check Search Console OAuth account, webmasters scope, and quota project (never leaks tokens)."""
    meta = _adc_metadata()
    if not meta.get("exists"):
        return {
            "authenticated": False,
            "email": None,
            "has_webmasters_scope": False,
            "quota_project_id": None,
            "config_dir": str(GSC_CONFIG_DIR),
            "next_step": "Run `google-stack gsc login` to sign in with your Search Console Google account.",
        }
    try:
        token, quota_proj = _get_access_token()
        req = urllib.request.Request(
            f"https://oauth2.googleapis.com/tokeninfo?access_token={urllib.parse.quote(token)}"
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            info = json.loads(resp.read().decode("utf-8", errors="ignore"))
        scopes = (info.get("scope") or "").split()
        has_scope = any("webmasters" in s for s in scopes)
        return {
            "authenticated": True,
            "email": info.get("email"),
            "has_webmasters_scope": has_scope,
            "quota_project_id": quota_proj,
            "config_dir": str(GSC_CONFIG_DIR),
            "ready": has_scope and bool(quota_proj),
            "next_step": (
                "Ready to query Search Console."
                if (has_scope and quota_proj)
                else "Run `google-stack gsc login` to grant webmasters scope and attach a free Search Console API project."
            ),
        }
    except Exception as exc:
        return {
            "authenticated": False,
            "email": None,
            "has_webmasters_scope": False,
            "quota_project_id": meta.get("quota_project_id"),
            "error": str(exc),
            "next_step": "Run `google-stack gsc login` to re-authenticate.",
        }


def gsc_login(account: str = "", project_id: str = "", no_browser: bool = False) -> dict[str, Any]:
    """Run official Google OAuth flow in isolated GSC config dir, enable searchconsole API, and set quota project."""
    if not shutil.which("gcloud"):
        raise RuntimeError("gcloud CLI not found. Install Google Cloud SDK first.")

    env = _gsc_env()
    # 1. Authenticate gcloud user (for project discovery + enabling free searchconsole.googleapis.com)
    login_cmd = ["gcloud", "auth", "login"]
    if account:
        login_cmd.append(f"--account={account}")
    if no_browser:
        login_cmd.append("--no-launch-browser")
    r1 = subprocess.run(login_cmd, env=env)
    if r1.returncode != 0:
        raise RuntimeError("gcloud auth login was cancelled or failed.")

    # 2. Authenticate ADC with Search Console (`webmasters`) scope
    adc_cmd = [
        "gcloud", "auth", "application-default", "login",
        f"--scopes={GSC_SCOPES}",
    ]
    if no_browser:
        adc_cmd.append("--no-launch-browser")
    r2 = subprocess.run(adc_cmd, env=env)
    if r2.returncode != 0:
        raise RuntimeError("gcloud auth application-default login failed.")

    # 3. Pick or create a free GCP project to enable searchconsole.googleapis.com (API itself is free)
    chosen_project = project_id.strip()
    if not chosen_project:
        rp = subprocess.run(
            ["gcloud", "projects", "list", "--format=value(projectId)", "--limit=5"],
            capture_output=True, text=True, env=env,
        )
        projects = [ln.strip() for ln in (rp.stdout or "").splitlines() if ln.strip()]
        if projects:
            chosen_project = projects[0]
        else:
            import random
            chosen_project = f"gsc-hub-{random.randint(100000, 999999)}"
            subprocess.run(
                ["gcloud", "projects", "create", chosen_project, "--name=Google Stack Hub GSC"],
                env=env, check=False,
            )

    if chosen_project:
        subprocess.run(["gcloud", "config", "set", "project", chosen_project], env=env, check=False)
        subprocess.run(
            ["gcloud", "services", "enable", "searchconsole.googleapis.com", f"--project={chosen_project}"],
            env=env, check=False,
        )
        subprocess.run(
            ["gcloud", "auth", "application-default", "set-quota-project", chosen_project],
            env=env, check=False,
        )

    return gsc_status()


def gsc_delete_site(site_url: str) -> dict[str, Any]:
    """Remove a property from Google Search Console."""
    encoded = urllib.parse.quote(site_url, safe="")
    _gsc_request("DELETE", f"/webmasters/v3/sites/{encoded}")
    return {"ok": True, "removed": site_url}


def gsc_list_sites() -> dict[str, Any]:
    """List all verified Search Console properties for the authenticated account."""
    res = _gsc_request("GET", "/webmasters/v3/sites")
    entries = res.get("siteEntry") or []
    sites = sorted(
        [{"siteUrl": e.get("siteUrl", ""), "permissionLevel": e.get("permissionLevel", "")} for e in entries],
        key=lambda x: x["siteUrl"],
    )
    return {"count": len(sites), "sites": sites}


def gsc_search_analytics(
    site_url: str,
    days: int = 28,
    dimension: str = "query",
    row_limit: int = 25,
) -> dict[str, Any]:
    """Fetch real Search Analytics (clicks, impressions, CTR, position) + striking-distance opportunities."""
    end_d = date.today() - timedelta(days=1)
    start_d = end_d - timedelta(days=max(1, min(days, 480)))
    encoded = urllib.parse.quote(site_url, safe="")
    payload = {
        "startDate": start_d.isoformat(),
        "endDate": end_d.isoformat(),
        "dimensions": [dimension],
        "rowLimit": max(1, min(row_limit, 250)),
    }
    res = _gsc_request("POST", f"/webmasters/v3/sites/{encoded}/searchAnalytics/query", payload)
    rows = []
    for r in res.get("rows") or []:
        keys = r.get("keys") or [""]
        rows.append({
            "key": keys[0],
            "clicks": int(r.get("clicks", 0)),
            "impressions": int(r.get("impressions", 0)),
            "ctr_pct": round(float(r.get("ctr", 0.0)) * 100.0, 2),
            "position": round(float(r.get("position", 0.0)), 1),
        })

    # Striking-distance quick wins: positions 4..20 with meaningful impressions & low CTR
    quick_wins = [
        r for r in rows
        if 4.0 <= r["position"] <= 20.0 and r["impressions"] >= 10 and r["ctr_pct"] < 5.0
    ]
    quick_wins.sort(key=lambda x: (-x["impressions"], x["position"]))

    return {
        "siteUrl": site_url,
        "startDate": start_d.isoformat(),
        "endDate": end_d.isoformat(),
        "dimension": dimension,
        "total_clicks": sum(r["clicks"] for r in rows),
        "total_impressions": sum(r["impressions"] for r in rows),
        "count": len(rows),
        "rows": rows,
        "striking_distance_quick_wins": quick_wins[:10],
    }


def gsc_list_sitemaps(site_url: str) -> dict[str, Any]:
    """List submitted sitemaps and error/warning counts."""
    encoded = urllib.parse.quote(site_url, safe="")
    res = _gsc_request("GET", f"/webmasters/v3/sites/{encoded}/sitemaps")
    items = []
    for s in res.get("sitemap") or []:
        items.append({
            "path": s.get("path", ""),
            "lastSubmitted": s.get("lastSubmitted", ""),
            "lastDownloaded": s.get("lastDownloaded", ""),
            "isPending": bool(s.get("isPending", False)),
            "warnings": int(s.get("warnings", 0)),
            "errors": int(s.get("errors", 0)),
        })
    return {"siteUrl": site_url, "count": len(items), "sitemaps": items}


def gsc_submit_sitemap(site_url: str, sitemap_url: str) -> dict[str, Any]:
    """Submit or resubmit a sitemap URL to Google Search Console."""
    enc_site = urllib.parse.quote(site_url, safe="")
    enc_map = urllib.parse.quote(sitemap_url, safe="")
    _gsc_request("PUT", f"/webmasters/v3/sites/{enc_site}/sitemaps/{enc_map}")
    return {"ok": True, "siteUrl": site_url, "sitemapUrl": sitemap_url, "status": "submitted"}


def gsc_delete_sitemap(site_url: str, sitemap_url: str) -> dict[str, Any]:
    """Delete a stale or broken sitemap from Google Search Console."""
    enc_site = urllib.parse.quote(site_url, safe="")
    enc_map = urllib.parse.quote(sitemap_url, safe="")
    _gsc_request("DELETE", f"/webmasters/v3/sites/{enc_site}/sitemaps/{enc_map}")
    return {"ok": True, "siteUrl": site_url, "sitemapUrl": sitemap_url, "status": "deleted"}


def gsc_inspect_url(site_url: str, inspection_url: str) -> dict[str, Any]:
    """Inspect a live URL using Google Search Console URL Inspection API."""
    payload = {
        "inspectionUrl": inspection_url,
        "siteUrl": site_url,
        "languageCode": "en-US",
    }
    res = _gsc_request("POST", "/v1/urlInspection/index:inspect", payload)
    idx = res.get("inspectionResult", {}).get("indexStatusResult", {})
    mob = res.get("inspectionResult", {}).get("mobileUsabilityResult", {})
    return {
        "inspectionUrl": inspection_url,
        "siteUrl": site_url,
        "verdict": idx.get("verdict"),
        "coverageState": idx.get("coverageState"),
        "indexingState": idx.get("indexingState"),
        "robotsTxtState": idx.get("robotsTxtState"),
        "pageFetchState": idx.get("pageFetchState"),
        "lastCrawlTime": idx.get("lastCrawlTime"),
        "googleCanonical": idx.get("googleCanonical"),
        "userCanonical": idx.get("userCanonical"),
        "mobileVerdict": mob.get("verdict"),
    }


LONG_TAIL_REGEX = r"^(\S+\s+){7,}\S+$"


def _long_tail_regex(min_words: int) -> str:
    """Build the GSC custom-regex equivalent of 'queries with >= min_words words'."""
    return rf"^(\S+\s+){{{max(1, min_words - 1)},}}\S+$" if min_words > 1 else r"^\S+$"


def gsc_long_tail_queries(
    site_url: str,
    days: int = 28,
    min_words: int = 8,
    min_impressions: int = 1,
    max_ctr_pct: float | None = 1.0,
    row_count: int = 250,
    query_regex: str = "",
    max_position: float | None = None,
) -> dict[str, Any]:
    """Find long, prompt-style questions a property already appears for (GEO/AEO answer-gap report).

    Mirrors Search Console UI: Performance > Search results > Query > Custom (regex) = ^(\\S+\\s+){7,}\\S+$
    Uses the API's server-side includingRegex filter, then joins query+page so each question
    points at the page that already ranks for it (where the direct answer belongs).
    """
    end_d = date.today() - timedelta(days=1)
    start_d = end_d - timedelta(days=max(1, min(days, 480)))
    regex = query_regex.strip() or _long_tail_regex(min_words)
    payload: dict[str, Any] = {
        "startDate": start_d.isoformat(),
        "endDate": end_d.isoformat(),
        "dimensions": ["query", "page"],
        "rowLimit": max(1, min(row_count, 25000)),
        "dimensionFilterGroups": [
            {"groupType": "and", "filters": [
                {"dimension": "query", "operator": "includingRegex", "expression": regex}
            ]}
        ],
    }
    result: dict[str, Any] = {"questions": [], "by_page": [], "truncated": False}
    start_row = 0
    page_size = min(payload["rowLimit"], 25000)
    encoded = urllib.parse.quote(site_url, safe="")
    while start_row < payload["rowLimit"]:
        page_payload = dict(payload, startRow=start_row, rowLimit=page_size)
        res = _gsc_request("POST", f"/webmasters/v3/sites/{encoded}/searchAnalytics/query", page_payload)
        batch = res.get("rows") or []
        for r in batch:
            keys = r.get("keys") or ["", ""]
            q = (keys[0] or "").strip()
            page_url = keys[1] if len(keys) > 1 else ""
            words = len(q.split())
            if words < min_words:
                continue
            impressions = int(r.get("impressions", 0))
            clicks = int(r.get("clicks", 0))
            if impressions < min_impressions:
                continue
            ctr_pct = round(float(r.get("ctr", 0.0)) * 100.0, 2)
            if max_ctr_pct is not None and ctr_pct > max_ctr_pct:
                continue
            position = round(float(r.get("position", 0.0)), 1)
            if max_position is not None and position > max_position:
                continue
            # Answer gap: impressions nobody clicked. Position damped so page-2 rows still read as reachable.
            gap = round(impressions * (1.0 - min(ctr_pct, 100.0) / 100.0) / max(position, 1.0) ** 0.5, 1)
            # Position 1-15 with no clicks = the snippet failed to answer -> add a direct answer.
            # Position 16+ = the page is simply not competitive yet -> that is a ranking/depth problem, not an answer gap.
            bucket = "answer_gap" if position <= 15.0 else "ranking_gap"
            result["questions"].append({
                "query": q,
                "page": page_url,
                "words": words,
                "impressions": impressions,
                "clicks": clicks,
                "ctr_pct": ctr_pct,
                "position": position,
                "answer_gap_score": gap,
                "bucket": bucket,
            })
        if len(batch) < page_size:
            break
        start_row += len(batch)
        if start_row >= payload["rowLimit"]:
            result["truncated"] = True

    questions = sorted(result["questions"], key=lambda x: (-x["answer_gap_score"], -x["impressions"]))
    pages: dict[str, dict[str, Any]] = {}
    for q in questions:
        p = pages.setdefault(q["page"], {
            "page": q["page"], "questions": 0, "impressions": 0, "clicks": 0,
            "best_position": q["position"], "top_questions": [],
        })
        p["questions"] += 1
        p["impressions"] += q["impressions"]
        p["clicks"] += q["clicks"]
        p["best_position"] = min(p["best_position"], q["position"])
        p["top_questions"].append(q["query"])
    by_page = sorted(pages.values(), key=lambda x: (-x["impressions"], -x["questions"]))
    for p in by_page:
        p["top_questions"] = p["top_questions"][:8]

    answer_gaps = [q for q in questions if q["bucket"] == "answer_gap"]
    ranking_gaps = [q for q in questions if q["bucket"] == "ranking_gap"]
    recommendations = [
        (
            f"Add a short answer block (H2 question + 40-60 word answer) to {q['page'] or 'the ranking page'} "
            f"for \"{q['query']}\" — {q['impressions']} impressions, {q['clicks']} clicks, "
            f"{q['ctr_pct']}% CTR at avg position {q['position']}."
        )
        for q in answer_gaps[:10]
    ]
    recommendations += [
        (
            f"Ranking gap, not an answer gap: \"{q['query']}\" sits at position {q['position']} on "
            f"{q['page'] or 'an unlisted page'} ({q['impressions']} impressions, {q['ctr_pct']}% CTR) — "
            "deepen the page (add the missing subtopic, internal links, schema) before expecting clicks."
        )
        for q in ranking_gaps[:5]
    ]
    if not questions:
        recommendations.append(
            "No long-tail questions matched this window. Try --days 90, lower --min-impressions, "
            "or inspect whether the property has query data yet (new properties need ~2-3 days of impressions)."
        )

    return {
        "siteUrl": site_url,
        "startDate": start_d.isoformat(),
        "endDate": end_d.isoformat(),
        "regex": regex,
        "min_words": min_words,
        "min_impressions": min_impressions,
        "max_ctr_pct": max_ctr_pct,
        "count": len(questions),
        "answer_gaps": answer_gaps[:25],
        "ranking_gaps": ranking_gaps[:25],
        "totals": {
            "impressions": sum(q["impressions"] for q in questions),
            "clicks": sum(q["clicks"] for q in questions),
            "ctr_pct": round(
                (sum(q["clicks"] for q in questions) / sum(q["impressions"] for q in questions)) * 100.0, 2
            ) if sum(q["impressions"] for q in questions) else 0.0,
            "questions": len(questions),
            "pages": len(by_page),
            "answer_gaps": len(answer_gaps),
            "ranking_gaps": len(ranking_gaps),
        },
        "truncated": result["truncated"],
        "questions": questions[:100],
        "by_page": by_page[:20],
        "recommendations": recommendations,
    }


def gsc_site_audit(site_url: str, days: int = 28) -> dict[str, Any]:
    """Run a full prioritized SEO enhancement audit combining queries, pages, and sitemaps."""
    queries = gsc_search_analytics(site_url, days=days, dimension="query", row_limit=40)
    pages = gsc_search_analytics(site_url, days=days, dimension="page", row_limit=40)
    sitemaps = gsc_list_sitemaps(site_url)

    recommendations = []
    if sitemaps["count"] == 0:
        recommendations.append("No sitemap submitted in Search Console. Submit sitemap.xml via `google-stack gsc submit-sitemap`.")
    for sm in sitemaps["sitemaps"]:
        if sm["errors"] > 0 or sm["warnings"] > 0:
            recommendations.append(f"Fix sitemap `{sm['path']}` ({sm['errors']} errors, {sm['warnings']} warnings).")
    for qw in queries["striking_distance_quick_wins"][:5]:
        recommendations.append(
            f"Optimize title/H1/FAQ for query '{qw['key']}' (pos {qw['position']}, {qw['impressions']} impr, {qw['ctr_pct']}% CTR)."
        )
    low_ctr_pages = [p for p in pages["rows"] if p["impressions"] >= 25 and p["ctr_pct"] < 2.5]
    for lp in low_ctr_pages[:5]:
        recommendations.append(
            f"Rewrite meta title & description on `{lp['key']}` ({lp['impressions']} impr, {lp['ctr_pct']}% CTR, avg pos {lp['position']})."
        )

    return {
        "siteUrl": site_url,
        "window_days": days,
        "totals": {
            "clicks": queries["total_clicks"],
            "impressions": queries["total_impressions"],
            "sitemaps": sitemaps["count"],
        },
        "top_queries": queries["rows"][:15],
        "striking_distance": queries["striking_distance_quick_wins"],
        "top_pages": pages["rows"][:15],
        "sitemaps": sitemaps["sitemaps"],
        "recommendations": recommendations,
    }
