"""An old chat whose row does not say its root or its agent (only its label and its id did) is still its agent's chat, on
the same lists, once the session owner opened it: opening replaces the label."""

import asyncio
import contextvars
import dataclasses
import json
import os
import sqlite3
from pathlib import Path

import pytest

from agent_runtime import rpc_methods  # noqa: F401 - registers the methods
from tests.agent_runtime.test_authority_chat_owner import seat  # noqa: F401 - fixture
from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER, _call
from tests.agent_runtime.test_authority_client import _answered, start_owner  # noqa: F401 - fixture
from tests.agent_runtime.session_owner import persona_turns  # noqa: F401 - the real-authority fixture

OLD = "agent_runtime_persona_chat"
pytestmark = pytest.mark.timeout(240)  # two real gateway starts


def _seed(home, seat, chats):  # noqa: F811
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.fixtures.storage_seed import seed_session

    with open_persistence(profile_scope(home=home)) as db:
        for chat, config in chats.items():
            parts = [chat, f"{chat}-2"] if "compressed" in config else [chat]
            config = {key: value for key, value in config.items() if key != "compressed"}
            for at, part in enumerate(parts):
                seed_session(db, part, OLD, parent_session_id=parts[at - 1] if at else None, model_config=config)
                db.messages.append(part, NewMessage(role="user", content="remember the lighthouse"))
                if part != parts[-1]:
                    db.sessions.end(part, "compression")


def _listed(scope, **asked):
    from agent_runtime.agents import install_id

    reply = _call("runtime.operator.conversation.list", install_id=install_id(), client_scope=scope, limit=100, **asked)
    return {row["session_id"]: (row["persona_instance_id"], row["openable"]) for row in reply["result"]["conversations"]}


def test_a_chat_that_never_said_its_root_or_its_agent_stays_on_the_lists(start_owner, persona_turns, seat, monkeypatch):  # noqa: F811
    from hermes_cli.gateway_client import GatewayRPCError, connect_gateway
    from hermes_constants import set_hermes_home_override
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import record_chat_move
    from agent_runtime.chat_history import ChatSessionReadRefused, existing_chat_session, read_thread
    from agent_runtime.old_chats import adopt_legacy_chats
    from agent_runtime.install_roots import ensure_install_identity, roots

    held, _model, _persona = persona_turns
    head = Path(os.environ["HERMES_HOME"])
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    ensure_install_identity(roots.store_root())
    for other in ("other", "third"):
        PersonaInstanceStore().write(dataclasses.replace(PersonaInstanceStore().get(seat), id=f"{seat}_{other}"))
    mine, agent = {"client_scope": MINE}, {"persona_id": "neko", "persona_instance_id": seat}
    shapes = {"whole": {**mine, **agent, "mission_chat_root_id": ...}, "no root": {**mine, **agent},
              "no agent": mine, "nothing": {}, "no account": agent, "compressed": {**mine, **agent, "compressed": 1},
              "compressed, no agent": {**mine, "compressed": 1}, "an empty agent": {**mine, "persona_instance_id": ""},
              "moved": {**mine, "persona_id": "neko", "persona_instance_id": f"{seat}_other"},
              "two agents": {**mine, "persona_id": "neko", "persona_instance_id": f"{seat}_third"},
              "a reset": {"_reset_from": ...}, "an orphan": {"_reset_from": "gone"}}
    chats, stores = {}, (head, held.home)  # an old chat lies in the chat head's store or its agent's own
    for place, home in enumerate(stores):
        here, earlier = {}, f"persona_chat_{seat}_{place}{1:011d}"
        for number, (name, config) in enumerate(shapes.items(), 1):
            chat = chats[name, place] = f"persona_chat_{seat}_{place}{number:011d}"
            here[chat] = {key: (earlier if key == "_reset_from" else chat) if value is ... else value for key, value in config.items()}
        _seed(home, seat, here)
        record_chat_move(chats["moved", place], f"{seat}_other")

    opened = {}

    async def open_all():
        set_hermes_home_override(held.home)
        async with connect_gateway() as viewer:
            for name, chat in chats.items():
                try:
                    opened[name] = (await viewer.rpc("session.resume", session_id=chat))["session_id"] == chat
                except GatewayRPCError as refused:
                    opened[name] = str(refused)

    def lists():
        """Each chat as its account, another one, and its agent's own list show it."""
        return [{name: rows.get(chat) for name, chat in chats.items()} for rows in (
            _listed(MINE), _listed(MINE, all_accounts=True), _listed(OTHER, all_accounts=True),
            _listed(MINE, all_accounts=True, persona_instance_id=seat))]

    def read():
        """Whether its account, and another one, read each chat and find its words in it."""
        told = {}
        for scope in (MINE, OTHER):
            for name, chat in chats.items():
                try:
                    with existing_chat_session(session_id=chat, client_scope=scope) as stored:
                        told[name, scope] = (True, bool(read_thread(chat, query="lighthouse", session_db=stored.db)["hits"]))
                except ChatSessionReadRefused:
                    told[name, scope] = (False, False)
        return told

    before, readable = lists(), read()
    assert readable[("whole", 0), MINE] == (True, True) and readable[("whole", 0), OTHER] == (False, False)
    # Settled by the list, and Hermes stopped before anyone opened them.
    adopt_legacy_chats(held.home, only=[chats[name, place] for name in ("nothing", "no root", "an orphan") for place in (0, 1)])
    assert lists() == before
    # A reset had its account from the chat before it alone; its own row says it now.
    before[0].update({("a reset", place): before[1]["a reset", place] for place in (0, 1)})
    refused = {"two agents", "an orphan"}  # nobody can say whose they are: closed, listed as before, and as they were
    for _start in range(2):
        owner = start_owner()
        _answered(lambda: contextvars.copy_context().run(asyncio.run, open_all()))
        # MUTATION: settle a chat without its stamp and it is gone from every list from here on.
        assert lists() == before
        now = read()
        assert not {key: (readable[key], now[key]) for key in now if now[key] != readable[key]}
        owner.kill()
        owner.wait()
        assert {name for (name, _), told in opened.items() if told is not True} == refused
        assert all("agent_unreadable" in opened[name, place] for name in refused for place in (0, 1))
    # Running Work reads the newest part's own row: a turn there is the chat's and its agent's.
    for (name, place), chat in chats.items():
        if name.startswith("compressed"):
            with sqlite3.connect(f"file:{held.home / 'state.db'}?mode=ro", uri=True) as db:
                part = json.loads(db.execute("SELECT model_config FROM sessions WHERE id=?", [f"{chat}-2"]).fetchone()[0])
            assert (part["mission_chat_root_id"], part["persona_instance_id"], part["client_scope"]) == (chat, seat, MINE)
    parts = {row for row in _listed(MINE, all_accounts=True) if row.endswith("-2")}
    assert not parts  # a part is no chat of its own
