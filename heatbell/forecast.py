"""Forecast acquisition: offline sample fixture by default, Open-Meteo with --live.

Open-Meteo (https://open-meteo.com) is free for non-commercial use, requires
no API key, and serves daily forecasts for any coordinates — which is what
makes HeatBell deployable in any country with a one-file configuration change
and runnable by an education-cluster officer with no procurement (DPG
Standard: platform independence). Weather data by Open-Meteo.com (CC-BY 4.0).

Offline-first: the default path reads a bundled sample fixture so the whole
pipeline runs with no network at all — a run is never blocked by connectivity,
which matters in South Sudan (do-no-harm: the tool degrades, never blocks).

Honest approximation: the daily heat index is computed from the forecast
daily *maximum* temperature and daily *mean* relative humidity. Because
humidity is usually below its daily mean at the hottest hour, this slightly
overstates the heat index — a conservative bias that is acceptable for child
safety and is documented in docs/deployment.md.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

import requests

from .config import CountryConfig, County
from .heatindex import heat_index_c

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
DAILY_FIELDS = "temperature_2m_max,relative_humidity_2m_mean"
REQUEST_TIMEOUT_S = 30


class ForecastError(RuntimeError):
    """Raised when forecast data is missing, unreachable or malformed."""


@dataclass(frozen=True)
class DayForecast:
    day: date
    temp_max_c: float
    rh_mean_pct: float
    heat_index_c: float


@dataclass(frozen=True)
class CountyForecast:
    county: County
    days: List[DayForecast]


@dataclass(frozen=True)
class ForecastBundle:
    """All county forecasts plus provenance for the decision log."""

    source: str  # e.g. "fixture:examples/forecast_sample.json" or "open-meteo:<url>"
    fetched_at: str  # ISO timestamp recorded when the data was read/fetched
    counties: List[CountyForecast]


def load_fixture(path, config: CountryConfig) -> ForecastBundle:
    """Load an offline Open-Meteo-shaped fixture keyed by county name."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ForecastError(f"forecast fixture not found: {path}")
    except ValueError as exc:
        raise ForecastError(f"{path}: invalid JSON: {exc}")
    if not isinstance(raw, dict):
        raise ForecastError(f"{path}: fixture root must be a mapping of county name -> payload")

    county_forecasts = []
    for county in config.counties:
        payload = raw.get(county.name)
        if payload is None:
            raise ForecastError(f"{path}: fixture has no forecast for county {county.name!r}")
        days = parse_daily(payload, context=f"{path}:{county.name}")
        county_forecasts.append(CountyForecast(county=county, days=days))
    return ForecastBundle(
        source=f"fixture:{path}",
        fetched_at=datetime.now().isoformat(timespec="minutes"),
        counties=county_forecasts,
    )


def fetch_live(config: CountryConfig, session: Optional[requests.Session] = None) -> ForecastBundle:
    """Fetch a live daily forecast for every configured county from Open-Meteo."""
    http = session or requests
    county_forecasts = []
    for county in config.counties:
        params = {
            "latitude": county.lat,
            "longitude": county.lon,
            "daily": DAILY_FIELDS,
            "forecast_days": config.forecast_days,
            "timezone": config.timezone,
        }
        try:
            resp = http.get(OPEN_METEO_URL, params=params, timeout=REQUEST_TIMEOUT_S)
            resp.raise_for_status()
            payload = resp.json()
        except requests.RequestException as exc:
            raise ForecastError(f"Open-Meteo request failed for {county.name}: {exc}") from exc
        except ValueError as exc:
            raise ForecastError(f"Open-Meteo returned non-JSON for {county.name}") from exc
        days = parse_daily(payload, context=f"open-meteo:{county.name}")
        county_forecasts.append(CountyForecast(county=county, days=days))
    return ForecastBundle(
        source=f"open-meteo:{OPEN_METEO_URL} daily={DAILY_FIELDS}",
        fetched_at=datetime.now().isoformat(timespec="minutes"),
        counties=county_forecasts,
    )


def parse_daily(payload, context: str) -> List[DayForecast]:
    """Validate an Open-Meteo daily payload and compute the heat index per day."""
    if not isinstance(payload, dict):
        raise ForecastError(f"{context}: forecast payload must be a mapping")
    daily = payload.get("daily")
    if not isinstance(daily, dict):
        raise ForecastError(f"{context}: payload is missing the 'daily' block")
    try:
        times = daily["time"]
        temps = daily["temperature_2m_max"]
        hums = daily["relative_humidity_2m_mean"]
    except KeyError as exc:
        raise ForecastError(f"{context}: daily block is missing field {exc}") from exc
    if not (len(times) == len(temps) == len(hums)):
        raise ForecastError(f"{context}: daily arrays have mismatched lengths")

    days = []
    for time_str, temp, hum in zip(times, temps, hums):
        if temp is None or hum is None:
            continue  # provider gap: skip the day rather than invent values
        try:
            day = date.fromisoformat(str(time_str))
        except ValueError as exc:
            raise ForecastError(f"{context}: bad date {time_str!r}") from exc
        temp_f = float(temp)
        hum_f = max(0.0, min(100.0, float(hum)))
        days.append(
            DayForecast(
                day=day,
                temp_max_c=temp_f,
                rh_mean_pct=hum_f,
                heat_index_c=round(heat_index_c(temp_f, hum_f), 1),
            )
        )
    if not days:
        raise ForecastError(f"{context}: no usable forecast days")
    return days
