"""Command-line interface: `heatbell check | run`.

All options live on the subcommands (``heatbell run --out DIR`` — no
global-flag ordering traps), so the README quickstart can be pasted verbatim.
A plain CLI with file outputs keeps HeatBell usable over low bandwidth and
easy to schedule (DPG Standard: platform independence).
"""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from . import llm
from .assess import AssessmentError, rank_counties
from .brief import OutputSafetyError, write_outputs
from .config import ConfigError, load_config
from .forecast import ForecastError, fetch_live, load_fixture
from .scripts_gen import write_scripts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="heatbell",
        description=(
            "AI school-heat advisory and learning continuity for education "
            "authorities. Advisory decision support only — the education "
            "authority decides."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="validate config and the offline sample forecast")
    _add_common_options(check)

    run = sub.add_parser("run", help="generate the advisory pack (brief, CSV, log, radio, SMS)")
    _add_common_options(run)
    run.add_argument("--live", action="store_true",
                     help="fetch live Open-Meteo forecasts instead of the offline sample")
    run.add_argument("--llm", action="store_true",
                     help="also write an AI-polished radio_script_ai.md "
                          "(needs ANTHROPIC_API_KEY or OPENAI_API_KEY; falls back silently)")
    run.add_argument("--out", default="outputs/heatbell-run", help="output directory")
    return parser


def _add_common_options(sub: argparse.ArgumentParser) -> None:
    sub.add_argument("--config", default="config/southsudan.yaml", help="country config file")
    sub.add_argument("--forecast", default="examples/forecast_sample.json",
                     help="offline forecast fixture (ignored with --live)")


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "check":
            return _cmd_check(args)
        if args.command == "run":
            return _cmd_run(args)
    except (ConfigError, ForecastError, AssessmentError, OutputSafetyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 1


def _cmd_check(args) -> int:
    config = load_config(args.config)
    bundle = load_fixture(args.forecast, config)
    ranked = rank_counties(bundle, config)
    school_days = len(ranked[0].school_days) if ranked else 0
    top = ranked[0]
    print(
        f"OK: {config.country} config valid; {len(config.counties)} counties; "
        f"{len(bundle.counties[0].days)} forecast day(s); {school_days} school day(s) assessed; "
        f"top={top.county.name} ({top.effective_tier})."
    )
    return 0


def _cmd_run(args) -> int:
    config = load_config(args.config)
    bundle = fetch_live(config) if args.live else load_fixture(args.forecast, config)
    ranked = rank_counties(bundle, config)

    paths = write_outputs(ranked, bundle, config, args.out)
    paths.update(write_scripts(ranked, bundle, config, args.out))

    ai_note = ""
    if args.llm:
        polished = llm.polish_radio_script(
            paths["radio_script"].read_text(encoding="utf-8"), ranked
        )
        if polished is not None:
            ai_path = paths["radio_script"].with_name("radio_script_ai.md")
            ai_path.write_text(polished, encoding="utf-8")
            paths["radio_script_ai"] = ai_path
            ai_note = " (+ AI-polished radio script)"
        else:
            ai_note = " (AI polish unavailable; deterministic templates used)"

    top = ranked[0]
    print(
        f"assessed {len(ranked)} counties; top={top.county.name} "
        f"({top.effective_tier}, score {top.score}); "
        f"outputs: {', '.join(str(p) for p in paths.values())}{ai_note}"
    )
    return 0
