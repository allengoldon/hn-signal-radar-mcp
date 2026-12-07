"""Apify Actor and local CLI entrypoint for Hacker News & Show HN Signal Radar."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from src.engine import RadarEngine
from src.mcp_server import run_mcp_stdio
from src.models import RadarConfig, SUPPORTED_SORT_MODES


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hn-signal-radar-mcp",
        description=(
            "Extract B2B pain points, Show HN / Launch HN product launches, competitor mentions, "
            "and tech trend signals from Hacker News via hn.algolia.com/api/v1."
        ),
    )
    parser.add_argument(
        "--queries",
        type=str,
        default=None,
        help="Comma-separated search queries (e.g., 'ai agent,mcp,devtools'). Pass '' for broad feed.",
    )
    parser.add_argument(
        "--competitors",
        type=str,
        default=None,
        help="Comma-separated competitor names/brands to watch (e.g., 'cursor,supabase,vercel').",
    )
    parser.add_argument(
        "--feed-types",
        type=str,
        default=None,
        help="Comma-separated feed tags (show_hn,ask_hn,launch_hn,front_page,story,comment).",
    )
    parser.add_argument(
        "--time-window-hours",
        type=int,
        default=168,
        help="Lookback window in hours (0 = all time, 168 = 7 days).",
    )
    parser.add_argument(
        "--min-points",
        type=int,
        default=5,
        help="Minimum HN points threshold (0-5000).",
    )
    parser.add_argument(
        "--min-comments",
        type=int,
        default=0,
        help="Minimum HN comments threshold (0-5000).",
    )
    parser.add_argument(
        "--only-pain-points",
        action="store_true",
        help="Filter output to signals with B2B pain-point indicators.",
    )
    parser.add_argument(
        "--include-top-comments",
        action="store_true",
        help="Fetch /api/v1/items/{id} for top stories to extract community pain excerpts.",
    )
    parser.add_argument(
        "--max-comment-enrichments",
        type=int,
        default=5,
        help="Max stories to enrich with thread comments (0-20).",
    )
    parser.add_argument(
        "--sort-by",
        choices=SUPPORTED_SORT_MODES,
        default="signal_score_desc",
        help="Sort order for returned HN signals.",
    )
    parser.add_argument(
        "--max-results-per-query",
        type=int,
        default=25,
        help="Max Algolia hitsPerPage per query/feed (1-100).",
    )
    parser.add_argument(
        "--max-output-items",
        type=int,
        default=40,
        help="Max deduplicated signals to emit (1-200).",
    )
    parser.add_argument(
        "--max-budget-usd",
        type=float,
        default=None,
        help="Optional finite PPE budget cap in USD.",
    )
    parser.add_argument(
        "--format",
        choices=("json", "markdown"),
        default="json",
        help="Stdout format for local CLI execution.",
    )
    parser.add_argument(
        "--output-json",
        type=str,
        default=None,
        help="Optional file path to write the full JSON report.",
    )
    parser.add_argument(
        "--output-md",
        type=str,
        default=None,
        help="Optional file path to write HN_TREND_BRIEF.md.",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Run as a JSON-RPC 2.0 stdio Model Context Protocol (MCP) server.",
    )
    return parser


def _config_from_cli_args(args: argparse.Namespace) -> RadarConfig:
    raw: Dict[str, Any] = {
        "time_window_hours": args.time_window_hours,
        "min_points": args.min_points,
        "min_comments": args.min_comments,
        "only_pain_points": args.only_pain_points,
        "include_top_comments": args.include_top_comments,
        "max_comment_enrichments": args.max_comment_enrichments,
        "sort_by": args.sort_by,
        "max_results_per_query": args.max_results_per_query,
        "max_output_items": args.max_output_items,
    }
    if args.queries is not None:
        raw["queries"] = args.queries
    if args.competitors is not None:
        raw["competitor_keywords"] = args.competitors
    if args.feed_types is not None:
        raw["feed_types"] = args.feed_types
    if args.max_budget_usd is not None:
        raw["max_budget_usd"] = args.max_budget_usd

    return RadarConfig.from_input(
        raw,
        env_max_charge_usd=os.environ.get("ACTOR_MAX_TOTAL_CHARGE_USD"),
    )


def run_cli(
    argv: Optional[Sequence[str]] = None,
    engine: Optional[RadarEngine] = None,
) -> int:
    """Execute the standalone CLI or MCP stdio server."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.mcp:
        return run_mcp_stdio(engine=engine)

    config = _config_from_cli_args(args)
    active_engine = engine or RadarEngine()
    result = active_engine.run(config)
    summary = result.to_summary_dict()

    if args.output_json:
        out_json = Path(args.output_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(
            json.dumps(summary, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )

    if args.output_md:
        out_md = Path(args.output_md)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(result.markdown_brief, encoding="utf-8")

    if args.format == "markdown":
        sys.stdout.write(result.markdown_brief)
    else:
        sys.stdout.write(json.dumps(summary, indent=2, ensure_ascii=True) + "\n")
    sys.stdout.flush()
    return 0


async def run_apify_actor() -> None:
    """Run inside the Apify platform runtime with PPE charging and Dataset/KV outputs."""
    from apify import Actor  # type: ignore[import-not-found]

    async with Actor:
        raw_input = await Actor.get_input() or {}
        config = RadarConfig.from_input(
            raw_input,
            env_max_charge_usd=os.environ.get("ACTOR_MAX_TOTAL_CHARGE_USD"),
        )
        engine = RadarEngine()
        result = await asyncio.to_thread(engine.run, config)

        charge_fn = getattr(Actor, "charge", None)
        if callable(charge_fn):
            for event_name, count in result.billing.get("events", {}).items():
                if count > 0:
                    try:
                        await charge_fn(event_name=event_name, count=int(count))
                    except Exception as exc:  # pragma: no cover - platform SDK fallback
                        Actor.log.warning(
                            f"PPE charge warning for {event_name} x{count}: {exc}"
                        )

        if result.signals:
            await Actor.push_data([s.to_dict() for s in result.signals])

        await Actor.set_value("OUTPUT", result.to_summary_dict())
        await Actor.set_value(
            "HN_TREND_BRIEF.md",
            result.markdown_brief,
            content_type="text/markdown",
        )
        Actor.log.info(
            f"Completed HN Signal Radar run: raw_hits={result.total_raw_hits}, "
            f"returned={result.total_returned}, pain={result.pain_signals_count}, "
            f"launches={result.launch_signals_count}, total_usd={result.billing.get('total_usd')}"
        )


def _should_use_apify_runtime(argv: Sequence[str]) -> bool:
    if argv:
        return False
    if os.environ.get("APIFY_IS_AT_HOME", "").strip().lower() in ("1", "true", "yes"):
        return True
    try:
        import apify  # noqa: F401  # type: ignore[import-not-found]
    except ImportError:
        return False
    return bool(os.environ.get("APIFY_DEFAULT_KEY_VALUE_STORE_ID"))


def main(argv: Optional[Sequence[str]] = None) -> int:
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    if _should_use_apify_runtime(effective_argv):
        asyncio.run(run_apify_actor())
        return 0
    return run_cli(effective_argv)


if __name__ == "__main__":
    raise SystemExit(main())
