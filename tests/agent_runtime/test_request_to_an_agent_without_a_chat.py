"""An agent asks one that never chatted, on the session owner."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest

from tests.agent_runtime.test_agent_messages_on_the_session_owner import (  # noqa: F401
    ASK, REPLY, _send, _serve, persona_turns, shared_owner, start_owner, two)

pytestmark = pytest.mark.timeout(240)


def test_an_agent_without_a_chat_goes_on_in_its_first_one(start_owner, two):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore

    start_owner()
    script, chat, tell, homes = two
    script.on(ASK, text=REPLY)
    script.on("You dispatched", text="done")
    script.on("ask Mika here", **_send(new_session=False))
    script.on("ask Mika anew", **_send())
    asker, chats = chat("neko", "a" * 64), []
    for turn, words in enumerate(("ask Mika here", "ask Mika here", "ask Mika anew"), 1):
        tell("neko", asker, words, f"typed-{turn}")
        _serve(lambda: len(script.heard(REPLY)) == turn, script)
        with closing(sqlite3.connect(homes["mika"] / "state.db")) as db:
            chats.append([row[0] for row in db.execute("SELECT id FROM sessions ORDER BY started_at")])

    [first] = chats[1]
    assert chats[2][0] == first and len(chats[2]) == 2
    assert PersonaInstanceStore().get("personainst_mika_1").default_chat_session_id == first
