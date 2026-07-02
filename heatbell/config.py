"""Load and validate a country configuration for HeatBell.

Everything country-specific lives in one YAML file: counties, heat-index
tiers, school week, escalation rule and ranking weights. Adapting HeatBell to
another country means replacing data and config, not rewriting the engine
(DPG Standard: platform independence and reusability).

Privacy by design: the :class:`County` schema holds county-level aggregates
only. There is no field anywhere in HeatBell for a person's name, phone
number, school roster or any other personal data (DPG Standard: privacy and
applicable-law compliance).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import yaml

WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
REQUIRED_TIERS = ("elevated", "high", "extreme")
REQUIRED_WEIGHTS = ("severity", "persistence", "exposure")


class ConfigError(ValueError):
    """Raised when a configuration file is missing, malformed or unsafe."""


@dataclass(frozen=True)
class County:
    """One county, described by aggregates only — no personal data fields exist."""

    name: str
    state: str
    lat: float
    lon: float
    enrollment: int  # estimated enrolled learners; ranking weight only


@dataclass(frozen=True)
class CountryConfig:
    country: str
    timezone: str
    forecast_days: int
    school_days: List[int]  # weekday numbers, Monday=0
    tiers: Dict[str, float]  # elevated/high/extreme thresholds in °C
    escalation_consecutive_high_days: int
    weights: Dict[str, float]  # severity/persistence/exposure
    counties: List[County]
    institutions: List[str]
    data_sources: List[str]

    @property
    def max_enrollment(self) -> int:
        return max(county.enrollment for county in self.counties)


def load_config(path="config/southsudan.yaml") -> CountryConfig:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}")
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML: {exc}")
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: config root must be a mapping")

    for key in ("country", "timezone", "heat_tiers", "counties"):
        if key not in raw:
            raise ConfigError(f"{path}: missing required key: {key}")

    tiers = _parse_tiers(raw["heat_tiers"], path)
    school_days = _parse_school_days(raw.get("school_days"), path)
    counties = _parse_counties(raw["counties"], path)

    forecast_days = int((raw.get("forecast") or {}).get("days", 7))
    if not 1 <= forecast_days <= 14:
        raise ConfigError(f"{path}: forecast.days must be between 1 and 14")

    escalation = int((raw.get("escalation") or {}).get("consecutive_high_days", 3))
    if not 2 <= escalation <= 7:
        raise ConfigError(f"{path}: escalation.consecutive_high_days must be between 2 and 7")

    weights = _parse_weights(raw.get("ranking_weights"), path)

    return CountryConfig(
        country=str(raw["country"]),
        timezone=str(raw["timezone"]),
        forecast_days=forecast_days,
        school_days=school_days,
        tiers=tiers,
        escalation_consecutive_high_days=escalation,
        weights=weights,
        counties=counties,
        institutions=[str(x) for x in raw.get("institutions", [])],
        data_sources=[str(x) for x in raw.get("data_sources", [])],
    )


def _parse_tiers(value, path: Path) -> Dict[str, float]:
    if not isinstance(value, dict):
        raise ConfigError(f"{path}: heat_tiers must be a mapping")
    tiers = {}
    for key in REQUIRED_TIERS:
        if key not in value:
            raise ConfigError(f"{path}: heat_tiers missing threshold: {key}")
        try:
            tiers[key] = float(value[key])
        except (TypeError, ValueError):
            raise ConfigError(f"{path}: heat_tiers.{key} must be numeric")
    if not tiers["elevated"] < tiers["high"] < tiers["extreme"]:
        raise ConfigError(f"{path}: heat_tiers must satisfy elevated < high < extreme")
    if tiers["elevated"] <= 0:
        raise ConfigError(f"{path}: heat_tiers.elevated must be positive")
    return tiers


def _parse_school_days(value, path: Path) -> List[int]:
    if value is None:
        return [0, 1, 2, 3, 4]  # Monday-Friday default
    if not isinstance(value, list) or not value:
        raise ConfigError(f"{path}: school_days must be a non-empty list of weekday names")
    days = []
    for entry in value:
        name = str(entry).strip().capitalize()
        if name not in WEEKDAY_NAMES:
            raise ConfigError(f"{path}: unknown school day {entry!r} (use Monday..Sunday)")
        days.append(WEEKDAY_NAMES.index(name))
    return sorted(set(days))


def _parse_weights(value, path: Path) -> Dict[str, float]:
    if value is None:
        return {"severity": 100.0, "persistence": 5.0, "exposure": 20.0}
    if not isinstance(value, dict):
        raise ConfigError(f"{path}: ranking_weights must be a mapping")
    weights = {}
    for key in REQUIRED_WEIGHTS:
        if key not in value:
            raise ConfigError(f"{path}: ranking_weights missing weight: {key}")
        try:
            weights[key] = float(value[key])
        except (TypeError, ValueError):
            raise ConfigError(f"{path}: ranking_weights.{key} must be numeric")
        if weights[key] < 0:
            raise ConfigError(f"{path}: ranking_weights.{key} must be >= 0")
    return weights


def _parse_counties(entries, path: Path) -> List[County]:
    if not isinstance(entries, list) or not entries:
        raise ConfigError(f"{path}: counties must be a non-empty list")
    counties = []
    seen = set()
    for item in entries:
        if not isinstance(item, dict):
            raise ConfigError(f"{path}: bad county entry: {item!r}")
        try:
            county = County(
                name=str(item["name"]),
                state=str(item.get("state", "")),
                lat=float(item["lat"]),
                lon=float(item["lon"]),
                enrollment=int(item["enrollment"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ConfigError(f"{path}: bad county entry {item!r}: {exc}")
        if not -90.0 <= county.lat <= 90.0 or not -180.0 <= county.lon <= 180.0:
            raise ConfigError(f"{path}: county {county.name!r} has out-of-range coordinates")
        if county.enrollment <= 0:
            raise ConfigError(f"{path}: county {county.name!r} must have enrollment > 0")
        if county.name in seen:
            raise ConfigError(f"{path}: duplicate county name: {county.name!r}")
        seen.add(county.name)
        counties.append(county)
    return counties
