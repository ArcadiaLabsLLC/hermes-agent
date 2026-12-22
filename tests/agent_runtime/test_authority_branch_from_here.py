"""A chat branched from one of its messages goes on, on the session owner: the new chat takes a message at once, with
the talk up to there, on the model the first one runs then. Real turns, as ``test_authority_turn_policy``.
"""

from __future__ import annotations

import uuid

import pytest

from tests.agent_runtime.test_authority_chat_verbs import _call, _reason, chat, CONVERSATION, MINE, OTHER  # noqa: F401
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 - the real-authority fixture
from tests.agent_runtime.test_authority_turn_requester import _mutate, _owner

pytestmark = pytest.mark.timeout(240)  # a real gateway start and its turns


async def _opened(authority, session_id):
    rpc, _viewer = await authority.client()
    return await rpc("session.resume", session_id=session_id)


def _branch(authority, chat, session_id, words, boundary):  # noqa: F811
    """"Branch from here" on the message *words* of a chat: the new chat's id."""
    target = {**chat, "session_id": session_id, "client_scope": MINE, "action": "branch", "boundary": boundary}
    said = authority.run(_opened(authority, session_id))["messages"]
    target["client_message_id"] = next(row["message_id"] for row in said if row["content"] == words)
    plan = _call(CONVERSATION + "history.preview", **target)["result"]
    made = _call(CONVERSATION + "history.apply", **target, preview_token=plan["preview_token"], operation_id=uuid.uuid4().hex)
    return made["result"]["result_session_id"]


def test_a_branch_takes_a_message_at_once(persona_turns, chat, monkeypatch):  # noqa: F811
    from agent_runtime.vocabulary import extract_runtime_context_envelope

    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")  # as Eternia starts its owner
    authority, model, _persona = persona_turns
    authority.identity = _owner()

    told = set()

    def say(words, session_id):
        turn = authority.turn(words, session_id=session_id)
        assert (turn.outcome, turn.session_id) == ("completed", session_id), turn.events
        asked = model.requests[-1]
        said = [extract_runtime_context_envelope(row["content"]) for row in asked["messages"] if row["role"] == "user"]
        *before, (_words, note) = said
        held = {earlier["revision"] for _said, earlier in before if earlier["delivery"] == "snapshot"}
        # The note is this turn's own, and says "as before" only of one that this chat holds, never the first chat's.
        # MUTATION: answer "unchanged" for every revision in runtime_context_delivery -> red.
        assert note["context_id"] not in told
        assert note["delivery"] == ("unchanged" if note["revision"] in held else "snapshot"), note
        told.add(note["context_id"])
        return asked["model"], asked.get("reasoning_effort"), [words for words, _note in said]

    first = chat["session_id"]
    authority.run(_mutate(authority, first, "model", model="picked", provider="custom:custom", reasoning="low"))
    for words in ("the lighthouse", "the harbour"):
        say(words, first)
    after = _branch(authority, chat, first, "the lighthouse", "after_reply")
    assert say("carry on", after) == ("picked", "low", ["hello there", "the lighthouse", "carry on"])
    before = _branch(authority, chat, first, "the lighthouse", "before_user_message")
    assert say("another way", before) == ("picked", "low", ["hello there", "another way"])
    assert say("and then", first)[2] == ["hello there", "the lighthouse", "the harbour", "and then"]
    for owned in (first, after, before):
        assert _reason(_call("runtime.persona.chat.get", session_id=owned, client_scope=OTHER)) == "session_not_found"

    # A branch of a branch, whose pick was taken back since: it runs what the agent runs.
    authority.run(_mutate(authority, after, "model", model="reset"))
    authority.run(_mutate(authority, after, "reasoning", effort=None))
    assert say("once more", _branch(authority, chat, after, "carry on", "after_reply")) == (
        "test-model", "high", ["hello there", "the lighthouse", "carry on", "once more"])
