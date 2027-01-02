"""``plugin.eternia-harness.chat_owner.move`` on a real session owner: a saved chat becomes the current one of a copy of its
own agent, for its own account alone, and never under a running reply."""

import asyncio
import contextvars
import dataclasses
import json
import os
import threading
import uuid
from pathlib import Path

import pytest

from agent_runtime import rpc_methods  # noqa: F401 - registers the methods
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_adopt_chat import _old_chat
from tests.agent_runtime.test_authority_chat_owner import seat  # noqa: F401 - fixture
from tests.agent_runtime.test_authority_client import _answered, _wait, start_owner  # noqa: F401 - fixture
from tests.agent_runtime.test_chat_list_moves_push import _Watcher
from tests.agent_runtime.test_device_chat_link import _Link
from tests.waiting import wait_until

PLUGIN = "plugin.eternia-harness.chat_owner."
MOVE, STAMP = PLUGIN + "move", PLUGIN + "stamp"
MINE, OTHER = "d" * 64, "e" * 64


def _copies(seat, *names):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    for name in names:
        store.write(dataclasses.replace(store.get(seat), id=f"{seat}_{name}", default_chat_session_id=None))
    return store, *(f"{seat}_{name}" for name in names)


@pytest.fixture
def heard():
    from agent_runtime.serve import release_all

    yield _Watcher("mine", MINE), _Watcher("stranger", OTHER)
    release_all("mine")
    release_all("stranger")


@pytest.mark.timeout(150)  # a real gateway start and a turn
def test_a_chat_moves_for_its_own_account_alone(persona_turns, seat, heard, monkeypatch):  # noqa: F811
    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona
    from hermes_cli.profiles import create_profile
    from persistence_assembly import open_persistence, open_persistence_reader, profile_scope

    authority, _model, _persona = persona_turns
    mine, stranger = heard
    store, second, gone, theirs = _copies(seat, "second", "gone", "theirs")
    create_profile("mika", no_alias=True, no_skills=True)
    AgentStore().save(AgentPersona(id="mika", display_name="Mika", role="agent", hermes_profile="mika"))
    store.write(dataclasses.replace(store.get(theirs), persona_id="mika"))

    def held():
        with open_persistence_reader(authority.home) as db:
            config = db.sessions.get(chat).model_config
        return config["persona_instance_id"], config.get("client_scope"), [
            copy.id for copy in store.list_all() if copy.default_chat_session_id == chat]

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc(STAMP, session_id=session_id, persona_instance_id=gone, client_scope=MINE)

    chat = authority.turn("hello", before=stamp).session_id
    store.patch_fields(gone, default_chat_session_id=chat, display_name="Gone")
    store.patch_fields(second, display_name="Second")

    async def ask(times=1, acting=None, refused=False, **params):
        rpc, _ = await authority.client()
        if acting:
            await rpc(PLUGIN + "acting", client_scope=acting)
        answers = [await rpc(MOVE, session_id=chat, refused=refused, **params) for _ in range(times)]
        return [json.dumps(answer) if refused else answer for answer in answers]

    def refused(reason, **params):
        before = held()
        [said] = authority.run(ask(refused=True, **{"persona_instance_id": second, "client_scope": MINE, **params}))
        assert reason in said and held() == before, said

    # MUTATION: drop the account check in ``move_chat_rpc`` and each of these moves the chat.
    refused("conversation_owner_changed", client_scope=OTHER)
    refused("conversation_owner_changed", client_scope=None)  # signed out: an account's chat is not theirs
    refused("conversation_owner_changed", acting=OTHER)  # its connection named another account, whatever the call says
    refused("conversation_owner_changed", acting=OTHER, client_scope=OTHER)
    refused("invalid_client_scope", client_scope="A" * 64)
    refused("persona_instance_not_found", persona_instance_id="personainst_nobody")
    refused("foreign_chat_session", persona_instance_id=theirs)  # another agent's
    store.retire(gone, reason="test")
    refused("persona_instance_not_found", persona_instance_id=gone)

    # The removed copy's chat goes to a live one of the same agent; again, the same answer and nothing more.
    first, again = authority.run(ask(2, persona_instance_id=second, client_scope=MINE, acting=MINE))
    assert first == again == {"session_id": chat, "persona_instance_id": second}
    assert held() == (second, MINE, [second])
    # The next copy takes it, and the one it leaves names it no more.
    [moved] = authority.run(ask(persona_instance_id=seat, client_scope=MINE))
    assert moved["persona_instance_id"] == seat and held() == (seat, MINE, [seat])

    # Its older answers keep the names of who wrote them, the deleted agent's too.
    async def known(**params):
        rpc, _ = await authority.client()
        page, facts = [await rpc("plugin.eternia-harness." + verb, session_id=chat, **more)
                       for verb, more in (("chat_page", {}), ("turn_facts", params))]
        return page["messages"][-1]["timestamp"], facts

    said, facts = authority.run(known())
    # MUTATION: read live agents alone and the deleted one has no name.
    assert [(was["id"], was["name"]) for was in facts["held_before"]] == [(gone, "Gone"), (second, "Second")]
    assert said < facts["held_before"][0]["until"] <= facts["held_before"][1]["until"]
    assert "held_before" not in authority.run(known(submission_ids=["another"]))[1]
    # On the copy that has it already: it becomes that copy's current one again.
    store.patch_fields(seat, default_chat_session_id="another")
    authority.run(ask(persona_instance_id=seat, client_scope=MINE))
    assert held() == (seat, MINE, [seat])
    wait_until(lambda: [move for move in mine.moves() if move[1] == "moved"] == [(chat, "moved")] * 2, what="the lists' word")
    assert stranger.moves() == []

    with open_persistence(profile_scope(home=authority.home)) as db:
        db.sessions.patch_model_config(chat, {"client_scope": "torn"})
    for account in (MINE, OTHER, None):
        refused("conversation_owner_unreadable", client_scope=account)


@pytest.mark.timeout(150)  # a real gateway start and two turns
def test_an_old_chat_is_moved_whole_or_refused(persona_turns, seat, monkeypatch):  # noqa: F811
    """Refused, and as it was, until the owner opened it once, in the chat head's store or its agent's own; then moved,
    and it goes on with all its words."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import open_chat
    from gateway.owner_identity import host_owner_subject

    authority, model, _persona = persona_turns
    authority.identity = {"provider": "local", "user_id": host_owner_subject()}  # nobody else opens an old chat first
    head = Path(os.environ["HERMES_HOME"])
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    store, second, gone = _copies(seat, "second", "gone")
    store.retire(gone, reason="test")
    away, here = _old_chat(head, gone, 1, account=MINE), _old_chat(authority.home, gone, 2, account=MINE)

    async def ask(chat, refused=False):
        rpc, _ = await authority.client()
        return await rpc(MOVE, session_id=chat, persona_instance_id=second, client_scope=MINE, refused=refused)

    async def opened(chat):
        rpc, _ = await authority.client()
        assert (await rpc("session.resume", session_id=chat))["messages"]

    def holder(chat):
        with open_chat(chat) as (record, _db):
            return record.instance_id

    for chat, reason in ((away, "not_found"), (here, "session_read_only")):
        assert authority.run(ask(chat, refused=True))["data"]["reason"] == reason
        assert holder(chat) == gone and PersonaInstanceStore().get(second).default_chat_session_id is None
    for chat in (here, away):
        authority.run(opened(chat))
        assert authority.run(ask(chat)) == {"session_id": chat, "persona_instance_id": second}
    for chat in (here, away):
        assert holder(chat) == second
        assert authority.turn("and now?", session_id=chat).outcome == "completed"
        assert "question 0" in str(model.requests[-1]["messages"]) and holder(chat) == second


@pytest.mark.timeout(150)  # a real gateway start
def test_a_device_moves_its_own_chat_alone(persona_turns, seat, monkeypatch):  # noqa: F811
    from agent_runtime.vocabulary import TIER_READ
    from agent_runtime.workspace_access import Access, AccessCheck

    authority, _model, _persona = persona_turns
    store, second, hidden = _copies(seat, "second", "hidden")
    phone, tablet = _Link(authority, MINE), _Link(authority, OTHER)
    chat = phone.chat(seat)
    looks = _Link(authority, MINE)
    looks.gate._caller = dataclasses.replace(looks.gate._caller, device_tier=TIER_READ)
    monkeypatch.setattr(AccessCheck, "instance", lambda _check, copy: (
        Access.DENIED if getattr(copy, "id", copy) == hidden else Access.ALLOWED))

    # The account is the pairing's, whatever the device says.
    asked = {"session_id": chat, "persona_instance_id": second, "client_scope": MINE}
    assert tablet.ask(MOVE, **asked) == "conversation_owner_changed"
    # MUTATION: give the verb the read tier and a device that may only look takes the chat along.
    assert looks.ask("session.resume", session_id=chat)["session_id"] == chat
    assert isinstance(looks.ask(MOVE, **asked), str)
    assert phone.ask(MOVE, **{**asked, "persona_instance_id": hidden}) == "profile_not_available"
    with monkeypatch.context() as busy:
        busy.setattr(type(store), "turn_in_flight", lambda _store, _copy, **_but: True)
        assert phone.ask(MOVE, **asked) == "persona_instance_busy"
    assert store.get(second).default_chat_session_id is None
    assert phone.ask(MOVE, **{**asked, "client_scope": OTHER}) == {"session_id": chat, "persona_instance_id": second}
    assert store.get(second).default_chat_session_id == chat
    # MUTATION: leave "held_before" out of ``gateway_view._REPLY`` and a phone shows the new name alone.
    assert [was["name"] for was in phone.ask("plugin.eternia-harness.turn_facts", session_id=chat)["held_before"]] == [
        store.get(seat).display_name]


@pytest.mark.timeout(150)  # a real gateway start in a process of its own, and three turns
def test_a_running_reply_keeps_its_chat_and_its_copy(start_owner, persona_turns, seat, monkeypatch):  # noqa: F811
    from agent_runtime.turn_requests import AuthorityClient
    from gateway.owner_identity import host_owner_subject
    from hermes_cli.gateway_client import GatewayRPCError, connect_gateway
    from hermes_constants import set_hermes_home_override

    held, model, _persona = persona_turns
    store, second = _copies(seat, "second")
    start_owner()
    client = AuthorityClient()

    async def move(chat, copy):
        set_hermes_home_override(held.home)
        async with connect_gateway() as viewer:  # as Eternia opening a chat it has not opened yet
            return await viewer.rpc(MOVE, session_id=chat, persona_instance_id=copy, client_scope=MINE)

    def moved(chat, copy):
        try:
            return _answered(lambda: contextvars.copy_context().run(asyncio.run, move(chat, copy)))["persona_instance_id"]
        except GatewayRPCError as refused:
            return json.dumps([str(refused), refused.data])

    def said(chat, text):
        return _answered(lambda: client.submit(held.home, chat, text, subject=host_owner_subject(),
                                               submission_id=uuid.uuid4().hex, turn_author=None))["admission_id"]

    def current():
        return [store.get(copy).default_chat_session_id for copy in (seat, second)]

    first, other, theirs = (_answered(lambda made=made, copy=copy: client.create_chat(
        held.home, copy, title=made, request_id=made, client_scope=MINE)) for made, copy in (
            ("first", seat), ("other", seat), ("theirs", second)))
    for chat in (first, other, theirs):
        _wait(client, held.home, chat, said(chat, "hello"), "terminal")
    assert current() == [other, theirs]

    release = threading.Event()
    model.script = [{"text": "slow", "held": release}, {"text": "slower", "held": release}]
    asked = len(model.requests)
    running = said(first, "take your time")
    wait_until(lambda: len(model.requests) > asked, what="the reply under way", timeout=60)
    # MUTATION: leave the owner out of ``chat_at_rest`` and the chat goes while its reply is written.
    assert "chat_busy" in moved(first, second)
    assert "persona_instance_busy" in moved(theirs, seat)  # another chat of the same agent
    assert "persona_instance_busy" in moved(other, seat)  # its own other one
    assert moved(first, seat) == seat  # the running one itself: a person looks at it
    assert current() == [first, theirs]
    also = said(other, "and this")  # as another agent's request, in a chat of its own
    wait_until(lambda: len(model.requests) > asked + 1, what="the second reply under way", timeout=60)
    # MUTATION: ask for the copy alone and a chat that runs beside another cannot be looked at.
    assert [moved(chat, seat) for chat in (other, first, other)] == [seat] * 3
    assert "persona_instance_busy" in moved(theirs, seat) and current() == [other, theirs]
    release.set()
    for chat, reply in ((first, running), (other, also)):
        assert _wait(client, held.home, chat, reply, "terminal")["outcome"] == "completed"
    assert moved(first, second) == second and current() == [other, first]
    assert moved(other, seat) == seat and current() == [other, first]
