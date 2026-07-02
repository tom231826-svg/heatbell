from datetime import datetime
from pathlib import Path

import pytest

from heatbell.assess import rank_counties
from heatbell.config import load_config
from heatbell.forecast import load_fixture

ROOT = Path(__file__).resolve().parents[1]

#: Fixed timestamp so rendered artifacts are reproducible in tests.
GENERATED_AT = datetime(2026, 7, 3, 6, 0)


def path(name: str) -> Path:
    return ROOT / name


@pytest.fixture()
def config():
    return load_config(path("config/southsudan.yaml"))


@pytest.fixture()
def bundle(config):
    return load_fixture(path("examples/forecast_sample.json"), config)


@pytest.fixture()
def ranked(bundle, config):
    return rank_counties(bundle, config)


@pytest.fixture(autouse=True)
def _no_ambient_llm(monkeypatch):
    """Keep tests hermetic: never pick up real API keys from the environment."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("HEATBELL_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("HEATBELL_LLM_MODEL", raising=False)
