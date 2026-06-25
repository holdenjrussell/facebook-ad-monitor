from pathlib import Path

from facebook_ad_monitor.config import load_config


def test_load_config_applies_defaults_and_competitor_overrides(tmp_path: Path) -> None:
    config_path = tmp_path / "brand.yaml"
    config_path.write_text(
        """
brand:
  name: CGK Linens
  website_url: https://www.cgklinens.com
slack:
  channel_id: C1234567890
  thread_ts: "1710000000.000000"
reports:
  limit: 15
  media_type: both
  slack: true
  drive: true
competitors:
  - name: Bedsure
    country: US
    limit: 12
  - name: Cozy Earth
    ad_library_url: https://www.facebook.com/ads/library/?active_status=all&ad_type=all&country=US&q=Cozy%20Earth&search_type=page
    enabled: false
""",
        encoding="utf-8",
    )

    config = load_config(config_path)

    assert config.brand.name == "CGK Linens"
    assert config.brand.slug == "cgk-linens"
    assert config.slack.channel_id == "C1234567890"
    assert config.reports.limit == 15
    assert config.reports.media_type == "both"
    assert len(config.enabled_competitors()) == 1
    assert config.enabled_competitors()[0].name == "Bedsure"
    assert config.enabled_competitors()[0].limit == 12


def test_load_config_rejects_missing_competitors(tmp_path: Path) -> None:
    config_path = tmp_path / "brand.yaml"
    config_path.write_text(
        """
brand:
  name: Empty Brand
competitors: []
""",
        encoding="utf-8",
    )

    try:
        load_config(config_path)
    except ValueError as exc:
        assert "at least one competitor" in str(exc)
    else:
        raise AssertionError("Expected load_config to reject empty competitors")
