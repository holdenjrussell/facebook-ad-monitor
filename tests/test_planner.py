from pathlib import Path

from facebook_ad_monitor.config import load_config
from facebook_ad_monitor.planner import build_monitor_plan


def _write_config(tmp_path: Path) -> Path:
    config_path = tmp_path / "brand.yaml"
    config_path.write_text(
        """
brand:
  name: CGK Linens
slack:
  channel_id: C1234567890
  thread_ts: "1710000000.000000"
reports:
  limit: 15
  media_type: both
  slack: true
  quiet: false
competitors:
  - name: Bedsure
    ad_library_url: https://www.facebook.com/ads/library/?active_status=all&ad_type=all&country=US&id=12345&search_type=page
    limit: 8
  - name: Quince
    country: US
""",
        encoding="utf-8",
    )
    return config_path


def test_build_monitor_plan_uses_safe_wrapper_and_slack_env(tmp_path: Path) -> None:
    config = load_config(_write_config(tmp_path))
    repo_root = Path("/repo")

    plan = build_monitor_plan(config, repo_root=repo_root, competitor_name="Bedsure")

    assert len(plan) == 1
    command = plan[0]
    assert command.competitor == "Bedsure"
    assert command.env["SLACK_CHANNEL_ID"] == "C1234567890"
    assert command.env["SLACK_THREAD_TS"] == "1710000000.000000"
    assert command.argv[:2] == ["bash", "/repo/scripts/monitor_safe.sh"]
    assert "--monitor" in command.argv
    assert "--slack" in command.argv
    assert "--quiet" not in command.argv
    assert command.argv[command.argv.index("--limit") + 1] == "8"
    assert command.argv[command.argv.index("--type") + 1] == "both"


def test_build_monitor_plan_marks_named_competitors_for_resolution(tmp_path: Path) -> None:
    config = load_config(_write_config(tmp_path))

    plan = build_monitor_plan(config, repo_root=Path("/repo"), competitor_name="Quince")

    assert plan[0].needs_resolution is True
    assert plan[0].resolve_argv == [
        "uv",
        "run",
        "--no-sync",
        "/repo/scripts/brand_resolver.py",
        "Quince",
        "--country",
        "US",
        "--json",
    ]


def test_build_monitor_plan_cron_mode_keeps_slack_but_suppresses_progress(tmp_path: Path) -> None:
    config = load_config(_write_config(tmp_path))

    plan = build_monitor_plan(config, repo_root=Path("/repo"), competitor_name="Bedsure", cron=True)

    assert "--slack" in plan[0].argv
    assert "--quiet" in plan[0].argv
    assert plan[0].env["SLACK_CHANNEL_ID"] == "C1234567890"
