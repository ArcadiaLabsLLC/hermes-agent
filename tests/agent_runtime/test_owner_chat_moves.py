"""A chat made, renamed, archived or deleted on the session owner reaches every window's list, as one the serve changed
does, and no agent goes on naming a deleted one. A real sessions-only gateway; the notices are read off the event log."""

from __future__ import annotations

import dataclasses
import uuid

import pytest

from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER, chat  # noqa: F401  (fixture)
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_chat_list_moves_push import _Watcher

pytestmark = pytest.mark.timeout(240)


def test_a_chat_changed_on_the_session_owner_is_told_to_its_accounts_windows(persona_turns, chat, monkeypatch):  # noqa: F811
    """Mutations: do not wrap ``write_mutation`` and nothing but the replies is heard; announce with no account and the
    other one hears it."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import CHAT_MOVED_EVENT
    from agent_runtime.chats.sessions import chat_list_moves
    from agent_runtime.serve import release_all
    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event
    from hermes_time import now

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    store = PersonaInstanceStore()
    mine, stranger = _Watcher("mine", MINE), _Watcher("stranger", OTHER)

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, client_scope=MINE,
                  persona_instance_id=chat["persona_instance_id"])

    async def mutate(operation, payload):
        rpc, _ = await authority.client()
        now = await rpc("session.resume", session_id=sid)
        await rpc("session.mutate", session_id=sid, request_id=uuid.uuid4().hex, operation=operation, payload=payload,
                  expected_revision=now["revision"], expected_generation=now["execution_generation"])

    try:
        model.script = [{"text": "hello"}]
        sid = authority.turn("hi", before=stamp).session_id
        assert mine.wait_for(1, created=True) == [(sid, "created")]
        # MUTATION: look for the chat only where its id says and the list never hears that it works.
        assert mine.wait_for(2) == [(sid, "turn_started"), (sid, "turn_ended")]
        for operation, payload in (("rename", {"title": "Release review"}), ("archive", {"archived": True}),
                                   ("archive", {"archived": False}), ("sidebar", {"pinned": True})):
            authority.run(mutate(operation, payload))
        looked, look = [], chat_list_moves.listed_chat_owner
        monkeypatch.setattr("agent_runtime.chats.listed_chat_owner", lambda root: looked.append(root) or look(root))
        for text in ("again", "and again"):
            assert authority.turn(text, session_id=sid).outcome == "completed"
        assert mine.wait_for(9)[5:] == [(sid, "turn_started"), (sid, "turn_ended")] * 2
        assert looked == [sid]  # among many agents a look takes a third of a second
        EventLog().append(Event(type=CHAT_MOVED_EVENT, task_id=None, run_id=None, persona_id="neko", ts=now(),
                                payload={"session_id": sid}))
        assert authority.turn("once more", session_id=sid).outcome == "completed"
        mine.wait_for(11)
        assert looked == [sid, sid]
        # MUTATION: clear only the agent the chat's id names and the other one goes on naming a chat that is gone.
        named = [chat["persona_instance_id"], "personainst_drifted"]
        store.write(dataclasses.replace(store.get(named[0]), id=named[1]))
        for agent in named:
            store.patch_fields(agent, default_chat_session_id=sid)
        authority.run(mutate("delete", {}))
        assert mine.wait_for(12)[-1] == (sid, "deleted")
        assert mine.moves()[2:5] == [(sid, "renamed"), (sid, "archived"), (sid, "unarchived")]
        assert [store.get(agent).default_chat_session_id for agent in named] == [None, None]
        assert stranger.moves() == stranger.moves(created=True) == []
    finally:
        release_all("mine")
        release_all("stranger")
