"""An agent whose profile memory is off is sent nothing of its saved notes and not the tool that writes them, and one
whose memory is on keeps both (``authority_policy``): as its agent is built, and across a chat's real turns."""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

NOTES = {"MEMORY.md": "The garden gate is green.", "USER.md": "The person plays the cello."}


def _write_notes(home):
    (home / "memories").mkdir(exist_ok=True)
    for name, note in NOTES.items():
        (home / "memories" / name).write_text(note, encoding="utf-8")


def _noted(asked):
    return {name for name, note in NOTES.items() if note in asked}


@pytest.mark.parametrize("off", [True, False])
def test_an_agent_is_built_with_its_notes_or_without(off, monkeypatch):
    """What a turn builds: the system prompt and the tools its first request carries."""
    from hermes_constants import get_hermes_home

    from agent_runtime.turn_run import AgentRunRequest, ProfileAgentRunner
    from agent_runtime.turn_run.authority_policy import _offer_its_tools, _policy_agent
    from agent_runtime.turn_run.operator_turn_policy import OperatorTurn

    home = get_hermes_home()
    _write_notes(home)
    (home / "config.yaml").write_text("memory:\n  memory_enabled: true\n  user_profile_enabled: true\n", encoding="utf-8")
    request = AgentRunRequest(profile=None, user_message="hi", enabled_toolsets=["memory", "file"], skip_memory=off)
    turn, left = OperatorTurn(ProfileAgentRunner(), None, request), []
    kept = SimpleNamespace(_eternia_blocked=None, _eternia_skip_memory=off)
    ctx = SimpleNamespace(user_config={}, enabled_toolsets=None, disabled_toolsets=None, session_key="k")
    runner = SimpleNamespace(_ctx=ctx, _runner=SimpleNamespace(_agent_cache={"k": (kept,)}, _evict_cached_agent=left.append))
    kept._eternia_blocked = frozenset(blocked := _offer_its_tools(turn, runner, False))
    assert left == []
    agent = _policy_agent(turn, blocked, {}, model="m", provider="custom", base_url="http://127.0.0.1:9/v1", api_key="k",
                          quiet_mode=True, enabled_toolsets=ctx.enabled_toolsets, disabled_toolsets=ctx.disabled_toolsets)
    sent = agent._build_system_prompt(None) + json.dumps(agent.tools)
    assert _noted(sent) == (set() if off else set(NOTES))
    assert ("memory" in agent.valid_tool_names) is not off and "read_file" in agent.valid_tool_names

    kept._eternia_skip_memory = not off  # the chat's agent from before the switch
    _offer_its_tools(turn, runner, False)
    assert left == ["k"]


@pytest.mark.timeout(60)  # a real gateway start
def test_a_chat_follows_its_agents_memory(persona_turns):  # noqa: F811
    """The one test over a real session owner, about a second a turn: what a chat was begun with is kept by its store."""
    from agent_runtime.agents import AgentStore

    authority, model, persona = persona_turns
    _write_notes(authority.home)

    def send(memory, chat=None):
        """A message with the agent's memory on or off: its chat, the notes and the tool it was sent, its system prompt."""
        AgentStore().save(dataclasses.replace(persona, include_profile_memory=memory))
        model.requests.clear()
        turn = authority.turn("hello", session_id=chat)
        assert turn.outcome == "completed"
        return turn.session_id, (_noted(json.dumps(model.requests)), "memory" in model.tools(-1)), model.requests[-1]["messages"][0]

    on, off = (set(NOTES), True), (set(), False)
    chat, had, _system = send(True)
    assert had == on
    assert send(False, chat)[1] == off
    _chat, had, system = send(True, chat)
    assert had == on
    assert send(True, chat)[1:] == (on, system)  # made again once, not at each turn

    begun_off, had, system = send(False)
    assert had == off
    assert send(False, begun_off)[1:] == (off, system)
    assert send(True, begun_off)[1] == on
