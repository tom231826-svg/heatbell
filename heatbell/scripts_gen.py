"""Broadcast products: radio_script.md and sms.txt from the deterministic ranking.

Radio remains the dominant mass medium in South Sudan and SMS works on basic
phones, so these two artifacts are the last mile of the advisory. Both are
rendered from deterministic templates (no AI required, no network required),
carry the advisory notice, and are screened against directive closure
language before writing (do-no-harm; DPG Standard: platform independence —
plain text usable by any broadcaster or bulk-SMS operator).
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

from .assess import CountyAssessment
from .brief import ADVISORY_NOTICE, ensure_output_safe, school_day_range
from .config import CountryConfig
from .forecast import ForecastBundle

SMS_CHAR_LIMIT = 480

_SMS_ADVICE = {
    "normal": "Normal classes. Keep drinking water available.",
    "elevated": "Water-shade-rest breaks; no sports in midday sun.",
    "high": "Morning classes 07:00-11:00 advised; exams in early morning; water-shade-rest.",
    "extreme": (
        "Morning classes 07:00-11:00 advised; authority may weigh temporary "
        "closure (last resort) with radio lessons."
    ),
}


def write_scripts(
    ranked: List[CountyAssessment],
    bundle: ForecastBundle,
    config: CountryConfig,
    out_dir="outputs/heatbell-run",
    *,
    generated_at: Optional[datetime] = None,
) -> Dict[str, Path]:
    """Write radio_script.md and sms.txt (both safety-screened)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    now = generated_at or datetime.now()
    paths = {"radio_script": out / "radio_script.md", "sms": out / "sms.txt"}
    paths["radio_script"].write_text(
        ensure_output_safe(render_radio_script(ranked, bundle, config, now), "radio_script.md"),
        encoding="utf-8",
    )
    paths["sms"].write_text(
        ensure_output_safe(render_sms(ranked, config), "sms.txt"),
        encoding="utf-8",
    )
    return paths


def counties_by_tier(ranked: List[CountyAssessment]) -> Dict[str, List[CountyAssessment]]:
    groups: Dict[str, List[CountyAssessment]] = {"extreme": [], "high": [], "elevated": [], "normal": []}
    for item in ranked:
        groups[item.effective_tier].append(item)
    return groups


def render_radio_script(
    ranked: List[CountyAssessment],
    bundle: ForecastBundle,
    config: CountryConfig,
    generated_at: datetime,
) -> str:
    groups = counties_by_tier(ranked)
    week = _spoken_range(ranked)
    lines = [
        f"# HeatBell radio script — school heat advisory, {config.country}",
        "",
        f"- Advisory window (school days): {school_day_range(ranked)}",
        f"- Prepared: {generated_at.isoformat(timespec='minutes')} ({config.timezone})",
        f"- Forecast source: {bundle.source}",
        "",
        f"> {ADVISORY_NOTICE}",
        "> For broadcast only after review and approval by the education authority.",
        "",
        "## Script (read aloud as written)",
        "",
        f"Good morning. This is the school heat advisory for the week of {week}, "
        "prepared for the education authorities.",
        "",
    ]

    if groups["extreme"]:
        peak = max(item.peak_heat_index_c for item in groups["extreme"])
        lines += [
            f"In {_join([i.county.name for i in groups['extreme']])}, the school-week heat "
            f"risk is EXTREME, with a feels-like temperature of up to {peak:.0f} degrees. "
            "The education authority may weigh a temporary pause of classes as a last "
            "resort, with lessons continuing by radio. Unless the authority announces a "
            "change, schools in these counties stay open with morning classes only, "
            "from 7 to 11 in the morning.",
            "",
        ]
    if groups["high"]:
        lines += [
            f"In {_join([i.county.name for i in groups['high']])}, the heat risk is HIGH. "
            "Morning classes from 7 to 11 are advised, with examinations moved to the "
            "coolest early hours. Schools remain open.",
            "",
        ]
    if groups["elevated"]:
        lines += [
            f"In {_join([i.county.name for i in groups['elevated']])}, the heat risk is "
            "ELEVATED. Schools run normal hours with the water-shade-rest routine: drink "
            "water often, rest in the shade, and no sports in the midday sun.",
            "",
        ]
    if groups["normal"]:
        lines += [
            f"In {_join([i.county.name for i in groups['normal']])}, normal school hours apply.",
            "",
        ]

    lines += [
        "For every parent and teacher: three things protect a child in the heat — "
        "water, shade and rest. Send children to school with drinking water, keep "
        "them out of the midday sun, and let them rest in the shade.",
        "",
        "Watch for the warning signs of heat illness in a child: dizziness, headache, "
        "confusion, or skin that is hot and dry. Move the child to the shade, give "
        "small sips of water, cool the skin with water, and call the nearest health "
        "worker if the child does not improve.",
        "",
        "To repeat: this bulletin does not decide anything. Schools follow the "
        "instructions of the education authority.",
        "",
        f"This advisory was prepared with HeatBell from the public weather forecast. "
        f"{ADVISORY_NOTICE}",
    ]
    return "\n".join(lines) + "\n"


def render_sms(ranked: List[CountyAssessment], config: CountryConfig) -> str:
    """One SMS per county, each within SMS_CHAR_LIMIT characters (ASCII-safe)."""
    header = [
        f"# HeatBell SMS advisories — {config.country}",
        f"# One message per county; each message is within {SMS_CHAR_LIMIT} characters.",
        f"# {ADVISORY_NOTICE}",
        "",
    ]
    messages = [_sms_for(item, ranked) for item in ranked]
    return "\n".join(header + [m + "\n" for m in messages])


def _sms_for(item: CountyAssessment, ranked: List[CountyAssessment]) -> str:
    short_range = _short_range(ranked)
    peak_day = date.fromisoformat(item.peak_day)
    escalated = " (3+ hot days in a row)" if item.escalated else ""
    message = (
        f"{item.county.name.upper()}: HeatBell {short_range}: "
        f"{item.effective_tier.upper()} school-heat risk{escalated}. "
        f"Peak feels-like {item.peak_heat_index_c:.0f}C {peak_day.day} {peak_day.strftime('%b')}. "
        f"{_SMS_ADVICE[item.effective_tier]} "
        "Schools remain open unless the education authority announces a change. "
        "Advisory only - the education authority decides."
    )
    if len(message) > SMS_CHAR_LIMIT:  # defensive: templates are sized to fit
        raise ValueError(f"SMS for {item.county.name} exceeds {SMS_CHAR_LIMIT} characters")
    return message


def _join(names: List[str]) -> str:
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def _spoken_range(ranked: List[CountyAssessment]) -> str:
    school = ranked[0].school_days
    first, last = school[0], school[-1]
    return (
        f"{first.weekday} {first.day.day} {first.day.strftime('%B')} to "
        f"{last.weekday} {last.day.day} {last.day.strftime('%B')}"
    )


def _short_range(ranked: List[CountyAssessment]) -> str:
    school = ranked[0].school_days
    first, last = school[0], school[-1]
    return f"{first.day.day} {first.day.strftime('%b')}-{last.day.day} {last.day.strftime('%b')}"
