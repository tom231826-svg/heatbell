# HeatBell

**Open-source AI school-heat advisory and learning continuity — built for South Sudan, designed for replication in any heat-exposed LDC.**

[![CI](https://github.com/tom231826-svg/heatbell/actions/workflows/ci.yml/badge.svg)](https://github.com/tom231826-svg/heatbell/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)

> **Status: working prototype.** HeatBell runs end-to-end today — offline on a
> bundled sample and live against [Open-Meteo](https://open-meteo.com)
> forecasts. It is **not deployed with an education authority**, its tier
> thresholds are pilot defaults that **must be calibrated with health and
> education officials**, and its enrollment figures are illustrative
> placeholders. It is advisory decision support, not an early-warning mandate:
> **the education authority decides.**

---

## The problem

South Sudan has closed **every school in the country** over extreme heat two
years in a row — [about two weeks in March 2024](https://www.washingtonpost.com/world/2024/03/17/south-sudan-schools-closed-heat-wave/32e4a36e-e43e-11ee-9eba-1558f848ec25_story.html)
as temperatures headed for 45 °C, and [two weeks again from February 2025](https://www.worldweatherattribution.org/women-and-girls-continue-to-bear-disproportionate-impacts-of-heatwaves-in-south-sudan-that-have-become-a-constant-threat/)
after children collapsed from heatstroke in Juba. World Weather Attribution
found that climate change made the February 2025 heat **"at least 2°C hotter
and at least 10 times more likely"** — this is now an every-year hazard, in
the country with one of the world's most fragile school systems.

A nationwide blanket closure is the bluntest possible instrument: it costs
millions of children weeks of learning in counties that were merely warm,
while giving the hottest counties no earlier warning than anyone else.

**HeatBell turns the blanket nationwide closure into a county-by-county
precision response** — computed days ahead from free public forecasts, ranked
transparently, and delivered in the formats South Sudan actually uses: a
decision brief for the ministry and education cluster, a radio script, and
SMS texts.

## What it does

```text
Open-Meteo daily forecast (free, no key)     config/southsudan.yaml (12 county seats)
                    \                              /
                     v                            v
               NOAA heat index  (county x day, °C)
                          |
        risk tiers: normal / elevated / high / extreme
        (+ escalation: 3+ consecutive hot days raise one tier)
                          |
          school-week view + deterministic ranking
                          |
       +------------------+--------------------+
       v                  v                    v
   brief.md          counties.csv      decision_log.json
 (for officials)   (for spreadsheets)  (full audit trail)
                          |
                          v
          radio_script.md  +  sms.txt  (broadcast-ready English)
          [--llm adds radio_script_ai.md — a separate file that
           never replaces the deterministic script]
```

1. **Forecasts** daily maximum temperature and mean humidity for every county
   seat from the free, keyless Open-Meteo API (or an offline sample fixture).
2. **Computes** the NOAA heat index and maps each county-day onto four risk
   tiers, with a cumulative-exposure escalation rule for consecutive hot days.
3. **Ranks** counties for the coming school week by severity, persistence and
   learner exposure — deterministic arithmetic, fully recorded in
   `decision_log.json`.
4. **Recommends** graduated advisory options: water-shade-rest protocols,
   morning-shift classes (07:00–11:00), exam rescheduling, and — only at the
   extreme tier, only as a last resort — *considering* closure paired with
   radio-lesson continuity.
5. **Writes** the last mile for a low-connectivity country: a radio script a
   presenter can read as-is and per-county SMS texts under 480 characters.

## Quickstart

```bash
git clone https://github.com/tom231826-svg/heatbell.git
cd heatbell
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 1. Validate the South Sudan config and the offline sample (no network)
heatbell check

# 2. Generate the full advisory pack from the offline sample (no network)
heatbell run --out outputs/demo

# 3. Same pack from LIVE Open-Meteo forecasts for all 12 counties
heatbell run --live --out outputs/live
```

Open `outputs/demo/brief.md`, `radio_script.md` and `sms.txt` after step 2.
The offline sample is illustrative (modelled on the magnitude of the
2024/2025 heatwaves) and exercises all four tiers plus the escalation rule;
`--live` shows the honest picture for the real coming week, which is often
calm — the correct output most days.

## Why AI, and why it cannot overrule the math

The risk core is deliberately deterministic — thresholds, escalation and
ranking are plain arithmetic that an official can recheck by hand from
`decision_log.json`. The AI sits **around** that core, is **optional**, and
**degrades safely** (see [do-no-harm rules](#do-no-harm-rules)):

- With `--llm` and `OPENAI_API_KEY`, HeatBell uses `gpt-6-luna`
  (`reasoning_effort=none`, bounded `max_completion_tokens`) to re-voice
  the radio script into more natural
  broadcast prose — and writes it to a **separate** `radio_script_ai.md`.
- The model receives tiers, counties and numbers as fixed facts. Its output is
  screened: directive closure language or a dropped at-risk county causes the
  AI version to be rejected outright.
- No key, a provider outage, or a rejected output all fall back silently to
  the deterministic templates. A run is never blocked.

`HEATBELL_LLM_PROVIDER=openai|anthropic|none` and `HEATBELL_LLM_MODEL` remain
explicit overrides. Anthropic requires an explicit provider selection plus
`ANTHROPIC_API_KEY`; it is never selected automatically. Without an OpenAI key,
the default stays template-only. Clear old provider/model overrides to use Luna.
See the [Luna API documentation](https://developers.openai.com/api/docs/models/gpt-6-luna).

## Do-no-harm rules

Enforced in code and covered by tests:

1. Every artifact carries, verbatim: *"Advisory decision support only — the
   education authority decides."*
2. No artifact may contain directive closure language ("closure order",
   "schools will close", …). The strongest permitted wording is *consider
   temporary closure only as a last resort*. Outputs are screened before
   writing; violating text raises an error instead of being written.
3. The LLM cannot change tiers, rankings or numbers, and its output lives in
   a separate file that never replaces the deterministic script.
4. Missing API key → silent deterministic fallback, never a blocked run.
5. No personal data: the schema has no field for a name, phone number or any
   person-level record — county aggregates only.

## Prototype status & roadmap

Honest gaps we know about:

- **School and enrollment data.** Current per-county enrollment numbers are
  illustrative placeholders. The pilot path is
  [HDX HOTOSM education facilities](https://data.humdata.org/dataset/hotosm_ssd_education_facilities)
  (OpenStreetMap-derived, refreshed monthly) plus
  [SSSAMS school listings](https://data.humdata.org/dataset/south-sudan-schools)
  — the latter dates from 2015, so both carry real staleness and coverage
  limits until reconciled with education-cluster records.
- **County resolution.** One forecast point per county seat; large counties
  have real intra-county variation.
- **Heat index approximation.** Computed from daily max temperature and daily
  *mean* humidity — a slightly conservative (protective) simplification,
  documented in [docs/deployment.md](docs/deployment.md).
- **Language.** English today; **Juba Arabic radio scripts are the top
  roadmap item**, followed by other national languages, with review by native
  speakers.
- **Institutional integration.** Wiring into the Ministry of General
  Education and Instruction and the Education Cluster's decision cycle
  (and their radio-lesson programming) is pilot work, not a code feature.
- Tier thresholds are pilot defaults informed by NWS heat-index categories and
  WHO heat guidance; they require sign-off by health authorities.

## Adapting to another country

Everything country-specific lives in **one file**. Copy
[`config/southsudan.yaml`](config/southsudan.yaml), replace the counties,
school week, thresholds and data sources, and run. No code changes. See
[docs/deployment.md](docs/deployment.md).

## Digital Public Goods alignment

MIT-licensed, SDG-relevant (SDG 4, 13, 3), platform-independent (plain
CLI → markdown/CSV/JSON/text), privacy-preserving by design (aggregate data
only, nothing personal to leak), and do-no-harm by construction. Full mapping
in [docs/DPG-compliance.md](docs/DPG-compliance.md).

Sibling tools in the same open toolkit:
[heatline](https://github.com/tom231826-svg/heatline) (heat-health early
warning, Jamaica), [foreact](https://github.com/tom231826-svg/foreact)
(anticipatory action, Fiji), [waicare](https://github.com/tom231826-svg/waicare)
and [talemaot](https://github.com/tom231826-svg/talemaot) (formerly
GroundTruth).

## Development

```bash
pip install -e ".[dev]"
pytest --cov=heatbell        # 75 tests, >90% coverage, no network required
```

## License & data

Code under the [MIT License](LICENSE). Weather data by
[Open-Meteo.com](https://open-meteo.com) (CC-BY 4.0). Heat index per the
[US NWS heat index equation](https://www.weather.gov/safety/heat-index).
Heat-health guidance grounded in
[WHO](https://www.who.int/news-room/fact-sheets/detail/climate-change-heat-and-health)
public materials. Problem framing draws on
[World Weather Attribution's February 2025 South Sudan study](https://www.worldweatherattribution.org/women-and-girls-continue-to-bear-disproportionate-impacts-of-heatwaves-in-south-sudan-that-have-become-a-constant-threat/)
and reporting on the [2024](https://www.washingtonpost.com/world/2024/03/17/south-sudan-schools-closed-heat-wave/32e4a36e-e43e-11ee-9eba-1558f848ec25_story.html)
and 2025 nationwide school closures. The bundled forecast sample is an
illustrative synthetic fixture for demonstration only.

## Acknowledgements

Built as an entry to the **UNFCCC AI for Climate Action Award (AICA) 2026**.
