"""Each model choice names its family and release date from upstream's models.dev cache, never the network
(row ``RT-PKG-THE-MODEL-CATALOGUE-NAMES-EACH-MODELS-FAMILY-AND-RELEASE-ORDER``)."""
from __future__ import annotations

import pytest

from agent_runtime.chat_settings import session_model_facts

REGISTRY = {"anthropic": {"id": "anthropic", "models": {
    "claude-opus-4-6": {"id": "claude-opus-4-6", "name": "Claude Opus 4.6", "family": "claude-opus",
                        "release_date": "2026-02-05"},
    "claude-month": {"id": "claude-month", "family": "", "release_date": "2026-02"},
}}}
INVENTORY = {"providers": [{"slug": "anthropic", "name": "Anthropic",
                            "models": ["claude-opus-4-6", "claude-month", "claude-unknown-9"]}]}


@pytest.fixture
def cached(monkeypatch):
    from agent import models_dev

    calls = []

    def fetch(force_refresh=False, *, allow_network=True):
        calls.append(allow_network)
        return REGISTRY

    monkeypatch.setattr(models_dev, "fetch_models_dev", fetch)
    return calls


def test_each_choice_names_its_family_and_release_date_from_the_cache_only(cached):
    """Killing mutations: drop ``**releases[key]`` -> the keys vanish (red); pass ``allow_network=True`` -> a
    network-allowed read is seen (red); keep a ``YYYY-MM`` date as is -> the partial date leaks (red)."""
    rows = {row["label"]: row for row in session_model_facts("s1", {}, INVENTORY)["models"]}
    assert {k: rows["claude-opus-4-6"][k] for k in ("family", "release_date")} == {
        "family": "claude-opus", "release_date": "2026-02-05"}
    assert {k: rows["claude-month"][k] for k in ("family", "release_date")} == {"family": None, "release_date": None}
    # Unknown to the catalogue: null, nothing guessed from the "claude-" prefix.
    assert {k: rows["claude-unknown-9"][k] for k in ("family", "release_date")} == {"family": None, "release_date": None}
    assert cached and not any(cached)
