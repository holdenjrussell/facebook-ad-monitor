# Facebook Ad Monitor

Portable Facebook Ad Library competitor monitoring for any brand/client. This repo packages the existing Ad Library scraper and competitive-analysis pipeline with:

- A generic `facebook-ad-monitor` CLI
- Brand-specific YAML configs
- Codex/Hermes skill files
- Safe wrappers for monitoring and analysis
- Slack summaries, Google Drive media uploads, and Google Doc analysis reports
- Hermes cron examples for recurring competitor reports

## Repository Layout

```text
scripts/                    Existing scraper/analysis engine
src/facebook_ad_monitor/     Generic CLI and config planner
skills/facebook-ad-monitor/  Portable Codex/Hermes skill
skills/ad-library-dl/        Legacy script inventory skill reference
config/                      Brand config examples
cron/                        Hermes cron examples
references/                  Clone/image-generation references
tests/                       Fast CLI/config tests
```

## Requirements

- Python 3.10+
- `uv` for running PEP 723 script dependencies
- BrightData MCP token in `BRIGHTDATA_API_KEY` for reliable Facebook scraping
- Vertex/Gemini access: `GOOGLE_APPLICATION_CREDENTIALS` and `GOOGLE_CLOUD_PROJECT`
- Slack bot token via `SLACK_BOT_TOKEN` or Hermes `hermes.json`
- Google Workspace OAuth credentials for Drive/Docs output
- Optional: `BRAVE_SEARCH_API_KEY` for better brand-name resolution
- Optional: `yt-dlp` for video fallback downloads

## Install on a New Machine

```bash
git clone https://github.com/holdenjrussell/facebook-ad-monitor.git
cd facebook-ad-monitor
./install.sh --all
cp .env.example .env
```

Fill `.env` with real credentials. The installer creates `.venv/`, installs the editable CLI, exposes `~/.local/bin/facebook-ad-monitor`, and copies the skill to Codex and Hermes skill folders.

## Configure a Brand

Create a starter config:

```bash
facebook-ad-monitor init-config \
  --brand "Client Brand" \
  --competitor "Competitor One" \
  --competitor "Competitor Two" \
  --slack-channel C1234567890 \
  --output config/client-brand.yaml
```

Config shape:

```yaml
brand:
  name: Client Brand
  slug: client-brand
  website_url: https://example.com

slack:
  channel_id: C1234567890
  thread_ts:

reports:
  limit: 15
  media_type: both
  slack: true
  drive: true
  quiet: false
  threshold: 3
  force: false

competitors:
  - name: Competitor One
    country: US
    enabled: true
    ad_library_url: https://www.facebook.com/ads/library/?active_status=all&ad_type=all&country=US&id=PAGE_ID&search_type=page
```

For recurring crons, prefer a verified `ad_library_url`. Without one, the CLI resolves the competitor name first using `scripts/brand_resolver.py`.

## Run Reports

Dry-run exact commands:

```bash
facebook-ad-monitor run --config config/client-brand.yaml --dry-run
```

Run all enabled competitors:

```bash
facebook-ad-monitor run --config config/client-brand.yaml
```

Run one competitor:

```bash
facebook-ad-monitor run --config config/client-brand.yaml --competitor "Competitor One"
```

Recurring/cron mode:

```bash
facebook-ad-monitor run --config config/client-brand.yaml --cron
```

`--cron` keeps Slack posting enabled when configured, but adds quiet mode so progress chatter does not pollute scheduled output.

## Legacy Direct Commands

Use safe wrappers for live work:

```bash
SLACK_CHANNEL_ID=C1234567890 \
  bash scripts/monitor_safe.sh "https://www.facebook.com/ads/library/?..." \
  --limit 15 --type both --threshold 3 --monitor --slack --quiet

SLACK_CHANNEL_ID=C1234567890 SLACK_THREAD_TS=123.456 \
  bash scripts/analyze_safe.sh "https://www.facebook.com/ads/library/?..." \
  --limit 10 --type both --slack --drive
```

Do not call `competitor_monitor.py` or `analyze_competitor.py` directly for live Slack work unless you are debugging locally; the wrappers cap scan limits, load env, and set safety gates.

## Hermes Cron Setup

Use `cron/hermes-competitor-monitor.example.json` as the shape:

```json
{
  "name": "client-facebook-ad-monitor-weekly",
  "schedule": "0 14 * * 1",
  "timezone": "America/New_York",
  "enabled": false,
  "kind": "cron",
  "prompt": "cd /absolute/path/to/facebook-ad-monitor\nfacebook-ad-monitor run --config config/client-brand.yaml --cron"
}
```

Keep destination channels in the YAML config so the same script works for every brand/client.

## CGK Linens Example

`config/cgk-linens.example.yaml` shows the CGK + Bedsure pattern. Before using it live:

1. Replace/confirm the Slack channel ID.
2. Resolve and verify Bedsure's Ad Library page:
   ```bash
   uv run --no-sync scripts/brand_resolver.py Bedsure --country US --json
   ```
3. Paste the verified `url` as `ad_library_url`.
4. Dry-run:
   ```bash
   facebook-ad-monitor run --config config/cgk-linens.example.yaml --dry-run
   ```

## Tests

Fast local verification:

```bash
uv run --with pytest python -m pytest -q
```

Script syntax check:

```bash
python3 -m compileall src scripts
```

## Security Notes

- Never commit `.env`, OAuth JSON, service-account JSON, downloaded media, or runtime workspace data.
- `.env.example` contains placeholders only.
- `AD_MONITOR_ADMIN_USER_ID` is optional; if unset, allowlist warnings are printed but not DM'd.
- BrightData and Slack credentials should be scoped to the workspace/client where the reports run.
