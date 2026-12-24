"""A chat branched from one of its messages goes on, on the session owner: the new chat takes a message at once, with
the talk up to there, on the model the first one runs then. Real turns, as ``test_authority_turn_policy``.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest

from agent_runtime.chat_undo import turn_changes
from agent_runtime.vocabulary import extract_runtime_context_envelope
from persistence_assembly import open_persistence_reader
from tests._downstream.load_wait import async_wait_for, wait_for
from tests.agent_runtime.test_authority_chat_verbs import _call, _reason, chat, CONVERSATION, MINE, OTHER  # noqa: F401
from tests.agent_runtime.session_owner import persona_turns  # noqa: F401 - the real-authority fixture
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


async def _stop_when(authority, session_id, ready):
    rpc, _viewer = await authority.client()
    await async_wait_for(ready, 30, what="the running turn")
    now = await rpc("session.resume", session_id=session_id)
    await rpc("session.interrupt", session_id=session_id, execution_generation=now["execution_generation"])


def test_a_stopped_reply_is_branched_and_goes_on(persona_turns, chat, monkeypatch, tmp_path):  # noqa: F811
    """A reply stopped in the middle of a tool: its files are read, and the branch that ends in it takes the next message."""
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    authority, model, _persona = persona_turns
    authority.identity = _owner()
    first, began = chat["session_id"], tmp_path / "began"
    model.script = [{"tool": "terminal", "args": {"command": f"touch {began}; sleep 30"}, "text": "half an answer"}]

    async def stops(session_id):
        stops.task = asyncio.ensure_future(_stop_when(authority, session_id, began.exists))

    assert authority.turn("run it", session_id=first, before=stops).outcome == "interrupted", stops.task
    said = authority.run(_opened(authority, first))["messages"]
    turn = next(row["message_id"] for row in said if row["content"] == "run it")
    changed = _call(CONVERSATION + "turn.changes", **{**chat, "client_scope": MINE, "client_message_id": turn})
    assert changed["result"]["files"] == [], changed
    branch = _branch(authority, chat, first, "run it", "after_reply")
    assert authority.turn("and now", session_id=branch).outcome == "completed"
    sent = model.requests[-1]["messages"]
    assert [row["role"] for row in sent if row["role"] == "tool"] == ["tool"]
    assert any("half an answer" in str(row["content"]) for row in sent if row["role"] == "assistant")
    assert authority.run(_opened(authority, branch))["messages"][-1]["content"] == "done"


def test_a_report_is_found_by_the_id_its_turn_ran_under(persona_turns, chat, monkeypatch):  # noqa: F811
    """A helper's report starts a turn: whoever saw it run knows it by its admission, its rows carry the report's id."""
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    authority, model, _persona = persona_turns
    authority.identity = _owner()
    first = chat["session_id"]
    model.script = [{"tool": "delegate_task", "args": {"goal": "look around", "context": "x"}}]
    assert authority.turn("go", session_id=first).outcome == "completed"

    def report():
        with open_persistence_reader(authority.home) as db:
            return [row for row in db.admissions.list(session_id=first, pending_only=False)
                    if row.principal_id.startswith("automation:") and row.status == "terminal"]

    ran = wait_for(report, 60)[0]
    assert ran.admission_id != ran.request_id
    records = []
    monkeypatch.setattr(turn_changes, "read_turn_checkpoint", lambda _chat, turn: records.append(turn))
    target = {**chat, "client_scope": MINE}
    for turn in (ran.admission_id, ran.request_id):
        assert "result" in (reply := _call(CONVERSATION + "turn.changes", **target, client_message_id=turn)), reply
        plan = _call(CONVERSATION + "history.preview", **target, action="branch", boundary="after_reply",
                     client_message_id=turn)
        assert "result" in plan, plan
    assert set(records) == {ran.request_id}, "the file record is kept under the id of the rows"
