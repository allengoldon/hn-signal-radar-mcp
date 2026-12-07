"""Data models and input normalization for Hacker News & Show HN Signal Radar."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

SUPPORTED_FEED_TYPES: Tuple[str, ...] = (
    "show_hn",
    "ask_hn",
    "launch_hn",
    "front_page",
    "story",
    "comment",
)
SUPPORTED_SORT_MODES: Tuple[str, ...] = (
    "signal_score_desc",
    "pain_score_desc",
    "points_desc",
    "comments_desc",
    "newest_desc",
)

DEFAULT_QUERIES: Tuple[str, ...] = ("ai agent", "mcp", "devtools")
DEFAULT_FEED_TYPES: Tuple[str, ...] = ("show_hn", "ask_hn")

SOURCE_LABELS: Dict[str, str] = {
    "algolia_search": "Algolia HN Search API v1 (hn.algolia.com/api/v1/search)",
    "algolia_search_by_date": "Algolia HN Chronological API v1 (hn.algolia.com/api/v1/search_by_date)",
    "algolia_items": "Algolia HN Item Thread API v1 (hn.algolia.com/api/v1/items/{id})",
}


def _parse_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "y", "on"):
        return True
    if text in ("0", "false", "no", "n", "off"):
        return False
    return default


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _parse_string_list(raw: Any) -> List[str]:
    if raw is None:
        return []
    items: List[str] = []
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",")]
    elif isinstance(raw, Sequence) and not isinstance(raw, (bytes, bytearray)):
        for entry in raw:
            if entry is not None:
                text = str(entry).strip()
                if text:
                    items.append(text)
    deduped: List[str] = []
    seen = set()
    for item in items:
        if not item:
            continue
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def parse_optional_budget_usd(value: Any) -> Optional[float]:
    """Parse an optional budget limit in USD safely.

    Returns ``None`` when unlimited, empty, non-finite (e.g., ``float('inf')``
    from Apify Unlimited budget runs), or non-positive.
    """
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed) or parsed <= 0.0:
        return None
    return parsed


@dataclass(frozen=True)
class RadarConfig:
    """Normalized execution configuration for a Hacker News Signal Radar run."""

    queries: Tuple[str, ...] = DEFAULT_QUERIES
    competitor_keywords: Tuple[str, ...] = ()
    feed_types: Tuple[str, ...] = DEFAULT_FEED_TYPES
    time_window_hours: int = 168
    min_points: int = 5
    min_comments: int = 0
    only_pain_points: bool = False
    include_top_comments: bool = False
    max_comment_enrichments: int = 5
    sort_by: str = "signal_score_desc"
    max_results_per_query: int = 25
    max_output_items: int = 40
    max_budget_usd: Optional[float] = None

    @classmethod
    def from_input(
        cls,
        raw_input: Optional[Mapping[str, Any]],
        env_max_charge_usd: Optional[str] = None,
    ) -> "RadarConfig":
        data = dict(raw_input or {})

        if "queries" in data:
            queries_list = _parse_string_list(data.get("queries"))
        elif "keywords" in data:
            queries_list = _parse_string_list(data.get("keywords"))
        else:
            queries_list = list(DEFAULT_QUERIES)

        comp_raw = (
            data.get("competitorKeywords")
            if "competitorKeywords" in data
            else data.get("competitor_keywords")
        )
        if comp_raw is None and "competitors" in data:
            comp_raw = data.get("competitors")
        competitors_list = _parse_string_list(comp_raw)

        feeds_raw = (
            data.get("feedTypes")
            if "feedTypes" in data
            else data.get("feed_types")
        )
        if feeds_raw is None and "modes" in data:
            feeds_raw = data.get("modes")
        if feeds_raw is None:
            feeds_list = list(DEFAULT_FEED_TYPES)
        else:
            feeds_list = []
            for entry in _parse_string_list(feeds_raw):
                norm = entry.lower().replace("-", "_").replace(" ", "_")
                if norm not in SUPPORTED_FEED_TYPES:
                    raise ValueError(
                        f"Unsupported feed_type '{entry}'. Supported: {SUPPORTED_FEED_TYPES}"
                    )
                if norm not in feeds_list:
                    feeds_list.append(norm)
            if not feeds_list:
                feeds_list = list(DEFAULT_FEED_TYPES)

        time_window_raw = (
            data.get("timeWindowHours")
            if "timeWindowHours" in data
            else data.get("time_window_hours")
        )
        time_window_hours = _clamp_int(time_window_raw, 168, 0, 8760)

        min_points_raw = (
            data.get("minPoints")
            if "minPoints" in data
            else data.get("min_points")
        )
        min_points = _clamp_int(min_points_raw, 5, 0, 5000)

        min_comments_raw = (
            data.get("minComments")
            if "minComments" in data
            else data.get("min_comments")
        )
        min_comments = _clamp_int(min_comments_raw, 0, 0, 5000)

        only_pain_raw = (
            data.get("onlyPainPoints")
            if "onlyPainPoints" in data
            else data.get("only_pain_points")
        )
        only_pain_points = _parse_bool(only_pain_raw, False)

        include_comments_raw = (
            data.get("includeTopComments")
            if "includeTopComments" in data
            else data.get("include_top_comments")
        )
        include_top_comments = _parse_bool(include_comments_raw, False)

        max_enrich_raw = (
            data.get("maxCommentEnrichments")
            if "maxCommentEnrichments" in data
            else data.get("max_comment_enrichments")
        )
        max_comment_enrichments = _clamp_int(max_enrich_raw, 5, 0, 20)

        sort_raw = (
            data.get("sortBy") if "sortBy" in data else data.get("sort_by")
        ) or "signal_score_desc"
        sort_by = str(sort_raw).strip().lower()
        if sort_by not in SUPPORTED_SORT_MODES:
            sort_by = "signal_score_desc"

        per_query_raw = (
            data.get("maxResultsPerQuery")
            if "maxResultsPerQuery" in data
            else data.get("max_results_per_query")
        )
        max_results_per_query = _clamp_int(per_query_raw, 25, 1, 100)

        max_out_raw = (
            data.get("maxOutputItems")
            if "maxOutputItems" in data
            else data.get("max_output_items")
        )
        max_output_items = _clamp_int(max_out_raw, 40, 1, 200)

        explicit_budget = parse_optional_budget_usd(
            data.get("maxBudgetUsd")
            if "maxBudgetUsd" in data
            else data.get("max_budget_usd")
        )
        if explicit_budget is None:
            cents_raw = (
                data.get("maxBudgetCents")
                if "maxBudgetCents" in data
                else data.get("max_budget_cents")
            )
            if cents_raw is not None:
                try:
                    cents = int(cents_raw)
                    if cents > 0:
                        explicit_budget = round(cents / 100.0, 6)
                except (TypeError, ValueError):
                    pass

        env_budget = parse_optional_budget_usd(env_max_charge_usd)
        effective_budget: Optional[float]
        if explicit_budget is not None and env_budget is not None:
            effective_budget = min(explicit_budget, env_budget)
        else:
            effective_budget = explicit_budget if explicit_budget is not None else env_budget

        return cls(
            queries=tuple(queries_list),
            competitor_keywords=tuple(competitors_list),
            feed_types=tuple(feeds_list),
            time_window_hours=time_window_hours,
            min_points=min_points,
            min_comments=min_comments,
            only_pain_points=only_pain_points,
            include_top_comments=include_top_comments,
            max_comment_enrichments=max_comment_enrichments,
            sort_by=sort_by,
            max_results_per_query=max_results_per_query,
            max_output_items=max_output_items,
            max_budget_usd=effective_budget,
        )


@dataclass
class HnCommentInsight:
    """Zero-PII excerpt of a high-signal HN discussion comment."""

    comment_id: str
    created_at: str
    text_excerpt: str
    pain_score: float
    matched_pain_phrases: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class HnSignalItem:
    """Normalized, Zero-PII, scored Hacker News product/pain/trend signal."""

    hn_object_id: str
    story_id: str
    item_kind: str
    feed_category: str
    signal_type: str
    title: str
    hn_url: str
    external_url: str
    story_domain: str
    created_at: str
    created_at_i: int
    age_hours: float
    points: int
    num_comments: int
    comments_per_point: float
    signal_score: float = 0.0
    signal_tier: str = "watch"
    pain_score: float = 0.0
    traction_score: float = 0.0
    recency_score: float = 0.0
    score_breakdown: Dict[str, float] = field(default_factory=dict)
    matched_queries: List[str] = field(default_factory=list)
    matched_feeds: List[str] = field(default_factory=list)
    matched_competitors: List[str] = field(default_factory=list)
    matched_pain_phrases: List[str] = field(default_factory=list)
    pain_categories: List[str] = field(default_factory=list)
    topic_clusters: List[str] = field(default_factory=list)
    summary_excerpt: str = ""
    top_pain_comments: List[HnCommentInsight] = field(default_factory=list)
    source_endpoint: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["top_pain_comments"] = [c.to_dict() for c in self.top_pain_comments]
        return data


@dataclass
class SourceExecutionStat:
    """Execution telemetry for an Algolia HN Search API endpoint."""

    source: str
    label: str
    queries_attempted: int = 0
    queries_succeeded: int = 0
    queries_failed: int = 0
    raw_hits_collected: int = 0
    elapsed_ms: float = 0.0
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RadarRunResult:
    """Complete execution summary, billing ledger, signals, and Markdown brief."""

    run_timestamp: str
    config: Dict[str, Any]
    total_raw_hits: int
    total_deduplicated: int
    total_returned: int
    pain_signals_count: int
    launch_signals_count: int
    competitor_signals_count: int
    topic_distribution: Dict[str, int]
    pain_category_distribution: Dict[str, int]
    competitor_mentions_summary: Dict[str, int]
    billing: Dict[str, Any]
    source_stats: List[SourceExecutionStat]
    signals: List[HnSignalItem]
    markdown_brief: str

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "run_timestamp": self.run_timestamp,
            "zero_pii_policy": (
                "No HN author handles, personal emails, phone numbers, or IP addresses "
                "are emitted. Free text is HTML-stripped and scrubbed for emails and phones."
            ),
            "config": self.config,
            "total_raw_hits": self.total_raw_hits,
            "total_deduplicated": self.total_deduplicated,
            "total_returned": self.total_returned,
            "pain_signals_count": self.pain_signals_count,
            "launch_signals_count": self.launch_signals_count,
            "competitor_signals_count": self.competitor_signals_count,
            "topic_distribution": self.topic_distribution,
            "pain_category_distribution": self.pain_category_distribution,
            "competitor_mentions_summary": self.competitor_mentions_summary,
            "billing": self.billing,
            "source_stats": [s.to_dict() for s in self.source_stats],
            "signals": [sig.to_dict() for sig in self.signals],
        }
