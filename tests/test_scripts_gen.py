"""Radio script and SMS generation — broadcast-ready, advisory-safe."""

import dataclasses

import pytest

from heatbell.brief import ADVISORY_NOTICE, directive_violations
from heatbell.scripts_gen import (
    SMS_CHAR_LIMIT,
    counties_by_tier,
    render_radio_script,
    render_sms,
    write_scripts,
)

from .conftest import GENERATED_AT


def _messages(sms_text):
    return [line for line in sms_text.splitlines() if line.strip() and not line.startswith("#")]


def test_radio_script_is_broadcast_ready(ranked, bundle, config):
    text = render_radio_script(ranked, bundle, config, GENERATED_AT)
    assert "read aloud" in text
    assert "Monday 29 June to Friday 3 July" in text  # spoken advisory window
    assert "In Renk and Malakal, the school-week heat risk is EXTREME" in text
    assert "In Juba, Aweil and Bor, the heat risk is HIGH" in text
    assert "ELEVATED" in text and "normal school hours apply" in text
    assert "Schools remain open." in text  # clear open/closed status
    assert "water, shade and rest" in text  # child-specific protection
    assert "dizziness, headache, confusion" in text  # symptom recognition
    assert "last resort" in text  # strongest permitted closure wording
    assert ADVISORY_NOTICE in text
    assert directive_violations(text) == []


def test_radio_script_omits_sections_for_absent_tiers(ranked, bundle, config):
    calm = [item for item in ranked if item.effective_tier == "normal"]
    text = render_radio_script(calm, bundle, config, GENERATED_AT)
    assert "EXTREME" not in text and "HIGH" not in text
    assert "normal school hours apply" in text


def test_sms_has_one_message_per_county_within_the_limit(ranked, config):
    text = render_sms(ranked, config)
    messages = _messages(text)
    assert len(messages) == len(ranked)
    for message in messages:
        assert len(message) <= SMS_CHAR_LIMIT
        assert "the education authority decides" in message
    assert ADVISORY_NOTICE in text


def test_sms_states_county_tier_peak_and_status(ranked, config):
    juba = next(m for m in _messages(render_sms(ranked, config)) if m.startswith("JUBA:"))
    assert "HIGH school-heat risk" in juba
    assert "Peak feels-like 39C" in juba
    assert "Schools remain open" in juba
    renk = next(m for m in _messages(render_sms(ranked, config)) if m.startswith("RENK:"))
    assert "EXTREME" in renk and "(3+ hot days in a row)" in renk


def test_sms_defensive_length_guard(ranked, config):
    bloated = dataclasses.replace(
        ranked[0], county=dataclasses.replace(ranked[0].county, name="X" * 600)
    )
    with pytest.raises(ValueError, match="exceeds"):
        render_sms([bloated] + ranked[1:], config)


def test_counties_by_tier_groups_every_county_once(ranked):
    groups = counties_by_tier(ranked)
    assert sorted(groups) == ["elevated", "extreme", "high", "normal"]
    total = sum(len(items) for items in groups.values())
    assert total == len(ranked)
    assert {i.county.name for i in groups["extreme"]} == {"Renk", "Malakal"}


def test_write_scripts_creates_both_files(ranked, bundle, config, tmp_path):
    paths = write_scripts(ranked, bundle, config, tmp_path, generated_at=GENERATED_AT)
    assert sorted(p.name for p in paths.values()) == ["radio_script.md", "sms.txt"]
    for path in paths.values():
        assert ADVISORY_NOTICE in path.read_text(encoding="utf-8")
