# Digital Public Goods Alignment

HeatBell is designed toward the Digital Public Goods Standard. This maps each
indicator to concrete properties of the code in this repository.

## 1. Open License

All code is MIT licensed ([LICENSE](../LICENSE)). Generated advisories can be
released under CC-BY where the education authority permits publication.

## 2. Relevance to the SDGs

- **SDG 4 (Quality education):** keeps children learning through heatwaves by
  replacing blanket nationwide closures with graduated, county-level options
  (morning shifts, exam moves, radio-lesson continuity).
- **SDG 13 (Climate action):** operationalises climate adaptation for the
  education sector in one of the most heat-exposed LDCs.
- **SDG 3 (Health):** propagates child-specific heat-illness prevention and
  symptom-recognition guidance through radio and SMS.

## 3. Clear Ownership

"HeatBell contributors" under the MIT license; intended to be transferred to
or co-owned with the national education authority in a pilot.

## 4. Platform Independence

A plain Python CLI with two small dependencies (requests, PyYAML). Inputs are
YAML and JSON; outputs are markdown, CSV, JSON and plain text. The forecast
source (Open-Meteo) is free and keyless; the offline fixture path means the
full pipeline runs with **no network at all**. No proprietary service is
required anywhere, including the optional AI layer (swappable, and absent by
default).

## 5. Documentation

README (quickstart that runs verbatim), [deployment and country adaptation](deployment.md),
and this mapping. Module docstrings state how each component serves the
standard.

## 6. Mechanism for Extracting Data

All state is plain files. `decision_log.json` contains every input, threshold,
weight and score used for a run — the complete audit trail is the export.

## 7. Privacy & Applicable Laws

Privacy by design: the configuration schema holds county aggregates only
(name, state, coordinates, enrollment estimate). **No field exists** for a
person's name, phone number, or any household- or student-level record, and a
test asserts this. There is nothing personal to breach.

## 8. Open Standards & Best Practices

Open data in (Open-Meteo CC-BY 4.0), an open government formula (NOAA/NWS
heat index), open formats out. Tested (75 tests, >90% coverage, CI on Python
3.9/3.11/3.12), typed dataclasses, deterministic core.

## 9. Do No Harm by Design

- Advisory-only: every artifact carries "Advisory decision support only — the
  education authority decides." (enforced and tested).
- No directive closure language can be written: outputs are screened against a
  banned-phrase list before touching disk; "consider temporary closure only as
  a last resort" is the ceiling.
- The optional LLM cannot alter tiers, rankings or numbers; its output is
  screened and written to a separate file that never replaces the
  deterministic script; any failure falls back silently.
- Escalation errs protective (cumulative-exposure rule raises risk; nothing
  auto-de-escalates).
- Content risks: messages carry protective health guidance only, no targeting
  of individuals, no personal data collected or displayed.
