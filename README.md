# Hacker News & Show HN Pain-Point, Launch & Trend Radar MCP

**Quick Try (Zero-Clone):** `uvx --from git+https://github.com/allengoldon/hn-signal-radar-mcp hn-signal-radar-mcp --mcp` *(run `--help` for CLI flags, or `pip install git+https://github.com/allengoldon/hn-signal-radar-mcp`)*

Extract **B2B pain points, Show HN / Launch HN product launches, competitor mentions, and emerging tech trend signals** from **Hacker News** using **100% official, free, unauthenticated Algolia HN Search API v1 endpoints** (`hn.algolia.com/api/v1`) — packaged as an **Apify Store Actor (Pay-Per-Event)**, standalone Python CLI, and **Model Context Protocol (MCP)** stdio server.

Built for **SaaS founders, product managers, GTM/competitive intelligence teams, VC analysts, and AI research agents** who want structured market-validation and pain-point signals without scraping HTML, managing API keys, or exposing personal user PII.

---

## Key Capabilities

- **100% Official Free Public JSON API (`hn.algolia.com/api/v1`):**
  - `https://hn.algolia.com/api/v1/search` (relevance-ranked stories, Show HN, Ask HN, comments)
  - `https://hn.algolia.com/api/v1/search_by_date` (chronological real-time feed monitoring)
  - `https://hn.algolia.com/api/v1/items/{id}` (optional thread comment tree enrichment for top-ranked stories)
- **Deterministic B2B Pain-Point & Commercial Intent Engine:**
  - Detects explicit buyer/builder friction across 5 categories: `alternative_seeking`, `migration_churn`, `unmet_need`, `workflow_friction`, and `cost_pricing_pain`.
  - Scores each item on `pain_score` (0–100), `traction_score` (0–100), `recency_score` (0–100), and unified `signal_score` (0–100) with tiers (`hot`, `strong`, `notable`, `watch`).
- **Competitor Watch & Topic Clustering:**
  - Monitors custom `competitorKeywords` with word-boundary matching and tracks share-of-voice across Show HN, Ask HN, and comment threads.
  - Tags stories across deterministic clusters: `ai_agents_mcp`, `devtools_infra`, `b2b_saas`, `security_compliance`, `data_engineering`, `fintech_payments`, and `open_source`.
- **Executive Markdown Brief (`HN_TREND_BRIEF.md`):**
  - Produces a clean, decision-ready Markdown brief summarizing topic distributions, B2B pain categories, competitor mentions, top signal tables, and top community feedback excerpts.
- **Strict Zero-PII Compliance:**
  - Never emits HN author usernames, personal emails, telephone numbers, or IP addresses.
  - Strips HTML tags, unescapes entities, redacts emails (`[REDACTED_EMAIL]`) and phone numbers (`[REDACTED_PHONE]`), and removes URL tracking parameters (`utm_*`, `fbclid`, `gclid`, `ref`).
- **SSRF-Hardened Networking:**
  - Enforces HTTPS-only connections strictly to `hn.algolia.com` on port 443, rejects embedded credentials and raw IP literals, blocks loopback/RFC1918/CGNAT/link-local/IMDS IP resolutions, validates redirects, and caps responses at 25 MiB.
- **Exact Micro-USD PPE Billing:**
  - Implements Apify Pay-Per-Event (PPE) accounting with `math.isfinite()` protection for Unlimited platform runs (`float('inf')` / `NaN`) and graceful soft-stopping under finite budget caps.

---

## Pay-Per-Event (PPE) Pricing

| Event Name | Description | Unit Price (USD) |
| --- | --- | ---: |
| `apify-actor-start` | Charged once per Actor run initialization | `$0.005` |
| `hn-algolia-query` | Charged per official API call to `hn.algolia.com/api/v1` | `$0.002` |
| `hn-signal-emitted` | Charged per deduplicated, scored HN signal emitted | `$0.004` |

Example run (3 queries × 2 feed types = 6 API calls, 20 signals emitted): `$0.005 + 6 × $0.002 + 20 × $0.004 = $0.097`.

---

## Input Configuration

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `queries` | stringList | `["ai agent", "mcp", "devtools"]` | Search keywords/topics. Pass `[]` to scan broad feeds. |
| `competitorKeywords` | stringList | `[]` | Optional competitor names/brands to track and tag. |
| `feedTypes` | stringList | `["show_hn", "ask_hn"]` | Feed tags: `show_hn`, `ask_hn`, `launch_hn`, `front_page`, `story`, `comment`. |
| `timeWindowHours` | integer | `168` | Lookback window in hours (`0` = all time, `168` = 7 days). |
| `minPoints` | integer | `5` | Minimum HN upvote points required (`0`–`5000`). |
| `minComments` | integer | `0` | Minimum HN comment count required (`0`–`5000`). |
| `onlyPainPoints` | boolean | `false` | Filter results to signals with pain-point triggers or `painScore >= 25`. |
| `includeTopComments` | boolean | `false` | Fetch `/api/v1/items/{id}` for top stories to extract Zero-PII community pain excerpts. |
| `maxCommentEnrichments` | integer | `5` | Max top stories to enrich with thread comments (`0`–`20`). |
| `sortBy` | string | `"signal_score_desc"` | `signal_score_desc`, `pain_score_desc`, `points_desc`, `comments_desc`, `newest_desc`. |
| `maxResultsPerQuery` | integer | `25` | Algolia `hitsPerPage` per query (`1`–`100`). |
| `maxOutputItems` | integer | `40` | Max deduplicated signals emitted (`1`–`200`). |
| `maxBudgetCents` | integer | `0` | Optional soft spending cap in USD cents (`0` inherits Apify platform limit). |

---

## Output Artifacts

1. **Dataset (`items`):** Deduplicated Zero-PII signal objects with `hn_object_id`, `story_id`, `item_kind`, `feed_category`, `signal_type`, `title`, `hn_url`, `external_url`, `story_domain`, `created_at`, `age_hours`, `points`, `num_comments`, `comments_per_point`, `signal_score`, `signal_tier`, `pain_score`, `traction_score`, `recency_score`, `score_breakdown`, `matched_queries`, `matched_feeds`, `matched_competitors`, `matched_pain_phrases`, `pain_categories`, `topic_clusters`, `summary_excerpt`, and `top_pain_comments`.
2. **Key-Value Store `OUTPUT`:** Full JSON execution summary, topic/pain/competitor distributions, API telemetry, PPE billing breakdown, and emitted signals.
3. **Key-Value Store `HN_TREND_BRIEF.md`:** Executive Markdown trend & pain-point brief.

---

## Local CLI Usage

No third-party dependencies are required for local CLI or MCP mode (Python 3.9+ standard library only).

```bash
# Run default Show HN & Ask HN scan for AI agent / MCP / devtools
python3 -B -m src.main

# Scan B2B pain points + competitor mentions and export JSON + HN_TREND_BRIEF.md
python3 -B -m src.main \
  --queries "workflow automation,alternative to" \
  --competitors "zapier,n8n" \
  --feed-types "ask_hn,show_hn,comment" \
  --time-window-hours 720 \
  --min-points 5 \
  --include-top-comments \
  --sort-by pain_score_desc \
  --format markdown \
  --output-json ./out/hn_signals.json \
  --output-md ./out/HN_TREND_BRIEF.md
```

---

## MCP Server Integration (JSON-RPC 2.0 over stdio)

Start the MCP server directly:

```bash
python3 -B -m src.main --mcp
```

Example MCP client configuration (Claude Desktop / Cursor / Windsurf):

```json
{
  "mcpServers": {
    "hn-signal-radar": {
      "command": "python3",
      "args": ["-B", "-m", "src.main", "--mcp"],
      "cwd": "/path/to/hn-signal-radar-mcp"
    }
  }
}
```

### Exposed MCP Tools

- `scan_hn_signals`: Scans Hacker News via official Algolia HN Search API v1 and returns Zero-PII scored signals, pain-point triggers, competitor mentions, and PPE billing telemetry.
- `get_hn_trend_brief`: Generates `HN_TREND_BRIEF.md` executive Markdown brief for founders, PMs, and GTM agents.
- `list_hn_sources_and_taxonomy`: Returns static metadata for official `hn.algolia.com/api/v1` endpoints, Zero-PII policy, and SSRF allowlist.

### Exposed MCP Resources

- `hn-radar://sources`: JSON catalog of official Algolia HN endpoints and security policies.
- `hn-radar://pricing`: JSON Pay-Per-Event pricing schedule.

---

## Testing

Run the full offline unit test suite:

```bash
python3 -B -m unittest discover -s tests -v
```

---

## Hosted Cloud MCP & Companion DevPulse Labs Tools

- **Run Hosted on Apify Store:** [Apify Actor (`devpulse_labs/hn-signal-radar-mcp`)](https://apify.com/devpulse_labs/hn-signal-radar-mcp) — Pay-Per-Event pricing with a free tier.
- **One-Click Hosted MCP Endpoint:** [`https://mcp.apify.com/?actors=devpulse_labs/hn-signal-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/hn-signal-radar-mcp) *(connect Claude Desktop, Cursor, or Windsurf using your Apify API token via `@apify/actors-mcp-server`).*
- **Build Your Own Hardened MCP Servers:** [**MCP Server & AI Agent Guardrail Production Starter Kit (`$29` Starter / `$49` Pro)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 Python stdlib & TypeScript ESM `stdio` + Streamable HTTP templates with SSRF DNS-pinning, token-bucket rate limiting, prompt-injection quarantine, and micro-USD budget circuit breakers.
- **Clip Web Tables & Technical Docs Offline:** [**Web Table & Docs Clipper Pro (`$19` Personal / `$49` Team)**](https://havsoul.gumroad.com/l/web-table-docs-clipper-pro) — 100% client-side Chrome extension (`connect-src 'none'`) exporting HTML tables (`colspan`/`rowspan`) & docs to GFM Markdown, deduplicated JSON, and Excel-safe UTF-8 CSV.
- **Audit Websites for AI Search (GEO/SEO):** [**AI Search GEO/SEO Agency Delivery Kit (`$29` Solo / `$59` Agency)**](https://havsoul.gumroad.com/l/ai-geo-audit-agency-kit) + free browser [**DevPulse GEO Tools (`llms.txt`, 14 AI Bots `robots.txt` & JSON-LD)**](https://allengoldon.github.io/llms-txt-geo-tools/).
- **Save 60%+ With the Flagship Bundle:** [**DevPulse All-Access Bundle (`$99` Solo / `$149` Agency Unlimited)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) **(`LIVE!`)** — flagship B2B engineering kits + Unified Audit Runner + All-18 Live Apify MCP Enterprise Bridge.
- **Full Ecosystem Hub:** Explore all 24 MCP servers (18 live on Apify), 13 live Gumroad packs, 16 zero-upload browser suites, 2 live Chrome Web Store extensions, and 1 GitHub Action at [github.com/allengoldon](https://github.com/allengoldon).
