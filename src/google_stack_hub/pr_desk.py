"""Digital PR & High-Authority Backlink Desk (Source of Sources, HARO, Featured, Qwoted)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .engine import DEFAULT_DB_PATH

PR_PLATFORMS: list[dict[str, Any]] = [
    {
        "id": "sos",
        "name": "Source of Sources (SOS)",
        "url": "https://sourceofsources.com/",
        "cost": "100% Free",
        "cadence": "3x daily email digests (morning / afternoon / evening)",
        "verification": "Muck Rack-verified journalist profiles",
        "best_for": "Fast, direct replies to vetted reporters at national tech, business & local news outlets",
        "strict_rule": "Zero-tolerance anti-spam: NEVER pitch off-topic or send mass templates (1 strike = permanent ban).",
    },
    {
        "id": "haro",
        "name": "HARO (Help a Reporter Out — Featured Relaunch)",
        "url": "https://www.helpareporter.com/",
        "cost": "Free classic 3x/day email digest",
        "cadence": "3x daily email digests (5:35 AM, 12:35 PM, 5:35 PM ET)",
        "verification": "Active AI-slop filter — human-written quotes convert ~3x higher",
        "best_for": "High-DR (70-90+) editorial backlinks & brand mentions in major business/tech publications",
        "strict_rule": "Reply within 1-2 hours with a ready-to-publish 75-140 word quote; never ask for a phone call unless requested.",
    },
    {
        "id": "featured",
        "name": "Featured.com",
        "url": "https://featured.com/",
        "cost": "Free tier (3 answers/mo) + Pro",
        "cadence": "Real-time dashboard + early HARO stream",
        "verification": "Direct publisher Q&A integrations",
        "best_for": "Guaranteed structured Q&A placements & contextual dofollow backlinks for SaaS and agencies",
        "strict_rule": "Submit concise, data-backed answers with zero fluff; keep bio URL pointing to canonical homepage or benchmark study.",
    },
    {
        "id": "qwoted",
        "name": "Qwoted",
        "url": "https://www.qwoted.com/",
        "cost": "Free starter tier",
        "cadence": "Live searchable feed",
        "verification": "Vetted tier-1 finance, tech & business reporters",
        "best_for": "Higher-tier business press (Forbes, Business Insider, TechRadar, trade journals)",
        "strict_rule": "Lead with concrete first-party study metrics (e.g., our 2026 live US crawl study: 84% missing FAQPage schema).",
    },
    {
        "id": "b2bwriter",
        "name": "Help a B2B Writer",
        "url": "https://helpab2bwriter.com/",
        "cost": "Free",
        "cadence": "Daily targeted topic emails",
        "verification": "Freelance B2B SaaS, marketing & SEO writers",
        "best_for": "High-relevance SEO, web performance, and SaaS editorial backlinks",
        "strict_rule": "Answer exact sub-questions in bullet form so writers can paste your quote directly.",
    },
]

BRAND_EXPERT_BIOS: dict[str, dict[str, Any]] = {
    "foundfast": {
        "brand": "FoundFast",
        "spokesperson": "FoundFast Lead Performance Engineer",
        "title": "Founder & Web Performance Engineer, FoundFast",
        "url": "https://foundfast.online",
        "email": "press@foundfast.online",
        "contact_email": "contact@foundfast.online",
        "instagram": "https://instagram.com/foundfastonline",
        "proof_stats": [
            "Audited 240+ active US business websites across 38+ states (4.9/5 rating).",
            "2026 live US small-business crawl benchmark: 84% ship zero FAQPage schema, 56% lack LocalBusiness JSON-LD, 60% have weak/truncated titles or meta descriptions, and median mobile server TTFB drags at 484ms.",
            "Production Lighthouse lifts: HVAC 49 -> 98 (-91% payload), Dental 54 -> 99, Roofing 40 -> 98 (IndexNow indexed in ChatGPT Search & Bing within 48 hours), SaaS 63 -> 100.",
        ],
        "bio": "Founder & Web Performance Engineer at FoundFast (https://foundfast.online), specializing in Core Web Vitals engineering, Google Search Console GEO audits, and IndexNow AI search visibility for US businesses.",
        "topics": ["SEO", "AI Search / GEO", "Google AI Overviews", "ChatGPT Search", "Core Web Vitals", "Website Speed", "Small Business Digital Marketing", "IndexNow"],
    },
    "nealfrazier": {
        "brand": "Neal Frazier Tech / NullAI",
        "spokesperson": "Neal Frazier",
        "title": "Neal Frazier — Founder & AI Systems Engineer, Neal Frazier Tech / NullAI",
        "url": "https://www.nealfrazier.tech",
        "email": "business@nealfrazier.tech",
        "proof_stats": [
            "Shipped NullAI (https://nullai.tech) & Zoth Studio v2: 88 free open-access browser, WebGPU, and CLI developer utilities with zero paywalls.",
            "Built ZothOS v3.4.0 & ZothOS-Lite: a sovereign local-first Linux OS and 56-model local AI orchestration stack.",
            "Launched FoundFast (https://foundfast.online): zero-login website speed, Google Search Console GEO, and IndexNow AI search audits backed by a 2026 live US crawl benchmark (84% missing FAQPage schema, 56% lacking LocalBusiness JSON-LD, 484ms median mobile TTFB).",
            "Released Notified (https://notified.space): 100% offline, zero-network-permission open-source Android notification history app.",
            "Built 5 free interactive 30-day engineering courses (100 Websites in 30 Days, AI Mastery, Linux Fundamentals, C in 30 Days, CISA/GRC) plus Quest 3S WebXR mixed-reality creative apps and 757 Tech Pro / AI & Coffee live workshops.",
        ],
        "bio": "Neal Frazier (business@nealfrazier.tech) is a Virginia Beach-based solo founder and AI systems engineer behind Neal Frazier Tech (https://www.nealfrazier.tech), NullAI (https://nullai.tech — 88 free open-access developer tools), ZothOS (local-first AI Linux OS), FoundFast (https://foundfast.online), Notified (offline privacy-first Android app), and 5 free 30-day interactive tech courses.",
        "topics": [
            "Local-First AI & Linux",
            "Solo Founders & Rapid Shipping",
            "Open-Source Developer Tools",
            "AI Search (GEO) & Web Performance",
            "Privacy-First Mobile & Offline Apps",
            "Free Technical Education",
            "WebXR & Quest 3S Spatial Apps",
            "Small Business AI Workshops",
        ],
    },
    "757tech": {
        "brand": "757 Tech Pro",
        "spokesperson": "Neal Frazier",
        "title": "Principal Technologist, 757 Tech Pro",
        "url": "https://757tech.pro",
        "proof_stats": [
            "Helps Virginia Beach and Hampton Roads small businesses modernize slow websites, automate lead intake, and run practical hands-on AI workshops.",
        ],
        "bio": "Neal Frazier leads 757 Tech Pro (https://757tech.pro), helping Hampton Roads small businesses fix mobile speed bottlenecks, capture AI search traffic, and deploy practical everyday AI automations.",
        "topics": ["Small Business Tech", "Local SEO", "AI Workshops", "Small Business Automation", "Hampton Roads Business"],
    },
    "frn": {
        "brand": "Family Reunite Network",
        "spokesperson": "Family Reunite Network Editorial Team",
        "title": "Community Advocate, Family Reunite Network",
        "url": "https://www.familyreunitenetwork.com",
        "proof_stats": [
            "Publishes guides, true reconnection stories, and practical search resources for adoptees, estranged families, and loved ones searching across states.",
        ],
        "bio": "Family Reunite Network (https://www.familyreunitenetwork.com) shares practical family-search resources, community stories, and books supporting families navigating separation and reconnection.",
        "topics": ["Family & Parenting", "Personal Resilience", "Community Stories", "Memoirs & Nonfiction Books"],
    },
}


class PRStore:
    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS pr_pitches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT NOT NULL,
                    brand TEXT NOT NULL,
                    outlet TEXT DEFAULT '',
                    journalist TEXT DEFAULT '',
                    topic TEXT NOT NULL,
                    target_url TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pitched',
                    published_url TEXT DEFAULT '',
                    dr_estimate INTEGER DEFAULT 0,
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    def add_pitch(
        self,
        platform: str,
        brand: str,
        topic: str,
        target_url: str,
        outlet: str = "",
        journalist: str = "",
        notes: str = "",
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as con:
            cur = con.execute(
                """
                INSERT INTO pr_pitches (platform, brand, outlet, journalist, topic, target_url, status, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pitched', ?, ?, ?)
                """,
                (platform.lower(), brand.lower(), outlet.strip(), journalist.strip(), topic.strip(), target_url.strip(), notes.strip(), now, now),
            )
            pid = cur.lastrowid
        return {"id": pid, "platform": platform.lower(), "brand": brand.lower(), "outlet": outlet, "topic": topic, "target_url": target_url, "status": "pitched", "created_at": now}

    def update_pitch(
        self,
        pitch_id: int,
        status: str | None = None,
        published_url: str | None = None,
        dr_estimate: int | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        fields = ["updated_at = ?"]
        vals: list[Any] = [now]
        if status:
            fields.append("status = ?")
            vals.append(status)
        if published_url is not None:
            fields.append("published_url = ?")
            vals.append(published_url)
        if dr_estimate is not None:
            fields.append("dr_estimate = ?")
            vals.append(int(dr_estimate))
        if notes is not None:
            fields.append("notes = ?")
            vals.append(notes)
        vals.append(pitch_id)
        with self._connect() as con:
            con.execute(f"UPDATE pr_pitches SET {', '.join(fields)} WHERE id = ?", vals)
            row = con.execute("SELECT * FROM pr_pitches WHERE id = ?", (pitch_id,)).fetchone()
        if not row:
            raise ValueError(f"Pitch id {pitch_id} not found")
        return dict(row)

    def list_pitches(self, status: str = "", brand: str = "", limit: int = 50) -> dict[str, Any]:
        clauses = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if brand:
            clauses.append("brand = ?")
            params.append(brand.lower())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 200)))
        with self._connect() as con:
            rows = con.execute(f"SELECT * FROM pr_pitches {where} ORDER BY id DESC LIMIT ?", params).fetchall()
            stats = con.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'pitched' THEN 1 ELSE 0 END) AS pitched,
                    SUM(CASE WHEN status = 'replied' THEN 1 ELSE 0 END) AS replied,
                    SUM(CASE WHEN status IN ('published', 'backlink_live') THEN 1 ELSE 0 END) AS published,
                    SUM(CASE WHEN status = 'backlink_live' THEN 1 ELSE 0 END) AS backlinks_live
                FROM pr_pitches
                """
            ).fetchone()
        total = int(stats["total"] or 0)
        pub = int(stats["published"] or 0)
        return {
            "summary": {
                "total": total,
                "pitched": int(stats["pitched"] or 0),
                "replied": int(stats["replied"] or 0),
                "published": pub,
                "backlinks_live": int(stats["backlinks_live"] or 0),
                "placement_rate_pct": round((pub / total) * 100, 1) if total else 0.0,
            },
            "pitches": [dict(r) for r in rows],
        }


def draft_journalist_pitch(
    query: str,
    brand: str = "foundfast",
    platform: str = "sos",
    journalist: str = "",
    outlet: str = "",
) -> dict[str, Any]:
    """Generate a tight, human-voiced, quote-ready SOS/HARO journalist pitch backed by first-party data."""
    profile = BRAND_EXPERT_BIOS.get(brand.lower(), BRAND_EXPERT_BIOS["foundfast"])
    plat_name = next((p["name"] for p in PR_PLATFORMS if p["id"] == platform.lower()), platform.upper())
    greeting = f"Hi {journalist.strip().split()[0]}," if journalist.strip() else "Hi there,"
    raw_line = query.strip().splitlines()[0].rstrip("?. ")
    if len(raw_line) > 68:
        short_topic = raw_line[:68].rsplit(" ", 1)[0].rstrip(",;:- ")
    else:
        short_topic = raw_line

    # Pick the sharpest 2026 first-party proof angle relevant to the query and brand
    q_low = query.lower()
    is_neal = brand.lower() == "nealfrazier"
    if is_neal and any(k in q_low for k in ("local", "linux", "open source", "open-source", "mcp", "agent", "developer", "solo", "bootstrapped", "indie", "ship")):
        data_quote = (
            "In 2026 I shipped 88 free browser and CLI developer tools on NullAI (nullai.tech), five free 30-day "
            "interactive engineering courses, and a local-first AI Linux environment (ZothOS) running 56 local models "
            "without cloud lock-in. The biggest shift I see among independent builders is moving repetitive workflows "
            "out of brittle SaaS subscriptions into lightweight, local-first tools and MCP pipelines you actually own."
        )
    elif is_neal and any(k in q_low for k in ("privacy", "offline", "android", "mobile", "security", "cyber")):
        data_quote = (
            "When I built Notified (notified.space) as an open-source Android notification history app, the hardest "
            "engineering constraint was shipping with literally zero network permissions so user data can never leave "
            "the phone. Privacy stops being a marketing claim the moment an app's manifest makes data exfiltration "
            "architecturally impossible."
        )
    elif is_neal and any(k in q_low for k in ("vr", "xr", "webxr", "quest", "spatial", "mixed reality")):
        data_quote = (
            "Building mixed-reality creative tools for Meta Quest 3S this year taught me that spatial apps live or die "
            "on physical accuracy rather than flashy menus — if a 3D sculpture drifts with your wrist or a brush feels "
            "disconnected from a desk surface, users quit in 30 seconds. Anchoring geometry cleanly in world space "
            "matters more than adding another dozen features."
        )
    elif any(k in q_low for k in ("ai", "chatgpt", "claude", "gemini", "perplexity", "search", "seo", "google", "overview")):
        data_quote = (
            "In our 2026 crawl of active US small-business websites, 84% shipped zero FAQPage structured data and "
            "56% lacked basic LocalBusiness JSON-LD. Because AI answer engines like Google AI Overviews, ChatGPT Search, "
            "and Perplexity extract direct answers from clean markup and fast HTML, fixing mobile load speed, adding "
            "plain-English Q&As in schema, and wiring IndexNow consistently unlocks citations within days rather than months."
        )
    elif any(k in q_low for k in ("speed", "mobile", "lighthouse", "performance", "bounce", "conversion", "website")):
        data_quote = (
            "Across our live audits of US service businesses in 2026, median mobile server response dragged at 484ms "
            "before counting unoptimized 4-6 MB hero images and blocking scripts. Cutting page weight by 85-90% and "
            "moving a mobile site from a 45 to a 98+ Lighthouse score removes the friction causing cellular visitors "
            "to bounce before they ever tap the call button."
        )
    else:
        if is_neal:
            data_quote = (
                f"Building across 88 free open-access web tools (nullai.tech), a local-first Linux AI stack, "
                f"five free 30-day technical courses, and live small-business speed audits this year showed me that "
                f"the highest-leverage move on '{short_topic}' is shipping concrete, verifiable utilities in the open "
                "instead of hiding basic features behind bloated retainers or paywalls."
            )
        else:
            data_quote = (
                f"From hands-on engineering across 240+ US business websites, the highest-ROI move on '{short_topic}' is "
                "replacing vague agency retainers with measurable technical fundamentals: sub-second mobile load times, "
                "verifiable structured data that search and AI engines can parse cleanly, and clear transparent pricing "
                "buyers can read immediately."
            )

    intro_proof = (
        "from what I built and shipped in 2026:"
        if is_neal and not any(k in q_low for k in ("seo", "search", "lighthouse", "speed", "overview"))
        else "backed by our 2026 live site audit data:"
    )
    subject = f"Source for {short_topic} — {profile['brand']}"
    body = (
        f"{greeting}\n\n"
        f"Saw your {plat_name} request"
        + (f" for {outlet.strip()}" if outlet.strip() else "")
        + f" on {short_topic}. Sharing a concise, ready-to-use quote {intro_proof}\n\n"
        f"\"{data_quote}\"\n\n"
        f"Happy to share the raw breakdown or a 1-sentence follow-up if helpful for your deadline.\n\n"
        f"Best,\n"
        f"{profile['title']}\n"
        f"{profile['url']}\n"
        + (f"{profile['email']}\n" if profile.get("email") else "")
    )

    return {
        "platform": platform.lower(),
        "platform_name": plat_name,
        "brand": brand.lower(),
        "target_url": profile["url"],
        "subject": subject,
        "word_count": len(body.split()),
        "pitch_text": body,
        "checklist": [
            "Personalize 1 sentence to match the journalist's exact question before sending.",
            "Reply within 1-2 hours of the digest arriving for peak placement odds.",
            "Do NOT ask for a backlink explicitly — let the clean URL in your signature earn it naturally.",
            "Log it with `google-stack pr add` so you can follow up if mentioned without a link.",
        ],
    }
