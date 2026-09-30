"""Optional, swappable AI layer (Anthropic / OpenAI / none) for narration polish.

HeatBell never *requires* an LLM: with no key configured the deterministic
templates run exactly as before, so a run is never blocked by a missing key or
a provider outage (do-no-harm rule 4). Configure via:

  HEATBELL_LLM_PROVIDER  openai | anthropic | none   (default: OpenAI if keyed)
  HEATBELL_LLM_MODEL     model id override
  OPENAI_API_KEY        enables GPT-6 Luna by default
  ANTHROPIC_API_KEY     used only with an explicit anthropic provider override

Hard boundary (do-no-harm rule 3): the LLM cannot change tiers, rankings or
numbers. It only re-voices the deterministic radio script; its output is
screened for directive closure language and for dropped counties, and it is
written to a SEPARATE file (radio_script_ai.md) that never replaces the
deterministic radio_script.md.
"""

from __future__ import annotations

import os
from typing import List, Optional

from .assess import CountyAssessment, tier_rank
from .brief import ADVISORY_NOTICE, directive_violations

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-6"
DEFAULT_OPENAI_MODEL = "gpt-6-luna"
REQUEST_TIMEOUT_S = 60

_POLISH_SYSTEM = (
    "You polish a school heat-advisory radio script so it flows naturally when read "
    "aloud by a broadcaster. You MUST keep every county name, risk tier word, number, "
    "date and time exactly as given, and you must not add, remove or reorder counties. "
    "Never write language that orders, announces or declares a school closure; a pause "
    "of classes may only be described as an option the education authority might "
    "consider as a last resort. Keep the advisory notice sentence verbatim. "
    "Output only the polished script."
)


class LLMError(RuntimeError):
    """Raised when no provider is usable or a provider call fails."""


def active_provider() -> str:
    """Resolve which backend to use: 'anthropic', 'openai' or 'none'."""
    forced = os.environ.get("HEATBELL_LLM_PROVIDER", "").strip().lower()
    if forced == "none":
        return "none"
    if forced == "anthropic":
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise LLMError("HEATBELL_LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set")
        return "anthropic"
    if forced == "openai":
        if not os.environ.get("OPENAI_API_KEY"):
            raise LLMError("HEATBELL_LLM_PROVIDER=openai but OPENAI_API_KEY is not set")
        return "openai"
    if forced:
        raise LLMError(f"unknown HEATBELL_LLM_PROVIDER {forced!r} (use anthropic, openai or none)")
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    return "none"


def available() -> bool:
    """True if an LLM backend is configured (never raises)."""
    try:
        return active_provider() != "none"
    except LLMError:
        return False


def generate(system: str, user: str, max_tokens: int = 1200) -> str:
    """One-shot generation with the active provider."""
    provider = active_provider()
    if provider == "none":
        raise LLMError("no LLM provider configured (set OPENAI_API_KEY for GPT-6 Luna)")
    if provider == "anthropic":
        return _anthropic(system, user, max_tokens)
    return _openai(system, user, max_tokens)


def polish_radio_script(script: str, ranked: List[CountyAssessment]) -> Optional[str]:
    """Re-voice the deterministic radio script; return None on any problem.

    Fallback ladder (do-no-harm rules 3+4): no provider -> None; provider error
    -> None; polished text that uses directive closure language or drops an
    advisory-tier county -> rejected, None. The caller writes the result to
    radio_script_ai.md only — the deterministic script is always kept.
    """
    if not available():
        return None
    try:
        polished = generate(_POLISH_SYSTEM, script)
    except LLMError:
        return None
    if directive_violations(polished):
        return None  # reject: the AI tried to harden advice into an order
    advisory_counties = [
        item.county.name for item in ranked if tier_rank(item.effective_tier) >= tier_rank("elevated")
    ]
    lowered = polished.lower()
    if any(name.lower() not in lowered for name in advisory_counties):
        return None  # reject: an at-risk county was dropped from the narration
    if ADVISORY_NOTICE not in polished:
        polished = polished.rstrip() + f"\n\n> {ADVISORY_NOTICE}\n"
    return polished


def _anthropic(system: str, user: str, max_tokens: int) -> str:  # pragma: no cover - network
    import requests

    model = os.environ.get("HEATBELL_LLM_MODEL") or DEFAULT_ANTHROPIC_MODEL
    resp = requests.post(
        ANTHROPIC_URL,
        timeout=REQUEST_TIMEOUT_S,
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
    )
    if resp.status_code != 200:
        raise LLMError(f"Anthropic API error {resp.status_code}: {resp.text[:300]}")
    try:
        data = resp.json()
        text = "".join(block["text"] for block in data["content"] if block.get("type") == "text")
    except (ValueError, KeyError, TypeError) as exc:
        raise LLMError(f"unexpected Anthropic response shape: {exc}") from exc
    if not text.strip():
        raise LLMError("Anthropic returned an empty message")
    return text.strip()


def _openai(system: str, user: str, max_tokens: int) -> str:  # pragma: no cover - network
    import requests

    model = os.environ.get("HEATBELL_LLM_MODEL") or DEFAULT_OPENAI_MODEL
    resp = requests.post(
        OPENAI_URL,
        timeout=REQUEST_TIMEOUT_S,
        headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
        json={
            "model": model,
            "max_completion_tokens": max_tokens,
            **({"reasoning_effort": "none"} if model == DEFAULT_OPENAI_MODEL else {}),
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        },
    )
    if resp.status_code != 200:
        raise LLMError(f"OpenAI API error {resp.status_code}: {resp.text[:300]}")
    try:
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise LLMError(f"unexpected OpenAI response shape: {exc}") from exc
    if not text or not text.strip():
        raise LLMError("OpenAI returned an empty message")
    return text.strip()
