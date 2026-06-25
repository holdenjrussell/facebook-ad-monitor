# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright>=1.40.0"]
# ///
"""Standalone competitor discovery script.

Multi-source competitor discovery using Brave Search + brand resolution.

Usage:
    uv run scripts/competitor_discover.py "Example Brand" --use-brave --limit 10 --slack
    uv run scripts/competitor_discover.py --category "bedding" --limit 10
    uv run scripts/competitor_discover.py "Bedsure" --auto-monitor --slack
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import sys
import urllib.request

# IMPORTANT: Do NOT use .resolve() -- breaks profile isolation via symlinks
_script_dir = pathlib.Path(__file__).parent
_skill_dir = _script_dir.parent
if str(_script_dir) not in sys.path:
    sys.path.insert(0, str(_script_dir))


def _load_skill_env():
    env_file = _skill_dir / ".env"
    if not env_file.exists():
        return
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip("'\"")
            if key and key not in os.environ:
                os.environ[key] = value


_load_skill_env()

from brand_resolver import resolve_brand, brave_search, discover_competitors


# ---------------------------------------------------------------------------
# Paths (profile-relative via symlink-safe derivation)
# ---------------------------------------------------------------------------

def _workspace_root() -> pathlib.Path:
    """Derive workspace root from script location (4 dirs up)."""
    env_root = os.environ.get("HERMES_PROFILE_ROOT")
    if env_root:
        return pathlib.Path(env_root) / "workspace"
    return _script_dir.parent.parent.parent / "workspace"


def _competitors_dir() -> pathlib.Path:
    d = _workspace_root() / "brand" / "competitors"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# Slack posting
# ---------------------------------------------------------------------------

def _post_to_slack(text: str) -> bool:
    """Post text to Slack using env vars."""
    token = os.environ.get("SLACK_BOT_TOKEN")
    channel = os.environ.get("SLACK_CHANNEL_ID")
    thread_ts = os.environ.get("SLACK_THREAD_TS")

    if not token or not channel:
        print("[competitor_discover] SLACK_BOT_TOKEN or SLACK_CHANNEL_ID not set, skipping Slack")
        return False

    payload = {
        "channel": channel,
        "text": text,
    }
    if thread_ts:
        payload["thread_ts"] = thread_ts

    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        "https://slack.com/api/chat.postMessage",
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read())
            if not body.get("ok"):
                print(f"[competitor_discover] Slack error: {body.get('error')}")
                return False
        return True
    except Exception as e:
        print(f"[competitor_discover] Slack post failed: {e}")
        return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Discover competitor brands")
    parser.add_argument("brand", nargs="?", help="Brand name to find competitors for")
    parser.add_argument("--category", help="Product category (e.g., 'bedding', 'supplements')")
    parser.add_argument("--limit", type=int, default=10, help="Max competitors to find (default: 10)")
    parser.add_argument("--use-brave", action="store_true", help="Use Brave Search API")
    parser.add_argument("--auto-monitor", action="store_true", help="Print monitor commands for each found brand")
    parser.add_argument("--slack", action="store_true", help="Post results to Slack")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Output as JSON")
    args = parser.parse_args()

    if not args.brand and not args.category:
        parser.error("Provide a brand name or --category")

    brand_name = args.brand or args.category

    print(f"Discovering competitors for: {brand_name}")
    if args.category:
        print(f"Category: {args.category}")
    print()

    competitors = discover_competitors(
        brand_name=brand_name,
        category=args.category,
        limit=args.limit,
        use_brave=args.use_brave or bool(os.environ.get("BRAVE_SEARCH_API_KEY")),
    )

    if not competitors:
        print("No competitors found. Make sure BRAVE_SEARCH_API_KEY is set.")
        return

    # Save results
    output_path = _competitors_dir() / "discovered.json"
    existing: list[dict] = []
    if output_path.exists():
        try:
            existing = json.loads(output_path.read_text())
        except Exception:
            existing = []

    # Merge: update existing entries, add new ones
    existing_names = {c.get("brand_name", "").lower() for c in existing}
    for comp in competitors:
        if comp.get("brand_name", "").lower() not in existing_names:
            comp["discovered_at"] = datetime.datetime.now().isoformat()
            existing.append(comp)

    output_path.write_text(json.dumps(existing, indent=2))
    print(f"Saved {len(existing)} total competitors to {output_path}")
    print()

    # Display results
    if args.json_output:
        print(json.dumps(competitors, indent=2))
    else:
        for i, comp in enumerate(competitors, 1):
            conf = comp.get("confidence_score", "unknown")
            marker = " [!!]" if conf == "danger" else ""
            print(f"  {i:2d}. {comp.get('brand_name', '?'):20s}  "
                  f"confidence={conf:6s}  "
                  f"source={comp.get('source', '?')}{marker}")
            if comp.get("url"):
                print(f"      {comp['url']}")

    # Auto-monitor commands
    if args.auto_monitor:
        print("\n--- Monitor commands ---")
        base_dir = _script_dir
        for comp in competitors:
            if comp.get("url") and comp.get("confidence_score") != "danger":
                print(f'uv run {base_dir}/competitor_monitor.py "{comp["url"]}" '
                      f'--limit 15 --monitor --slack')

    # Slack summary
    if args.slack:
        lines = [f"*Competitor Discovery: {brand_name}*\n"]
        for i, comp in enumerate(competitors, 1):
            conf = comp.get("confidence_score", "unknown")
            name = comp.get("brand_name", "?")
            lines.append(f"{i}. *{name}* (confidence: {conf})")
        if args.auto_monitor:
            lines.append(f"\n_{len([c for c in competitors if c.get('confidence_score') != 'danger'])} brands ready for monitoring_")
        _post_to_slack("\n".join(lines))


if __name__ == "__main__":
    main()
