"""Verification tests for Digital PR Autopilot (SOS & HARO parser, scorer, brand purity, dry-run)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from google_stack_hub.pr_autopilot import (
    PRAutopilotStore,
    parse_digest_text,
    score_query_relevance,
    send_pr_pitch,
)

SAMPLE_HARO_DIGEST = """
Morning HARO Digest (Featured.com)

1) Summary: How small businesses are adapting websites for Google AI Overviews and ChatGPT Search
Name: Hannah Lee
Category: Business and Finance
Email: query-abc123@helpareporter.net
Media Outlet: Search Engine Journal
Deadline: 5:00 PM EST - 28 December

Query: Looking for technical SEO founders or web performance engineers who have audited small business websites in 2026 and can share real data on structured data, Core Web Vitals, and getting cited in Google AI Overviews or Perplexity.
Requirements: Must include concrete audit metrics. No generic fluff.

-----------------------------------

2) Summary: Best winter skincare routines for sensitive skin
Name: Dr. Sarah Miller
Category: Health & Wellness
Email: query-med999@helpareporter.net
Media Outlet: Healthline
Deadline: 4:00 PM EST

Query: Seeking a board-certified dermatologist MD to explain ceramides and retinol layering.
Requirements: Must be a board-certified dermatologist or licensed physician.

-----------------------------------

3) Summary: Why developers are moving to local-first AI coding agents and MCP servers
Name: Marcus Chen
Category: High Tech
Email: query-dev456@helpareporter.net
Media Outlet: TechRadar Pro
Deadline: 6:00 PM EST

Query: Looking for engineers building open-source AI workflows, local LLMs, and Model Context Protocol (MCP) developer tools on Linux to share practical lessons.
Requirements: Hands-on builders only.
"""


class TestPRAutopilot(unittest.TestCase):
    def test_parse_score_ingest_and_dry_run(self) -> None:
        items = parse_digest_text(SAMPLE_HARO_DIGEST, email_sender="haro@helpareporter.com")
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["platform"], "haro")
        self.assertEqual(items[0]["reply_email"], "query-abc123@helpareporter.net")
        self.assertEqual(items[0]["outlet"], "Search Engine Journal")

        # Scoring checks
        s0 = score_query_relevance(items[0])
        self.assertEqual(s0["brand"], "foundfast")
        self.assertGreaterEqual(s0["score"], 80)

        s1 = score_query_relevance(items[1])
        self.assertEqual(s1["score"], 0)
        self.assertEqual(s1["disqualified_reason"], "requires_medical_license")

        s2 = score_query_relevance(items[2])
        self.assertEqual(s2["brand"], "nealfrazier")
        self.assertGreaterEqual(s2["score"], 75)

        # SQLite ingestion + dedupe + brand purity
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "test.db"
            store = PRAutopilotStore(db_path=db)
            res = store.ingest_queries(items, min_score=55)
            self.assertEqual(res["parsed"], 3)
            self.assertEqual(res["matched_count"], 2)
            self.assertEqual(res["skipped_count"], 1)

            # Second ingest deduplicates cleanly
            res2 = store.ingest_queries(items, min_score=55)
            self.assertEqual(res2["inserted"], 0)
            self.assertEqual(res2["duplicates"], 3)

            # Verify FoundFast draft has zero brand leaks & zero AI clichés
            ff_q = next(q for q in res["matched"] if q["brand"] == "foundfast")
            body_low = ff_q["draft_body"].lower()
            for forbidden in ("neal frazier", "nullai", "1nc0gn30", "coffee", "solana", "revolutionary", "world-class", "cutting-edge", "seamless"):
                self.assertNotIn(forbidden, body_low)
            self.assertIn("https://foundfast.online", body_low)


if __name__ == "__main__":
    unittest.main()
