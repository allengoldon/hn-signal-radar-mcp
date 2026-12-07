"""Official Algolia HN Search API v1 adapters, URL builders, and Zero-PII text normalizers."""

from __future__ import annotations

import html
import re
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from src.fetcher import SafeHttpFetcher
from src.models import SOURCE_LABELS

ALGOLIA_HN_BASE: str = "https://hn.algolia.com/api/v1"

_SCRIPT_STYLE_RE = re.compile(
    r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)\d{3,4}[\s.-]?\d{3,5}(?!\w)"
)
_TRACKING_PARAM_PREFIXES = ("utm_", "ref", "fbclid", "gclid", "mc_cid", "mc_eid")


def strip_html_and_scrub_pii(raw: Optional[str], max_len: int = 420) -> str:
    """Convert HN HTML text into clean plain text and redact emails/phones."""
    if not raw:
        return ""
    text = _SCRIPT_STYLE_RE.sub(" ", str(raw))
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = _PHONE_RE.sub("[REDACTED_PHONE]", text)
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if max_len > 0 and len(text) > max_len:
        return text[: max_len - 3].rstrip() + "..."
    return text


def parse_utc_timestamp(raw: Optional[str], created_at_i: Optional[int] = None) -> datetime:
    """Parse ISO-8601 string or epoch seconds into a timezone-aware UTC datetime."""
    if raw and isinstance(raw, str):
        text = raw.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            pass
    if isinstance(created_at_i, (int, float)) and created_at_i > 0:
        return datetime.fromtimestamp(float(created_at_i), tz=timezone.utc)
    return datetime.now(timezone.utc)


def format_utc_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sanitize_external_url(raw_url: Optional[str]) -> Tuple[str, str]:
    """Sanitize an external story URL, strip tracking params, and return (clean_url, domain)."""
    if not raw_url or not isinstance(raw_url, str):
        return "", ""
    text = raw_url.strip()
    if not text:
        return "", ""
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return "", ""
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return "", ""
    query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
    filtered_pairs = [
        (k, v)
        for k, v in query_pairs
        if not any(k.lower().startswith(prefix) for prefix in _TRACKING_PARAM_PREFIXES)
    ]
    clean_query = urllib.parse.urlencode(filtered_pairs)
    netloc = hostname
    if parsed.port:
        netloc = f"{hostname}:{parsed.port}"
    clean_url = urllib.parse.urlunparse(
        (parsed.scheme.lower(), netloc, parsed.path, "", clean_query, "")
    )
    domain = hostname[4:] if hostname.startswith("www.") else hostname
    return clean_url, domain


def _algolia_tag_for_feed(feed_type: str) -> str:
    if feed_type == "launch_hn":
        return "story"
    return feed_type


def build_algolia_search_url(
    query: str,
    feed_type: str,
    min_points: int = 0,
    min_comments: int = 0,
    cutoff_unix: Optional[int] = None,
    hits_per_page: int = 25,
    page: int = 0,
    by_date: bool = True,
) -> str:
    """Build a properly URL-encoded official Algolia HN Search API v1 URL."""
    endpoint = "search_by_date" if by_date else "search"
    tag = _algolia_tag_for_feed(feed_type)

    effective_query = query.strip()
    if feed_type == "launch_hn":
        if effective_query:
            effective_query = f'"Launch HN" {effective_query}'
        else:
            effective_query = '"Launch HN"'

    params: List[Tuple[str, str]] = [
        ("tags", tag),
        ("hitsPerPage", str(max(1, min(100, int(hits_per_page))))),
        ("page", str(max(0, int(page)))),
    ]
    if effective_query:
        params.insert(0, ("query", effective_query))

    numeric_filters: List[str] = []
    if cutoff_unix is not None and cutoff_unix > 0:
        numeric_filters.append(f"created_at_i>{int(cutoff_unix)}")
    if feed_type != "comment" and min_points > 0:
        numeric_filters.append(f"points>={int(min_points)}")
    if feed_type != "comment" and min_comments > 0:
        numeric_filters.append(f"num_comments>={int(min_comments)}")
    if numeric_filters:
        params.append(("numericFilters", ",".join(numeric_filters)))

    return f"{ALGOLIA_HN_BASE}/{endpoint}?{urllib.parse.urlencode(params)}"


def build_algolia_item_url(story_id: str) -> str:
    clean_id = re.sub(r"[^0-9]", "", str(story_id).strip())
    if not clean_id:
        raise ValueError(f"Invalid Hacker News item ID: '{story_id}'")
    return f"{ALGOLIA_HN_BASE}/items/{clean_id}"


def fetch_algolia_search(
    fetcher: SafeHttpFetcher,
    query: str,
    feed_type: str,
    min_points: int,
    min_comments: int,
    cutoff_unix: Optional[int],
    hits_per_page: int,
    by_date: bool = True,
) -> Tuple[str, Dict[str, Any]]:
    """Query Algolia HN Search API v1 and return (url, json_payload)."""
    url = build_algolia_search_url(
        query=query,
        feed_type=feed_type,
        min_points=min_points,
        min_comments=min_comments,
        cutoff_unix=cutoff_unix,
        hits_per_page=hits_per_page,
        by_date=by_date,
    )
    payload = fetcher.get_json(url)
    if not isinstance(payload, dict):
        return url, {"hits": []}
    return url, payload


def fetch_algolia_item(
    fetcher: SafeHttpFetcher,
    story_id: str,
) -> Tuple[str, Dict[str, Any]]:
    """Fetch a full HN story/comment tree from /api/v1/items/{id}."""
    url = build_algolia_item_url(story_id)
    payload = fetcher.get_json(url)
    if not isinstance(payload, dict):
        return url, {}
    return url, payload


def flatten_item_comments(
    item_payload: Dict[str, Any],
    max_comments: int = 30,
) -> List[Dict[str, Any]]:
    """Flatten top-level and nested children comments from an Algolia /items/{id} tree."""
    collected: List[Dict[str, Any]] = []
    stack = list(reversed(item_payload.get("children") or []))
    while stack and len(collected) < max_comments:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        text = node.get("text")
        if text and isinstance(text, str) and node.get("type") == "comment":
            collected.append(node)
        children = node.get("children") or []
        if isinstance(children, list) and children:
            for child in reversed(children[:6]):
                stack.append(child)
    return collected


def get_supported_sources_catalog() -> Dict[str, Any]:
    """Return static catalog metadata for official Algolia HN Search API v1 endpoints."""
    return {
        "sources": [
            {
                "id": "algolia_search",
                "label": SOURCE_LABELS["algolia_search"],
                "base_url": f"{ALGOLIA_HN_BASE}/search",
                "auth_required": False,
                "rate_notes": "Official free Algolia Hacker News Search API (relevance-ranked).",
            },
            {
                "id": "algolia_search_by_date",
                "label": SOURCE_LABELS["algolia_search_by_date"],
                "base_url": f"{ALGOLIA_HN_BASE}/search_by_date",
                "auth_required": False,
                "rate_notes": "Official free Algolia Hacker News chronological search API.",
            },
            {
                "id": "algolia_items",
                "label": SOURCE_LABELS["algolia_items"],
                "base_url": f"{ALGOLIA_HN_BASE}/items/{{id}}",
                "auth_required": False,
                "rate_notes": "Official free Algolia Hacker News item & nested comment tree endpoint.",
            },
        ],
        "zero_pii_policy": {
            "author_handles_emitted": False,
            "emails_redacted": True,
            "phones_redacted": True,
            "tracking_query_params_stripped": True,
        },
        "ssrf_policy": {
            "https_only": True,
            "allowed_hosts": ["hn.algolia.com"],
            "blocks_private_and_imds_ips": True,
        },
    }
