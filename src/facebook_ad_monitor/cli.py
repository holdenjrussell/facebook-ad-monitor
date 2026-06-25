from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Sequence

import yaml

from .config import load_config, slugify
from .planner import CommandPlan, build_monitor_plan


def _run_subprocess(argv: list[str], env: dict[str, str] | None = None, *, capture: bool = False) -> subprocess.CompletedProcess:
    merged_env = None
    if env:
        import os

        merged_env = os.environ.copy()
        merged_env.update(env)
    return subprocess.run(
        argv,
        check=False,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
        env=merged_env,
    )


def _extract_json(text: str) -> dict:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError(f"Resolver did not return JSON:\n{text}")
    return json.loads(text[start : end + 1])


def _resolve_plan(plan: CommandPlan) -> CommandPlan:
    if not plan.needs_resolution:
        return plan
    if not plan.resolve_argv:
        raise ValueError(f"{plan.competitor} needs resolution but has no resolver command")

    print(f"[resolve] {plan.competitor}")
    result = _run_subprocess(plan.resolve_argv, capture=True)
    if result.returncode != 0:
        print(result.stdout or "", file=sys.stderr)
        raise RuntimeError(f"Brand resolution failed for {plan.competitor}")
    resolved = _extract_json(result.stdout or "")
    url = resolved.get("url")
    if not url:
        raise RuntimeError(f"Resolver did not return a URL for {plan.competitor}")
    print(f"[resolve] {plan.competitor}: {url}")
    return plan.with_url(url)


def _cmd_run(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    plans = build_monitor_plan(
        config,
        competitor_name=args.competitor,
        cron=args.cron,
        repo_root=args.repo_root,
    )

    for plan in plans:
        print(f"# {plan.competitor}")
        if args.dry_run:
            resolver = plan.resolver_shell_command()
            if resolver:
                print(resolver)
            print(plan.shell_command())
            continue

        executable_plan = _resolve_plan(plan)
        result = _run_subprocess(executable_plan.argv, executable_plan.env)
        if result.returncode != 0:
            return result.returncode
    return 0


def _cmd_init_config(args: argparse.Namespace) -> int:
    output = Path(args.output).expanduser()
    output.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "brand": {
            "name": args.brand,
            "slug": slugify(args.brand),
            "website_url": args.website_url,
        },
        "slack": {
            "channel_id": args.slack_channel,
            "thread_ts": args.slack_thread,
        },
        "reports": {
            "limit": args.limit,
            "media_type": args.media_type,
            "slack": True,
            "drive": True,
            "quiet": False,
            "threshold": 3,
        },
        "competitors": [
            {
                "name": competitor,
                "country": args.country,
                "enabled": True,
            }
            for competitor in args.competitor
        ],
    }
    output.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    print(f"Wrote {output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="facebook-ad-monitor",
        description="Run configurable Facebook Ad Library competitor monitoring.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run monitor scans from a brand config")
    run_parser.add_argument("--config", required=True, help="Path to brand YAML config")
    run_parser.add_argument("--competitor", help="Run one enabled competitor by name")
    run_parser.add_argument("--repo-root", help="Repository root containing scripts/")
    run_parser.add_argument("--cron", action="store_true", help="Add --quiet for recurring cron runs")
    run_parser.add_argument("--dry-run", action="store_true", help="Print commands without executing")
    run_parser.set_defaults(func=_cmd_run)

    init_parser = subparsers.add_parser("init-config", help="Write a starter brand config")
    init_parser.add_argument("--brand", required=True, help="Brand/client name")
    init_parser.add_argument(
        "--competitor",
        action="append",
        required=True,
        help="Competitor brand name. Repeat for multiple competitors.",
    )
    init_parser.add_argument("--slack-channel", required=True, help="Slack channel ID for reports")
    init_parser.add_argument("--slack-thread", help="Optional Slack thread timestamp")
    init_parser.add_argument("--website-url", help="Optional brand storefront URL")
    init_parser.add_argument("--country", default="US", help="Facebook Ad Library country code")
    init_parser.add_argument("--limit", type=int, default=15, help="Ads to scan per competitor")
    init_parser.add_argument(
        "--media-type",
        choices=["images", "videos", "both"],
        default="both",
        help="Media type to scan",
    )
    init_parser.add_argument("--output", required=True, help="Destination YAML path")
    init_parser.set_defaults(func=_cmd_init_config)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
