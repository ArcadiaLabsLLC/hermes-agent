"""A chat on the session owner names the provider, or the saved key, it could not use, and asks no model."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent.credential_pool import PooledCredential
from agent_runtime.install_roots import process_home_scope
from hermes_cli.auth import write_credential_pool
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)

HIDDEN = "sk-ant-api03-made-up-key-0000\0"


@pytest.mark.timeout(180)  # a real gateway start
@pytest.mark.parametrize("provider, key, code, words", [
    ("anthropic", HIDDEN, "api_key_control_character", "Provider 'anthropic' API key contains a hidden character"),
    ("anthropic", None, "provider_unavailable", "'anthropic' has no key or sign-in that works here"),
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
