from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

import yaml


VALID_MEDIA_TYPES = {"images", "videos", "both"}


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "brand"


@dataclass(frozen=True)
class Brand:
    name: str
    slug: str
    website_url: str | None = None


@dataclass(frozen=True)
class Slack:
    channel_id: str | None = None
    thread_ts: str | None = None


@dataclass(frozen=True)
class Reports:
    limit: int = 15
    media_type: str = "both"
    slack: bool = True
    drive: bool = True
    quiet: bool = False
    threshold: int = 3
    force: bool = False


@dataclass(frozen=True)
class Competitor:
    name: str
    ad_library_url: str | None = None
    country: str = "US"
    enabled: bool = True
    limit: int | None = None
    media_type: str | None = None


@dataclass(frozen=True)
class MonitorConfig:
    path: Path
    brand: Brand
    slack: Slack
    reports: Reports
    competitors: tuple[Competitor, ...]

    def enabled_competitors(self) -> tuple[Competitor, ...]:
        return tuple(c for c in self.competitors if c.enabled)


def _as_mapping(value: Any, label: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a mapping")
    return value


def _as_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    raise ValueError(f"Expected boolean value, got {value!r}")


def _as_int(value: Any, default: int, label: str) -> int:
    if value is None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be an integer") from exc
    if parsed < 1:
        raise ValueError(f"{label} must be greater than zero")
    return parsed


def _parse_reports(raw: dict[str, Any]) -> Reports:
    media_type = str(raw.get("media_type", raw.get("type", "both"))).strip().lower()
    if media_type not in VALID_MEDIA_TYPES:
        raise ValueError(f"reports.media_type must be one of {sorted(VALID_MEDIA_TYPES)}")

    return Reports(
        limit=_as_int(raw.get("limit"), 15, "reports.limit"),
        media_type=media_type,
        slack=_as_bool(raw.get("slack"), True),
        drive=_as_bool(raw.get("drive"), True),
        quiet=_as_bool(raw.get("quiet"), False),
        threshold=_as_int(raw.get("threshold"), 3, "reports.threshold"),
        force=_as_bool(raw.get("force"), False),
    )


def _parse_competitor(raw: Any, index: int) -> Competitor:
    if isinstance(raw, str):
        raw = {"name": raw}
    if not isinstance(raw, dict):
        raise ValueError(f"competitors[{index}] must be a mapping or string")

    name = str(raw.get("name", "")).strip()
    if not name:
        raise ValueError(f"competitors[{index}].name is required")

    media_type = raw.get("media_type", raw.get("type"))
    if media_type is not None:
        media_type = str(media_type).strip().lower()
        if media_type not in VALID_MEDIA_TYPES:
            raise ValueError(
                f"competitors[{index}].media_type must be one of {sorted(VALID_MEDIA_TYPES)}"
            )

    return Competitor(
        name=name,
        ad_library_url=raw.get("ad_library_url") or raw.get("url"),
        country=str(raw.get("country", "US")).strip().upper() or "US",
        enabled=_as_bool(raw.get("enabled"), True),
        limit=_as_int(raw.get("limit"), 0, f"competitors[{index}].limit")
        if raw.get("limit") is not None
        else None,
        media_type=media_type,
    )


def load_config(path: str | Path) -> MonitorConfig:
    config_path = Path(path).expanduser()
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError("config root must be a mapping")

    brand_raw = _as_mapping(raw.get("brand"), "brand")
    brand_name = str(brand_raw.get("name", "")).strip()
    if not brand_name:
        raise ValueError("brand.name is required")

    slack_raw = _as_mapping(raw.get("slack"), "slack")
    reports = _parse_reports(_as_mapping(raw.get("reports"), "reports"))

    competitor_values = raw.get("competitors")
    if not isinstance(competitor_values, list) or not competitor_values:
        raise ValueError("config must include at least one competitor")
    competitors = tuple(
        _parse_competitor(item, index) for index, item in enumerate(competitor_values)
    )
    if not any(c.enabled for c in competitors):
        raise ValueError("config must include at least one enabled competitor")

    return MonitorConfig(
        path=config_path,
        brand=Brand(
            name=brand_name,
            slug=str(brand_raw.get("slug") or slugify(brand_name)),
            website_url=brand_raw.get("website_url"),
        ),
        slack=Slack(
            channel_id=slack_raw.get("channel_id"),
            thread_ts=str(slack_raw["thread_ts"]) if slack_raw.get("thread_ts") else None,
        ),
        reports=reports,
        competitors=competitors,
    )
