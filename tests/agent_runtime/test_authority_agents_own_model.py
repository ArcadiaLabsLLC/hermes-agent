"""The model and the thinking level a person makes one agent's own, by ``runtime.persona.instance.set_model``: what its
chats ask the provider for, above its profile's (owner 2026-12-20) and below a pick made in the chat."""

from __future__ import annotations

import os
from pathlib import Path
import uuid

import pytest

from gateway.config import Platform
from gateway.session_local_recovery import local_adapter_map
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.session_owner import _Model
from tests.agent_runtime.test_authority_chat_verbs import _call
from tests.agent_runtime.test_authority_model_picks import _named, _runs_on
from tests.agent_runtime.test_authority_turn_requester import _mutate, _owner

pytestmark = pytest.mark.timeout(90)  # a real gateway start and a turn per chat


@pytest.fixture
def agents(persona_turns, monkeypatch):  # noqa: F811
    """Two copies of one agent: ``(own, other, new, ask, make_default)``; ``new`` makes a chat with one of them, ``ask``
    runs a turn and answers what it asked for."""
    from tests.agent_runtime.persona_instance_mint import mint_instance, mint_placed_instance

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])
    own, other = mint_instance("neko").id, mint_placed_instance("neko").id

    def new(seat):
        async def make():
            rpc, _ = await authority.client()
            chat = (await rpc("session.create", request_id=uuid.uuid4().hex, cwd=str(authority.home), source="gui",
                              follow_profile_config=True))["session_id"]
            await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=chat, persona_instance_id=seat, client_scope=None)
            return chat

        return authority.run(make())

    def ask(chat):
        turn = authority.turn("hello", session_id=chat)
        assert turn.outcome == "completed", turn.events
        return model.requests[-1]["model"], model.requests[-1].get("reasoning_effort")

    def make_default(seat, **choice):
        reply = _call("runtime.persona.instance.set_model", persona_instance_id=seat, **choice)
        assert reply["result"]["ok"], reply

    return own, other, new, ask, make_default


def _next(authority, chat):
    """What Eternia shows for the chat's next turn."""
    from agent_runtime.chat_settings import next_turn_model_selection
    from agent_runtime.runtime_config import load_agent_runtime_config
    from gateway.session_persistence import authority_persistence

    shown = next_turn_model_selection(session_db=authority_persistence(authority.held["authority"]), session_id=chat,
                                      persona=None, config=load_agent_runtime_config(), instance=None)
    return shown["effective_model"], shown["effective_reasoning_effort"]


def test_an_agents_own_model_is_what_its_chats_ask_for(persona_turns, agents):  # noqa: F811
    authority, _model, _persona = persona_turns
    own, other, new, ask, make_default = agents
    config = authority.home / "config.yaml"  # with no key in it, two chats' stored policies are equal
    config.write_text(config.read_text(encoding="utf-8").replace("  api_key: k\n", ""), encoding="utf-8")
    before = new(own)
    assert ask(before) == ("test-model", "high")

    make_default(own, model="its-own", provider="custom", reasoning_effort="low")
    assert ask(before) == ("its-own", "low")  # one that follows its agent
    assert _next(authority, new(own)) == ("its-own", "low")
    assert ask(new(other)) == ("test-model", "high")

    make_default(own, use_default=True)
    assert _next(authority, before) == ("test-model", "high")


def test_a_pick_in_a_chat_stands_above_the_agents_own_model(persona_turns, agents):  # noqa: F811
    authority, _model, _persona = persona_turns
    own, _other, new, ask, make_default = agents
    chat = new(own)
    authority.run(_mutate(authority, chat, "model", model="picked", provider="custom"))
    authority.run(_mutate(authority, chat, "reasoning", effort="minimal"))
    make_default(own, model="its-own", provider="custom", reasoning_effort="low")
    assert ask(chat) == ("picked", "minimal") == _next(authority, chat)
    authority.run(_mutate(authority, chat, "model", model="reset"))
    assert ask(chat) == ("its-own", "minimal")


def test_an_agents_own_provider_is_asked_with_its_own_key(persona_turns, agents):  # noqa: F811
    """The profile's address and key stay with the profile's provider; the agent's is its install's entry."""
    authority, _model, _persona = persona_turns
    own, other, new, _ask, make_default = agents
    named = _Model()
    (Path(os.environ["HERMES_HOME"]) / "config.yaml").write_text(_named(named), encoding="utf-8")
    authority.identity = _owner()
    chat, beside = new(own), new(other)

    make_default(own, model="named-model", provider="custom:named")
    assert _runs_on(named)(authority, chat) == ("named-model", "Bearer named-key")
    named.close()

    make_default(own, model="routed-model", provider="openrouter")  # upstream asks a block's own address with its key
    policies = local_adapter_map(authority.held["authority"])[Platform.LOCAL].policies

    def runs_on(chat=chat):
        return policies[chat].effective(authority.held["authority"])[0]["model"]

    assert (runs_on(beside)["provider"], runs_on(beside)["default"]) == ("custom", "test-model")
    block = runs_on()
    assert (block["provider"], block["default"]) == ("openrouter", "routed-model")
    assert not {"base_url", "api_key"} & set(block)
    make_default(own, model="lost", provider="custom")  # an endpoint without its name is none, never another's
    (authority.home / "config.yaml").write_text("model: {default: theirs, provider: openrouter}\n", encoding="utf-8")
    assert runs_on() == {"default": "theirs", "provider": "openrouter"}


def test_a_turn_resolves_its_config_once(monkeypatch):
    """A dozen questions as a turn begins, one answer; another chat's equal policy, and the next turn, have their own."""
    from types import SimpleNamespace

    from agent_runtime.chat_settings import agents_own_model as own
    from gateway.session_policy import _TURN_PROFILE

    asked = []
    monkeypatch.setattr(own, "_resolved", lambda _authority, policy, live: asked.append(policy.chat) or {**live, "chat": policy.chat})
    authority, live = object(), {"model": "the profile's"}

    class _Policy(SimpleNamespace):
        def __eq__(self, _other):
            return True

    mine, beside = _Policy(chat="mine"), _Policy(chat="beside")
    for _turn in range(2):
        token = _TURN_PROFILE.set((mine, live))
        assert [own.chat_profile_config(authority, mine, live)["chat"] for _ in range(6)] == ["mine"] * 6
        assert own.chat_profile_config(authority, beside, live)["chat"] == "beside"
        assert own.chat_profile_config(authority, mine, dict(live))["chat"] == "mine"  # a read that is not the turn's
        _TURN_PROFILE.reset(token)
    assert own.chat_profile_config(authority, mine, live) and asked == ["mine", "beside", "mine"] * 2 + ["mine"]
