"""A chat made on upstream's session authority belongs to one agent and one account from the moment it is made, and
another account is neither shown nor given it (``plugin.eternia-harness.chat_owner.*``, driven over a real authority)."""

from __future__ import annotations

import dataclasses
import json
import os
import uuid

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)

STAMP, READABLE, ARCHIVED = ("plugin.eternia-harness.chat_owner." + verb for verb in ("stamp", "readable", "archived"))
PAGE = "plugin.eternia-harness.chat_page"
MINE, OTHER = "a" * 64, "b" * 64


@pytest.fixture
def seat(persona_turns):  # noqa: F811
    from tests.agent_runtime.persona_instance_mint import mint_instance

    return mint_instance("neko").id


@pytest.mark.timeout(90)  # a real gateway start and two turns
def test_a_new_chat_is_stamped_once_and_only_its_account_may_read_it(persona_turns, seat):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import chat_in
    from agent_runtime.chat_history import chat_owner_refusal
    from agent_runtime.chat_binding import readable_profile_chats
    from persistence_assembly import open_persistence_reader

    authority, _model, _persona = persona_turns
    store = PersonaInstanceStore()
    retired, second = f"{seat}_copy", f"{seat}_second"
    for copy in (retired, second):
        store.write(dataclasses.replace(store.get(seat), id=copy))
    store.retire(retired, reason="test")

    async def made():
        rpc, _ = await authority.client()

        async def chat():
            return (await rpc("session.create", request_id=uuid.uuid4().hex, source="gui"))["session_id"]

        mine, unstamped = await chat(), await chat()
        stamp = {"session_id": mine, "persona_instance_id": seat, "client_scope": MINE}
        first = await rpc(STAMP, **stamp)
        assert first == await rpc(STAMP, **stamp)  # a retry answers the same stamp
        assert first == {"session_id": mine, "persona_instance_id": seat, "client_scope": MINE, "persona_id": "neko",
                         "mission_chat_root_id": mine}
        # MUTATION: read a malformed account as none given and the operator's chat is stamped.
        for malformed in ("not-a-digest", "A" * 64, 7):
            await rpc(STAMP, refused=True, session_id=unstamped, persona_instance_id=seat, client_scope=malformed)
        for refused in ({"client_scope": OTHER}, {"client_scope": None}, {"persona_instance_id": "personainst_nobody"}):
            await rpc(STAMP, refused=True, **{**stamp, **refused})
        # MUTATION: answer a retired copy in ``agents.profile_agent`` and it is given a new chat.
        await rpc(STAMP, refused=True, session_id=unstamped, persona_instance_id=retired, client_scope=MINE)
        for verb, named in ((STAMP, {"session_id": unstamped, "persona_instance_id": seat}),
                            (READABLE, {"session_ids": [mine]})):
            await rpc(verb, refused=True, **named)  # the account left out is an error, not "signed out"
        # The caller died between the two calls: the same request finds its chat, which takes the stamp then.
        halfway, again = [(await rpc("session.create", request_id="one-request", source="gui"))["session_id"]
                          for _ in range(2)]
        assert halfway == again
        kept = await rpc(STAMP, session_id=again, persona_instance_id=seat, client_scope=MINE)
        # MUTATION: skip ``stamp_chat_owner``'s refusal of a chat that holds a stamp and a second agent takes the first one's chat.
        assert (await rpc("session.create", request_id="one-request", source="gui"))["session_id"] == halfway
        await rpc(STAMP, refused=True, session_id=halfway, persona_instance_id=second, client_scope=MINE)
        assert await rpc(STAMP, session_id=halfway, persona_instance_id=seat, client_scope=MINE) == kept
        with open_persistence_reader(authority.home) as db:
            row = db.sessions.get(halfway).model_config
        assert (row["persona_instance_id"], row["client_scope"]) == (seat, MINE)
        terminal = (await rpc("session.create", request_id=uuid.uuid4().hex, source="cli"))["session_id"]
        return mine, unstamped, terminal

    async def signed_out():
        rpc, _ = await authority.client()
        made = (await rpc("session.create", request_id=uuid.uuid4().hex, source="gui"))["session_id"]
        await rpc(STAMP, session_id=made, persona_instance_id=seat, client_scope=None)
        return made

    mine, unstamped, terminal = authority.run(made())
    unowned = authority.run(signed_out())
    authority.turn("hello", session_id=mine)  # the turn's own config writes leave the stamp
    authority.turn("hello", session_id=unstamped)

    async def after():
        rpc, _ = await authority.client()
        # a chat already used is nobody's to take
        await rpc(STAMP, refused=True, session_id=unstamped, persona_instance_id=seat, client_scope=OTHER)
        return [(await rpc(READABLE, session_ids=[unstamped, terminal, mine, unowned, "gone"], client_scope=who))["session_ids"]
                for who in (MINE, OTHER, None)]

    assert authority.run(after()) == [[mine, unowned], [unowned], [unowned]]
    with open_persistence_reader(authority.home) as db:
        assert chat_owner_refusal(mine, MINE, session_db=db) is None
        assert chat_owner_refusal(mine, OTHER, session_db=db)["error_kind"] == "conversation_owner_changed"
    assert readable_profile_chats(authority.home, [mine], client_scope=OTHER) == frozenset()
    with open_persistence_reader(authority.home) as db:
        assert [chat_in(db, chat).unstamped for chat in (mine, unowned, terminal, unstamped)] == [False, False, False, True]


@pytest.mark.timeout(90)  # a real gateway start and two turns
def test_a_connection_that_names_its_account_changes_no_other_accounts_chat(persona_turns, seat):  # noqa: F811
    """This computer's Eternia, signed in as one account, on a chat of another; one that names none is the operator."""
    authority, _model, _persona = persona_turns
    from tools import registry

    acts = "plugin.eternia-harness.chat_owner.acting"

    async def made():
        rpc, _ = await authority.client()
        chats = [(await rpc("session.create", request_id=uuid.uuid4().hex, source="gui"))["session_id"] for _ in range(3)]
        for chat, account in zip(chats, (MINE, OTHER)):
            await rpc(STAMP, session_id=chat, persona_instance_id=seat, client_scope=account, title=f"Of {account[0]}")
        return chats

    theirs, own, anothers_new = authority.run(made())
    authority.turn("hello", session_id=theirs)

    async def after():
        rpc, _ = await authority.client()

        def change(operation, **payload):
            return "session.mutate", {"operation": operation, "payload": payload, "request_id": uuid.uuid4().hex,
                                      "expected_revision": 0, "expected_generation": 0}

        await rpc(acts, refused=True)  # the account left out is an error, not "signed out"
        for _again in range(2):
            assert await rpc(acts, client_scope=OTHER) == {"client_scope": OTHER}
        for changed in (MINE, None):
            assert (await rpc(acts, refused=True, client_scope=changed))["data"]["reason"] == "account_already_named"
        for verb, params in (
                ("session.resume", {}), ("session.resume", {"omit_messages": True}), (PAGE, {}), ("prompt.submit", {"text": "x", "submission_id": "s1"}),
                change("rename", title="x"), change("archive", archived=True), change("delete"),
                change("rewind", target_message_id=1),
                ("approval.respond", {"prompt_id": "p", "choice": "deny", "execution_generation": 1}),
                ("clarify.respond", {"prompt_id": "p", "answer": "x", "execution_generation": 1})):
            error = await rpc(verb, refused=True, session_id=theirs, **params)
            assert error["data"]["reason"] == "conversation_owner_changed", verb
        # The profile a call names says where its chat is looked for first, never whose it is.
        for profile in ("neko", "default", "nobody"):
            error = await rpc("session.resume", refused=True, session_id=theirs, profile=profile)
            assert error["data"]["reason"] == "conversation_owner_changed", profile
        # A chat is named by its id alone, an account is this connection's, and what Eternia does not send is refused.
        for verb, params, reason in (
                ("session.resume", {"session_id": "gone"}, "not_found"),
                ("session.resume", {"session_id": "gone", "omit_messages": True}, "not_found"),
                (PAGE, {"session_id": "gone"}, "not_found"), (PAGE, {"session_id": own, "order": "x"}, "invalid_params"),
                ("session.resume", {"session_id": theirs[:22]}, "not_found"),
                ("session.resume", {"session_id": anothers_new}, "conversation_owner_changed"),
                ("session.resume", {"title": "Of a"}, "invalid_params"),
                ("session.resume", {"session_id": own, "latest": "cli"}, "invalid_params"),
                ("session.create", {"source": "gui", "title": "Of a"}, "invalid_params"),
                ("session.list", {"title": "Of a"}, "invalid_params"),
                (READABLE, {"session_ids": [theirs], "client_scope": MINE}, "conversation_owner_changed"),
                (ARCHIVED, {"client_scope": None}, "conversation_owner_changed"),
                ("plugin.eternia-harness.chat_owner.adopt", {"session_ids": [theirs]}, "conversation_owner_changed"),
                ("session.prune", {"session_ids": [theirs]}, "method_not_allowed"),
                ("session.active_list", {}, "method_not_allowed"),
                ("plugin.eternia-harness.running.turns", {}, "method_not_allowed")):
            assert (await rpc(verb, refused=True, **params))["data"]["reason"] == reason, (verb, params)
        for scope in ("live", "stored"):
            assert theirs not in str(await rpc("session.list", scope=scope, picker=True)), scope
        assert own in str(await rpc("session.list", scope="live", picker=True))
        assert (await rpc("delegation.status", session_id=own))["active"] == []
        assert (await rpc("session.resume", session_id=own, omit_messages=True))["message_count"] == 0
        assert (await rpc(PAGE, session_id=own))["messages"] == []
        registry.invalidate_check_fn_cache()
        created = await rpc("session.create", request_id=uuid.uuid4().hex, source="gui")
        just_made = created["session_id"]
        # Eternia waits for no terminal banner, and still reads the model from the answer.
        for answered in (created, await rpc("session.resume", session_id=just_made)):
            assert "tools" not in answered["info"] and answered["info"]["model"]
        # Which tools answer is asked meanwhile, for the first turn. MUTATION: do not ask, and none was.
        wait_for(lambda: registry._check_fn_cache)
        await rpc(STAMP, session_id=just_made, persona_instance_id=seat, client_scope=OTHER)
        for account in ({"client_scope": None}, None):
            operator, _ = await authority.client()
            if account is not None:
                await operator(acts, **account)
            opened = await operator("session.resume", session_id=theirs)
            assert ("tools" in opened["info"]) is (account is None)  # a terminal keeps its banner

    authority.run(after())


@pytest.mark.timeout(90)
def test_a_press_is_checked_on_the_open_store_each_time(persona_turns, seat, monkeypatch):  # noqa: F811
    """The open store answers a yes at once; whatever it does not say yes to gets the full check's answer."""
    from agent_runtime.chat_binding import whose_chat
    from agent_runtime.observability import record_work

    authority, _model, _persona = persona_turns
    in_full, full_check = [], whose_chat._in_full
    monkeypatch.setattr(whose_chat, "_in_full", lambda chat, *a, **kw: (in_full.append(chat), full_check(chat, *a, **kw))[1])

    async def pressed():
        operator, _ = await authority.client()
        own, theirs = [(await operator("session.create", request_id=uuid.uuid4().hex, source="gui"))["session_id"]
                       for _ in range(2)]
        for chat, account in ((own, OTHER), (theirs, MINE)):
            await operator(STAMP, session_id=chat, persona_instance_id=seat, client_scope=account)
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.acting", client_scope=OTHER)

        async def reason(verb, chat, **params):
            return (await rpc(verb, refused=True, session_id=chat, execution_generation=1, **params))["data"]["reason"]

        async def refused(chat):
            assert await reason("session.interrupt", chat) == "conversation_owner_changed"
            for choice in ("once", "deny"):
                assert await reason("approval.respond", chat, prompt_id="p", choice=choice) == "conversation_owner_changed"

        record_work("start", "a-press")
        await rpc("session.resume", session_id=own, omit_messages=True)
        # MUTATION: leave the step out and a recording does not say what the question cost.
        assert record_work("stop", "a-press")["names"].count(whose_chat.STEP) == 1
        for _again in range(2):
            await rpc("session.resume", session_id=own, omit_messages=True)
            # MUTATION: answer False from the open store and the full check is asked for the person's own chat.
            assert own not in in_full
            # MUTATION: answer True for any chat it holds and the other account's turn is stopped.
            await refused(theirs)
        assert await reason("session.interrupt", "gone") == "not_found"

        # Its own new chat is open to it until another account takes it.
        new = (await rpc("session.create", request_id=uuid.uuid4().hex, source="gui"))["session_id"]
        await rpc("session.resume", session_id=new, omit_messages=True)
        await operator(STAMP, session_id=new, persona_instance_id=seat, client_scope=MINE)
        # MUTATION: remember the yes and this chat still opens.
        await refused(new)

        # MUTATION: leave the question of the file out and the full check is not asked.
        monkeypatch.setattr("agent_runtime.upstream_doors.sessions.session_store_replaced", lambda _store: True)
        await rpc("session.resume", session_id=own, omit_messages=True)
        assert own in in_full
        await refused(theirs)

    authority.run(pressed())


@pytest.mark.timeout(90)
@pytest.mark.parametrize("persona_turns", ["compression:\n  in_place: false\n"], indirect=True)
def test_a_continuation_stays_its_accounts(persona_turns, seat):  # noqa: F811
    """A branch, a compressed continuation and a reset write no owner of their own."""
    from agent_runtime.chat_history import chat_owner_refusal
    from agent_runtime.chat_binding import readable_profile_chats
    from persistence_assembly import open_persistence_reader

    authority, _model, _persona = persona_turns

    async def made():
        rpc, _ = await authority.client()
        made = (await rpc("session.create", request_id=uuid.uuid4().hex, source="gui"))["session_id"]
        await rpc(STAMP, session_id=made, persona_instance_id=seat, client_scope=MINE)
        return made

    root = authority.run(made())
    for text in range(6):
        authority.turn(f"message {text} " + "word " * 200, session_id=root)

    async def moved(operation):
        rpc, _ = await authority.client()
        opened = await rpc("session.resume", session_id=root)
        done = await rpc("session.mutate", session_id=root, request_id=uuid.uuid4().hex, payload={}, operation=operation,
                         expected_revision=opened["revision"], expected_generation=opened["execution_generation"])
        assert "target_session_id" in done or operation == "branch", str(done)
        return done["branched_session_id"] if operation == "branch" else done["target_session_id"]

    moved_to = []
    for operation in ("branch", "compress", "reset"):
        moved_to.append(authority.run(moved(operation)))
    assert len({root, *moved_to}) == 4  # each made a row of its own
    with open_persistence_reader(authority.home) as db:
        assert not any("client_scope" in (db.sessions.get(chat).model_config or {}) for chat in moved_to)
        for chat in moved_to:
            assert chat_owner_refusal(chat, OTHER, session_db=db)["error_kind"] == "conversation_owner_changed"
    assert readable_profile_chats(authority.home, moved_to, client_scope=MINE) == frozenset(moved_to)
    branch = moved_to[0]

    async def deleted():
        rpc, _ = await authority.client()
        await rpc(STAMP, refused=True, session_id=branch, persona_instance_id=seat, client_scope=OTHER)
        await rpc(STAMP, session_id=branch, persona_instance_id=seat, client_scope=MINE)
        opened = await rpc("session.resume", session_id=root)
        second = (await rpc("session.mutate", session_id=root, request_id=uuid.uuid4().hex, payload={},
                            operation="branch", expected_revision=opened["revision"],
                            expected_generation=opened["execution_generation"]))["branched_session_id"]
        opened = await rpc("session.resume", session_id=root)
        await rpc("session.mutate", session_id=root, request_id=uuid.uuid4().hex, payload={}, operation="delete",
                  expected_revision=opened["revision"], expected_generation=opened["execution_generation"])
        return second

    orphan = authority.run(deleted())  # its origin is gone, and it was never stamped: nobody's, never everybody's
    assert readable_profile_chats(authority.home, [branch, orphan], client_scope=MINE) == frozenset({branch})
    with open_persistence_reader(authority.home) as db:
        assert chat_owner_refusal(orphan, OTHER, session_db=db)["error_kind"] == "conversation_owner_changed"


@pytest.mark.timeout(90)  # a real gateway start and a turn
def test_an_archived_chat_is_listed_to_its_account_and_keeps_its_turn_facts(persona_turns, seat):  # noqa: F811
    authority, _model, _persona = persona_turns

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc(STAMP, session_id=session_id, persona_instance_id=seat, client_scope=MINE)

    session_id = authority.turn("hello", before=stamp).session_id

    async def archive_and_list():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=session_id)

        async def mutate(operation, payload):
            revision = (await rpc("session.resume", session_id=session_id))["revision"]
            await rpc("session.mutate", session_id=session_id, request_id=uuid.uuid4().hex,
                      expected_revision=revision, operation=operation, payload=payload)

        async def listed(**who):
            return [row["session_id"] for row in (await rpc(ARCHIVED, **who))["sessions"]]

        async def facts():
            return (await rpc("plugin.eternia-harness.turn_facts", session_id=session_id))["facts"]

        before = await facts()
        assert before and await listed(client_scope=MINE) == []
        await mutate("archive", {"archived": True})
        assert await facts() == before
        assert await listed(client_scope=MINE) == [session_id]
        assert await listed(client_scope=OTHER) == [] == await listed(client_scope=None)
        await rpc(ARCHIVED, refused=True)  # no account named
        await mutate("archive", {"archived": False})
        assert await listed(client_scope=MINE) == [] and await facts() == before

    authority.run(archive_and_list())


@pytest.mark.timeout(90)
@pytest.mark.parametrize("persona_turns", ["compression:\n  in_place: false\n"], indirect=True)
def test_a_chat_compressed_in_the_middle_of_a_reply_stays_its_accounts(persona_turns, seat):  # noqa: F811
    from agent_runtime.chat_history import chat_owner_refusal
    from agent_runtime.chat_binding import readable_profile_chats
    from persistence_assembly import open_persistence_reader

    authority, model, _persona = persona_turns

    async def made():
        rpc, _ = await authority.client()
        made = (await rpc("session.create", request_id=uuid.uuid4().hex, source="gui"))["session_id"]
        await rpc(STAMP, session_id=made, persona_instance_id=seat, client_scope=MINE)
        return made

    root = authority.run(made())
    for text in range(8):
        assert authority.turn(f"message {text} " + "word " * 4000, session_id=root).outcome == "completed"
    with open_persistence_reader(authority.home) as db:
        assert db.lineage.tip(root) == root
    model.script = [{"tool": "read_file", "args": {"path": str(authority.home / "config.yaml")}, "prompt_tokens": 120000}]
    assert authority.turn("go on", session_id=root).outcome == "completed"  # its tool call leaves the model full
    with open_persistence_reader(authority.home) as db:
        tip = db.lineage.tip(root)
        assert tip != root, "no turn compressed the chat"
        assert chat_owner_refusal(tip, OTHER, session_db=db)["error_kind"] == "conversation_owner_changed"
    assert readable_profile_chats(authority.home, [tip], client_scope=MINE) == frozenset({tip})


@pytest.mark.timeout(90)  # a real gateway start and a turn with a helper
def test_a_helper_is_its_parent_chats_accounts(persona_turns, seat):  # noqa: F811
    """``subagent.list`` / ``.tail`` / ``.steer`` / ``.interrupt`` and a helper's ``session.transcript`` name a helper by
    one of its two ids; the account that may not reach its parent chat reaches it by neither."""
    from agent_runtime.chat_binding import account_reaches_helper
    from persistence.conversation.sessions import NewSession
    from persistence_assembly import open_persistence, profile_scope

    authority, model, _persona = persona_turns
    model.script = [{"tool": "delegate_task", "args": {"goal": "look around", "context": "x"}}]

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc(STAMP, session_id=session_id, persona_instance_id=seat, client_scope=MINE)

    chat = authority.turn("go", before=stamp).session_id
    helpers = wait_for(lambda: _helpers_of(authority.home, chat), 60)
    ((child, subagent_id),) = helpers

    def reached(account):
        return [account_reaches_helper(authority.home, helper, client_scope=account) for helper in (subagent_id, child)]

    assert reached(MINE) == [True, True]
    assert reached(OTHER) == reached(None) == [False, False]
    # A helper's own helper is the root chat's too, by either id.
    with open_persistence(profile_scope(home=authority.home)) as db:
        db.sessions.create(NewSession(session_id="deeper", source="subagent", parent_session_id=child, model_config={
            "_delegate_from": child, "_subagent_id": "sa-1-deeper"}))
    for account, reaches in ((MINE, True), (OTHER, False), (None, False)):
        # MUTATION: have ``_parent_chat`` stop at the first parent's stored row and every account reaches it.
        assert {account_reaches_helper(authority.home, helper, client_scope=account)
                for helper in ("deeper", "sa-1-deeper")} == {reaches}, account
    # A chat is no helper, and an id nobody has names none.
    for other in (chat, "sa-0-00000000", ""):
        assert not account_reaches_helper(authority.home, other, client_scope=MINE)
    with open_persistence(profile_scope(home=authority.home)) as db:
        db.sessions.patch_model_config(chat, dict.fromkeys(("client_scope", "persona_id", "persona_instance_id")))
    assert reached(MINE) == reached(OTHER) == [False, False]  # nobody's chat, nobody's helper


def _helpers_of(home, chat):
    """``(session id, subagent id)`` of each helper session delegated from ``chat``."""
    import sqlite3

    with sqlite3.connect(f"file:{home / 'state.db'}?mode=ro", uri=True) as db:
        rows = db.execute("SELECT id, model_config FROM sessions WHERE source='subagent'").fetchall()
    return [(sid, made["_subagent_id"]) for sid, config in rows
            if (made := json.loads(config or "{}")).get("_delegate_from") == chat]


def test_an_agents_own_chat_opens_without_the_banner():
    """A chat in an agent's own profile goes on over upstream's second connection: it is still Eternia's question."""
    import asyncio
    import types

    from agent_runtime.chat_binding import acting_account

    async def dispatch(connection, request):
        if connection.next is not None:
            return await acting_account._dispatched(dispatch, connection.next, request)
        return acting_account._FOR_ETERNIA.get()

    named, plain = (types.SimpleNamespace(next=types.SimpleNamespace(next=None)) for _ in range(2))
    setattr(named, acting_account._ACCOUNT, MINE)
    asked = [asyncio.run(acting_account._dispatched(dispatch, each, {"method": "session.resume"})) for each in (named, plain)]
    assert asked == ["session.resume", None]
