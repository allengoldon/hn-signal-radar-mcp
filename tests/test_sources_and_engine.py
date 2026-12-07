"""Offline tests for Algolia HN adapters, Zero-PII scrubbing, pain scoring, and RadarEngine."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from typing import Any, Dict

from src.engine import RadarEngine, detect_competitor_mentions, detect_pain_signals
from src.models import RadarConfig
from src.sources import (
    build_algolia_search_url,
    sanitize_external_url,
    strip_html_and_scrub_pii,
)


class _StubFetcher:
    def __init__(self, responses: Dict[str, Any]) -> None:
        self._responses = responses
        self.called_urls: list[str] = []

    def get_json(self, url: str) -> Any:
        self.called_urls.append(url)
        for prefix, payload in self._responses.items():
            if prefix in url:
                return payload
        return {"hits": []}


class TestSourcesAndEngine(unittest.TestCase):
    def test_url_builder_and_zero_pii_scrubbing(self) -> None:
        url = build_algolia_search_url(
            query="ai agent",
            feed_type="ask_hn",
            min_points=10,
            min_comments=3,
            cutoff_unix=1796000000,
            hits_per_page=20,
            by_date=False,
        )
        self.assertTrue(url.startswith("https://hn.algolia.com/api/v1/search?"))
        self.assertIn("tags=ask_hn", url)
        self.assertIn("points%3E%3D10", url)
        self.assertIn("num_comments%3E%3D3", url)

        scrubbed = strip_html_and_scrub_pii(
            "<p>Contact founder@example.com or +1-415-555-0199 — it&#x27;s broken!</p>"
        )
        self.assertNotIn("founder@example.com", scrubbed)
        self.assertNotIn("415-555-0199", scrubbed)
        self.assertIn("[REDACTED_EMAIL]", scrubbed)
        self.assertIn("[REDACTED_PHONE]", scrubbed)
        self.assertIn("it's broken!", scrubbed)

        clean_ext, domain = sanitize_external_url(
            "https://www.Example.com/launch?utm_source=hn&plan=pro&ref=home"
        )
        self.assertEqual(clean_ext, "https://www.example.com/launch?plan=pro")
        self.assertEqual(domain, "example.com")

    def test_pain_and_competitor_detectors(self) -> None:
        raw_pts, phrases, cats = detect_pain_signals(
            "Ask HN: Alternative to expensive CRM? We are migrating away from VendorX because it's a nightmare."
        )
        self.assertGreaterEqual(raw_pts, 40.0)
        self.assertIn("alternative_to", phrases)
        self.assertIn("migrating_away", phrases)
        self.assertIn("pain_point", phrases)
        self.assertIn("alternative_seeking", cats)
        self.assertIn("migration_churn", cats)

        comps = detect_competitor_mentions(
            "Switching from Zapier to an open-source MCP workflow engine",
            "https://github.com/org/repo",
            ["zapier", "n8n", "make"],
        )
        self.assertEqual(comps, ["zapier"])

    def test_engine_deduplication_zero_pii_comment_enrichment_and_brief(self) -> None:
        fixed_now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        ask_hit = {
            "objectID": "5001",
            "story_id": 5001,
            "author": "secret_user_123",
            "title": "Ask HN: Looking for an alternative to Zapier for AI agent MCP workflows",
            "story_text": "<p>Zapier is too expensive and brittle. Email me at alice@private-corp.io or +1 650 555 0101.</p>",
            "url": "",
            "points": 84,
            "num_comments": 42,
            "created_at": "2026-12-07T02:00:00Z",
            "created_at_i": int(fixed_now.timestamp()) - 36000,
            "_tags": ["story", "ask_hn", "author_secret_user_123"],
        }
        show_hit = {
            "objectID": "5002",
            "story_id": 5002,
            "author": "builder_bob",
            "title": "Show HN: Open-source MCP Audit CLI for DevTools",
            "story_text": "<p>We built an open-source TypeScript CLI.</p>",
            "url": "https://github.com/acme/mcp-audit?utm_source=hn",
            "points": 120,
            "num_comments": 24,
            "created_at": "2026-12-06T12:00:00Z",
            "created_at_i": int(fixed_now.timestamp()) - 86400,
            "_tags": ["story", "show_hn", "author_builder_bob"],
        }
        item_5001 = {
            "id": 5001,
            "children": [
                {
                    "id": 50011,
                    "type": "comment",
                    "author": "commenter_xyz",
                    "created_at": "2026-12-07T04:00:00Z",
                    "created_at_i": int(fixed_now.timestamp()) - 28800,
                    "text": "<p>We are struggling with Zapier enterprise pricing too! Reach out bob@hidden.dev.</p>",
                    "children": [],
                }
            ],
        }
        item_5002 = {"id": 5002, "children": []}

        fetcher = _StubFetcher(
            {
                "tags=ask_hn": {"hits": [ask_hit]},
                "tags=show_hn": {"hits": [show_hit]},
                "/items/5001": item_5001,
                "/items/5002": item_5002,
            }
        )
        engine = RadarEngine(fetcher=fetcher, clock_fn=lambda: fixed_now)
        cfg = RadarConfig.from_input(
            {
                "queries": ["mcp"],
                "competitorKeywords": ["Zapier"],
                "feedTypes": ["show_hn", "ask_hn"],
                "includeTopComments": True,
                "maxCommentEnrichments": 2,
                "minPoints": 5,
            }
        )
        result = engine.run(cfg)
        summary_json = json.dumps(result.to_summary_dict())

        # Strict Zero-PII assertions
        for pii in ("secret_user_123", "builder_bob", "commenter_xyz", "alice@private-corp.io", "650 555 0101", "bob@hidden.dev"):
            self.assertNotIn(pii, summary_json)
            self.assertNotIn(pii, result.markdown_brief)

        self.assertEqual(result.total_deduplicated, 2)
        self.assertEqual(result.total_returned, 2)
        self.assertEqual(result.competitor_signals_count, 1)
        self.assertEqual(result.launch_signals_count, 1)
        self.assertGreaterEqual(result.pain_signals_count, 1)
        self.assertIn("Zapier", result.competitor_mentions_summary)

        top = result.signals[0]
        self.assertEqual(top.hn_object_id, "5001")
        self.assertEqual(top.signal_type, "competitor_watch")
        self.assertGreaterEqual(len(top.top_pain_comments), 1)
        self.assertIn("struggling_with", top.matched_pain_phrases)
        self.assertIn("# Hacker News & Show HN Pain-Point, Launch & Trend Brief", result.markdown_brief)

    def test_finite_budget_caps_queries_and_signals(self) -> None:
        fixed_now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        hits = [
            {
                "objectID": str(6000 + i),
                "story_id": 6000 + i,
                "title": f"Show HN: Tool {i}",
                "points": 20 + i,
                "num_comments": 5,
                "created_at_i": int(fixed_now.timestamp()) - 3600,
                "_tags": ["story", "show_hn"],
            }
            for i in range(5)
        ]
        fetcher = _StubFetcher({"tags=show_hn": {"hits": hits}})
        engine = RadarEngine(fetcher=fetcher, clock_fn=lambda: fixed_now)
        # Budget: $0.015 = 15,000 micro-USD -> $0.005 start + $0.002 query = $0.007 -> 2 signals ($0.008) max!
        cfg = RadarConfig.from_input(
            {
                "queries": ["tool"],
                "feedTypes": ["show_hn"],
                "maxBudgetUsd": 0.015,
            }
        )
        result = engine.run(cfg)
        self.assertEqual(result.total_returned, 2)
        self.assertTrue(result.billing["budget_stopped"])
        self.assertLessEqual(result.billing["total_usd"], 0.015)


if __name__ == "__main__":
    unittest.main()
