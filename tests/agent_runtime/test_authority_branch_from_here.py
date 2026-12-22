"""A chat branched from one of its messages goes on, on the session owner: the new chat takes a message at once, with
the talk up to there, on the model the first one runs then. Real turns, as ``test_authority_turn_policy``.
"""

from __future__ import annotations

import uuid

import pytest

from agent_runtime.vocabulary import extract_runtime_context_envelope
from tests.agent_runtime.test_authority_chat_verbs import _call, _reason, chat, CONVERSATION, MINE, OTHER  # noqa: F401
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 - the real-authority fixture
from tests.agent_runtime.test_authority_turn_requester import _mutate, _owner

pytestmark = pytest.mark.timeout(240)  # a real gateway start and its turns


def _branch(chat, session_id, words, boundary):  # noqa: F811
    """"Branch from here" on the message *words* of a chat: the new chat's id."""
    target = {**chat, "session_id": session_id, "client_scope": MINE, "action": "branch", "boundary": boundary}
    said = _call("runtime.persona.chat.history", session_id=session_id, client_scope=MINE)["result"]["messages"]
    target["client_message_id"] = next(row["client_message_id"] for row in said if row["text"] == words)
    plan = _call(CONVERSATION + "history.preview", **target)["result"]
    made = _call(CONVERSATION + "history.apply", **target, preview_token=plan["preview_token"], operation_id=uuid.uuid4().hex)
    return made["result"]["result_session_id"]


def test_a_branch_takes_a_message_at_once(persona_turns, chat, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")  # as Eternia starts its owner
    authority, model, _persona = persona_turns
    authority.identity = _owner()

    def say(words, session_id):
        turn = authority.turn(words, session_id=session_id)
        assert (turn.outcome, turn.session_id) == ("completed", session_id), turn.events
        asked = model.requests[-1]
        return asked["model"], asked.get("reasoning_effort"), [
            extract_runtime_context_envelope(row["content"])[0] for row in asked["messages"] if row["role"] == "user"]

    first = chat["session_id"]
    authority.run(_mutate(authority, first, "model", model="picked", provider="custom:custom", reasoning="low"))
    for words in ("the lighthouse", "the harbour"):
        say(words, first)
    after = _branch(chat, first, "the lighthouse", "after_reply")
    assert say("carry on", after) == ("picked", "low", ["hello there", "the lighthouse", "carry on"])
    before = _branch(chat, first, "the lighthouse", "before_user_message")
    assert say("another way", before) == ("picked", "low", ["hello there", "another way"])
    assert say("and then", first)[2] == ["hello there", "the lighthouse", "the harbour", "and then"]
    for owned in (first, after, before):
        assert _reason(_call("runtime.persona.chat.get", session_id=owned, client_scope=OTHER)) == "session_not_found"

    # A branch of a branch, whose pick was taken back since: it runs what the agent runs.
    authority.run(_mutate(authority, after, "model", model="reset"))
    authority.run(_mutate(authority, after, "reasoning", effort=None))
    assert say("once more", _branch(chat, after, "carry on", "after_reply")) == (
        "test-model", "high", ["hello there", "the lighthouse", "carry on", "once more"])
