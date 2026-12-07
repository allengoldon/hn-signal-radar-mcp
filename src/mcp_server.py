"""JSON-RPC 2.0 stdio Model Context Protocol (MCP) Server for HN Signal Radar."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, IO, List, Mapping, Optional

from src import __version__
from src.engine import RadarEngine
from src.models import RadarConfig, SUPPORTED_FEED_TYPES, SUPPORTED_SORT_MODES
from src.sources import get_supported_sources_catalog

MCP_PROTOCOL_VERSION: str = "2024-11-05"
PACKAGE_ROOT: Path = Path(__file__).resolve().parent.parent


def _load_pricing_plan() -> Dict[str, Any]:
    plan_path = PACKAGE_ROOT / ".actor" / "pay_per_event_plan.json"
    if plan_path.is_file():
        return json.loads(plan_path.read_text(encoding="utf-8"))
    return {"pricingModel": "PAY_PER_EVENT", "events": []}


TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "name": "scan_hn_signals",
        "description": (
            "Scan Hacker News (Show HN, Ask HN, Launch HN, Front Page, Stories, Comments) "
            "via the official Algolia HN Search API v1 to extract Zero-PII B2B pain points, "
            "product launches, competitor mentions, and scored trend signals."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "queries": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Keywords or topics to search (e.g., ['ai agent', 'mcp', 'devtools']). "
                        "Pass [] to scan the broad feed."
                    ),
                },
                "competitor_keywords": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional competitor names/brands to monitor.",
                },
                "feed_types": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(SUPPORTED_FEED_TYPES)},
                    "default": ["show_hn", "ask_hn"],
                },
                "time_window_hours": {"type": "integer", "default": 168},
                "min_points": {"type": "integer", "default": 5},
                "min_comments": {"type": "integer", "default": 0},
                "only_pain_points": {"type": "boolean", "default": False},
                "include_top_comments": {"type": "boolean", "default": False},
                "max_comment_enrichments": {"type": "integer", "default": 5},
                "sort_by": {
                    "type": "string",
                    "enum": list(SUPPORTED_SORT_MODES),
                    "default": "signal_score_desc",
                },
                "max_results_per_query": {"type": "integer", "default": 25},
                "max_output_items": {"type": "integer", "default": 40},
                "max_budget_usd": {
                    "type": "number",
                    "description": "Optional finite PPE budget cap in USD.",
                },
            },
        },
    },
    {
        "name": "get_hn_trend_brief",
        "description": (
            "Generate an executive Markdown HN_TREND_BRIEF.md report summarizing Hacker News "
            "B2B pain-point categories, Show HN launches, competitor share-of-voice, and top signals."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "queries": {"type": "array", "items": {"type": "string"}},
                "competitor_keywords": {"type": "array", "items": {"type": "string"}},
                "feed_types": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(SUPPORTED_FEED_TYPES)},
                    "default": ["show_hn", "ask_hn"],
                },
                "time_window_hours": {"type": "integer", "default": 168},
                "min_points": {"type": "integer", "default": 5},
                "only_pain_points": {"type": "boolean", "default": False},
                "include_top_comments": {"type": "boolean", "default": False},
                "max_output_items": {"type": "integer", "default": 25},
            },
        },
    },
    {
        "name": "list_hn_sources_and_taxonomy",
        "description": (
            "List official free Algolia HN Search API endpoints (hn.algolia.com/api/v1), "
            "supported feed tags, pain-signal taxonomy, and Zero-PII / SSRF policies."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


RESOURCE_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "uri": "hn-radar://sources",
        "name": "Official Algolia HN Search API Catalog",
        "description": "Official hn.algolia.com/api/v1 endpoints, Zero-PII policy, and SSRF allowlist.",
        "mimeType": "application/json",
    },
    {
        "uri": "hn-radar://pricing",
        "name": "Pay-Per-Event Pricing Plan",
        "description": "Apify Pay-Per-Event (PPE) event definitions and USD rates.",
        "mimeType": "application/json",
    },
]


class HnRadarMcpServer:
    """Stateless JSON-RPC 2.0 MCP server wrapping RadarEngine."""

    def __init__(self, engine: Optional[RadarEngine] = None) -> None:
        self._engine = engine or RadarEngine()

    def handle_request(self, request: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
        """Process a single JSON-RPC 2.0 request and return a response dict (or None for notifications)."""
        if not isinstance(request, Mapping):
            return self._error(None, -32600, "Invalid Request: expected JSON object.")

        req_id = request.get("id")
        method = request.get("method")
        params = request.get("params") if isinstance(request.get("params"), Mapping) else {}

        if not isinstance(method, str) or not method:
            return self._error(req_id, -32600, "Invalid Request: missing method.")

        if method.startswith("notifications/"):
            return None

        if method == "initialize":
            return self._result(
                req_id,
                {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": {
                        "name": "hn-signal-radar-mcp",
                        "version": __version__,
                    },
                },
            )

        if method == "ping":
            return self._result(req_id, {})

        if method == "tools/list":
            return self._result(req_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            return self._handle_tool_call(req_id, params)

        if method == "resources/list":
            return self._result(req_id, {"resources": RESOURCE_DEFINITIONS})

        if method == "resources/read":
            return self._handle_resource_read(req_id, params)

        return self._error(req_id, -32601, f"Method not found: {method}")

    def _handle_tool_call(
        self, req_id: Any, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        tool_name = str(params.get("name") or "").strip()
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, Mapping):
            return self._error(req_id, -32602, "Tool arguments must be a JSON object.")

        if tool_name == "list_hn_sources_and_taxonomy":
            payload = get_supported_sources_catalog()
            return self._result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, indent=2, ensure_ascii=True),
                        }
                    ],
                    "structuredContent": payload,
                    "isError": False,
                },
            )

        if tool_name in ("scan_hn_signals", "get_hn_trend_brief"):
            try:
                config = RadarConfig.from_input(arguments)
            except ValueError as exc:
                return self._error(req_id, -32602, f"Invalid HN radar parameters: {exc}")

            result = self._engine.run(config)
            if tool_name == "scan_hn_signals":
                summary = result.to_summary_dict()
                return self._result(
                    req_id,
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(summary, indent=2, ensure_ascii=True),
                            }
                        ],
                        "structuredContent": summary,
                        "isError": False,
                    },
                )

            return self._result(
                req_id,
                {
                    "content": [{"type": "text", "text": result.markdown_brief}],
                    "structuredContent": {
                        "run_timestamp": result.run_timestamp,
                        "total_returned": result.total_returned,
                        "pain_signals_count": result.pain_signals_count,
                        "launch_signals_count": result.launch_signals_count,
                        "competitor_signals_count": result.competitor_signals_count,
                        "billing": result.billing,
                        "markdown_brief": result.markdown_brief,
                    },
                    "isError": False,
                },
            )

        return self._error(req_id, -32602, f"Unknown tool: {tool_name}")

    def _handle_resource_read(
        self, req_id: Any, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        uri = str(params.get("uri") or "").strip()
        if uri == "hn-radar://sources":
            text = json.dumps(get_supported_sources_catalog(), indent=2, ensure_ascii=True)
            return self._result(
                req_id,
                {
                    "contents": [
                        {"uri": uri, "mimeType": "application/json", "text": text}
                    ]
                },
            )
        if uri == "hn-radar://pricing":
            text = json.dumps(_load_pricing_plan(), indent=2, ensure_ascii=True)
            return self._result(
                req_id,
                {
                    "contents": [
                        {"uri": uri, "mimeType": "application/json", "text": text}
                    ]
                },
            )
        return self._error(req_id, -32602, f"Unknown resource URI: {uri}")

    def serve_stdio(
        self,
        stdin: Optional[IO[str]] = None,
        stdout: Optional[IO[str]] = None,
    ) -> None:
        """Serve newline-delimited JSON-RPC 2.0 MCP traffic over stdio."""
        in_stream = stdin or sys.stdin
        out_stream = stdout or sys.stdout

        for raw_line in in_stream:
            line = raw_line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError as exc:
                resp = self._error(None, -32700, f"Parse error: {exc}")
                out_stream.write(json.dumps(resp, ensure_ascii=True) + "\n")
                out_stream.flush()
                continue

            response = self.handle_request(request)
            if response is not None:
                out_stream.write(json.dumps(response, ensure_ascii=True) + "\n")
                out_stream.flush()

    @staticmethod
    def _result(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _error(req_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }


def run_mcp_stdio(engine: Optional[RadarEngine] = None) -> int:
    server = HnRadarMcpServer(engine=engine)
    server.serve_stdio()
    return 0
