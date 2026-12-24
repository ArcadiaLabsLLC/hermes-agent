"""A chat on the session owner names the provider, or the saved key, it could not use, and asks no model."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent.credential_pool import PooledCredential
from agent_runtime.install_roots import process_home_scope
from hermes_cli.auth import write_credential_pool
from tests.agent_runtime.engine_packs import engines  # noqa: F401  (fixture)
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

HIDDEN = "sk-ant-api03-made-up-key-0000\0"


@pytest.mark.timeout(90)  # a real gateway start
@pytest.mark.parametrize("provider, key, code, words", [
    ("anthropic", HIDDEN, "api_key_control_character", "Provider 'anthropic' API key contains a hidden character"),
    ("anthropic", None, "provider_unavailable", "'anthropic' has no key or sign-in that works here"),
    ("openrouter", None, "provider_unavailable", "'openrouter' has no key or sign-in that works here"),
    ("fakeco", None, "provider_unavailable", "'fakeco' is not set up on this computer"),
])
def test_a_provider_that_cannot_be_used(persona_turns, provider, key, code, words):  # noqa: F811
    authority, model, _persona = persona_turns
    (authority.home / "config.yaml").write_text(  # an entry of the agent's own is not one: the install's count
        f"model:\n  provider: {provider}\n  default: claude-sonnet-5\n  context_length: 200000\n"
        f"providers:\n  fakeco:\n    base_url: {model.base_url}\n    api_key: made-up-key\n", encoding="utf-8")
    if key:  # saved at the install, as Eternia saves it
        with process_home_scope(Path(os.environ["HERMES_HOME"])):
            write_credential_pool("anthropic", [PooledCredential(
                provider="anthropic", id="k1", label="k1", auth_type="api_key", priority=0, source="manual",
                access_token=key).to_dict()])
    turn = authority.turn("hello")
    [facts] = [event["payload"] for event in turn.events if event.get("type") == "plugin.eternia-harness.turn.facts"]
    assert turn.outcome == "failed" and model.requests == []
    [notice] = facts["notices"]
    assert notice["code"] == code and words in notice["text"]
    said = str(facts["notices"])
    assert not [leak for leak in ("made-up-key", model.base_url, str(authority.home)) if leak in said]


@pytest.mark.timeout(90)  # a real gateway start
def test_a_turn_on_a_damaged_engine_says_so_before_the_model_is_asked(persona_turns, engines, monkeypatch):  # noqa: F811
    from agent_runtime.install_roots import engine_door

    site = engines.install("provider-bedrock", {"boto3/__init__.py": ""})
    (site / "boto3" / "__init__.py").write_text("changed", encoding="utf-8")
    monkeypatch.setenv(engine_door.ENGINE_PACKS_ENV, str(site))
    engine_door.open_door()
    authority, model, _persona = persona_turns
    config = authority.home / "config.yaml"
    working = config.read_text(encoding="utf-8")
    config.write_text("model:\n  provider: bedrock\n  default: claude-sonnet-5\n", encoding="utf-8")
    turn = authority.turn("hello")
    [facts] = [event["payload"] for event in turn.events if event.get("type") == "plugin.eternia-harness.turn.facts"]
    assert turn.outcome == "failed" and model.requests == []
    [notice] = facts["notices"]
    assert (notice["code"], notice["text"]) == (
        "runtime_dependency_damaged",
        "The Amazon Bedrock add-on's files are damaged. Repair it in Settings. Nothing was sent.")
    config.write_text(working, encoding="utf-8")
    assert authority.turn("hello").outcome == "completed"  # a chat that does not need the engine goes on


@pytest.mark.timeout(90)  # a real gateway start
def test_a_used_up_sign_in_says_so_and_never_spends_the_saved_key(persona_turns, monkeypatch):  # noqa: F811
    from agent.credential_pool import load_pool
    from agent.secret_scope import build_profile_secret_scope, reset_secret_scope, set_secret_scope
    from tests.agent_runtime.test_provider_credential_source import GRANT, KEY, _exhaust_the_grant, _grant

    authority, model, _persona = persona_turns
    monkeypatch.setattr("hermes_cli.auth.is_provider_explicitly_configured", lambda _provider: True)
    monkeypatch.setattr("agent.anthropic_credentials.read_hermes_oauth_credentials", _grant)
    monkeypatch.setattr("agent.anthropic_credentials.read_claude_code_credentials", lambda: None)
    chosen = (f"model:\n  provider: anthropic\n  default: claude-sonnet-4-5\n  base_url: {model.base_url}\n"
              "providers:\n  anthropic:\n    credential_source: account\n")
    root = Path(os.environ["HERMES_HOME"])
    for home in (root, authority.home):
        (home / "config.yaml").write_text(chosen, encoding="utf-8")
        (home / ".env").write_text(f"ANTHROPIC_API_KEY={KEY}\n", encoding="utf-8")
    with process_home_scope(root):
        held = set_secret_scope(build_profile_secret_scope(root), profile_home=str(root))
        try:
            _exhaust_the_grant(load_pool("anthropic"))
        finally:
            reset_secret_scope(held)
    turn = authority.turn("hello")
    [facts] = [event["payload"] for event in turn.events if event.get("type") == "plugin.eternia-harness.turn.facts"]
    # MUTATION: leave ``refuse_an_unusable_chosen_credential`` out of the turn and the saved key's owner pays.
    assert turn.outcome == "failed" and model.requests == []
    # MUTATION: call it outside the ``try`` and the chat only says that something went wrong.
    [notice] = facts["notices"]
    assert notice["code"] == "chosen_credential_unusable" and "is not spent unless you switch" in notice["text"], notice
    assert not [leak for leak in (KEY, GRANT, model.base_url, str(authority.home)) if leak in str(facts["notices"])]
