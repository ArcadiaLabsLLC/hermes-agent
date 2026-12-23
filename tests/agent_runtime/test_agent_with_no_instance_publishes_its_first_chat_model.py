"""An agent with no instance yet publishes the model its first chat runs on, as Hermes works it out.

RT-AN-AGENT-WITH-NO-INSTANCE-YET-PUBLISHES-THE-MODEL-ITS-FIRST-CHAT-RUNS-ON (review w1118a.71). The persona row
(``agent_views/template_rows.py::_agent_summary``, the one builder of the snapshot's agents section and the persona state
patch) published only the persona's own ``default_model`` / ``default_provider``, so for an agent with no instance
Eternia guessed the tiers itself and skipped the profile-config tier. The row now carries ``effective_model`` /
``effective_provider`` from ``next_turn_model_selection(instance=None)``, the resolver every turn folds.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

PROFILE_MODEL, PROFILE_PROVIDER = "profile-model-7", "profile-provider"


@pytest.fixture
def two_profiles(tmp_path, monkeypatch):
    """The serve on ``profiles/base`` whose config names no default model; profile ``neko`` names its own.

    The agent's model is its profile's (owner 2026-12-20): the turn's cascade ranks the profile's model above the
    serve config's default."""

    from agent_runtime.agent_readiness import profile_context

    root = tmp_path / ".hermes"
    base, neko = root / "profiles" / "base", root / "profiles" / "neko"
    for path in (root / "agent-runtime", base, neko):
        path.mkdir(parents=True, exist_ok=True)
    (base / "config.yaml").write_text("agent_runtime: {}\n", encoding="utf-8")
    (neko / "config.yaml").write_text(
        f"model:\n  default: {PROFILE_MODEL}\n  provider: {PROFILE_PROVIDER}\n", encoding="utf-8")
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(root / "agent-runtime"))
    monkeypatch.setenv("HERMES_HOME", str(base))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(base))
    monkeypatch.setattr("agent_runtime.install_roots.persona_profile.profile_exists", lambda name: name == "neko")
    monkeypatch.setattr("agent_runtime.install_roots.persona_profile.get_profile_dir", lambda name: {"neko": neko}[name])
    return SimpleNamespace(base=base, neko=neko)


def _persona(**fields):
    from agent_runtime.vocabulary import AgentPersona

    return AgentPersona(**{"id": "neko", "display_name": "Neko", "role": "lead", "hermes_profile": "neko", **fields})


def _resolver_answer(persona) -> dict:
    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.chat_settings import next_turn_model_selection

    return next_turn_model_selection(session_db=None, session_id=None, persona=persona,
                                     config=load_agent_runtime_config(), instance=None)


def test_an_agent_with_no_model_of_its_own_publishes_its_profiles_model(two_profiles):
    """KILLING MUTATION (run 2026-11-21): ``_first_chat_model`` answering the persona's own model else the
    runtime default (Eternia's no-instance guess, the profile tier skipped) -> ``None`` is published where
    the resolver says ``profile-model-7``, red."""

    from agent_runtime.agent_views import _agent_summary

    persona = _persona()
    answer = _resolver_answer(persona)
    assert (answer["effective_model"], answer["effective_provider"]) == (PROFILE_MODEL, PROFILE_PROVIDER)

    row = _agent_summary(persona)

    assert (row["effective_model"], row["effective_provider"]) == (PROFILE_MODEL, PROFILE_PROVIDER)
    # The row's persona-era keys now carry the model the profile holds.
    assert (row["default_model"], row["default_provider"]) == (PROFILE_MODEL, PROFILE_PROVIDER)


def test_the_serves_own_default_does_not_outrank_the_agents_profile_model(two_profiles):
    """One variable changed: the serve's config names a default too; the profile's model still wins, as a turn
    ranks it (the model is held once, by the agent's profile)."""

    from agent_runtime.agent_views import _agent_summary

    (two_profiles.base / "config.yaml").write_text("model:\n  default: serve-default\n  provider: serve-provider\n",
                                                   encoding="utf-8")
    persona = _persona()
    row = _agent_summary(persona)

    assert (row["effective_model"], row["effective_provider"]) == (PROFILE_MODEL, PROFILE_PROVIDER)
    assert row["effective_model"] == _resolver_answer(persona)["effective_model"]
