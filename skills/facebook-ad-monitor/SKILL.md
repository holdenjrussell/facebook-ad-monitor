---
name: facebook-ad-monitor
description: Configure, install, and run reusable Facebook Ad Library competitor monitoring for any brand or client. Use when asked to monitor competitor Facebook/Meta ads, scrape Facebook Ad Library, set up recurring Slack reports, upload competitor ad media to Google Drive, create Google Docs competitive analysis reports, resolve brand names to Ad Library URLs, or install this repo as a Codex/Hermes skill and CLI on a new machine.
---

# Facebook Ad Monitor

Use this skill to run the repo at `holdenjrussell/facebook-ad-monitor` as a portable competitor-ad monitoring system. The repo wraps the proven Ad Library engine with a generic CLI, brand YAML configs, safe wrappers, Slack delivery, Google Drive uploads, Google Doc analysis, and Hermes cron examples.

## First Steps

1. If the repo is not present, clone it:
   ```bash
   git clone https://github.com/holdenjrussell/facebook-ad-monitor.git
   cd facebook-ad-monitor
   ```
2. Install the local CLI and copy this skill into the available runtimes:
   ```bash
   ./install.sh --all
   ```
3. Copy `.env.example` to `.env` and fill real credentials. Never commit `.env`.
4. Create or edit a brand config:
   ```bash
   facebook-ad-monitor init-config \
     --brand "Brand Name" \
     --competitor "Competitor One" \
     --slack-channel C1234567890 \
     --output config/brand-name.yaml
   ```
5. Dry-run the exact commands before live scraping:
   ```bash
   facebook-ad-monitor run --config config/brand-name.yaml --dry-run
   ```

## Required Environment

Load credentials from `.env` at the repo root or from the host environment:

- `BRIGHTDATA_API_KEY` for reliable Facebook scraping through BrightData MCP.
- `GOOGLE_APPLICATION_CREDENTIALS` and `GOOGLE_CLOUD_PROJECT` for Vertex Gemini.
- `SLACK_BOT_TOKEN` for Slack report posting unless Hermes provides it.
- Google Workspace OAuth credentials at the active profile path when Drive/Docs output is needed.
- Optional `BRAVE_SEARCH_API_KEY` improves brand-name to Facebook page resolution.
- Optional `AD_MONITOR_ADMIN_USER_ID` receives Slack allowlist warning DMs.

## Brand Configs

Use YAML files under `config/`. Each config has:

- `brand`: client name, slug, optional storefront URL.
- `slack`: `channel_id` and optional `thread_ts`.
- `reports`: default `limit`, `media_type`, Slack/Drive flags, quiet/cron mode.
- `competitors`: names plus optional explicit `ad_library_url`, country, enabled flag, and per-competitor overrides.

Prefer explicit `ad_library_url` for recurring crons. If absent, the CLI resolves the brand name via `scripts/brand_resolver.py` before scanning.

## Commands

Manual scan:
```bash
facebook-ad-monitor run --config config/cgk-linens.example.yaml --competitor Bedsure
```

Recurring/cron scan:
```bash
facebook-ad-monitor run --config config/cgk-linens.example.yaml --cron
```

Direct legacy engine commands are still available in `scripts/`. Use safe wrappers for live work:
```bash
SLACK_CHANNEL_ID=C123 SLACK_THREAD_TS=123.456 \
  bash scripts/analyze_safe.sh "https://www.facebook.com/ads/library/?..." --limit 10 --slack --drive

SLACK_CHANNEL_ID=C123 \
  bash scripts/monitor_safe.sh "https://www.facebook.com/ads/library/?..." --limit 15 --monitor --slack --quiet
```

## Crons

Use `cron/hermes-competitor-monitor.example.json` as the Hermes cron shape. Keep one cron per brand/client config and set the Slack channel in the YAML config, not in script code.

For system cron, run:
```cron
0 14 * * 1 cd /path/to/facebook-ad-monitor && /path/to/facebook-ad-monitor/.venv/bin/facebook-ad-monitor run --config config/brand.yaml --cron
```

## References

Read `README.md` for full installation and operating docs. Read `references/clone-image-generation-backends.md` only when working on clone generation. Read `skills/ad-library-dl/SKILL.md` only when you need the full legacy script inventory.
