from pathlib import Path

from facebook_ad_monitor.cli import main


def test_run_dry_run_prints_monitor_command(tmp_path: Path, capsys) -> None:
    config_path = tmp_path / "brand.yaml"
    config_path.write_text(
        """
brand:
  name: CGK Linens
slack:
  channel_id: C1234567890
reports:
  limit: 15
competitors:
  - name: Bedsure
    ad_library_url: https://www.facebook.com/ads/library/?active_status=all&ad_type=all&country=US&q=Bedsure&search_type=page
""",
        encoding="utf-8",
    )

    exit_code = main(["run", "--config", str(config_path), "--dry-run"])

    assert exit_code == 0
    output = capsys.readouterr().out
    assert "Bedsure" in output
    assert "monitor_safe.sh" in output
    assert "SLACK_CHANNEL_ID=C1234567890" in output


def test_init_config_writes_brand_config(tmp_path: Path) -> None:
    output_path = tmp_path / "brand.yaml"

    exit_code = main(
        [
            "init-config",
            "--brand",
            "Example Brand",
            "--competitor",
            "Competitor One",
            "--slack-channel",
            "C123",
            "--output",
            str(output_path),
        ]
    )

    assert exit_code == 0
    text = output_path.read_text(encoding="utf-8")
    assert "name: Example Brand" in text
    assert "channel_id: C123" in text
    assert "name: Competitor One" in text
