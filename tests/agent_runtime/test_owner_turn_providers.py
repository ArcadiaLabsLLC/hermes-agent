"""An agent's chat on the session owner asks the provider saved at the install, at the install's address with the
install's key, whatever entry of the same name its own profile holds. Real turns; two loopback models note who was
asked and with which key."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agent.credential_pool import PooledCredential
from agent_runtime.install_roots import process_home_scope
from hermes_cli.auth import write_credential_pool
from tests.agent_runtime.test_authority_turn_policy import _Model, persona_turns  # noqa: F401  (fixture)

pytestmark = pytest.mark.timeout(240)  # a real gateway start
CHOSEN = "model:\n  provider: custom:shared\n  default: my-model\n  context_length: 128000\n"


def _asked(model):
    """The key each question to *model* came with. Asking a server how large its model's context is, is none."""
    seen, handler = [], model.server.RequestHandlerClass
    answer = handler.do_POST

    def noted(self):
        if self.path.endswith("/chat/completions"):
            seen.append(self.headers.get("Authorization"))
        return answer(self)

    handler.do_POST = noted
    return seen


def _save(home, model, how, secret):
    """The provider ``shared`` in *home*'s config, its key kept *how*."""
    line = {"inline": f"    api_key: {secret}\n", "key_env": "    key_env: SHARED_KEY\n"}.get(how, "")
    config = home / "config.yaml"
    before = config.read_text(encoding="utf-8") if config.exists() else ""
    config.write_text(f"{before}providers:\n  shared:\n    base_url: {model.base_url}\n{line}", encoding="utf-8")
    if how == "key_env":
        (home / ".env").write_text(f"SHARED_KEY={secret}\n", encoding="utf-8")
    elif how == "pool":
        with process_home_scope(home):
            write_credential_pool("custom:shared", [PooledCredential(
                provider="custom:shared", id="k1", label="k1", auth_type="api_key", priority=0, source="manual",
                access_token=secret, base_url=model.base_url).to_dict()])


@pytest.fixture
def two(persona_turns):  # noqa: F811
    """``(authority, install's model, its keys, profile's keys, save)``: agent ``neko`` runs on ``custom:shared``."""
    authority, installs, _persona = persona_turns
    profiles = _Model()
    root = Path(os.environ["HERMES_HOME"])
    (authority.home / "config.yaml").write_text(CHOSEN, encoding="utf-8")

    def save(how, *, install=True, profile=True):
        if install:
            _save(root, installs, how, "installs-key")
        if profile:
            _save(authority.home, profiles, how, "profiles-key")

    yield authority, installs, _asked(installs), _asked(profiles), save
    profiles.server.shutdown()


# MUTATION: let the profile's entry win over the install's of the same name and every case asks the profile's address.
@pytest.mark.parametrize("how, own", [("inline", True), ("key_env", True), ("pool", True), ("inline", "copied")])
def test_the_installs_provider_is_asked_with_the_installs_key(two, how, own):
    """``copied``: the profile holds what copying an agent leaves in the copy's, the entry without its key."""
    from agent_runtime.agents.identity.persona_assignments.independent import _carried_model_config

    authority, model, installs, profiles, save = two
    save(how)
    if own == "copied":
        config, carried = authority.home / "config.yaml", _carried_model_config(authority.home)
        assert "api_key" not in carried["providers"]["shared"]
        config.write_text(json.dumps(carried), encoding="utf-8")
    turn = authority.turn("hello")
    assert (turn.outcome, installs, profiles) == ("completed", ["Bearer installs-key"] * len(installs), [])
    assert installs and model.requests[0]["model"] == "my-model"


def test_a_model_picked_in_a_chat_is_the_installs_too(two):
    authority, model, installs, profiles, save = two
    save("inline")
    chat = authority.turn("hello").session_id

    async def pick():
        rpc, _ = await authority.client()
        held = await rpc("session.resume", session_id=chat)
        return await rpc("session.mutate", session_id=chat, request_id="pick", operation="model",
                         expected_revision=held["revision"], expected_generation=held["execution_generation"],
                         payload={"model": "picked", "provider": "custom:shared"})

    authority.run(pick())
    assert authority.turn("on the picked one", session_id=chat).outcome == "completed"
    assert model.requests[-1]["model"] == "picked" and set(installs) == {"Bearer installs-key"} and profiles == []


def test_a_provider_only_the_agents_profile_holds_is_not_one(two):
    authority, _model, installs, profiles, save = two
    save("inline", install=False)
    assert authority.turn("hello").outcome == "failed"
    assert installs == profiles == []
