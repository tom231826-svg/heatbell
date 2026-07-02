"""Auditable outputs: brief.md + counties.csv + decision_log.json.

Every artifact carries the advisory notice, every score in the brief traces
back to inputs, thresholds and weights recorded in decision_log.json, and
every artifact is screened against directive closure language before it is
written (DPG Standard: transparency, do-no-harm). Plain markdown/CSV/JSON
keep outputs inspectable and archivable without proprietary software.
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from . import __version__
from .assess import TIER_ORDER, CountyAssessment
from .config import CountryConfig
from .forecast import ForecastBundle

#: Do-no-harm rule 1 — this exact sentence appears in every output artifact.
ADVISORY_NOTICE = "Advisory decision support only — the education authority decides."

#: Do-no-harm rule 2 — imperative/declarative closure language is banned in
#: every artifact, template or AI-polished alike. The strongest permitted
#: wording is "consider temporary closure only as a last resort".
FORBIDDEN_DIRECTIVES = (
    r"closure\s+order",
    r"order(?:s|ed)?\s+(?:all\s+|the\s+)?schools?\s+(?:to\s+)?close",
    r"\bclose\s+(?:all\s+|the\s+|your\s+)?schools?\b",
    r"schools?\s+must\s+(?:be\s+)?close",
    r"must\s+(?:be\s+)?closed?\b",
    r"shall\s+(?:be\s+)?closed?\b",
    r"will\s+(?:be\s+)?closed?\b",
    r"\bare\s+(?:now\s+)?closed\b",
    r"schools?\s+(?:is|are)\s+closing",
    r"immediate\s+closure",
    r"mandatory\s+closure",
)


class OutputSafetyError(ValueError):
    """Raised when an output would violate a do-no-harm language rule."""


def directive_violations(text: str) -> List[str]:
    """Return every banned directive phrase found in ``text`` (empty = safe)."""
    found = []
    for pattern in FORBIDDEN_DIRECTIVES:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            found.append(match.group(0))
    return found


def ensure_output_safe(text: str, artifact: str) -> str:
    """Guard applied to every artifact before it is written to disk."""
    violations = directive_violations(text)
    if violations:
        raise OutputSafetyError(
            f"{artifact}: directive closure language is not allowed "
            f"(found: {', '.join(violations)}). HeatBell is advisory only."
        )
    if ADVISORY_NOTICE not in text:
        raise OutputSafetyError(f"{artifact}: missing the mandatory advisory notice")
    return text


def write_outputs(
    ranked: List[CountyAssessment],
    bundle: ForecastBundle,
    config: CountryConfig,
    out_dir="outputs/heatbell-run",
    *,
    generated_at: Optional[datetime] = None,
) -> Dict[str, Path]:
    """Write brief.md, counties.csv and decision_log.json (safety-screened)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    now = generated_at or datetime.now()
    paths = {
        "brief": out / "brief.md",
        "counties_csv": out / "counties.csv",
        "decision_log": out / "decision_log.json",
    }
    paths["brief"].write_text(
        ensure_output_safe(render_brief(ranked, bundle, config, now), "brief.md"),
        encoding="utf-8",
    )
    _write_csv(paths["counties_csv"], ranked)
    paths["decision_log"].write_text(
        ensure_output_safe(
            json.dumps(decision_log(ranked, bundle, config, now), indent=2, ensure_ascii=False),
            "decision_log.json",
        ),
        encoding="utf-8",
    )
    return paths


def school_day_range(ranked: List[CountyAssessment]) -> str:
    """Human-readable range of assessed school days, e.g. 'Mon 2026-06-29 to Fri 2026-07-03'."""
    if not ranked:
        return "no school days"
    school = ranked[0].school_days
    first, last = school[0], school[-1]
    return f"{first.weekday[:3]} {first.day.isoformat()} to {last.weekday[:3]} {last.day.isoformat()}"


def render_brief(
    ranked: List[CountyAssessment],
    bundle: ForecastBundle,
    config: CountryConfig,
    generated_at: datetime,
) -> str:
    tiers = config.tiers
    lines = [
        f"# HeatBell school-heat advisory brief — {config.country}",
        "",
        f"- Generated: {generated_at.isoformat(timespec='minutes')} ({config.timezone})",
        f"- Forecast source: {bundle.source}",
        f"- Forecast fetched: {bundle.fetched_at}",
        f"- School days assessed: {school_day_range(ranked)}",
        f"- Counties assessed: {len(ranked)}",
        f"- HeatBell version: {__version__}",
        "",
        f"> {ADVISORY_NOTICE} HeatBell recommends options; any decision to adjust "
        "or suspend classes rests solely with the authority.",
        "",
        "## Risk tiers (pilot defaults — calibrate with health authorities)",
        "",
        "| Tier | Heat index (°C) | Advisory posture |",
        "|---|---|---|",
        f"| normal | < {tiers['elevated']:.0f} | normal operations |",
        f"| elevated | {tiers['elevated']:.0f}-{tiers['high'] - 0.1:.1f} | water-shade-rest protocol, limit outdoor activity |",
        f"| high | {tiers['high']:.0f}-{tiers['extreme'] - 0.1:.1f} | morning classes 07:00-11:00, exam changes |",
        f"| extreme | >= {tiers['extreme']:.0f} | consider closure only as a last resort + radio lessons |",
        "",
        f"Escalation: {config.escalation_consecutive_high_days}+ consecutive days at high tier "
        "or above raise a county one tier (cumulative exposure).",
        "",
        "## County ranking",
        "",
    ]
    for index, item in enumerate(ranked, start=1):
        lines.extend(_county_section(index, item))
    lines.extend(
        [
            "## Method",
            "",
            "Deterministic score, fully reproducible from decision_log.json:",
            "",
            f"- severity: {config.weights['severity']:.0f} x tier rank of the effective week tier (0-3)",
            f"- persistence: {config.weights['persistence']:.0f} x sum of daily tier ranks over school days",
            f"- exposure: {config.weights['exposure']:.0f} x (county enrollment / max county enrollment)",
            "",
            "Heat index: NOAA/NWS Rothfusz regression from forecast daily max temperature "
            "and daily mean relative humidity (a conservative approximation, documented in "
            "docs/deployment.md).",
            "",
            "## Data sources",
            "",
        ]
    )
    for source in config.data_sources:
        lines.append(f"- {source}")
    lines.extend(
        [
            "",
            "## Limitations",
            "",
            "- Enrollment figures are illustrative placeholders pending education-cluster data.",
            "- Tier thresholds are pilot defaults and require sign-off by health and education authorities.",
            f"- {ADVISORY_NOTICE}",
        ]
    )
    return "\n".join(lines) + "\n"


def _county_section(index: int, item: CountyAssessment) -> List[str]:
    county = item.county
    escalated = " (escalated)" if item.escalated else ""
    lines = [
        f"### {index}. {county.name} ({county.state}) — {item.effective_tier.upper()}{escalated}",
        "",
        f"- Score: {item.score:.1f} (severity {item.severity_points:.1f} + persistence "
        f"{item.persistence_points:.1f} + exposure {item.exposure_points:.1f})",
        f"- Peak heat index: {item.peak_heat_index_c:.1f} °C on {item.peak_day} ({item.peak_tier} tier)",
        f"- School days by tier: " + ", ".join(f"{t}={item.days_at[t]}" for t in TIER_ORDER),
        f"- Enrolled learners (estimate): {county.enrollment:,}",
        f"- Why: {'; '.join(item.reasons)}",
        "- Recommended advisory actions:",
    ]
    lines.extend(f"  - {action}" for action in item.actions)
    lines.extend(["", "| Date | Day | Max temp °C | RH % | Heat index °C | Tier |", "|---|---|---:|---:|---:|---|"])
    for day in item.school_days:
        lines.append(
            f"| {day.day.isoformat()} | {day.weekday[:3]} | {day.temp_max_c:.1f} | "
            f"{day.rh_mean_pct:.0f} | {day.heat_index_c:.1f} | {day.tier} |"
        )
    lines.append("")
    return lines


def decision_log(
    ranked: List[CountyAssessment],
    bundle: ForecastBundle,
    config: CountryConfig,
    generated_at: datetime,
) -> dict:
    """Full audit trail: inputs, thresholds, weights, scores and reasons."""
    return {
        "generated_at": generated_at.isoformat(),
        "tool": {"name": "heatbell", "version": __version__},
        "advisory_notice": ADVISORY_NOTICE,
        "forecast": {"source": bundle.source, "fetched_at": bundle.fetched_at},
        "config": {
            "country": config.country,
            "timezone": config.timezone,
            "forecast_days": config.forecast_days,
            "school_days": config.school_days,
            "heat_tiers_c": config.tiers,
            "escalation_consecutive_high_days": config.escalation_consecutive_high_days,
            "ranking_weights": config.weights,
        },
        "ranking": [
            {
                "rank": index,
                "county": item.county.name,
                "state": item.county.state,
                "enrollment_estimate": item.county.enrollment,
                "score": item.score,
                "score_components": {
                    "severity": item.severity_points,
                    "persistence": item.persistence_points,
                    "exposure": item.exposure_points,
                },
                "peak_heat_index_c": item.peak_heat_index_c,
                "peak_day": item.peak_day,
                "peak_tier": item.peak_tier,
                "effective_tier": item.effective_tier,
                "escalated": item.escalated,
                "max_consecutive_high_days": item.max_consecutive_high_days,
                "school_days_at_tier": item.days_at,
                "school_days": [
                    {
                        "date": day.day.isoformat(),
                        "weekday": day.weekday,
                        "temp_max_c": day.temp_max_c,
                        "rh_mean_pct": day.rh_mean_pct,
                        "heat_index_c": day.heat_index_c,
                        "tier": day.tier,
                    }
                    for day in item.school_days
                ],
                "reasons": item.reasons,
                "advisory_actions": item.actions,
            }
            for index, item in enumerate(ranked, start=1)
        ],
    }


def _write_csv(path: Path, ranked: List[CountyAssessment]) -> None:
    fields = [
        "rank", "county", "state", "effective_tier", "escalated", "peak_heat_index_c",
        "peak_day", "days_extreme", "days_high", "days_elevated", "days_normal",
        "school_days_assessed", "enrollment_estimate", "score", "advisory_notice",
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    for index, item in enumerate(ranked, start=1):
        writer.writerow(
            {
                "rank": index,
                "county": item.county.name,
                "state": item.county.state,
                "effective_tier": item.effective_tier,
                "escalated": item.escalated,
                "peak_heat_index_c": item.peak_heat_index_c,
                "peak_day": item.peak_day,
                "days_extreme": item.days_at["extreme"],
                "days_high": item.days_at["high"],
                "days_elevated": item.days_at["elevated"],
                "days_normal": item.days_at["normal"],
                "school_days_assessed": len(item.school_days),
                "enrollment_estimate": item.county.enrollment,
                "score": item.score,
                "advisory_notice": ADVISORY_NOTICE,
            }
        )
    path.write_text(ensure_output_safe(buffer.getvalue(), "counties.csv"), encoding="utf-8")
