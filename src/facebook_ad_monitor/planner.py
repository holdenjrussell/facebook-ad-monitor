from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import os
import shlex

from .config import Competitor, MonitorConfig


RESOLVED_URL_PLACEHOLDER = "<resolved-ad-library-url>"


@dataclass(frozen=True)
class CommandPlan:
    competitor: str
    argv: list[str]
    env: dict[str, str]
    needs_resolution: bool = False
    resolve_argv: list[str] | None = None

    def with_url(self, url: str) -> "CommandPlan":
        return replace(
            self,
            argv=[url if part == RESOLVED_URL_PLACEHOLDER else part for part in self.argv],
            needs_resolution=False,
        )

    def shell_command(self) -> str:
        env_prefix = " ".join(
            f"{key}={shlex.quote(value)}" for key, value in sorted(self.env.items())
        )
        command = " ".join(shlex.quote(part) for part in self.argv)
        return f"{env_prefix} {command}".strip()

    def resolver_shell_command(self) -> str | None:
        if not self.resolve_argv:
            return None
        return " ".join(shlex.quote(part) for part in self.resolve_argv)


def default_repo_root() -> Path:
    configured = os.environ.get("FACEBOOK_AD_MONITOR_REPO")
    if configured:
        return Path(configured).expanduser()
    return Path(__file__).resolve().parents[2]


def _competitors(
    config: MonitorConfig, competitor_name: str | None
) -> tuple[Competitor, ...]:
    competitors = config.enabled_competitors()
    if not competitor_name:
        return competitors
    matches = tuple(c for c in competitors if c.name.lower() == competitor_name.lower())
    if not matches:
        available = ", ".join(c.name for c in competitors)
        raise ValueError(f"Unknown enabled competitor {competitor_name!r}. Available: {available}")
    return matches


def _env(config: MonitorConfig) -> dict[str, str]:
    env: dict[str, str] = {}
    if config.slack.channel_id:
        env["SLACK_CHANNEL_ID"] = config.slack.channel_id
    if config.slack.thread_ts:
        env["SLACK_THREAD_TS"] = config.slack.thread_ts
    if config.brand.website_url:
        env["BRAND_WEBSITE_URL"] = config.brand.website_url
    return env


def _monitor_argv(
    repo_root: Path,
    config: MonitorConfig,
    competitor: Competitor,
    *,
    cron: bool,
) -> list[str]:
    url = competitor.ad_library_url or RESOLVED_URL_PLACEHOLDER
    limit = competitor.limit or config.reports.limit
    media_type = competitor.media_type or config.reports.media_type

    argv = [
        "bash",
        str(repo_root / "scripts" / "monitor_safe.sh"),
        url,
        "--limit",
        str(limit),
        "--type",
        media_type,
        "--threshold",
        str(config.reports.threshold),
        "--monitor",
    ]
    if config.reports.slack:
        argv.append("--slack")
    if cron or config.reports.quiet:
        argv.append("--quiet")
    if config.reports.force:
        argv.append("--force")
    return argv


def _resolve_argv(repo_root: Path, competitor: Competitor) -> list[str]:
    return [
        "uv",
        "run",
        "--no-sync",
        str(repo_root / "scripts" / "brand_resolver.py"),
        competitor.name,
        "--country",
        competitor.country,
        "--json",
    ]


def build_monitor_plan(
    config: MonitorConfig,
    *,
    repo_root: str | Path | None = None,
    competitor_name: str | None = None,
    cron: bool = False,
) -> list[CommandPlan]:
    root = Path(repo_root).expanduser() if repo_root else default_repo_root()
    plans: list[CommandPlan] = []
    for competitor in _competitors(config, competitor_name):
        needs_resolution = competitor.ad_library_url is None
        plans.append(
            CommandPlan(
                competitor=competitor.name,
                argv=_monitor_argv(root, config, competitor, cron=cron),
                env=_env(config),
                needs_resolution=needs_resolution,
                resolve_argv=_resolve_argv(root, competitor) if needs_resolution else None,
            )
        )
    return plans
