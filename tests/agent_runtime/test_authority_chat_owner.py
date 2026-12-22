"""A chat made on upstream's session authority belongs to one agent and one account from the moment it is made, and
another account is neither shown nor given it (``plugin.eternia-harness.chat_owner.*``, driven over a real authority)."""

from __future__ import annotations

import uuid

import pytest

from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 - the real-authority fixture

STAMP, READABLE = ("plugin.eternia-harness.chat_owner." + verb for verb in ("stamp", "readable"))
MINE, OTHER = "a" * 64, "b" * 64


@pytest.fixture
def seat(persona_turns):  # noqa: F811
    from tests.agent_runtime.persona_instance_mint import mint_instance

    return mint_instance("neko").id


@pytest.mark.timeout(120)  # a real gateway start and two turns
def test_a_new_chat_is_stamped_once_and_only_its_account_may_read_it(persona_turns, seat):  # noqa: F811
    from agent_runtime.chats import chat_owner_refusal, readable_profile_chats, unstamped_chat
    from persistence_assembly import open_persistence_reader

    authority, _model, _persona = persona_turns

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
        for refused in ({"client_scope": OTHER}, {"client_scope": None}, {"persona_instance_id": "personainst_nobody"}):
            await rpc(STAMP, refused=True, **{**stamp, **refused})
        for verb, named in ((STAMP, {"session_id": unstamped, "persona_instance_id": seat}),
                            (READABLE, {"session_ids": [mine]})):
            await rpc(verb, refused=True, **named)  # the account left out is an error, not "signed out"
        return mine, unstamped

    mine, unstamped = authority.run(made())
    authority.turn("hello", session_id=mine)  # the turn's own config writes leave the stamp
    authority.turn("hello", session_id=unstamped)

    async def after():
        rpc, _ = await authority.client()
        # a chat already used is nobody's to take
        await rpc(STAMP, refused=True, session_id=unstamped, persona_instance_id=seat, client_scope=OTHER)
        return [(await rpc(READABLE, session_ids=[unstamped, mine, "gone"], client_scope=who))["session_ids"]
                for who in (MINE, OTHER)]

    assert authority.run(after()) == [[mine], []]
    with open_persistence_reader(authority.home) as db:
        assert chat_owner_refusal(mine, MINE, session_db=db) is None
        assert chat_owner_refusal(mine, OTHER, session_db=db)["error_kind"] == "conversation_owner_changed"
    assert readable_profile_chats(authority.home, [mine], client_scope=OTHER) == frozenset()
    from agent_runtime.install_roots import process_home_scope

    with process_home_scope(authority.home):
        assert (unstamped_chat(mine), unstamped_chat(unstamped)) == (False, True)


@pytest.mark.timeout(180)
@pytest.mark.parametrize("persona_turns", ["compression:\n  in_place: false\n"], indirect=True)
def test_a_continuation_stays_its_accounts(persona_turns, seat):  # noqa: F811
    """A branch, a compressed continuation and a reset write no owner of their own."""
    from agent_runtime.chats import chat_owner_refusal, readable_profile_chats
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
