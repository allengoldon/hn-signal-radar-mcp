"""Core orchestration, B2B pain/launch/trend scoring, and HN_TREND_BRIEF.md generator."""

from __future__ import annotations

import math
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from src.billing import (
    BillingLedger,
    EVENT_ACTOR_START,
    EVENT_ALGOLIA_QUERY,
    EVENT_SIGNAL_EMITTED,
)
from src.fetcher import FetchError, SafeHttpFetcher
from src.models import (
    HnCommentInsight,
    HnSignalItem,
    RadarConfig,
    RadarRunResult,
    SOURCE_LABELS,
    SourceExecutionStat,
)
from src.sources import (
    ALGOLIA_HN_BASE,
    fetch_algolia_item,
    fetch_algolia_search,
    flatten_item_comments,
    format_utc_iso,
    parse_utc_timestamp,
    sanitize_external_url,
    strip_html_and_scrub_pii,
)

PAIN_PHRASE_PATTERNS: Tuple[Tuple[str, str, float, re.Pattern[str]], ...] = (
    ("alternative_to", "alternative_seeking", 18.0, re.compile(r"\balternative(?:s)?\s+to\b", re.I)),
    ("replacement_for", "alternative_seeking", 18.0, re.compile(r"\breplacement(?:s)?\s+for\b", re.I)),
    ("looking_for", "alternative_seeking", 14.0, re.compile(r"\blooking\s+for\s+(?:a|an|some|the\s+best)\b", re.I)),
    ("anyone_built", "alternative_seeking", 16.0, re.compile(r"\b(?:has\s+anyone\s+built|anyone\s+using|what\s+do\s+you\s+use\s+for)\b", re.I)),
    ("recommend_tool", "alternative_seeking", 12.0, re.compile(r"\brecommend(?:ation|ed)?\s+(?:a|an|for)\b", re.I)),
    ("migrating_away", "migration_churn", 20.0, re.compile(r"\b(?:migrating|moving|switching)\s+(?:away\s+)?from\b", re.I)),
    ("switched_from", "migration_churn", 16.0, re.compile(r"\b(?:switched|ditching|replaced)\s+from\b", re.I)),
    ("wish_there_was", "unmet_need", 20.0, re.compile(r"\b(?:wish\s+there\s+was|why\s+is\s+there\s+no|somebody\s+build)\b", re.I)),
    ("missing_feature", "unmet_need", 15.0, re.compile(r"\b(?:missing\s+feature|biggest\s+gap|nobody\s+solves)\b", re.I)),
    ("struggling_with", "workflow_friction", 16.0, re.compile(r"\bstruggling\s+with\b", re.I)),
    ("pain_point", "workflow_friction", 18.0, re.compile(r"\b(?:pain\s+point|frustrating|nightmare|broken|unusable)\b", re.I)),
    ("tedious_manual", "workflow_friction", 14.0, re.compile(r"\b(?:tedious|manual\s+process|brittle|flaky|footgun)\b", re.I)),
    ("too_expensive", "cost_pricing_pain", 18.0, re.compile(r"\b(?:too\s+expensive|overpriced|enterprise\s+pricing|bill\s+shock|pricing\s+changed)\b", re.I)),
    ("vendor_lockin", "cost_pricing_pain", 15.0, re.compile(r"\b(?:vendor\s+lock-?in|seat\s+tax|per-seat\s+pricing)\b", re.I)),
)

TOPIC_CLUSTER_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("ai_agents_mcp", re.compile(r"\b(?:ai\s+agent|agents|mcp|model\s+context\s+protocol|llm|rag|claude|openai|anthropic|gemini|copilot|evals?)\b", re.I)),
    ("devtools_infra", re.compile(r"\b(?:devtools|cli|sdk|ide|compiler|kubernetes|docker|ci/cd|postgres|sqlite|rust|typescript|python|observability|terraform)\b", re.I)),
    ("b2b_saas", re.compile(r"\b(?:saas|b2b|crm|erp|workflow|automation|webhook|analytics|dashboard|onboarding|self-serve|multi-tenant)\b", re.I)),
    ("security_compliance", re.compile(r"\b(?:security|soc\s?2|compliance|gdpr|hipaa|cve|vulnerability|auth|oauth|sso|rbac|secrets?)\b", re.I)),
    ("data_engineering", re.compile(r"\b(?:etl|elt|data\s+pipeline|warehouse|duckdb|parquet|kafka|airflow|dbt|scraping|crawler)\b", re.I)),
    ("fintech_payments", re.compile(r"\b(?:billing|stripe|invoice|payments?|fintech|tax|vat|ledger|accounting|payroll)\b", re.I)),
    ("open_source", re.compile(r"\b(?:open[- ]source|oss|mit\s+license|apache\s+2|self-host(?:ed|ing)?|github\.com)\b", re.I)),
)

LAUNCH_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*(?:show|launch)\s+hn\s*:", re.I),
    re.compile(r"\b(?:we\s+built|i\s+built|introducing|open[- ]sourced|v1\.0|announcing)\b", re.I),
)


def detect_pain_signals(text: str) -> Tuple[float, List[str], List[str]]:
    """Detect B2B pain & unmet-need phrases deterministically; return (raw_pts, phrases, categories)."""
    if not text:
        return 0.0, [], []
    matched_phrases: List[str] = []
    categories: List[str] = []
    raw_pts = 0.0
    for phrase_id, category, weight, pattern in PAIN_PHRASE_PATTERNS:
        if pattern.search(text):
            matched_phrases.append(phrase_id)
            if category not in categories:
                categories.append(category)
            raw_pts += weight
    return min(70.0, raw_pts), matched_phrases, categories


def detect_competitor_mentions(
    text: str,
    url: str,
    competitors: Sequence[str],
) -> List[str]:
    """Return competitor keywords matched via case-insensitive word-boundary search."""
    if not competitors:
        return []
    haystack = f"{text}\n{url}"
    matched: List[str] = []
    for comp in competitors:
        term = comp.strip()
        if not term:
            continue
        pattern = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
        if pattern.search(haystack):
            matched.append(term)
    return matched


def classify_topic_clusters(text: str, domain: str) -> List[str]:
    combined = f"{text} {domain}".strip()
    clusters: List[str] = []
    for cluster_name, pattern in TOPIC_CLUSTER_PATTERNS:
        if pattern.search(combined):
            clusters.append(cluster_name)
    return clusters


def classify_feed_category(tags: Sequence[str], title: str, requested_feed: str) -> str:
    tag_set = {str(t).lower() for t in tags}
    lowered_title = title.strip().lower()
    if lowered_title.startswith("launch hn:") or requested_feed == "launch_hn":
        return "launch_hn"
    if "show_hn" in tag_set or lowered_title.startswith("show hn:"):
        return "show_hn"
    if "ask_hn" in tag_set or lowered_title.startswith("ask hn:"):
        return "ask_hn"
    if "comment" in tag_set:
        return "comment"
    if "front_page" in tag_set:
        return "front_page"
    return "story"


def score_hn_signal(
    item: HnSignalItem,
    raw_pain_pts: float,
    is_launch_match: bool,
) -> HnSignalItem:
    """Compute deterministic 0-100 pain_score, traction_score, recency_score, and signal_score."""
    # 1. Pain Score (0-100)
    engagement_ratio = item.comments_per_point
    debate_bonus = 0.0
    if item.num_comments >= 15 and engagement_ratio >= 1.0:
        debate_bonus = 18.0
    elif item.num_comments >= 5 and engagement_ratio >= 0.7:
        debate_bonus = 10.0

    ask_hn_bonus = 12.0 if item.feed_category == "ask_hn" else 0.0
    comment_bonus = 8.0 if item.item_kind == "comment" and raw_pain_pts > 0 else 0.0
    thread_comment_bonus = min(15.0, sum(c.pain_score * 0.15 for c in item.top_pain_comments))
    item.pain_score = round(
        min(100.0, raw_pain_pts + debate_bonus + ask_hn_bonus + comment_bonus + thread_comment_bonus),
        1,
    )

    # 2. Traction Score (0-100) using log1p scaling on points & comments
    pts_component = min(60.0, (math.log1p(max(0, item.points)) / math.log1p(500)) * 60.0)
    cmt_component = min(40.0, (math.log1p(max(0, item.num_comments)) / math.log1p(250)) * 40.0)
    item.traction_score = round(min(100.0, pts_component + cmt_component), 1)

    # 3. Recency Score (0-100)
    age = max(0.0, item.age_hours)
    if age <= 24.0:
        recency = 100.0
    elif age <= 72.0:
        recency = 85.0
    elif age <= 168.0:
        recency = 70.0
    elif age <= 360.0:
        recency = 50.0
    elif age <= 720.0:
        recency = 35.0
    else:
        recency = 18.0
    item.recency_score = round(recency, 1)

    # 4. Signal Type Classification
    if item.matched_competitors:
        item.signal_type = "competitor_watch"
    elif item.pain_score >= 30.0 or (
        item.matched_pain_phrases and item.feed_category not in ("show_hn", "launch_hn")
    ):
        item.signal_type = "b2b_pain_point"
    elif item.feed_category in ("show_hn", "launch_hn") or is_launch_match:
        item.signal_type = "product_launch"
    else:
        item.signal_type = "tech_trend"

    # 5. Composite Signal Score (0-100)
    competitor_boost = 10.0 if item.matched_competitors else 0.0
    launch_boost = 6.0 if item.feed_category in ("show_hn", "launch_hn") else 0.0
    b2b_topic_boost = 5.0 if any(t in ("ai_agents_mcp", "b2b_saas", "devtools_infra", "security_compliance") for t in item.topic_clusters) else 0.0

    composite = (
        item.traction_score * 0.42
        + item.pain_score * 0.33
        + item.recency_score * 0.25
        + competitor_boost
        + launch_boost
        + b2b_topic_boost
    )
    item.signal_score = round(max(0.0, min(100.0, composite)), 1)
    item.score_breakdown = {
        "traction_weighted": round(item.traction_score * 0.42, 1),
        "pain_weighted": round(item.pain_score * 0.33, 1),
        "recency_weighted": round(item.recency_score * 0.25, 1),
        "relevance_bonus": round(competitor_boost + launch_boost + b2b_topic_boost, 1),
    }

    if item.signal_score >= 75.0:
        item.signal_tier = "hot"
    elif item.signal_score >= 55.0:
        item.signal_tier = "strong"
    elif item.signal_score >= 35.0:
        item.signal_tier = "notable"
    else:
        item.signal_tier = "watch"

    return item


def _sort_signals(items: List[HnSignalItem], sort_by: str) -> List[HnSignalItem]:
    if sort_by == "pain_score_desc":
        return sorted(items, key=lambda s: (-s.pain_score, -s.signal_score, -s.points))
    if sort_by == "points_desc":
        return sorted(items, key=lambda s: (-s.points, -s.num_comments, -s.signal_score))
    if sort_by == "comments_desc":
        return sorted(items, key=lambda s: (-s.num_comments, -s.points, -s.signal_score))
    if sort_by == "newest_desc":
        return sorted(items, key=lambda s: (-s.created_at_i, -s.signal_score))
    return sorted(items, key=lambda s: (-s.signal_score, -s.pain_score, -s.points))


def render_markdown_brief(result_without_md: RadarRunResult) -> str:
    """Render an executive HN_TREND_BRIEF.md summarizing pain points, launches, and trends."""
    cfg = result_without_md.config
    billing = result_without_md.billing
    signals = result_without_md.signals

    lines: List[str] = [
        "# Hacker News & Show HN Pain-Point, Launch & Trend Brief",
        "",
        f"- **Generated (UTC):** `{result_without_md.run_timestamp}`",
        f"- **Queries:** `{', '.join(cfg.get('queries') or []) or '(broad feed)'}`",
        f"- **Feed Types:** `{', '.join(cfg.get('feed_types') or [])}`",
        f"- **Lookback Window:** `{cfg.get('time_window_hours')}h` | **Min Points:** `{cfg.get('min_points')}`",
        f"- **Signals Returned:** `{result_without_md.total_returned}` (deduplicated from `{result_without_md.total_raw_hits}` raw hits)",
        f"- **Signal Mix:** Pain Points `{result_without_md.pain_signals_count}` | Product Launches `{result_without_md.launch_signals_count}` | Competitor Mentions `{result_without_md.competitor_signals_count}`",
        f"- **PPE Billing:** `${billing.get('total_usd', 0.0):.4f} USD` (budget_stopped=`{billing.get('budget_stopped', False)}`)",
        "- **Zero-PII Compliance:** No HN author usernames, personal emails, phone numbers, or IP addresses are stored or emitted.",
        "",
    ]

    if result_without_md.topic_distribution:
        lines.append("## Topic Cluster Distribution")
        lines.append("")
        lines.append("| Topic Cluster | Signal Count |")
        lines.append("| --- | ---: |")
        for topic, cnt in sorted(
            result_without_md.topic_distribution.items(), key=lambda kv: (-kv[1], kv[0])
        ):
            lines.append(f"| `{topic}` | {cnt} |")
        lines.append("")

    if result_without_md.pain_category_distribution:
        lines.append("## B2B Pain-Point Categories")
        lines.append("")
        lines.append("| Pain Category | Matched Signals |")
        lines.append("| --- | ---: |")
        for cat, cnt in sorted(
            result_without_md.pain_category_distribution.items(), key=lambda kv: (-kv[1], kv[0])
        ):
            lines.append(f"| `{cat}` | {cnt} |")
        lines.append("")

    if result_without_md.competitor_mentions_summary:
        lines.append("## Competitor Share-of-Voice")
        lines.append("")
        lines.append("| Competitor Keyword | Mentions |")
        lines.append("| --- | ---: |")
        for comp, cnt in sorted(
            result_without_md.competitor_mentions_summary.items(), key=lambda kv: (-kv[1], kv[0])
        ):
            lines.append(f"| `{comp}` | {cnt} |")
        lines.append("")

    lines.append("## Top Scored Signals")
    lines.append("")
    if not signals:
        lines.append("_No Hacker News signals matched the configured thresholds._")
        lines.append("")
    else:
        lines.append("| Rank | Feed | Type | Score | Pain | Pts | Cmts | Title | Domain |")
        lines.append("| ---: | --- | --- | ---: | ---: | ---: | ---: | --- | --- |")
        for idx, sig in enumerate(signals[:25], start=1):
            safe_title = sig.title.replace("|", "\\|")
            if len(safe_title) > 78:
                safe_title = safe_title[:75].rstrip() + "..."
            lines.append(
                f"| {idx} | `{sig.feed_category}` | `{sig.signal_type}` | "
                f"{sig.signal_score:.1f} ({sig.signal_tier}) | {sig.pain_score:.1f} | "
                f"{sig.points} | {sig.num_comments} | [{safe_title}]({sig.hn_url}) | `{sig.story_domain or 'news.ycombinator.com'}` |"
            )
        lines.append("")

        lines.append("## Signal Intelligence Cards (Top 10)")
        lines.append("")
        for idx, sig in enumerate(signals[:10], start=1):
            lines.append(f"### {idx}. {sig.title}")
            lines.append(
                f"- **HN Discussion:** {sig.hn_url}"
                + (f" | **Product/Link:** {sig.external_url}" if sig.external_url else "")
            )
            lines.append(
                f"- **Metrics:** Score `{sig.signal_score:.1f}` (`{sig.signal_tier}`) | Pain `{sig.pain_score:.1f}` | "
                f"Points `{sig.points}` | Comments `{sig.num_comments}` | Age `{sig.age_hours:.1f}h`"
            )
            if sig.matched_pain_phrases:
                lines.append(f"- **Pain Triggers:** `{', '.join(sig.matched_pain_phrases)}`")
            if sig.matched_competitors:
                lines.append(f"- **Competitors Matched:** `{', '.join(sig.matched_competitors)}`")
            if sig.topic_clusters:
                lines.append(f"- **Topic Clusters:** `{', '.join(sig.topic_clusters)}`")
            if sig.summary_excerpt:
                lines.append(f"- **Excerpt (Zero-PII):** {sig.summary_excerpt}")
            if sig.top_pain_comments:
                lines.append("- **Top Community Pain / Feedback Excerpts:**")
                for c in sig.top_pain_comments[:3]:
                    lines.append(
                        f"  - *(Pain {c.pain_score:.0f})* {c.text_excerpt}"
                    )
            lines.append("")

    lines.append("## Official API Telemetry")
    lines.append("")
    lines.append("| Endpoint | Attempted | Succeeded | Failed | Raw Hits | Elapsed (ms) |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for stat in result_without_md.source_stats:
        lines.append(
            f"| {stat.label} | {stat.queries_attempted} | {stat.queries_succeeded} | "
            f"{stat.queries_failed} | {stat.raw_hits_collected} | {stat.elapsed_ms:.1f} |"
        )
    lines.append("")
    return "\n".join(lines)


class RadarEngine:
    """Orchestrates Algolia HN Search API queries, Zero-PII scoring, PPE billing, and brief output."""

    def __init__(
        self,
        fetcher: Optional[SafeHttpFetcher] = None,
        clock_fn: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._fetcher = fetcher or SafeHttpFetcher()
        self._clock = clock_fn or (lambda: datetime.now(timezone.utc))

    def run(
        self,
        config: RadarConfig,
        charge_callback: Optional[Callable[[str, int], None]] = None,
    ) -> RadarRunResult:
        now = self._clock().astimezone(timezone.utc)
        now_unix = int(now.timestamp())
        cutoff_unix: Optional[int] = (
            now_unix - (config.time_window_hours * 3600)
            if config.time_window_hours > 0
            else None
        )

        ledger = BillingLedger(
            max_budget_usd=config.max_budget_usd,
            charge_callback=charge_callback,
        )

        search_stat = SourceExecutionStat(
            source="algolia_search",
            label=SOURCE_LABELS["algolia_search"],
        )
        by_date_stat = SourceExecutionStat(
            source="algolia_search_by_date",
            label=SOURCE_LABELS["algolia_search_by_date"],
        )
        items_stat = SourceExecutionStat(
            source="algolia_items",
            label=SOURCE_LABELS["algolia_items"],
        )

        # Build query plan: configured queries + competitor keywords (if not already in queries)
        planned_queries: List[str] = list(config.queries)
        seen_q = {q.lower() for q in planned_queries}
        for comp in config.competitor_keywords:
            if comp.lower() not in seen_q:
                planned_queries.append(comp)
                seen_q.add(comp.lower())
        if not planned_queries:
            planned_queries = [""]

        if not ledger.charge(EVENT_ACTOR_START, 1):
            return self._build_empty_result(
                now=now,
                config=config,
                ledger=ledger,
                stats=[search_stat, by_date_stat, items_stat],
            )

        candidates_by_id: Dict[str, Tuple[HnSignalItem, float, bool]] = {}
        total_raw_hits = 0

        for feed_type in config.feed_types:
            if ledger.budget_stopped:
                break
            for query_text in planned_queries:
                if not ledger.can_afford(EVENT_ALGOLIA_QUERY, 1):
                    ledger.mark_budget_stopped()
                    break

                use_by_date = (not query_text.strip()) or (config.sort_by == "newest_desc")
                stat = by_date_stat if use_by_date else search_stat
                stat.queries_attempted += 1
                t0 = time.monotonic()
                try:
                    endpoint_url, payload = fetch_algolia_search(
                        fetcher=self._fetcher,
                        query=query_text,
                        feed_type=feed_type,
                        min_points=config.min_points,
                        min_comments=config.min_comments,
                        cutoff_unix=cutoff_unix,
                        hits_per_page=config.max_results_per_query,
                        by_date=use_by_date,
                    )
                    stat.queries_succeeded += 1
                    ledger.charge(EVENT_ALGOLIA_QUERY, 1)
                except FetchError as exc:
                    stat.queries_failed += 1
                    stat.errors.append(f"{feed_type}/{query_text or '*'}: {exc}")
                    ledger.charge(EVENT_ALGOLIA_QUERY, 1)
                    stat.elapsed_ms += round((time.monotonic() - t0) * 1000.0, 2)
                    continue
                stat.elapsed_ms += round((time.monotonic() - t0) * 1000.0, 2)

                hits = payload.get("hits") or []
                if not isinstance(hits, list):
                    continue
                stat.raw_hits_collected += len(hits)
                total_raw_hits += len(hits)

                for hit in hits:
                    if not isinstance(hit, dict):
                        continue
                    parsed = self._parse_hit(
                        hit=hit,
                        now=now,
                        requested_feed=feed_type,
                        query_text=query_text,
                        competitors=config.competitor_keywords,
                        endpoint_url=endpoint_url,
                    )
                    if parsed is None:
                        continue
                    item, raw_pain, is_launch = parsed
                    if item.item_kind == "story":
                        if item.points < config.min_points or item.num_comments < config.min_comments:
                            continue

                    existing = candidates_by_id.get(item.hn_object_id)
                    if existing is None:
                        candidates_by_id[item.hn_object_id] = (item, raw_pain, is_launch)
                    else:
                        ex_item, ex_pain, ex_launch = existing
                        if query_text and query_text not in ex_item.matched_queries:
                            ex_item.matched_queries.append(query_text)
                        if feed_type not in ex_item.matched_feeds:
                            ex_item.matched_feeds.append(feed_type)
                        if is_launch and not ex_launch:
                            candidates_by_id[item.hn_object_id] = (ex_item, max(ex_pain, raw_pain), True)

        # Initial scoring
        scored_items: List[HnSignalItem] = [
            score_hn_signal(item, raw_pain_pts=raw_pain, is_launch_match=is_launch)
            for item, raw_pain, is_launch in candidates_by_id.values()
        ]

        if config.only_pain_points:
            scored_items = [
                s for s in scored_items if s.pain_score >= 25.0 or bool(s.matched_pain_phrases)
            ]

        scored_items = _sort_signals(scored_items, config.sort_by)

        # Optional /items/{id} thread comment enrichment for top ranked stories
        if config.include_top_comments and config.max_comment_enrichments > 0 and scored_items:
            enriched_count = 0
            for sig in scored_items:
                if enriched_count >= config.max_comment_enrichments:
                    break
                if sig.item_kind != "story" or not sig.story_id:
                    continue
                if not ledger.can_afford(EVENT_ALGOLIA_QUERY, 1):
                    ledger.mark_budget_stopped()
                    break
                items_stat.queries_attempted += 1
                t0 = time.monotonic()
                try:
                    _, item_payload = fetch_algolia_item(self._fetcher, sig.story_id)
                    items_stat.queries_succeeded += 1
                    ledger.charge(EVENT_ALGOLIA_QUERY, 1)
                except FetchError as exc:
                    items_stat.queries_failed += 1
                    items_stat.errors.append(f"item/{sig.story_id}: {exc}")
                    ledger.charge(EVENT_ALGOLIA_QUERY, 1)
                    items_stat.elapsed_ms += round((time.monotonic() - t0) * 1000.0, 2)
                    continue
                items_stat.elapsed_ms += round((time.monotonic() - t0) * 1000.0, 2)
                enriched_count += 1

                raw_comments = flatten_item_comments(item_payload, max_comments=30)
                items_stat.raw_hits_collected += len(raw_comments)
                insights: List[HnCommentInsight] = []
                for c in raw_comments:
                    c_text = strip_html_and_scrub_pii(c.get("text"), max_len=280)
                    if not c_text:
                        continue
                    c_pain, c_phrases, c_cats = detect_pain_signals(c_text)
                    if c_pain <= 0 and len(insights) >= 3:
                        continue
                    c_dt = parse_utc_timestamp(c.get("created_at"), c.get("created_at_i"))
                    insights.append(
                        HnCommentInsight(
                            comment_id=str(c.get("id") or ""),
                            created_at=format_utc_iso(c_dt),
                            text_excerpt=c_text,
                            pain_score=round(min(100.0, c_pain), 1),
                            matched_pain_phrases=c_phrases,
                        )
                    )
                    for p in c_phrases:
                        if p not in sig.matched_pain_phrases:
                            sig.matched_pain_phrases.append(p)
                    for cat in c_cats:
                        if cat not in sig.pain_categories:
                            sig.pain_categories.append(cat)

                insights.sort(key=lambda ci: (-ci.pain_score, ci.comment_id))
                sig.top_pain_comments = insights[:5]
                _, raw_pain, is_launch = candidates_by_id[sig.hn_object_id]
                score_hn_signal(sig, raw_pain_pts=raw_pain, is_launch_match=is_launch)

            scored_items = _sort_signals(scored_items, config.sort_by)

        total_deduplicated = len(scored_items)
        emitted = scored_items[: config.max_output_items]

        # Enforce finite budget cap on emitted records
        affordable_signals = ledger.max_affordable_units(EVENT_SIGNAL_EMITTED)
        if affordable_signals is not None and len(emitted) > affordable_signals:
            emitted = emitted[:affordable_signals]
            ledger.mark_budget_stopped()

        if emitted:
            ledger.charge(EVENT_SIGNAL_EMITTED, len(emitted))

        return self._finalize_result(
            now=now,
            config=config,
            total_raw_hits=total_raw_hits,
            total_deduplicated=total_deduplicated,
            emitted=emitted,
            ledger=ledger,
            stats=[s for s in (search_stat, by_date_stat, items_stat) if s.queries_attempted > 0 or s.source == "algolia_search"],
        )

    def _parse_hit(
        self,
        hit: Dict[str, Any],
        now: datetime,
        requested_feed: str,
        query_text: str,
        competitors: Sequence[str],
        endpoint_url: str,
    ) -> Optional[Tuple[HnSignalItem, float, bool]]:
        obj_id = str(hit.get("objectID") or "").strip()
        if not obj_id:
            return None

        tags = [str(t) for t in (hit.get("_tags") or []) if t is not None]
        is_comment = "comment" in tags or bool(hit.get("comment_text"))
        item_kind = "comment" if is_comment else "story"

        raw_title = (
            hit.get("title")
            if not is_comment
            else (hit.get("story_title") or f"Comment on HN item {hit.get('story_id') or obj_id}")
        )
        title = strip_html_and_scrub_pii(raw_title, max_len=240)
        if not title:
            return None

        story_id = str(hit.get("story_id") or obj_id).strip()
        hn_url = f"https://news.ycombinator.com/item?id={obj_id}"

        raw_ext = hit.get("story_url") if is_comment else hit.get("url")
        external_url, story_domain = sanitize_external_url(raw_ext)

        body_source = hit.get("comment_text") if is_comment else hit.get("story_text")
        summary_excerpt = strip_html_and_scrub_pii(body_source, max_len=420)

        created_at_i_raw = hit.get("created_at_i")
        created_at_i = int(created_at_i_raw) if isinstance(created_at_i_raw, (int, float)) else 0
        dt = parse_utc_timestamp(hit.get("created_at"), created_at_i)
        if created_at_i <= 0:
            created_at_i = int(dt.timestamp())
        age_hours = max(0.0, round((now - dt).total_seconds() / 3600.0, 2))

        points = int(hit.get("points") or 0)
        num_comments = int(hit.get("num_comments") or 0)
        comments_per_point = round(num_comments / max(1, points), 3)

        feed_category = classify_feed_category(tags, title, requested_feed)
        if requested_feed == "launch_hn" and feed_category != "launch_hn":
            if "launch hn" not in title.lower() and "launch hn" not in summary_excerpt.lower():
                return None

        combined_text = f"{title}\n{summary_excerpt}".strip()
        raw_pain_pts, pain_phrases, pain_categories = detect_pain_signals(combined_text)
        matched_competitors = detect_competitor_mentions(combined_text, external_url, competitors)
        topic_clusters = classify_topic_clusters(combined_text, story_domain)
        is_launch = feed_category in ("show_hn", "launch_hn") or any(
            pat.search(combined_text) for pat in LAUNCH_PATTERNS
        )

        item = HnSignalItem(
            hn_object_id=obj_id,
            story_id=story_id,
            item_kind=item_kind,
            feed_category=feed_category,
            signal_type="tech_trend",
            title=title,
            hn_url=hn_url,
            external_url=external_url,
            story_domain=story_domain,
            created_at=format_utc_iso(dt),
            created_at_i=created_at_i,
            age_hours=age_hours,
            points=points,
            num_comments=num_comments,
            comments_per_point=comments_per_point,
            matched_queries=[query_text] if query_text else [],
            matched_feeds=[requested_feed],
            matched_competitors=matched_competitors,
            matched_pain_phrases=pain_phrases,
            pain_categories=pain_categories,
            topic_clusters=topic_clusters,
            summary_excerpt=summary_excerpt,
            source_endpoint=endpoint_url.split("?", 1)[0],
        )
        return item, raw_pain_pts, is_launch

    def _build_empty_result(
        self,
        now: datetime,
        config: RadarConfig,
        ledger: BillingLedger,
        stats: List[SourceExecutionStat],
    ) -> RadarRunResult:
        return self._finalize_result(
            now=now,
            config=config,
            total_raw_hits=0,
            total_deduplicated=0,
            emitted=[],
            ledger=ledger,
            stats=stats,
        )

    def _finalize_result(
        self,
        now: datetime,
        config: RadarConfig,
        total_raw_hits: int,
        total_deduplicated: int,
        emitted: List[HnSignalItem],
        ledger: BillingLedger,
        stats: List[SourceExecutionStat],
    ) -> RadarRunResult:
        topic_dist: Dict[str, int] = {}
        pain_dist: Dict[str, int] = {}
        comp_dist: Dict[str, int] = {}
        pain_count = 0
        launch_count = 0
        comp_count = 0

        for sig in emitted:
            if sig.signal_type == "b2b_pain_point" or sig.pain_score >= 25.0:
                pain_count += 1
            if sig.signal_type == "product_launch" or sig.feed_category in ("show_hn", "launch_hn"):
                launch_count += 1
            if sig.matched_competitors:
                comp_count += 1
            for topic in sig.topic_clusters:
                topic_dist[topic] = topic_dist.get(topic, 0) + 1
            for cat in sig.pain_categories:
                pain_dist[cat] = pain_dist.get(cat, 0) + 1
            for comp in sig.matched_competitors:
                comp_dist[comp] = comp_dist.get(comp, 0) + 1

        cfg_dict = {
            "queries": list(config.queries),
            "competitor_keywords": list(config.competitor_keywords),
            "feed_types": list(config.feed_types),
            "time_window_hours": config.time_window_hours,
            "min_points": config.min_points,
            "min_comments": config.min_comments,
            "only_pain_points": config.only_pain_points,
            "include_top_comments": config.include_top_comments,
            "max_comment_enrichments": config.max_comment_enrichments,
            "sort_by": config.sort_by,
            "max_results_per_query": config.max_results_per_query,
            "max_output_items": config.max_output_items,
            "max_budget_usd": config.max_budget_usd,
        }

        result = RadarRunResult(
            run_timestamp=format_utc_iso(now),
            config=cfg_dict,
            total_raw_hits=total_raw_hits,
            total_deduplicated=total_deduplicated,
            total_returned=len(emitted),
            pain_signals_count=pain_count,
            launch_signals_count=launch_count,
            competitor_signals_count=comp_count,
            topic_distribution=topic_dist,
            pain_category_distribution=pain_dist,
            competitor_mentions_summary=comp_dist,
            billing=ledger.to_dict(),
            source_stats=stats,
            signals=emitted,
            markdown_brief="",
        )
        result.markdown_brief = render_markdown_brief(result)
        return result
