"""A model picked in a chat on the session owner: one saved on this computer, the agent's own endpoint, and the agent's
default again. Real turns, as ``test_authority_turn_policy``; each pick holds over an owner's restart.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agent.credential_pool import PooledCredential
from agent_runtime.install_roots import process_home_scope
from agent_runtime.local_llm import model_alias
from hermes_cli.auth import write_credential_pool
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_local_model import local  # noqa: F401
from tests.agent_runtime.session_owner import _Authority, _install, _Model, _signed_in
from tests.agent_runtime.test_authority_turn_requester import _mutate, _owner, _resumed
from tests.agent_runtime.test_local_llama_adapter import fixed_admission  # noqa: F401

pytestmark = pytest.mark.timeout(180)  # two real gateway starts


@pytest.fixture
def restarted():
    """A second life of an owner: ``restarted(authority)``."""
    from gateway import status

    lives = []

    def restart(authority):
        authority.close()
        status.remove_pid_file()  # what the end of its process does
        status.release_gateway_runtime_lock()
        lives.append(_Authority(authority.home))
        lives[-1].identity = _owner()
        return lives[-1]

    yield restart
    for life in lives:
        life.close()


def _named(model):
    return f"providers:\n  named:\n    base_url: {model.base_url}\n    api_key: named-key\n"


def _runs_on(model):
    """``run(authority, chat)``: the model's name and the key the chat's next turn sent."""
    keys, answer = [], model.server.RequestHandlerClass.do_POST

    def do_POST(request):
        keys.append(request.headers["Authorization"])
        answer(request)

    model.server.RequestHandlerClass.do_POST = do_POST

    def run(authority, chat):
        asked = len(model.requests)
        turn = authority.turn("go on", session_id=chat)
        assert turn.outcome == "completed", turn.events
        assert len(model.requests) == asked + 1
        return model.requests[-1]["model"], keys[-1]

    return run


@pytest.mark.parametrize("named", [str, model_alias])
def test_a_saved_local_model_can_be_picked(local, restarted, monkeypatch, named):  # noqa: F811
    """With its server down too: the turn says to load it, and runs on it once it is loaded."""
    from hermes_cli.local_runtime import endpoint

    authority, model, manager, model_id, _runs = local
    manager.config_store.write(manager.config)  # as saving it does: the owner reads the file, the serve its own copy
    (authority.home / "config.yaml").write_text(_signed_in(model), encoding="utf-8")
    authority.identity = _owner()
    chat = authority.turn("hello").session_id
    resident, manager.engine.resident = manager.engine.resident, set()
    with monkeypatch.context() as down:
        down.setattr(endpoint, "_state_endpoint", lambda: None)
        authority.run(_mutate(authority, chat, "model", model=named(model_id), provider="llamacpp"))
        refused = authority.turn("go on", session_id=chat)
        assert refused.outcome == "failed" and "Load the selected local model" in str(refused.events)
        authority = restarted(authority)
    manager.engine.resident = resident
    info = authority.run(_resumed(authority, chat))["info"]
    assert (info["model"], info["provider"]) == (model_id, "llamacpp")
    assert _runs_on(model)(authority, chat)[0] == model_alias(model_id)


def _signed_in_to_one_of_three(install):
    """A key for one provider, an expired sign-in to another; to every other nobody ever signed in."""
    (install / "auth.json").write_text(json.dumps({"credential_pool": {"anthropic": [{
        "id": "a", "auth_type": "oauth", "source": "manual:hermes_pkce", "label": "who@example.test",
        "last_status": "dead", "access_token": "dead-access", "refresh_token": "dead-refresh",
        "last_error_reason": "invalid_grant"}]}}))
    return "DEEPSEEK_API_KEY=planted-key\n"


def _save_a_key(provider):
    with process_home_scope(Path(os.environ["HERMES_HOME"])):
        write_credential_pool(provider, [PooledCredential(
            provider=provider, id="k1", label="k1", auth_type="api_key", priority=0, source="manual",
            access_token="planted-key").to_dict()])


def _refused_picks_say_why(authority, chat):
    def refused(provider, picked="some-model"):
        with pytest.raises(AssertionError) as answer:
            authority.run(_mutate(authority, chat, "model", model=picked, provider=provider))
        said = answer.value.args[0]["error"]["data"]
        assert "planted-key" not in str(said) and "dead-" not in str(said)
        return said

    for provider in ("openai-codex", "minimax", "openrouter"):  # one is signed in to, the others take a key
        assert refused(provider) == {"reason": "sign_in_required", "field": provider,
                                     "detail": "No sign-in or key is saved for it."}
    assert refused("anthropic")["reason"] == "provider_reauth_required"
    assert refused("no-such-provider")["reason"] == "model_resolution_failed"
    assert refused("deepseek", "no such model")["reason"] == "model_resolution_failed"
    _save_a_key("openrouter")
    assert authority.run(_mutate(authority, chat, "model", model="some-model", provider="openrouter"))["provider"] == "openrouter"


@pytest.mark.parametrize("key", ["api_key: own-key", "key_env: OWN_ENDPOINT_KEY"])
def test_the_agents_own_endpoint_can_be_picked(persona_turns, restarted, key):  # noqa: F811
    """From a chat that runs on another endpoint, beside a named one; its key goes with it and the other one's not. The
    picks refused before it say why and leave the chat as it was."""
    authority, model, _persona = persona_turns
    other, install = _Model(), Path(os.environ["HERMES_HOME"])  # an agent's providers are its install's
    (install / ".env").write_text("OWN_ENDPOINT_KEY=the-installs-key\n" + _signed_in_to_one_of_three(install), encoding="utf-8")
    (authority.home / ".env").write_text("OWN_ENDPOINT_KEY=own-key\n", encoding="utf-8")
    (authority.home / "config.yaml").write_text(_signed_in(model).replace("api_key: k", key), encoding="utf-8")
    (install / "config.yaml").write_text(_named(other), encoding="utf-8")
    authority.identity = _owner()
    chat = authority.turn("hello").session_id
    if key.startswith("key_env"):  # once is enough
        _refused_picks_say_why(authority, chat)
    authority.run(_mutate(authority, chat, "model", model="named-model", provider="custom:named"))
    assert _runs_on(other)(authority, chat) == ("named-model", "Bearer named-key")
    authority.run(_mutate(authority, chat, "model", model="own-model", provider="custom:custom"))
    run = _runs_on(model)
    assert run(authority, chat) == ("own-model", "Bearer own-key")
    assert run(restarted(authority), chat) == ("own-model", "Bearer own-key")
    other.close()


def _agent_on_the_installs_model(tmp_path, monkeypatch):
    from hermes_cli.harness_parts.init_commands import init_harness_store
    from hermes_cli.profiles import get_profile_dir

    root, model, other = _install(tmp_path, monkeypatch), _Model(), _Model()
    monkeypatch.setenv("HERMES_HEAD_HOME", str(root))
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")  # an old chat is settled as it opens
    (root / "config.yaml").write_text(_signed_in(model).replace("api_key: k", "api_key: own-key") + _named(other), encoding="utf-8")
    init_harness_store()
    return root / "config.yaml", get_profile_dir("base"), model, other


def test_the_agents_default_is_followed_again(tmp_path, monkeypatch, restarted):
    """For an agent whose profile names no model of its own, and for its chat of the old engine that came with a pick:
    the chat runs what the agent runs, and goes on doing so when that changes."""
    config, home, model, other = _agent_on_the_installs_model(tmp_path, monkeypatch)
    old = _old_chat_with_a_pick(home)
    authority = _Authority(home)
    try:
        authority.identity = _owner()
        run, elsewhere = _runs_on(model), _runs_on(other)
        chat = authority.turn("hello").session_id
        authority.run(_mutate(authority, chat, "model", model="picked", provider="custom:named"))
        for picked in (chat, old):
            assert elsewhere(authority, picked) == ("picked", "Bearer named-key")
        # A pick of the very model the agent runs is a pick too.
        same = authority.turn("hello").session_id
        authority.run(_mutate(authority, same, "model", model="test-model", provider="custom:custom"))
        for picked in (chat, old, same):
            authority.run(_mutate(authority, picked, "model", model="reset"))
            assert run(authority, picked) == ("test-model", "Bearer own-key")
        config.write_text(config.read_text().replace("test-model", "later-model"), encoding="utf-8")
        for picked in (chat, old, same):
            assert run(authority, picked) == ("later-model", "Bearer own-key"), picked
    finally:
        authority.close()
    authority = restarted(authority)
    assert run(authority, old) == ("later-model", "Bearer own-key")
    authority.run(_mutate(authority, old, "model", model="picked again", provider="custom:named"))
    assert elsewhere(authority, old) == ("picked again", "Bearer named-key")


def _old_chat_with_a_pick(home):
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.agent_runtime.test_old_chat_without_its_stamp import _seed

    agent = mint_instance("base")
    chat = f"persona_chat_{agent.id}_{7:012d}"
    _seed(home, agent.id, {chat: {
        "client_scope": "a" * 64, "persona_id": "base", "persona_instance_id": agent.id, "mission_chat_root_id": chat,
        "mission_control_chat_model_override": {"model": "picked", "provider": "custom:named"}}})
    return chat
