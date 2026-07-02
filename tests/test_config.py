"""Country configuration loading and validation."""

import dataclasses

import pytest

from heatbell.config import ConfigError, County, load_config

from .conftest import path

MINIMAL = """
country: Testland
timezone: Africa/Juba
heat_tiers: {elevated: 36.0, high: 39.0, extreme: 41.0}
counties:
  - {name: A, state: S, lat: 5.0, lon: 30.0, enrollment: 100}
"""


def test_south_sudan_config_loads(config):
    assert config.country == "South Sudan"
    assert config.timezone == "Africa/Juba"
    assert len(config.counties) == 12
    assert config.tiers == {"elevated": 36.0, "high": 39.0, "extreme": 41.0}
    assert config.school_days == [0, 1, 2, 3, 4]  # Monday-Friday
    assert config.escalation_consecutive_high_days == 3
    assert config.max_enrollment == 120000  # Juba


def test_county_schema_has_no_personal_data_fields():
    # Do-no-harm rule 5: privacy by design — the schema cannot hold personal
    # data because no such field exists (county aggregates only).
    fields = {f.name for f in dataclasses.fields(County)}
    assert fields == {"name", "state", "lat", "lon", "enrollment"}


def test_minimal_config_defaults(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(MINIMAL, encoding="utf-8")
    config = load_config(cfg)
    assert config.forecast_days == 7
    assert config.school_days == [0, 1, 2, 3, 4]
    assert config.weights == {"severity": 100.0, "persistence": 5.0, "exposure": 20.0}
    assert config.escalation_consecutive_high_days == 3


def test_missing_file_raises():
    with pytest.raises(ConfigError, match="not found"):
        load_config(path("config/nope.yaml"))


def test_missing_required_key(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("country: X\ntimezone: UTC\ncounties: []\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="heat_tiers"):
        load_config(cfg)


def test_tier_thresholds_must_ascend(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(MINIMAL.replace("high: 39.0", "high: 50.0"), encoding="utf-8")
    with pytest.raises(ConfigError, match="elevated < high < extreme"):
        load_config(cfg)


def test_bad_county_rejected(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(MINIMAL.replace("lat: 5.0", "lat: 950.0"), encoding="utf-8")
    with pytest.raises(ConfigError, match="coordinates"):
        load_config(cfg)

    cfg.write_text(MINIMAL.replace("enrollment: 100", "enrollment: 0"), encoding="utf-8")
    with pytest.raises(ConfigError, match="enrollment"):
        load_config(cfg)


def test_unknown_school_day_rejected(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(MINIMAL + "school_days: [Funday]\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Funday"):
        load_config(cfg)


def test_duplicate_county_rejected(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(
        MINIMAL + "  - {name: A, state: S, lat: 6.0, lon: 31.0, enrollment: 50}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="duplicate"):
        load_config(cfg)
