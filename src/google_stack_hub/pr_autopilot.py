"""Autonomous Digital PR Inbox Scanner, Relevance Scorer, Draft Engine & SMTP Sender.

Supports Source of Sources (SOS), HARO (Featured relaunch), and Help a B2B Writer.
Enforces strict anti-spam / anti-ban relevance filtering, human-voiced copy,
deduplication, daily send limits, Signal alerts, and systemd 3x/day scheduling.
"""

from __future__ import annotations

import email
import hashlib
import html as html_lib
import imaplib
import json
import os
import re
import smtplib
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
from typing import Any

from .engine import DEFAULT_DB_PATH
from .gsc import _send_signal_bridge
from .pr_desk import BRAND_EXPERT_BIOS, PRStore, draft_journalist_pitch

MAIL_CONFIG_PATH = Path(
    os.environ.get(
        "GOOGLE_STACK_PR_MAIL_CONFIG",
        Path.home() / ".config" / "google-stack-hub" / "pr-mail.json",
    )
)

MAIL_PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "titan": {
        "imap_host": "imap.titan.email",
        "imap_port": 993,
        "smtp_host": "smtp.titan.email",
        "smtp_port": 465,
        "smtp_ssl": True,
        "setup_hint": "Titan Email (Hostinger Business Email — nealfrazier.tech & foundfast.online): enable third-party email apps in Titan Webmail Settings -> Enable Titan on other apps, then use your mailbox email + password.",
    },
    "gmail": {
        "imap_host": "imap.gmail.com",
        "imap_port": 993,
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 465,
        "smtp_ssl": True,
        "setup_hint": "Create a Gmail App Password at https://myaccount.google.com/apppasswords (requires 2FA enabled).",
    },
    "hostinger": {
        "imap_host": "imap.hostinger.com",
        "imap_port": 993,
        "smtp_host": "smtp.hostinger.com",
        "smtp_port": 465,
        "smtp_ssl": True,
        "setup_hint": "Use your Hostinger custom mailbox (e.g. press@foundfast.online) and mailbox password.",
    },
    "zoho": {
        "imap_host": "imap.zoho.com",
        "imap_port": 993,
        "smtp_host": "smtp.zoho.com",
        "smtp_port": 465,
        "smtp_ssl": True,
        "setup_hint": "Enable IMAP in Zoho Mail settings and use an App-Specific Password.",
    },
    "fastmail": {
        "imap_host": "imap.fastmail.com",
        "imap_port": 993,
        "smtp_host": "smtp.fastmail.com",
        "smtp_port": 465,
        "smtp_ssl": True,
        "setup_hint": "Create an App Password for IMAP/SMTP in Fastmail Settings -> Privacy & Security.",
    },
    "outlook": {
        "imap_host": "outlook.office365.com",
        "imap_port": 993,
        "smtp_host": "smtp.office365.com",
        "smtp_port": 587,
        "smtp_ssl": False,
        "setup_hint": "Enable IMAP and SMTP AUTH in Outlook / Microsoft 365 settings.",
    },
}

# Weighted keyword matrices per brand (high precision -> prevents SOS spam bans)
BRAND_KEYWORDS: dict[str, list[tuple[str, int]]] = {
    "foundfast": [
        ("ai overview", 26),
        ("ai overviews", 26),
        ("chatgpt search", 26),
        ("perplexity", 22),
        ("generative engine optimization", 28),
        ("answer engine optimization", 28),
        ("core web vitals", 28),
        ("lighthouse", 24),
        ("page speed", 24),
        ("pagespeed", 24),
        ("website speed", 24),
        ("site speed", 24),
        ("mobile speed", 24),
        ("indexnow", 28),
        ("google search console", 26),
        ("structured data", 24),
        ("json-ld", 24),
        ("schema markup", 24),
        ("faq schema", 24),
        ("llms.txt", 24),
        ("technical seo", 24),
        ("local seo", 22),
        ("ai search", 24),
        ("search visibility", 20),
        ("zero-click", 20),
        ("organic traffic", 16),
        ("seo", 16),
        ("website audit", 20),
        ("slow website", 20),
        ("website redesign", 14),
        ("bounce rate", 16),
        ("conversion rate", 14),
        ("small business website", 18),
        ("google ranking", 18),
        ("bing", 12),
    ],
    "nealfrazier": [
        ("local-first ai", 28),
        ("local llm", 24),
        ("open source ai", 24),
        ("open-source ai", 24),
        ("ai coding agent", 24),
        ("coding agent", 24),
        ("computer control", 28),
        ("computer-use", 28),
        ("computer use", 24),
        ("prompt injection", 28),
        ("ai safety", 22),
        ("ai security", 24),
        ("llm security", 24),
        ("agent governance", 26),
        ("agentic", 20),
        ("autonomous agent", 24),
        ("desktop automation", 24),
        ("human-in-the-loop", 24),
        ("cyber attack", 22),
        ("cyber attacks", 22),
        ("ai tools", 18),
        ("developer tools", 22),
        ("developer experience", 22),
        ("devrel", 22),
        ("developer productivity", 20),
        ("mcp server", 26),
        ("model context protocol", 26),
        ("mcp", 18),
        ("linux", 20),
        ("cybersecurity", 22),
        ("privacy", 18),
        ("offline app", 22),
        ("android", 16),
        ("self-hosted", 22),
        ("ai workflow", 20),
        ("ai agent", 24),
        ("ai agents", 24),
        ("solo founder", 22),
        ("bootstrapped", 20),
        ("indie hacker", 20),
        ("side project", 18),
        ("free coding", 20),
        ("learn to code", 18),
        ("webassembly", 16),
        ("webxr", 24),
        ("vr app", 22),
        ("mixed reality", 22),
        ("quest 3", 22),
    ],
    "757tech": [
        ("small business ai", 24),
        ("ai workshop", 26),
        ("small business automation", 24),
        ("virginia beach", 28),
        ("hampton roads", 28),
        ("norfolk", 20),
        ("small business tech", 22),
        ("lead intake", 18),
        ("it consultant", 16),
        ("local business marketing", 18),
    ],
    "frn": [
        ("family reunion", 28),
        ("estranged family", 28),
        ("birth parent", 26),
        ("adoptee", 26),
        ("reconnecting with family", 28),
        ("finding biological", 26),
        ("genealogy", 20),
        ("family search", 22),
        ("self-published memoir", 20),
    ],
}

# Hard disqualifiers: journalists demanding credentials we do not hold -> NEVER pitch!
DISQUALIFIER_PATTERNS: list[tuple[str, str]] = [
    (r"\b(board[- ]certified|licensed)\s+(physician|doctor|md|dermatologist|cardiologist|dentist|psychiatrist|therapist|psychologist|nutritionist|dietitian|vet|veterinarian)\b", "requires_medical_license"),
    (r"\b(must be|seeking|looking for)\s+(an?\s+)?(md|do|rn|np|phd|cpa|cfp|attorney|lawyer|esquire|realtor|mortgage broker|licensed financial advisor)\b", "requires_regulated_credential"),
    (r"\b(wedding planner|plastic surgeon|orthodontist|chiropractor|astrologer|celebrity stylist|interior designer|chef|sommelier)\b", "unrelated_niche_credential"),
    (r"\b(f500|fortune 500)\s+(cmo|ceo|cfo|cto)\s+only\b", "enterprise_exec_only"),
]

# AI cliché scrubber (HARO explicitly filters AI-sounding pitches)
CLICHE_REPLACEMENTS: list[tuple[str, str]] = [
    (r"\brevolutionary\b", "practical"),
    (r"\bworld-class\b", "high-speed"),
    (r"\bcutting-edge\b", "modern"),
    (r"\bseamless(?:ly)?\b", "cleanly"),
    (r"\bnext-gen\b", "current"),
    (r"\bgame-changer\b", "measurable edge"),
    (r"\bdelve into\b", "examine"),
    (r"\btapestry\b", "mix"),
]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def _clean_text(raw: str) -> str:
    txt = html_lib.unescape(raw or "")
    txt = re.sub(r"<br\s*/?>", "\n", txt, flags=re.I)
    txt = re.sub(r"</p\s*>", "\n\n", txt, flags=re.I)
    txt = re.sub(r"<style[^>]*>.*?</style>", " ", txt, flags=re.I | re.S)
    txt = re.sub(r"<script[^>]*>.*?</script>", " ", txt, flags=re.I | re.S)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\r\n?", "\n", txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip()


def _scrub_cliches(text: str) -> str:
    out = text
    for pat, repl in CLICHE_REPLACEMENTS:
        out = re.sub(pat, repl, out, flags=re.I)
    return out


def load_mail_config(mask_secret: bool = False) -> dict[str, Any]:
    if not MAIL_CONFIG_PATH.is_file():
        return {"configured": False, "path": str(MAIL_CONFIG_PATH)}
    try:
        data = json.loads(MAIL_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"configured": False, "path": str(MAIL_CONFIG_PATH), "error": str(exc)}
    cfg = {
        "configured": bool(data.get("email") and data.get("password") and data.get("imap_host") and data.get("smtp_host")),
        "path": str(MAIL_CONFIG_PATH),
        "provider": data.get("provider", "custom"),
        "email": data.get("email", ""),
        "from_name": data.get("from_name", "FoundFast Engineering"),
        "reply_to": data.get("reply_to", data.get("email", "")),
        "imap_host": data.get("imap_host", ""),
        "imap_port": int(data.get("imap_port", 993)),
        "smtp_host": data.get("smtp_host", ""),
        "smtp_port": int(data.get("smtp_port", 465)),
        "smtp_ssl": bool(data.get("smtp_ssl", True)),
        "daily_send_cap": int(data.get("daily_send_cap", 6)),
        "min_score": int(data.get("min_score", 35)),
    }
    if not mask_secret:
        cfg["password"] = data.get("password", "")
    else:
        cfg["has_password"] = bool(data.get("password"))
    return cfg


def save_mail_config(
    email_addr: str,
    password: str,
    provider: str = "gmail",
    from_name: str = "FoundFast Performance Team",
    reply_to: str = "",
    imap_host: str = "",
    imap_port: int = 0,
    smtp_host: str = "",
    smtp_port: int = 0,
    smtp_ssl: bool | None = None,
    daily_send_cap: int = 6,
    min_score: int = 35,
) -> dict[str, Any]:
    preset = MAIL_PROVIDER_PRESETS.get(provider.lower(), {})
    final_imap_host = imap_host.strip() or preset.get("imap_host", "")
    final_imap_port = int(imap_port or preset.get("imap_port", 993))
    final_smtp_host = smtp_host.strip() or preset.get("smtp_host", "")
    final_smtp_port = int(smtp_port or preset.get("smtp_port", 465))
    final_smtp_ssl = preset.get("smtp_ssl", True) if smtp_ssl is None else bool(smtp_ssl)

    if not email_addr.strip() or "@" not in email_addr:
        raise ValueError("Valid sender email address is required.")
    if not password:
        raise ValueError("Mailbox password or app password is required.")
    if not final_imap_host or not final_smtp_host:
        raise ValueError("Both imap_host and smtp_host are required (or choose provider: gmail, hostinger, zoho, fastmail, outlook).")

    payload = {
        "provider": provider.lower(),
        "email": email_addr.strip(),
        "password": password,
        "from_name": from_name.strip() or "FoundFast Performance Team",
        "reply_to": (reply_to or email_addr).strip(),
        "imap_host": final_imap_host,
        "imap_port": final_imap_port,
        "smtp_host": final_smtp_host,
        "smtp_port": final_smtp_port,
        "smtp_ssl": final_smtp_ssl,
        "daily_send_cap": max(1, min(int(daily_send_cap), 20)),
        "min_score": max(20, min(int(min_score), 95)),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    MAIL_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    MAIL_CONFIG_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.chmod(MAIL_CONFIG_PATH, 0o600)
    return load_mail_config(mask_secret=True)


def test_mail_connection() -> dict[str, Any]:
    cfg = load_mail_config(mask_secret=False)
    if not cfg.get("configured"):
        return {
            "ok": False,
            "error": "PR mailbox not configured yet.",
            "setup_cmd": "google-stack pr mail-config --provider gmail --email your@gmail.com --password '<app-password>'",
        }
    res: dict[str, Any] = {
        "ok": False,
        "email": cfg["email"],
        "imap_ok": False,
        "smtp_ok": False,
        "imap_messages": 0,
    }
    # Test IMAP
    try:
        imap = imaplib.IMAP4_SSL(cfg["imap_host"], cfg["imap_port"], timeout=15)
        imap.login(cfg["email"], cfg["password"])
        status, count = imap.select("INBOX", readonly=True)
        if status == "OK" and count and count[0]:
            res["imap_messages"] = int(count[0].decode("utf-8", "ignore"))
        imap.logout()
        res["imap_ok"] = True
    except Exception as exc:
        res["imap_error"] = str(exc)

    # Test SMTP
    try:
        if cfg["smtp_ssl"]:
            smtp = smtplib.SMTP_SSL(cfg["smtp_host"], cfg["smtp_port"], timeout=15)
        else:
            smtp = smtplib.SMTP(cfg["smtp_host"], cfg["smtp_port"], timeout=15)
            smtp.starttls()
        smtp.login(cfg["email"], cfg["password"])
        smtp.quit()
        res["smtp_ok"] = True
    except Exception as exc:
        res["smtp_error"] = str(exc)

    res["ok"] = bool(res["imap_ok"] and res["smtp_ok"])
    return res


def detect_platform(text: str, sender: str = "", subject: str = "") -> str:
    blob = f"{sender} {subject} {text[:800]}".lower()
    if "sourceofsources" in blob or "source of sources" in blob or "peter shankman" in blob:
        return "sos"
    if "helpareporter" in blob or "haro" in blob or "featured.com" in blob:
        return "haro"
    if "helpab2bwriter" in blob or "b2b writer" in blob:
        return "b2bwriter"
    if "qwoted" in blob:
        return "qwoted"
    return "sos"


def parse_digest_text(
    raw_text: str,
    platform_hint: str = "",
    email_subject: str = "",
    email_sender: str = "",
) -> list[dict[str, Any]]:
    """Parse multi-query HARO or Source of Sources digest text into structured journalist queries."""
    cleaned = _clean_text(raw_text)
    if not cleaned:
        return []
    platform = platform_hint.lower() if platform_hint else detect_platform(cleaned, email_sender, email_subject)

    # Split blocks on HARO numbered headers (`1) Summary:` or `1. Summary:` or dashed dividers)
    blocks: list[str] = []
    haro_splits = re.split(r"\n(?=\d+\)\s*Summary\s*:|-{10,}\s*\n\s*\d+\))", cleaned, flags=re.I)
    if len(haro_splits) > 1:
        blocks = [b.strip() for b in haro_splits if re.search(r"Summary\s*:", b, re.I)]
    else:
        # Try Source of Sources / generic dashed or numbered query sections
        sos_splits = re.split(
            r"\n(?=(?:Query\s*#?\d+|={6,}|-{6,}|#{2,3}\s+|\d+\.\s+[A-Z]))",
            cleaned,
        )
        candidate_blocks = [
            b.strip()
            for b in sos_splits
            if len(b.strip()) > 60 and (EMAIL_RE.search(b) or re.search(r"\b(deadline|outlet|query|looking for|seeking|reporter)\b", b, re.I))
        ]
        blocks = candidate_blocks or [cleaned]

    parsed: list[dict[str, Any]] = []
    for block in blocks:
        # Ignore footer / unsubscribe / intro boilerplate
        if len(block) < 40:
            continue
        if re.search(r"^(unsubscribe|manage preferences|you are receiving this email|copyright)", block.strip(), re.I):
            continue

        def _grab(label: str) -> str:
            m = re.search(rf"^\s*(?:\d+[\)\.]\s*)?{label}\s*:\s*(.+)$", block, re.I | re.M)
            return m.group(1).strip() if m else ""

        summary = _grab("Summary") or _grab("Headline") or _grab("Topic") or _grab("Subject")
        journalist = _grab("Name") or _grab("Reporter") or _grab("Journalist") or _grab("Author")
        outlet = _grab("Media Outlet") or _grab("Outlet") or _grab("Publication")
        category = _grab("Category")
        deadline = _grab("Deadline")
        email_field = _grab("Email") or _grab("Reply to") or _grab("Contact")
        requirements = ""

        # Extract multiline Query and Requirements sections when present
        q_match = re.search(
            r"Query\s*:\s*(.*?)(?=\n\s*(?:Requirements|Deadline|Email|Media Outlet|Back to Top|-{5,}|={5,})|\Z)",
            block,
            re.I | re.S,
        )
        req_match = re.search(
            r"Requirements\s*:\s*(.*?)(?=\n\s*(?:Back to Top|-{5,}|={5,})|\Z)",
            block,
            re.I | re.S,
        )
        query_body = q_match.group(1).strip() if q_match else ""
        if req_match:
            requirements = req_match.group(1).strip()

        # Find best reply email in the block (skip generic no-reply/support addresses)
        emails = [
            e for e in EMAIL_RE.findall(email_field + " " + block)
            if not re.search(r"(noreply|no-reply|unsubscribe|support@sourceofsources|support@helpareporter|privacy@)", e, re.I)
        ]
        reply_email = emails[0] if emails else ""

        if not summary:
            first_line = next((ln.strip(" -#*\t") for ln in block.splitlines() if len(ln.strip(" -#*\t")) > 12), "")
            summary = re.sub(r"^\d+[\)\.]\s*", "", first_line)[:140]
        if not query_body:
            query_body = block[:1800]

        parsed.append(
            {
                "platform": platform,
                "summary": summary[:180],
                "journalist": journalist[:100],
                "outlet": outlet[:120],
                "category": category[:80],
                "deadline": deadline[:100],
                "reply_email": reply_email[:160],
                "query_body": query_body[:2400],
                "requirements": requirements[:800],
                "source_subject": email_subject[:180],
            }
        )

    return parsed


TIER1_OUTLET_RE = re.compile(
    r"\b(communications of the acm|cacm\.acm\.org|ieee|techcrunch|wired|ars technica|the verge|forbes|fast company|venturebeat|zdnet|infoq|the new stack|dark reading|bleepingcomputer|krebs|reuters|bloomberg|yonhap|cnbc|wsj|wall street journal|mit technology review)\b",
    re.I,
)


def score_query_relevance(item: dict[str, Any], min_score: int = 35) -> dict[str, Any]:
    """Score a parsed journalist query (0-100) across our 4 brands with strict anti-spam guards."""
    text = " ".join(
        [
            item.get("summary", ""),
            item.get("category", ""),
            item.get("query_body", ""),
            item.get("requirements", ""),
        ]
    ).lower()
    outlet_text = f"{item.get('outlet', '')} {item.get('summary', '')}"

    # Check hard disqualifiers first (protects SOS zero-tolerance ban rule)
    for pat, reason in DISQUALIFIER_PATTERNS:
        if re.search(pat, text, re.I):
            return {
                "score": 0,
                "brand": "none",
                "matched_keywords": [],
                "disqualified_reason": reason,
            }

    best_brand = "foundfast"
    best_score = 0
    best_hits: list[str] = []

    for brand, kw_list in BRAND_KEYWORDS.items():
        score = 0
        hits: list[str] = []
        for kw, weight in kw_list:
            if re.search(r"\b" + re.escape(kw) + r"\b", text):
                score += weight
                hits.append(kw)
        # Bonus if query asks for founder / engineer / agency / expert with real data
        if score > 0 and re.search(r"\b(founder|engineer|seo|agency|expert|experts|researcher|specialist|small business|data|study|benchmark)\b", text):
            score += 10
        # Tier-1 authority outlet bonus when topic already matches
        if score > 0 and TIER1_OUTLET_RE.search(outlet_text):
            score += 15
            hits.append("tier1_outlet")
        score = min(100, score)
        if score > best_score:
            best_score = score
            best_brand = brand
            best_hits = hits

    return {
        "score": best_score,
        "brand": best_brand if best_score > 0 else "none",
        "matched_keywords": best_hits[:8],
        "disqualified_reason": "" if best_score >= min_score else ("review_queue" if best_score >= 25 else "below_relevance_threshold"),
    }


def _query_fingerprint(item: dict[str, Any]) -> str:
    norm = f"{item.get('platform','')}|{item.get('reply_email','').lower()}|{re.sub(r'\\W+', '', item.get('summary','').lower())[:60]}"
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]


class PRAutopilotStore:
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
                CREATE TABLE IF NOT EXISTS pr_queries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fingerprint TEXT UNIQUE NOT NULL,
                    platform TEXT NOT NULL,
                    brand TEXT NOT NULL,
                    score INTEGER NOT NULL DEFAULT 0,
                    matched_keywords TEXT DEFAULT '',
                    disqualified_reason TEXT DEFAULT '',
                    summary TEXT NOT NULL,
                    outlet TEXT DEFAULT '',
                    journalist TEXT DEFAULT '',
                    reply_email TEXT DEFAULT '',
                    deadline TEXT DEFAULT '',
                    category TEXT DEFAULT '',
                    query_body TEXT NOT NULL,
                    requirements TEXT DEFAULT '',
                    draft_subject TEXT DEFAULT '',
                    draft_body TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'draft_ready',
                    sent_at TEXT DEFAULT '',
                    pitch_id INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    def ingest_queries(
        self,
        items: list[dict[str, Any]],
        min_score: int = 35,
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        inserted = 0
        duplicates = 0
        matched: list[dict[str, Any]] = []
        review_queued: list[dict[str, Any]] = []
        skipped = 0

        with self._connect() as con:
            for item in items:
                fp = _query_fingerprint(item)
                exists = con.execute("SELECT id FROM pr_queries WHERE fingerprint = ?", (fp,)).fetchone()
                if exists:
                    duplicates += 1
                    continue

                scoring = score_query_relevance(item, min_score=min_score)
                score = int(scoring["score"])
                if score >= min_score:
                    brand = scoring["brand"]
                    status = "draft_ready"
                elif score >= 25:
                    brand = scoring["brand"]
                    status = "review_queue"
                else:
                    brand = "none"
                    status = "skipped"
                draft_subject = ""
                draft_body = ""

                if status in ("draft_ready", "review_queue"):
                    draft = draft_journalist_pitch(
                        query=f"{item.get('summary','')}\n{item.get('query_body','')}",
                        brand=brand,
                        platform=item.get("platform", "sos"),
                        journalist=item.get("journalist", ""),
                        outlet=item.get("outlet", ""),
                    )
                    draft_subject = _scrub_cliches(draft["subject"])
                    draft_body = _scrub_cliches(draft["pitch_text"])
                else:
                    skipped += 1

                cur = con.execute(
                    """
                    INSERT INTO pr_queries (
                        fingerprint, platform, brand, score, matched_keywords, disqualified_reason,
                        summary, outlet, journalist, reply_email, deadline, category,
                        query_body, requirements, draft_subject, draft_body, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        fp,
                        item.get("platform", "sos"),
                        brand,
                        score,
                        ", ".join(scoring.get("matched_keywords", [])),
                        scoring.get("disqualified_reason", ""),
                        item.get("summary", ""),
                        item.get("outlet", ""),
                        item.get("journalist", ""),
                        item.get("reply_email", ""),
                        item.get("deadline", ""),
                        item.get("category", ""),
                        item.get("query_body", ""),
                        item.get("requirements", ""),
                        draft_subject,
                        draft_body,
                        status,
                        now,
                        now,
                    ),
                )
                qid = cur.lastrowid
                inserted += 1
                if status == "draft_ready":
                    row = con.execute("SELECT * FROM pr_queries WHERE id = ?", (qid,)).fetchone()
                    if row:
                        matched.append(dict(row))
                elif status == "review_queue":
                    row = con.execute("SELECT * FROM pr_queries WHERE id = ?", (qid,)).fetchone()
                    if row:
                        review_queued.append(dict(row))

        return {
            "ok": True,
            "parsed": len(items),
            "inserted": inserted,
            "duplicates": duplicates,
            "matched_count": len(matched),
            "review_queue_count": len(review_queued),
            "skipped_count": skipped,
            "min_score": min_score,
            "matched": matched,
            "review_queued": review_queued,
        }

    def rescore_non_sent(self, min_score: int = 35) -> dict[str, Any]:
        """Re-score existing skipped/review_queue queries after keyword or threshold upgrades."""
        now = datetime.now(timezone.utc).isoformat()
        promoted: list[dict[str, Any]] = []
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM pr_queries WHERE status IN ('skipped', 'review_queue')"
            ).fetchall()
            for r in rows:
                item = dict(r)
                scoring = score_query_relevance(item, min_score=min_score)
                score = int(scoring["score"])
                if score >= min_score:
                    brand = scoring["brand"]
                    status = "draft_ready"
                elif score >= 25:
                    brand = scoring["brand"]
                    status = "review_queue"
                else:
                    brand = "none"
                    status = "skipped"
                draft_subject = item.get("draft_subject", "")
                draft_body = item.get("draft_body", "")
                if status in ("draft_ready", "review_queue") and not draft_body:
                    draft = draft_journalist_pitch(
                        query=f"{item.get('summary','')}\n{item.get('query_body','')}",
                        brand=brand,
                        platform=item.get("platform", "sos"),
                        journalist=item.get("journalist", ""),
                        outlet=item.get("outlet", ""),
                    )
                    draft_subject = _scrub_cliches(draft["subject"])
                    draft_body = _scrub_cliches(draft["pitch_text"])
                con.execute(
                    """
                    UPDATE pr_queries
                    SET brand=?, score=?, matched_keywords=?, disqualified_reason=?,
                        draft_subject=?, draft_body=?, status=?, updated_at=?
                    WHERE id=?
                    """,
                    (
                        brand,
                        score,
                        ", ".join(scoring.get("matched_keywords", [])),
                        scoring.get("disqualified_reason", ""),
                        draft_subject,
                        draft_body,
                        status,
                        now,
                        item["id"],
                    ),
                )
                if status in ("draft_ready", "review_queue"):
                    promoted.append({"id": item["id"], "status": status, "score": score, "brand": brand, "outlet": item["outlet"], "summary": item["summary"]})
        return {"ok": True, "rescored": len(rows), "promoted_count": len(promoted), "promoted": promoted}

    def list_queries(self, status: str = "", min_score: int = 0, limit: int = 40) -> dict[str, Any]:
        clauses = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if min_score > 0:
            clauses.append("score >= ?")
            params.append(min_score)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 200)))
        with self._connect() as con:
            rows = con.execute(
                f"SELECT * FROM pr_queries {where} ORDER BY CASE status WHEN 'draft_ready' THEN 0 WHEN 'sent' THEN 1 ELSE 2 END, score DESC, id DESC LIMIT ?",
                params,
            ).fetchall()
            counts = con.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'draft_ready' THEN 1 ELSE 0 END) AS draft_ready,
                    SUM(CASE WHEN status = 'sent' THEN 1 ELSE 0 END) AS sent,
                    SUM(CASE WHEN status = 'skipped' THEN 1 ELSE 0 END) AS skipped
                FROM pr_queries
                """
            ).fetchone()
        return {
            "summary": {
                "total": int(counts["total"] or 0),
                "draft_ready": int(counts["draft_ready"] or 0),
                "sent": int(counts["sent"] or 0),
                "skipped": int(counts["skipped"] or 0),
            },
            "queries": [dict(r) for r in rows],
        }

    def get_query(self, query_id: int) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM pr_queries WHERE id = ?", (query_id,)).fetchone()
        return dict(row) if row else None

    def count_sent_today(self) -> int:
        day_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._connect() as con:
            row = con.execute(
                "SELECT COUNT(*) AS c FROM pr_queries WHERE status = 'sent' AND sent_at LIKE ?",
                (f"{day_prefix}%",),
            ).fetchone()
        return int(row["c"] or 0) if row else 0

    def recently_emailed_recipient(self, reply_email: str, days: int = 14) -> bool:
        if not reply_email:
            return False
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        with self._connect() as con:
            row = con.execute(
                "SELECT id FROM pr_queries WHERE status = 'sent' AND LOWER(reply_email) = LOWER(?) AND sent_at >= ? LIMIT 1",
                (reply_email, cutoff),
            ).fetchone()
        return bool(row)

    def mark_status(self, query_id: int, status: str, pitch_id: int = 0) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as con:
            if status == "sent":
                con.execute(
                    "UPDATE pr_queries SET status = ?, sent_at = ?, pitch_id = ?, updated_at = ? WHERE id = ?",
                    (status, now, pitch_id, now, query_id),
                )
            else:
                con.execute(
                    "UPDATE pr_queries SET status = ?, updated_at = ? WHERE id = ?",
                    (status, now, query_id),
                )
            row = con.execute("SELECT * FROM pr_queries WHERE id = ?", (query_id,)).fetchone()
        if not row:
            raise ValueError(f"PR query #{query_id} not found")
        return dict(row)


def _decode_mime_header(val: str) -> str:
    if not val:
        return ""
    parts = decode_header(val)
    out = []
    for chunk, enc in parts:
        if isinstance(chunk, bytes):
            out.append(chunk.decode(enc or "utf-8", errors="ignore"))
        else:
            out.append(str(chunk))
    return "".join(out)


def _extract_email_body(msg: email.message.Message) -> str:
    text_parts: list[str] = []
    html_parts: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = (part.get_content_type() or "").lower()
            disp = (part.get("Content-Disposition") or "").lower()
            if "attachment" in disp:
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="ignore")
            if ctype == "text/plain":
                text_parts.append(decoded)
            elif ctype == "text/html":
                html_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            decoded = payload.decode(msg.get_content_charset() or "utf-8", errors="ignore")
            if (msg.get_content_type() or "").lower() == "text/html":
                html_parts.append(decoded)
            else:
                text_parts.append(decoded)
    if text_parts:
        return "\n".join(text_parts)
    return _clean_text("\n".join(html_parts))


def notify_matched_queries_signal(matched: list[dict[str, Any]]) -> dict[str, Any]:
    if not matched:
        return {"ok": True, "skipped": "no_new_matches"}
    lines = [f"Digital PR Alert: {len(matched)} high-match journalist quer{'y' if len(matched)==1 else 'ies'} ready:"]
    for q in matched[:4]:
        lines.append(
            f"\n#{q['id']} [{q['platform'].upper()} · {q['brand']} · {q['score']}/100]\n"
            f"Outlet: {q['outlet'] or 'TBD'} | Deadline: {q['deadline'] or 'ASAP'}\n"
            f"Topic: {q['summary']}\n"
            f"To: {q['reply_email'] or '(check digest)'}\n"
            f"Send: google-stack pr send {q['id']}"
        )
    lines.append("\nReview/Edit in cockpit: http://127.0.0.1:8194")
    return _send_signal_bridge("\n".join(lines))


def scan_raw_digest(
    raw_text: str,
    platform_hint: str = "",
    min_score: int = 35,
    notify_signal: bool = False,
) -> dict[str, Any]:
    items = parse_digest_text(raw_text, platform_hint=platform_hint)
    store = PRAutopilotStore()
    res = store.ingest_queries(items, min_score=min_score)
    if notify_signal and res.get("matched"):
        res["signal_delivery"] = notify_matched_queries_signal(res["matched"])
    return res


def find_thunderbird_inboxes() -> list[Path]:
    """Locate local Thunderbird synced IMAP INBOX mbox files (most recently modified first)."""
    candidates: list[Path] = []
    for base in (Path.home() / ".config" / "thunderbird", Path.home() / ".thunderbird"):
        if base.is_dir():
            candidates.extend(p for p in base.glob("*/ImapMail/*/INBOX") if p.is_file() and p.stat().st_size > 0)
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates


def scan_thunderbird_digests(
    tail_mb: int = 8,
    min_score: int = 35,
    notify_signal: bool = False,
) -> dict[str, Any]:
    """Fast tail-scan of local Thunderbird synced IMAP INBOX mbox files for SOS & HARO digests."""
    inboxes = find_thunderbird_inboxes()
    if not inboxes:
        return {"ok": False, "error": "No Thunderbird ImapMail INBOX found in ~/.config/thunderbird or ~/.thunderbird."}

    # Scan the most recently updated INBOX (deduplicated by email server dir)
    inbox = inboxes[0]
    sz = inbox.stat().st_size
    read_bytes = min(sz, max(1, tail_mb) * 1024 * 1024)
    with open(inbox, "rb") as f:
        f.seek(max(0, sz - read_bytes))
        tail = f.read()

    starts = [m.start() for m in re.finditer(rb"(?m)^From ", tail)]
    emails_checked = 0
    digests_found = 0
    all_items: list[dict[str, Any]] = []

    for idx, pos in enumerate(starts):
        end = starts[idx + 1] if idx + 1 < len(starts) else len(tail)
        raw = tail[pos:end]
        # Strip the mbox 'From ...' envelope line
        nl = raw.find(b"\n")
        if nl == -1:
            continue
        msg = email.message_from_bytes(raw[nl + 1 :])
        emails_checked += 1
        sender = _decode_mime_header(msg.get("From", ""))
        subject = _decode_mime_header(msg.get("Subject", ""))
        probe = f"{sender} {subject}".lower()
        if not any(
            tok in probe
            for tok in ("sourceofsources", "source of sources", "helpareporter", "haro", "featured.com", "helpab2bwriter", "qwoted")
        ):
            continue
        # Skip welcome / verification / unsubscribe system notices (only parse real query digests)
        if any(skip in subject.lower() for skip in ("verify your email", "welcome to sos", "welcome to haro", "confirm your")):
            continue
        digests_found += 1
        body = _extract_email_body(msg)
        items = parse_digest_text(body, email_subject=subject, email_sender=sender)
        all_items.extend(items)

    store = PRAutopilotStore()
    res = store.ingest_queries(all_items, min_score=min_score)
    res["source"] = "thunderbird"
    res["inbox_path"] = str(inbox)
    res["emails_checked"] = emails_checked
    res["digests_found"] = digests_found
    if notify_signal and res.get("matched"):
        res["signal_delivery"] = notify_matched_queries_signal(res["matched"])
    return res


def compose_in_thunderbird(
    query_id: int,
    custom_subject: str | None = None,
    custom_body: str | None = None,
) -> dict[str, Any]:
    """Open a pre-filled compose window in Neal's running Thunderbird for 1-click human review & send."""
    store = PRAutopilotStore()
    q = store.get_query(query_id)
    if not q:
        return {"ok": False, "error": f"PR query #{query_id} not found."}
    if not q.get("reply_email"):
        return {"ok": False, "error": f"PR query #{query_id} has no reply email."}

    tb_bin = Path.home() / "Desktop" / "thunderbird" / "thunderbird"
    cmd_bin = str(tb_bin) if tb_bin.is_file() else "thunderbird"
    subject = _scrub_cliches((custom_subject or q.get("draft_subject") or f"Source for {q['summary'][:60]}").strip())
    body = _scrub_cliches((custom_body or q.get("draft_body") or "").strip())

    drafts_dir = Path.home() / ".local" / "share" / "google-stack-hub" / "pr-drafts"
    drafts_dir.mkdir(parents=True, exist_ok=True)
    body_file = drafts_dir / f"pr-query-{query_id}.txt"
    body_file.write_text(body, encoding="utf-8")

    safe_to = q["reply_email"].replace("'", "")
    safe_subj = subject.replace("'", "")
    compose_arg = f"to='{safe_to}',subject='{safe_subj}',message='{body_file}'"
    env = dict(os.environ)
    env.setdefault("DISPLAY", ":0")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    subprocess.Popen([cmd_bin, "-compose", compose_arg], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {
        "ok": True,
        "query_id": query_id,
        "to": q["reply_email"],
        "subject": subject,
        "body_file": str(body_file),
        "launcher": cmd_bin,
    }


def scan_imap_digests(
    since_days: int = 2,
    min_score: int = 0,
    notify_signal: bool = False,
) -> dict[str, Any]:
    cfg = load_mail_config(mask_secret=False)
    if not cfg.get("configured"):
        return {
            "ok": False,
            "error": "PR mailbox not configured. Run `google-stack pr mail-config` first.",
            "setup_cmd": "google-stack pr mail-config --provider gmail --email your@gmail.com --password '<app-password>'",
        }
    threshold = min_score or int(cfg.get("min_score", 35))
    since_str = (datetime.now(timezone.utc) - timedelta(days=max(1, since_days))).strftime("%d-%b-%Y")

    imap = imaplib.IMAP4_SSL(cfg["imap_host"], cfg["imap_port"], timeout=20)
    emails_checked = 0
    digests_found = 0
    all_items: list[dict[str, Any]] = []

    try:
        imap.login(cfg["email"], cfg["password"])
        imap.select("INBOX", readonly=True)
        status, data = imap.search(None, f"(SINCE {since_str})")
        if status == "OK" and data and data[0]:
            msg_ids = data[0].split()[-80:]  # cap to latest 80 recent emails
            for mid in reversed(msg_ids):
                emails_checked += 1
                st, hdr_data = imap.fetch(mid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                if st != "OK" or not hdr_data or not isinstance(hdr_data[0], tuple):
                    continue
                hdr_msg = email.message_from_bytes(hdr_data[0][1])
                sender = _decode_mime_header(hdr_msg.get("From", ""))
                subject = _decode_mime_header(hdr_msg.get("Subject", ""))
                probe = f"{sender} {subject}".lower()
                if not any(
                    tok in probe
                    for tok in (
                        "sourceofsources",
                        "source of sources",
                        "helpareporter",
                        "haro",
                        "featured.com",
                        "helpab2bwriter",
                        "qwoted",
                    )
                ):
                    continue

                digests_found += 1
                st2, full_data = imap.fetch(mid, "(RFC822)")
                if st2 != "OK" or not full_data or not isinstance(full_data[0], tuple):
                    continue
                full_msg = email.message_from_bytes(full_data[0][1])
                body = _extract_email_body(full_msg)
                items = parse_digest_text(body, email_subject=subject, email_sender=sender)
                all_items.extend(items)
    finally:
        try:
            imap.logout()
        except Exception:
            pass

    store = PRAutopilotStore()
    res = store.ingest_queries(all_items, min_score=threshold)
    res["emails_checked"] = emails_checked
    res["digests_found"] = digests_found
    res["since_days"] = since_days
    if notify_signal and res.get("matched"):
        res["signal_delivery"] = notify_matched_queries_signal(res["matched"])
    return res


def send_pr_pitch(
    query_id: int,
    dry_run: bool = False,
    custom_subject: str | None = None,
    custom_body: str | None = None,
) -> dict[str, Any]:
    store = PRAutopilotStore()
    q = store.get_query(query_id)
    if not q:
        return {"ok": False, "error": f"PR query #{query_id} not found."}
    if q["status"] == "sent":
        return {"ok": False, "error": f"PR query #{query_id} was already sent at {q['sent_at']}."}
    if not q.get("reply_email"):
        return {"ok": False, "error": f"PR query #{query_id} has no journalist reply email parsed."}
    if q.get("score", 0) < 35:
        return {"ok": False, "error": f"Refusing to send low-relevance query #{query_id} (score {q['score']}/100) to protect SOS/HARO standing."}

    cfg = load_mail_config(mask_secret=False)
    subject = _scrub_cliches((custom_subject or q.get("draft_subject") or f"Source for {q['summary'][:60]}").strip())
    body = _scrub_cliches((custom_body or q.get("draft_body") or "").strip())
    if not body:
        return {"ok": False, "error": "Pitch body is empty."}

    # Brand-pure sender name (never leak personal/NullAI into FoundFast commercial emails)
    profile = BRAND_EXPERT_BIOS.get(q.get("brand", "foundfast"), BRAND_EXPERT_BIOS["foundfast"])
    sender_name = profile["brand"] if q.get("brand") == "foundfast" else cfg.get("from_name", profile["spokesperson"])

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "query_id": query_id,
            "from": formataddr((sender_name, cfg.get("email") or "unconfigured@example.com")),
            "to": q["reply_email"],
            "subject": subject,
            "word_count": len(body.split()),
            "body": body,
        }

    if not cfg.get("configured"):
        return {
            "ok": False,
            "error": "PR mailbox not configured yet. Configure IMAP/SMTP with `google-stack pr mail-config` first.",
        }

    sent_today = store.count_sent_today()
    if sent_today >= int(cfg.get("daily_send_cap", 6)):
        return {
            "ok": False,
            "error": f"Daily anti-spam send cap reached ({sent_today}/{cfg['daily_send_cap']}). Try again tomorrow.",
        }
    if store.recently_emailed_recipient(q["reply_email"], days=14):
        return {
            "ok": False,
            "error": f"Duplicate-recipient guard: {q['reply_email']} was already pitched within the last 14 days.",
        }

    msg = EmailMessage()
    msg["From"] = formataddr((sender_name, cfg["email"]))
    msg["To"] = q["reply_email"]
    if cfg.get("reply_to"):
        msg["Reply-To"] = cfg["reply_to"]
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=cfg["email"].split("@")[-1])
    msg.set_content(body)

    if cfg["smtp_ssl"]:
        with smtplib.SMTP_SSL(cfg["smtp_host"], cfg["smtp_port"], timeout=20) as smtp:
            smtp.login(cfg["email"], cfg["password"])
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(cfg["smtp_host"], cfg["smtp_port"], timeout=20) as smtp:
            smtp.starttls()
            smtp.login(cfg["email"], cfg["password"])
            smtp.send_message(msg)

    # Log into PRStore backlink tracker automatically
    pr_store = PRStore()
    pitch_rec = pr_store.add_pitch(
        platform=q["platform"],
        brand=q["brand"],
        topic=q["summary"],
        target_url=profile["url"],
        outlet=q["outlet"],
        journalist=q["journalist"],
        notes=f"Sent via PR Autopilot to {q['reply_email']} (score {q['score']}/100)",
    )
    updated_q = store.mark_status(query_id, "sent", pitch_id=int(pitch_rec["id"]))
    return {
        "ok": True,
        "dry_run": False,
        "query_id": query_id,
        "pitch_id": pitch_rec["id"],
        "to": q["reply_email"],
        "subject": subject,
        "sent_at": updated_q["sent_at"],
    }


def install_pr_timer(enable: bool = True) -> dict[str, Any]:
    """Install a 3x/day systemd user timer aligned to SOS & HARO digest drops (6 AM, 1 PM, 6 PM)."""
    unit_dir = Path.home() / ".config" / "systemd" / "user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    bin_path = str(Path.home() / ".local" / "bin" / "google-stack")
    if not Path(bin_path).is_file():
        bin_path = "/usr/local/bin/google-stack"

    service_path = unit_dir / "google-stack-pr-scan.service"
    timer_path = unit_dir / "google-stack-pr-scan.timer"

    service_text = (
        "[Unit]\n"
        "Description=Google Stack Hub Digital PR Digest Scanner (SOS & HARO)\n"
        "After=network-online.target\n\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart={bin_path} --json pr scan --auto --notify-signal\n"
    )
    timer_text = (
        "[Unit]\n"
        "Description=Scan Source of Sources & HARO digests 3x daily (6:00, 13:00, 18:00)\n\n"
        "[Timer]\n"
        "OnCalendar=*-*-* 06:00:00\n"
        "OnCalendar=*-*-* 13:00:00\n"
        "OnCalendar=*-*-* 18:00:00\n"
        "RandomizedDelaySec=120\n"
        "Persistent=true\n\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    service_path.write_text(service_text, encoding="utf-8")
    timer_path.write_text(timer_text, encoding="utf-8")

    enabled_ok = False
    msg = "Wrote unit files."
    if enable:
        try:
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=True, capture_output=True, text=True)
            subprocess.run(
                ["systemctl", "--user", "enable", "--now", "google-stack-pr-scan.timer"],
                check=True,
                capture_output=True,
                text=True,
            )
            enabled_ok = True
            msg = "Enabled and started google-stack-pr-scan.timer (06:00, 13:00, 18:00 daily)."
        except Exception as exc:
            msg = f"Wrote unit files, but systemctl --user enable failed: {exc}"

    return {
        "ok": True,
        "enabled": enabled_ok,
        "service_path": str(service_path),
        "timer_path": str(timer_path),
        "schedule": ["06:00", "13:00", "18:00"],
        "message": msg,
    }
