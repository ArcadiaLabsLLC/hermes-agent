"""An agent whose profile memory is off is sent nothing of its saved notes and not the tool that writes them, and one
whose memory is on keeps both (``authority_policy``, over a real session owner)."""

from __future__ import annotations

import dataclasses
import json

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

pytestmark = pytest.mark.timeout(60)  # a real gateway start
ONE_AGENT = True
NOTES = {"MEMORY.md": "The garden gate is green.", "USER.md": "The person plays the cello."}


@pytest.fixture
def agent(persona_turns):  # noqa: F811
    """``send(memory, chat)``: a message with the agent's memory on or off; answers its chat, which notes stood anywhere
    in what the model was asked, and whether it was offered the tool."""
    from agent_runtime.agents import AgentStore

    authority, model, persona = persona_turns
    (authority.home / "memories").mkdir(exist_ok=True)
    for name, note in NOTES.items():
        (authority.home / "memories" / name).write_text(note, encoding="utf-8")

    def send(memory, chat=None):
        AgentStore().save(dataclasses.replace(persona, include_profile_memory=memory))
        model.requests.clear()
        turn = authority.turn("hello", session_id=chat)
        assert turn.outcome == "completed" and model.requests
        asked = json.dumps(model.requests)
        return turn.session_id, {name for name, note in NOTES.items() if note in asked}, "memory" in model.tools(-1)

    return send


def test_an_agent_with_memory_off_gets_no_note_and_no_tool_for_them(agent):
    # MUTATION: leave the toolset on in ``_offer_its_tools`` and both notes stand in the first request.
    chat, notes, tool = agent(False)
    assert (notes, tool) == (set(), False)
    assert agent(False, chat)[1:] == (set(), False)


def test_a_chat_that_had_its_notes_has_none_once_memory_is_off(agent):
    chat, notes, tool = agent(True)
    assert (notes, tool) == (set(NOTES), True)
    # MUTATION: keep the agent in ``_leave_an_agent_built_with_other_tools``, or the stored prompt in
    # ``_leave_out_notes_sent_before``, and this chat still has them.
    assert agent(False, chat)[1:] == (set(), False)
    assert agent(False)[1:] == (set(), False)


def test_memory_switched_on_gives_the_chat_its_tool_back(agent):
    chat, *_off = agent(False)
    # MUTATION: keep the agent in ``_leave_an_agent_built_with_other_tools`` and the tool stays away.
    assert agent(True, chat)[2]
