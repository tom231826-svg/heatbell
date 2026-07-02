# Deployment Notes

## Minimum setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
heatbell check
heatbell run --out outputs/demo          # offline sample
heatbell run --live --out outputs/live   # live Open-Meteo forecasts
```

No API key, no account, no database. A weekly cron entry (or a GitHub Actions
schedule) running `heatbell run --live` before the school week starts is a
complete minimal deployment.

## Adapting to another country

Everything country-specific is one file. To deploy outside South Sudan:

1. Copy `config/southsudan.yaml` to `config/<country>.yaml`.
2. Replace the counties/districts (name, admin area, coordinates of a
   representative town, enrollment estimate).
3. Set the timezone and, if needed, the school week (e.g. Sunday–Thursday).
4. Review the heat-index tiers with national health authorities — the
   defaults are pilot values, not clinical thresholds.
5. Update `institutions` and `data_sources` for provenance.
6. Run `heatbell check --config config/<country>.yaml`, then
   `heatbell run --live --config config/<country>.yaml`.

No code changes are required. Open-Meteo serves any coordinates worldwide.

## Data limitations to state honestly in any pilot

- **Enrollment figures are illustrative.** The shipped numbers are
  placeholders for ranking-weight demonstration. Replace them with
  education-cluster / EMIS data. The candidate open sources —
  [HDX HOTOSM education facilities](https://data.humdata.org/dataset/hotosm_ssd_education_facilities)
  (monthly OSM-derived refresh) and
  [SSSAMS school listings](https://data.humdata.org/dataset/south-sudan-schools)
  (2015) — are respectively incomplete and dated, and need reconciliation
  before operational use.
- **One forecast point per county.** County seats stand in for whole
  counties; intra-county variation (rivers, elevation) is not modelled.
- **Heat index approximation.** The daily heat index is computed from the
  forecast daily *maximum* temperature and daily *mean* relative humidity.
  Humidity at the hottest hour is usually below the daily mean, so this
  slightly overstates the felt heat — a conservative, protective bias, but a
  bias; hourly computation is a roadmap item.
- **Forecast skill.** Open-Meteo blends global models; South Sudan has sparse
  ground observations, so verification against local station data should be
  part of any pilot.
- **Language.** Advisories are English-only today. Juba Arabic is the first
  roadmap language; scripts must be reviewed by native speakers and the
  education authority before broadcast.

## Operational integration

HeatBell is designed to sit **behind** the education authority and the
Education Cluster:

- The authority (not HeatBell) decides and announces any change to school
  operations; HeatBell's outputs are inputs to that decision, and every
  artifact says so.
- The radio script is a draft for the authority's approved broadcaster;
  `radio_script_ai.md`, when present, is an alternative wording of the same
  facts, never a different risk picture.
- `counties.csv` is formatted for the cluster's existing spreadsheet
  workflows; `decision_log.json` is the audit record to archive with the
  decision.
