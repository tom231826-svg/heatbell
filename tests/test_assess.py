"""Deterministic risk core: tiers, escalation, school-week view, ranking."""

from datetime import date, timedelta

import pytest

from heatbell.assess import (
    AssessmentError,
    assess_county,
    assign_tier,
    rank_counties,
    tier_rank,
)
from heatbell.config import County
from heatbell.forecast import CountyForecast, DayForecast, ForecastBundle

MONDAY = date(2026, 6, 29)
TIERS = {"elevated": 36.0, "high": 39.0, "extreme": 41.0}


def _forecast(county, heat_indexes, start=MONDAY):
    days = [
        DayForecast(day=start + timedelta(days=i), temp_max_c=hi - 2.0,
                    rh_mean_pct=30.0, heat_index_c=hi)
        for i, hi in enumerate(heat_indexes)
    ]
    return CountyForecast(county=county, days=days)


def _county(name="Testville", enrollment=1000):
    return County(name=name, state="Test State", lat=5.0, lon=30.0, enrollment=enrollment)


def test_tier_boundaries_match_documented_thresholds():
    assert assign_tier(35.9, TIERS) == "normal"
    assert assign_tier(36.0, TIERS) == "elevated"
    assert assign_tier(38.9, TIERS) == "elevated"
    assert assign_tier(39.0, TIERS) == "high"
    assert assign_tier(40.9, TIERS) == "high"
    assert assign_tier(41.0, TIERS) == "extreme"


def test_three_consecutive_high_days_escalate_one_tier(config):
    # Mon-Wed high, rest normal: cumulative exposure raises high -> extreme.
    assessment = assess_county(_forecast(_county(), [39.5, 39.5, 39.5, 30, 30]), config)
    assert assessment.peak_tier == "high"
    assert assessment.escalated is True
    assert assessment.max_consecutive_high_days == 3
    assert assessment.effective_tier == "extreme"
    assert any("cumulative exposure" in reason for reason in assessment.reasons)


def test_two_high_days_do_not_escalate(config):
    assessment = assess_county(_forecast(_county(), [39.5, 39.5, 30, 39.5, 30]), config)
    assert assessment.escalated is False
    assert assessment.effective_tier == "high"


def test_streak_counts_across_the_weekend(config):
    # Fri + Sat + Sun + Mon at high: only Fri/Mon are school days, but heat
    # exposure is cumulative over calendar days, so the streak is 4.
    friday = date(2026, 7, 3)
    assessment = assess_county(_forecast(_county(), [39.5, 39.5, 39.5, 39.5], start=friday), config)
    assert assessment.max_consecutive_high_days == 4
    assert assessment.escalated is True
    assert len(assessment.school_days) == 2  # Fri and Mon only


def test_escalation_never_overflows_above_extreme(config):
    assessment = assess_county(_forecast(_county(), [45, 45, 45, 45, 45]), config)
    assert assessment.peak_tier == "extreme"
    assert assessment.escalated is True
    assert assessment.effective_tier == "extreme"


def test_weekends_are_excluded_from_the_school_week_view(config):
    # Mon..Sun forecast: extreme values only on Sat/Sun must not raise the
    # school-week tier (but tier counts cover school days only).
    assessment = assess_county(
        _forecast(_county(), [34, 34, 34, 34, 34, 45, 45]), config
    )
    assert [d.school_day for d in assessment.days] == [True] * 5 + [False] * 2
    assert assessment.effective_tier == "normal"
    assert assessment.days_at == {"normal": 5, "elevated": 0, "high": 0, "extreme": 0}


def test_horizon_without_school_days_raises(config):
    saturday = date(2026, 7, 4)
    with pytest.raises(AssessmentError, match="no school days"):
        assess_county(_forecast(_county(), [38, 38], start=saturday), config)


def test_ranking_is_deterministic_with_documented_tiebreaks(config):
    same, bigger, alpha = _county("Zulu", 1000), _county("Mike", 5000), _county("Alpha", 1000)
    bundle = ForecastBundle(
        source="test", fetched_at="2026-07-03T06:00",
        counties=[_forecast(c, [39.5, 38, 37, 36, 35]) for c in (same, bigger, alpha)],
    )

    ranked = rank_counties(bundle, config)

    # Equal tiers/days: larger enrollment scores higher (exposure weight),
    # equal enrollment falls back to alphabetical county name.
    assert [a.county.name for a in ranked] == ["Mike", "Alpha", "Zulu"]
    assert ranked[0].score > ranked[1].score
    assert ranked[1].score == ranked[2].score


def test_score_components_are_recorded_and_sum_to_score(config, ranked):
    for item in ranked:
        assert item.score == pytest.approx(
            item.severity_points + item.persistence_points + item.exposure_points, abs=0.2
        )
        assert item.severity_points == config.weights["severity"] * tier_rank(item.effective_tier)


def test_sample_fixture_exercises_every_tier_and_the_escalation_rule(ranked):
    by_name = {item.county.name: item for item in ranked}
    assert ranked[0].county.name == "Renk"  # hottest county leads the ranking
    assert by_name["Renk"].effective_tier == "extreme"
    malakal = by_name["Malakal"]
    assert (malakal.peak_tier, malakal.effective_tier, malakal.escalated) == ("high", "extreme", True)
    assert by_name["Juba"].effective_tier == "high"
    assert by_name["Wau"].effective_tier == "elevated"
    assert by_name["Yambio"].effective_tier == "normal"
    tiers_present = {item.effective_tier for item in ranked}
    assert tiers_present == {"normal", "elevated", "high", "extreme"}
