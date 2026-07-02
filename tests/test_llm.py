"""Optional AI layer: provider resolution, safe fallback, bounded polish.

All offline — no network, no API keys. The point is that the AI is real but
optional and bounded: it can re-voice the radio script, never rewrite the
risk picture, and its absence never blocks a run.
"""

import pytest

from heatbell import llm
from heatbell.brief import ADVISORY_NOTICE
from heatbell.scripts_gen import render_radio_script

from .conftest import GENERATED_AT


@pytest.fixture()
def script(ranked, bundle, config):
    return render_radio_script(ranked, bundle, config, GENERATED_AT)


def test_provider_defaults_to_none_without_keys():
    assert llm.active_provider() == "none"
    assert llm.available() is False


def test_forced_provider_without_key_raises_but_available_is_safe(monkeypatch):
    monkeypatch.setenv("HEATBELL_LLM_PROVIDER", "anthropic")
    with pytest.raises(llm.LLMError):
        llm.active_provider()
    assert llm.available() is False  # available() must never raise


def test_unknown_provider_rejected(monkeypatch):
    monkeypatch.setenv("HEATBELL_LLM_PROVIDER", "wizard")
    with pytest.raises(llm.LLMError, match="wizard"):
        llm.active_provider()


def test_keys_select_providers(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert llm.active_provider() == "anthropic"
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    assert llm.active_provider() == "openai"
    monkeypatch.setenv("HEATBELL_LLM_PROVIDER", "none")
    assert llm.active_provider() == "none"


def test_generate_without_provider_raises():
    with pytest.raises(llm.LLMError, match="no LLM provider"):
        llm.generate("system", "user")


def test_polish_returns_none_without_provider(script, ranked):
    # Do-no-harm rule 4: missing key -> silent deterministic fallback.
    assert llm.polish_radio_script(script, ranked) is None


def test_polish_returns_none_on_provider_error(script, ranked, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)

    def boom(system, user, max_tokens=1200):
        raise llm.LLMError("provider down")

    monkeypatch.setattr(llm, "generate", boom)
    assert llm.polish_radio_script(script, ranked) is None


def test_polish_accepts_a_faithful_revoicing(script, ranked, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "generate", lambda system, user, max_tokens=1200: "POLISHED\n" + user)

    polished = llm.polish_radio_script(script, ranked)

    assert polished is not None and polished.startswith("POLISHED")
    assert ADVISORY_NOTICE in polished


def test_polish_rejects_directive_closure_language(script, ranked, monkeypatch):
    # Do-no-harm rule 3: the model cannot harden advice into an order.
    monkeypatch.setattr(llm, "available", lambda: True)
    hardened = script.replace("last resort", "last resort") + "\nAll schools must close now."
    monkeypatch.setattr(llm, "generate", lambda system, user, max_tokens=1200: hardened)

    assert llm.polish_radio_script(script, ranked) is None


def test_polish_rejects_output_that_drops_an_at_risk_county(script, ranked, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    without_renk = script.replace("Renk", "")
    monkeypatch.setattr(llm, "generate", lambda system, user, max_tokens=1200: without_renk)

    assert llm.polish_radio_script(script, ranked) is None


def test_polish_appends_advisory_notice_if_model_dropped_it(script, ranked, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    stripped = script.replace(ADVISORY_NOTICE, "Advisory bulletin.")
    monkeypatch.setattr(llm, "generate", lambda system, user, max_tokens=1200: stripped)

    polished = llm.polish_radio_script(script, ranked)

    assert polished is not None
    assert ADVISORY_NOTICE in polished  # guaranteed even if the model drops it
