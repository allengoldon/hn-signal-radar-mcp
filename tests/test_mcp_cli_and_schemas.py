"""Offline tests for MCP JSON-RPC 2.0 server, CLI entrypoint, and .actor schemas."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.engine import RadarEngine
from src.main import run_cli
from src.mcp_server import HnRadarMcpServer

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


class _StubFetcher:
    def get_json(self, url: str):
        return {
            "hits": [
                {
                    "objectID": "7001",
                    "story_id": 7001,
                    "title": "Ask HN: Why is there no simple MCP billing proxy?",
                    "story_text": "Struggling with per-seat pricing for AI agent tooling.",
                    "points": 55,
                    "num_comments": 31,
                    "created_at": "2026-12-07T08:00:00Z",
                    "created_at_i": 1796630400,
                    "_tags": ["story", "ask_hn"],
                }
            ]
        }


class TestMcpCliAndSchemas(unittest.TestCase):
    def setUp(self) -> None:
        fixed_now = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
        self.engine = RadarEngine(fetcher=_StubFetcher(), clock_fn=lambda: fixed_now)

    def test_mcp_stdio_lifecycle_tools_and_resources(self) -> None:
        server = HnRadarMcpServer(engine=self.engine)
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "list_hn_sources_and_taxonomy", "arguments": {}},
            },
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "scan_hn_signals",
                    "arguments": {"queries": ["mcp"], "feed_types": ["ask_hn"]},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "get_hn_trend_brief",
                    "arguments": {"queries": ["mcp"], "feed_types": ["ask_hn"]},
                },
            },
            {"jsonrpc": "2.0", "id": 7, "method": "resources/list"},
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "resources/read",
                "params": {"uri": "hn-radar://pricing"},
            },
        ]
        in_stream = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
        out_stream = io.StringIO()
        server.serve_stdio(stdin=in_stream, stdout=out_stream)

        responses = [json.loads(line) for line in out_stream.getvalue().splitlines() if line.strip()]
        # 8 responses (notification emits none)
        self.assertEqual(len(responses), 8)
        self.assertEqual(responses[0]["result"]["serverInfo"]["name"], "hn-signal-radar-mcp")
        self.assertEqual(len(responses[2]["result"]["tools"]), 3)
        self.assertEqual(responses[4]["result"]["structuredContent"]["total_returned"], 1)
        self.assertIn("# Hacker News & Show HN", responses[5]["result"]["content"][0]["text"])
        self.assertEqual(len(responses[6]["result"]["resources"]), 2)
        self.assertIn("PAY_PER_EVENT", responses[7]["result"]["contents"][0]["text"])

    def test_cli_outputs_json_and_markdown_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_json = Path(tmpdir) / "out.json"
            out_md = Path(tmpdir) / "HN_TREND_BRIEF.md"
            buf = io.StringIO()
            old_stdout = __import__("sys").stdout
            try:
                __import__("sys").stdout = buf
                rc = run_cli(
                    [
                        "--queries",
                        "mcp",
                        "--feed-types",
                        "ask_hn",
                        "--format",
                        "markdown",
                        "--output-json",
                        str(out_json),
                        "--output-md",
                        str(out_md),
                    ],
                    engine=self.engine,
                )
            finally:
                __import__("sys").stdout = old_stdout

            self.assertEqual(rc, 0)
            self.assertTrue(out_json.is_file())
            self.assertTrue(out_md.is_file())
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed["total_returned"], 1)
            self.assertIn("Ask HN: Why is there no simple MCP billing proxy?", out_md.read_text(encoding="utf-8"))

    def test_actor_schemas_and_ppe_plan_valid(self) -> None:
        actor_dir = PACKAGE_ROOT / ".actor"
        for filename in (
            "actor.json",
            "input_schema.json",
            "output_schema.json",
            "dataset_schema.json",
            "pay_per_event_plan.json",
        ):
            path = actor_dir / filename
            self.assertTrue(path.is_file(), f"Missing {path}")
            json.loads(path.read_text(encoding="utf-8"))

        ppe = json.loads((actor_dir / "pay_per_event_plan.json").read_text(encoding="utf-8"))
        event_names = {ev["eventName"] for ev in ppe["events"]}
        self.assertEqual(
            event_names,
            {"apify-actor-start", "hn-algolia-query", "hn-signal-emitted"},
        )


if __name__ == "__main__":
    unittest.main()
