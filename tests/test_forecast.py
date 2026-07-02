"""Forecast fixture loading, Open-Meteo parsing and the --live request path."""

import json
from datetime import date

import pytest

from heatbell.forecast import (
    DAILY_FIELDS,
    OPEN_METEO_URL,
    ForecastError,
    fetch_live,
    load_fixture,
    parse_daily,
)

from .conftest import path


def test_fixture_loads_every_configured_county(config, bundle):
    assert bundle.source.startswith("fixture:")
    assert bundle.fetched_at  # provenance recorded for the decision log
    assert len(bundle.counties) == len(config.counties)
    juba = next(cf for cf in bundle.counties if cf.county.name == "Juba")
    assert len(juba.days) == 7
    first = juba.days[0]
    assert first.day == date(2026, 6, 29)
    assert first.heat_index_c > first.temp_max_c  # humidity makes it feel hotter


def test_fixture_missing_county_raises(tmp_path, config):
    fx = tmp_path / "f.json"
    fx.write_text("{}", encoding="utf-8")
    with pytest.raises(ForecastError, match="no forecast for county"):
        load_fixture(fx, config)


def test_fixture_missing_file_and_bad_json(tmp_path, config):
    with pytest.raises(ForecastError, match="not found"):
        load_fixture(tmp_path / "missing.json", config)
    bad = tmp_path / "bad.json"
    bad.write_text("[not json", encoding="utf-8")
    with pytest.raises(ForecastError, match="invalid JSON"):
        load_fixture(bad, config)


def test_parse_daily_validates_shape():
    with pytest.raises(ForecastError, match="daily"):
        parse_daily({"nope": {}}, context="t")
    with pytest.raises(ForecastError, match="missing field"):
        parse_daily({"daily": {"time": ["2026-06-29"]}}, context="t")
    with pytest.raises(ForecastError, match="mismatched"):
        parse_daily(
            {"daily": {"time": ["2026-06-29"], "temperature_2m_max": [1, 2],
                       "relative_humidity_2m_mean": [50]}},
            context="t",
        )


def test_parse_daily_skips_provider_gaps_and_clamps_humidity():
    days = parse_daily(
        {
            "daily": {
                "time": ["2026-06-29", "2026-06-30", "2026-07-01"],
                "temperature_2m_max": [38.0, None, 39.0],
                "relative_humidity_2m_mean": [130.0, 40.0, 30.0],
            }
        },
        context="t",
    )
    assert len(days) == 2  # the None day is skipped, never invented
    assert days[0].rh_mean_pct == 100.0  # clamped into the valid range

    with pytest.raises(ForecastError, match="no usable"):
        parse_daily(
            {"daily": {"time": ["2026-06-29"], "temperature_2m_max": [None],
                       "relative_humidity_2m_mean": [None]}},
            context="t",
        )


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _FakeSession:
    """Records Open-Meteo requests and replays the offline fixture."""

    def __init__(self):
        self.calls = []
        self._fixture = json.loads(
            path("examples/forecast_sample.json").read_text(encoding="utf-8")
        )
        self._by_coords = {
            (round(p["latitude"], 4), round(p["longitude"], 4)): p
            for name, p in self._fixture.items()
            if not name.startswith("_")
        }

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params), timeout))
        key = (round(params["latitude"], 4), round(params["longitude"], 4))
        return _FakeResponse(self._by_coords[key])


def test_fetch_live_builds_open_meteo_daily_requests(config):
    session = _FakeSession()

    bundle = fetch_live(config, session=session)

    assert len(session.calls) == len(config.counties)
    url, params, timeout = session.calls[0]
    assert url == OPEN_METEO_URL
    assert params["daily"] == DAILY_FIELDS == "temperature_2m_max,relative_humidity_2m_mean"
    assert params["timezone"] == "Africa/Juba"
    assert params["forecast_days"] == 7
    assert timeout is not None
    assert bundle.source.startswith("open-meteo:")
    assert len(bundle.counties) == len(config.counties)
