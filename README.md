# Hacker News & Show HN Pain-Point, Launch & Trend Radar MCP

**Extract B2B pain points, Show HN / Launch HN launches, competitor mentions, and tech trend signals directly from the official Algolia Hacker News Search API v1 (`hn.algolia.com/api/v1`) with deterministic `0–100` scoring — zero scraping, zero PII, zero API keys.**

| ☁️ Try Hosted Cloud MCP (24×7) | ⚡ Run Zero-Install via `uvx` | 📄 White-Label Preview & Starter Kit |
| --- | --- | --- |
| [**Launch on Apify Cloud MCP →**](https://mcp.apify.com/?actors=devpulse_labs/hn-signal-radar-mcp)<br>[Apify Store (`devpulse_labs`)](https://apify.com/devpulse_labs/hn-signal-radar-mcp) | [**Copy `.vscode/mcp.json` & `uvx` →**](#quick-start-zero-install-uvx--ide-mcp-setup)<br>[GitHub Source](https://github.com/allengoldon/hn-signal-radar-mcp) | [**Preview White-Label Agency PDF (`Cmd/Ctrl+P`) →**](https://allengoldon.github.io/previews/ai-geo-agency-audit-report.html)<br>[**Buy MCP Starter Kit ($29/$49)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) · [**All-Access ($99/$149)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) |

> **Free Browser Sandboxes, Playbook & CI Gate:** [**Free MCP Client Sandbox Tester**](https://allengoldon.github.io/mcp-client-sandbox-tester/) · [**Free MCP Config Studio**](https://allengoldon.github.io/mcp-config-studio/) · [**MCP Server SSRF & DNS-Pinning Production Guide**](https://allengoldon.github.io/guides/mcp-server-ssrf-dns-pinning-production-guide.html) · [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate)

---

## Live Sample Output (Real Engine JSON + `HN_TREND_BRIEF.md`)

Running `hn-signal-radar-mcp` scores Hacker News discussions for explicit buyer pain phrases, competitor migrations, and Show HN traction:

```json
{
  "hn_object_id": "42381920",
  "feed_category": "ask_hn",
  "signal_type": "pain_point",
  "signal_score": 87.5,
  "signal_tier": "hot",
  "pain_score": 82.0,
  "points": 146,
  "num_comments": 93,
  "title": "Ask HN: Looking for a lightweight alternative to legacy CI runners",
  "story_domain": "news.ycombinator.com",
  "matched_pain_phrases": ["alternative to"],
  "topic_clusters": ["devtools_infra", "ai_agents_mcp"],
  "hn_url": "https://news.ycombinator.com/item?id=42381920"
}
```

Sample `HN_TREND_BRIEF.md` Top Scored Signals:

| Rank | Feed | Type | Score | Pain | Pts | Cmts | Title | Domain |
| ---: | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 1 | `ask_hn` | `pain_point` | 87.5 (hot) | 82.0 | 146 | 93 | [Ask HN: Looking for a lightweight alternative to legacy CI runners](https://news.ycombinator.com/item?id=42381920) | `news.ycombinator.com` |

---

## Quick Start: Zero-Install `uvx` & IDE MCP Setup

No third-party dependencies required for local CLI or MCP mode (Python 3.9+ standard library only).

### 1. Run Immediately via `uvx` (Zero Clone)

```bash
# Scan B2B pain points & competitor mentions on Hacker News via uvx
uvx --from git+https://github.com/allengoldon/hn-signal-radar-mcp \
  hn-signal-radar-mcp \
  --queries "workflow automation,alternative to" \
  --feed-types "ask_hn,show_hn" \
  --sort-by pain_score_desc \
  --format markdown

# Local CLI run exporting JSON + HN_TREND_BRIEF.md
python3 -B -m src.main \
  --queries "workflow automation,alternative to" \
  --competitors "zapier,n8n" \
  --feed-types "ask_hn,show_hn,comment" \
  --time-window-hours 720 \
  --include-top-comments \
  --format markdown \
  --output-json ./out/hn_signals.json \
  --output-md ./out/HN_TREND_BRIEF.md
```

### 2. VS Code (`.vscode/mcp.json`)

```json
{
  "servers": {
    "hn-signal-radar": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/hn-signal-radar-mcp",
        "hn-signal-radar-mcp",
        "--mcp"
      ]
    }
  }
}
```

### 3. Claude Desktop / Cursor / Windsurf (`mcp.json`)

```json
{
  "mcpServers": {
    "hn-signal-radar": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/hn-signal-radar-mcp",
        "hn-signal-radar-mcp",
        "--mcp"
      ]
    }
  }
}
```

### 4. Hosted Cloud MCP (24×7 Zero-Maintenance)

- **One-Click Cloud MCP:** [`https://mcp.apify.com/?actors=devpulse_labs/hn-signal-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/hn-signal-radar-mcp)
- **Apify Store Actor:** [`https://apify.com/devpulse_labs/hn-signal-radar-mcp`](https://apify.com/devpulse_labs/hn-signal-radar-mcp)

---

## Free CLI/MCP vs. Commercial Production Kits ($29–$49 / $99–$149 Bundle)

| Capability | Free Open-Source CLI & MCP (MIT) | [MCP Production Starter Kit ($29 Starter / $49 Pro)](https://havsoul.gumroad.com/l/mcp-production-starter-kit) | [DevPulse All-Access Bundle ($99 Solo / $149 Team)](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) |
| --- | :---: | :---: | :---: |
| Live Algolia HN Search pain-point, Show HN & competitor JSON + MD | ✅ | ✅ | ✅ |
| `uvx` Stdio MCP Server + Apify Cloud MCP integration | ✅ | ✅ | ✅ |
| **5 Hardened Python & TypeScript MCP Server Templates (DNS-Pinned SSRF + PPE Guards)** | — | ✅ | ✅ |
| **White-label Print/PDF Audit Templates + GEO/SEO & OpsGuard Automation Packs** ([Live Preview](https://allengoldon.github.io/previews/ai-geo-agency-audit-report.html)) | — | — | ✅ |
| **All 10+ Engineering, GEO/SEO, DevSecOps, FinOps & MCP Starter Kits (Save 60%+)** | — | — | ✅ |
| **Pricing Model** | Free (MIT) / Pay-Per-Event on Apify | **One-time purchase (Commercial source license)** | **One-time purchase (All future v1.x updates)** |

---

## Key Capabilities

- **100% Official Free Public JSON API (`hn.algolia.com/api/v1`):** Queries `/search`, `/search_by_date`, and `/items/{id}` (optional thread comment tree enrichment).
- **Deterministic B2B Pain-Point & Competitor Watch:** Detects friction across `alternative_seeking`, `migration_churn`, `unmet_need`, `workflow_friction`, and `cost_pricing_pain`; tags stories across `ai_agents_mcp`, `devtools_infra`, `b2b_saas`, `security_compliance`, `data_engineering`, `fintech_payments`, and `open_source`.
- **Zero-PII & SSRF Hardening:** Never emits HN author usernames, emails, phones, or IPs; strips tracking parameters (`utm_*`, `fbclid`, `gclid`); restricts HTTPS port `443` strictly to `hn.algolia.com` with 25 MiB response caps.

---

## Pay-Per-Event (PPE) Pricing & Input Configuration

| Event Name | Description | Unit Price (USD) |
| --- | --- | ---: |
| `apify-actor-start` | Charged once per Actor run initialization | `$0.005` |
| `hn-algolia-query` | Charged per official API call to `hn.algolia.com/api/v1` | `$0.002` |
| `hn-signal-emitted` | Charged per deduplicated, scored HN signal emitted | `$0.004` |

Example run (6 API calls + 20 signals emitted): `$0.005 + 6 × $0.002 + 20 × $0.004 = $0.097`.

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `queries` / `competitorKeywords` | stringList | `["ai agent","mcp","devtools"]` / `[]` | Search keywords and optional competitor brands to track. |
| `feedTypes` / `timeWindowHours` | stringList / integer | `["show_hn","ask_hn"]` / `168` | Feed tags and lookback window in hours (`0` = all time). |
| `minPoints` / `onlyPainPoints` | integer / boolean | `5` / `false` | Upvote threshold and explicit pain-point filter. |
| `includeTopComments` / `maxOutputItems` | boolean / integer | `false` / `40` | Thread comment enrichment toggle and max emitted signals (`1–200`). |
| `sortBy` / `maxBudgetCents` | string / integer | `"signal_score_desc"` / `0` | Sort order and optional soft budget cap in USD cents. |

### Exposed MCP Tools & Resources

- **Tools:** `scan_hn_signals`, `get_hn_trend_brief`, `list_hn_sources_and_taxonomy`
- **Resources:** `hn-radar://sources`, `hn-radar://pricing`
- **Output Artifacts:** Apify Dataset (`items`), Key-Value Store `OUTPUT`, Key-Value Store `HN_TREND_BRIEF.md`.

---

## Testing

```bash
python3 -B -m unittest discover -s tests -v
```

---

## Upgrade to Production Automation, White-Label Packs & 24×7 Hosted MCP

- **Vertical Toolkit:** [**MCP Production Starter Kit ($29 Starter / $49 Pro)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 Python stdlib & TypeScript MCP server templates (`stdio` + Streamable HTTP) with SSRF allowlisting, Zero-PII scrubbing, and PPE budget guards ([**White-Label PDF Preview**](https://allengoldon.github.io/previews/ai-geo-agency-audit-report.html) — `Cmd/Ctrl+P`).
- **Full 10-in-1 Engineering, FinOps, GEO & DevSecOps Suite (Save 60%+):** Unlock [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle).
- **Automated GitHub CI/CD PR Blocking Gate:** Install [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate) ([Source](https://github.com/allengoldon/devpulse-ai-ready-pr-gate)).
- **24×7 Hosted Cloud MCP & Apify Store:** Run zero-config scheduled jobs on [Apify Store (`devpulse_labs/hn-signal-radar-mcp`)](https://apify.com/devpulse_labs/hn-signal-radar-mcp) or wire Claude Desktop, Cursor, and Windsurf directly to [`https://mcp.apify.com/?actors=devpulse_labs/hn-signal-radar-mcp`](https://mcp.apify.com/?actors=devpulse_labs/hn-signal-radar-mcp) · [GitHub Source](https://github.com/allengoldon/hn-signal-radar-mcp).
