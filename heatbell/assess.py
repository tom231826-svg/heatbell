"""Deterministic risk core: county × day heat index → tiers → school-week ranking.

This module is the auditable heart of HeatBell. It contains no AI: every tier,
escalation and rank comes from documented thresholds and arithmetic recorded
in decision_log.json, so the education authority can reproduce any number by
hand (DPG Standard: transparency; do-no-harm: the optional LLM layer can never
change anything computed here).

School-week view: tiers, ranking and advice cover the school days (Mon-Fri by
default) inside the forecast horizon. The consecutive-day escalation streak is
computed over calendar days, because cumulative heat exposure does not pause
at weekends.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from .config import CountryConfig, County
from .forecast import CountyForecast, ForecastBundle

TIER_ORDER = ("normal", "elevated", "high", "extreme")

# Advisory action catalogue per tier. Wording is deliberately non-directive:
# even at "extreme" the strongest language is "consider ... as a last resort"
# (do-no-harm rule: HeatBell never orders a closure; the authority decides).
TIER_ACTIONS: Dict[str, List[str]] = {
    "normal": [
        "Normal school operations.",
        "Keep safe drinking water available and encourage regular water breaks.",
    ],
    "elevated": [
        "Activate the water-shade-rest protocol for all outdoor periods.",
        "Move sports and assemblies to early morning; keep learners out of direct sun at midday.",
    ],
    "high": [
        "Recommend morning-shift classes (07:00-11:00) with dismissal before peak heat.",
        "Reschedule examinations to the coolest early-morning hours.",
        "Suspend strenuous outdoor activity; watch learners for dizziness, headache or confusion.",
    ],
    "extreme": [
        "All high-tier measures apply.",
        "Consider temporary closure only as a last resort, paired with radio-lesson "
        "continuity so learning does not stop.",
        "Coordinate with the education cluster and health authorities on shaded, "
        "cooler spaces and extra water points.",
    ],
}


class AssessmentError(ValueError):
    """Raised when a forecast cannot be assessed (e.g. no school days in horizon)."""


@dataclass(frozen=True)
class DayRisk:
    day: object  # datetime.date
    weekday: str
    temp_max_c: float
    rh_mean_pct: float
    heat_index_c: float
    tier: str
    school_day: bool


@dataclass(frozen=True)
class CountyAssessment:
    county: County
    days: List[DayRisk]  # every forecast day, school days flagged
    peak_tier: str
    peak_heat_index_c: float
    peak_day: str  # ISO date of the school-day peak
    effective_tier: str
    escalated: bool
    max_consecutive_high_days: int
    days_at: Dict[str, int]  # school-day counts per tier
    severity_points: float
    persistence_points: float
    exposure_points: float
    score: float
    reasons: List[str]
    actions: List[str]

    @property
    def school_days(self) -> List[DayRisk]:
        return [d for d in self.days if d.school_day]


def tier_rank(tier: str) -> int:
    return TIER_ORDER.index(tier)


def assign_tier(heat_index: float, tiers: Dict[str, float]) -> str:
    """Map a heat-index value (°C) onto a configured risk tier."""
    if heat_index >= tiers["extreme"]:
        return "extreme"
    if heat_index >= tiers["high"]:
        return "high"
    if heat_index >= tiers["elevated"]:
        return "elevated"
    return "normal"


def assess_county(forecast: CountyForecast, config: CountryConfig) -> CountyAssessment:
    """Assess one county's school-week heat risk from its daily forecast."""
    days = [
        DayRisk(
            day=entry.day,
            weekday=entry.day.strftime("%A"),
            temp_max_c=entry.temp_max_c,
            rh_mean_pct=entry.rh_mean_pct,
            heat_index_c=entry.heat_index_c,
            tier=assign_tier(entry.heat_index_c, config.tiers),
            school_day=entry.day.weekday() in config.school_days,
        )
        for entry in forecast.days
    ]
    school = [d for d in days if d.school_day]
    if not school:
        raise AssessmentError(
            f"{forecast.county.name}: forecast horizon contains no school days"
        )

    peak = max(school, key=lambda d: d.heat_index_c)
    streak = _max_consecutive_high(days, config)
    escalated = streak >= config.escalation_consecutive_high_days
    peak_rank = tier_rank(peak.tier)
    effective_rank = min(peak_rank + 1, len(TIER_ORDER) - 1) if escalated else peak_rank
    effective_tier = TIER_ORDER[effective_rank]

    days_at = {tier: sum(1 for d in school if d.tier == tier) for tier in TIER_ORDER}
    severity = config.weights["severity"] * effective_rank
    persistence = config.weights["persistence"] * sum(tier_rank(d.tier) for d in school)
    exposure = config.weights["exposure"] * (
        forecast.county.enrollment / config.max_enrollment
    )
    score = round(severity + persistence + exposure, 1)

    reasons = _reasons(forecast.county, school, peak, streak, escalated, effective_tier, config)
    return CountyAssessment(
        county=forecast.county,
        days=days,
        peak_tier=peak.tier,
        peak_heat_index_c=peak.heat_index_c,
        peak_day=peak.day.isoformat(),
        effective_tier=effective_tier,
        escalated=escalated,
        max_consecutive_high_days=streak,
        days_at=days_at,
        severity_points=round(severity, 1),
        persistence_points=round(persistence, 1),
        exposure_points=round(exposure, 1),
        score=score,
        reasons=reasons,
        actions=list(TIER_ACTIONS[effective_tier]),
    )


def rank_counties(bundle: ForecastBundle, config: CountryConfig) -> List[CountyAssessment]:
    """Assess every county and rank them deterministically.

    Order: score desc, then enrollment desc, then county name asc — so the same
    inputs always produce the same ranking (reproducibility over cleverness).
    """
    assessments = [assess_county(forecast, config) for forecast in bundle.counties]
    assessments.sort(key=lambda a: (-a.score, -a.county.enrollment, a.county.name))
    return assessments


def _max_consecutive_high(days: List[DayRisk], config: CountryConfig) -> int:
    """Longest calendar-day run at tier 'high' or above (cumulative exposure)."""
    high = tier_rank("high")
    best = current = 0
    for entry in days:
        current = current + 1 if tier_rank(entry.tier) >= high else 0
        best = max(best, current)
    return best


def _reasons(
    county: County,
    school: List[DayRisk],
    peak: DayRisk,
    streak: int,
    escalated: bool,
    effective_tier: str,
    config: CountryConfig,
) -> List[str]:
    reasons = [
        f"peak heat index {peak.heat_index_c:.1f} °C on {peak.weekday} {peak.day.isoformat()} "
        f"({peak.tier} tier)"
    ]
    high_or_above = sum(1 for d in school if tier_rank(d.tier) >= tier_rank("high"))
    if high_or_above:
        reasons.append(f"{high_or_above} of {len(school)} school day(s) at high tier or above")
    if escalated:
        reasons.append(
            f"{streak} consecutive day(s) at high tier or above — risk raised one tier "
            f"to {effective_tier} (cumulative exposure rule)"
        )
    if county.enrollment >= 0.5 * config.max_enrollment:
        reasons.append(f"large learner exposure (~{county.enrollment:,} enrolled, estimate)")
    return reasons
