"""Auditable outputs and the do-no-harm language guard."""

import csv
import json

import pytest

from heatbell.brief import (
    ADVISORY_NOTICE,
    OutputSafetyError,
    decision_log,
    directive_violations,
    ensure_output_safe,
    render_brief,
    write_outputs,
)
from heatbell.scripts_gen import write_scripts

from .conftest import GENERATED_AT


def _all_artifacts(ranked, bundle, config, tmp_path):
    paths = write_outputs(ranked, bundle, config, tmp_path, generated_at=GENERATED_AT)
    paths.update(write_scripts(ranked, bundle, config, tmp_path, generated_at=GENERATED_AT))
    return paths


def test_write_outputs_creates_the_three_audit_artifacts(ranked, bundle, config, tmp_path):
    paths = write_outputs(ranked, bundle, config, tmp_path, generated_at=GENERATED_AT)
    assert sorted(p.name for p in paths.values()) == [
        "brief.md", "counties.csv", "decision_log.json",
    ]
    for path in paths.values():
        assert path.exists() and path.stat().st_size > 0


def test_every_artifact_contains_the_advisory_notice(ranked, bundle, config, tmp_path):
    # Do-no-harm rule 1: the notice appears verbatim in all five artifacts.
    paths = _all_artifacts(ranked, bundle, config, tmp_path)
    assert len(paths) == 5
    for path in paths.values():
        assert ADVISORY_NOTICE in path.read_text(encoding="utf-8"), path.name


def test_no_artifact_contains_directive_closure_language(ranked, bundle, config, tmp_path):
    # Do-no-harm rule 2: nothing HeatBell writes may order a closure.
    for path in _all_artifacts(ranked, bundle, config, tmp_path).values():
        assert directive_violations(path.read_text(encoding="utf-8")) == [], path.name


@pytest.mark.parametrize(
    "bad",
    [
        "All schools must close on Monday.",
        "This is a closure order for Juba county.",
        "Schools will be closed until further notice.",
        "Close all schools immediately.",
        "Schools in Renk are closed this week.",
        "We order the schools to close.",
    ],
)
def test_output_guard_blocks_directive_language(bad):
    text = f"{ADVISORY_NOTICE}\n{bad}"
    assert directive_violations(text)
    with pytest.raises(OutputSafetyError, match="advisory only"):
        ensure_output_safe(text, "test.md")


def test_output_guard_requires_the_advisory_notice():
    with pytest.raises(OutputSafetyError, match="advisory notice"):
        ensure_output_safe("A perfectly polite brief with no notice.", "test.md")


def test_output_guard_accepts_last_resort_wording():
    text = f"Consider temporary closure only as a last resort.\n{ADVISORY_NOTICE}"
    assert ensure_output_safe(text, "test.md") == text


def test_brief_shows_tiers_ranking_and_method(ranked, bundle, config):
    text = render_brief(ranked, bundle, config, GENERATED_AT)
    assert "# HeatBell school-heat advisory brief — South Sudan" in text
    assert "| Tier | Heat index (°C) | Advisory posture |" in text
    assert "1. Renk (Upper Nile) — EXTREME (escalated)" in text
    assert "consider closure only as a last resort" in text.lower()
    assert "## Method" in text and "## Data sources" in text and "## Limitations" in text
    assert "fixture:" in text  # forecast provenance is shown to the reader


def test_decision_log_records_full_provenance_and_scores(ranked, bundle, config):
    log = decision_log(ranked, bundle, config, GENERATED_AT)
    assert log["advisory_notice"] == ADVISORY_NOTICE
    assert log["forecast"]["source"].startswith("fixture:")
    assert log["forecast"]["fetched_at"]
    assert log["config"]["heat_tiers_c"] == {"elevated": 36.0, "high": 39.0, "extreme": 41.0}
    assert log["config"]["escalation_consecutive_high_days"] == 3
    assert log["config"]["ranking_weights"] == config.weights

    top = log["ranking"][0]
    parts = top["score_components"]
    assert top["score"] == pytest.approx(
        parts["severity"] + parts["persistence"] + parts["exposure"], abs=0.2
    )
    assert top["rank"] == 1
    assert len(top["school_days"]) == 5
    assert {"date", "weekday", "temp_max_c", "rh_mean_pct", "heat_index_c", "tier"} == set(
        top["school_days"][0]
    )
    assert top["reasons"] and top["advisory_actions"]


def test_decision_log_holds_aggregates_only_no_personal_data(ranked, bundle, config):
    # Do-no-harm rule 5: no person-level field exists anywhere in the log.
    log = decision_log(ranked, bundle, config, GENERATED_AT)
    allowed = {
        "rank", "county", "state", "enrollment_estimate", "score", "score_components",
        "peak_heat_index_c", "peak_day", "peak_tier", "effective_tier", "escalated",
        "max_consecutive_high_days", "school_days_at_tier", "school_days", "reasons",
        "advisory_actions",
    }
    for entry in log["ranking"]:
        assert set(entry) == allowed
    flattened = json.dumps(log).lower()
    for personal_marker in ("phone", "student_name", "teacher", "address", "household"):
        assert personal_marker not in flattened


def test_counties_csv_is_ranked_and_complete(ranked, bundle, config, tmp_path):
    paths = write_outputs(ranked, bundle, config, tmp_path, generated_at=GENERATED_AT)
    with paths["counties_csv"].open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 12
    assert [row["county"] for row in rows] == [item.county.name for item in ranked]
    assert rows[0]["effective_tier"] == "extreme"
    assert rows[0]["rank"] == "1"
    assert float(rows[0]["score"]) >= float(rows[-1]["score"])
    assert rows[0]["advisory_notice"] == ADVISORY_NOTICE
