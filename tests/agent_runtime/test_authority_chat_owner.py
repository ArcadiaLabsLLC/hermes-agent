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
    from agent_runtime.chats import chat_owner_refusal, readable_profile_chats
    from persistence_assembly import open_persistence_reader

    authority, _model, _persona = persona_turns

    async def made():
        rpc, _ = await authority.client()

        async def chat():
            return (await rpc("session.create", request_id=uuid.uuid4().hex, source="gui"))["session_id"]

        mine, untagged = await chat(), await chat()
        stamp = {"session_id": mine, "persona_instance_id": seat, "client_scope": MINE}
        first = await rpc(STAMP, **stamp)
        assert first == await rpc(STAMP, **stamp)  # a retry answers the same stamp
        assert first == {"session_id": mine, "persona_instance_id": seat, "client_scope": MINE, "persona_id": "neko",
                         "mission_chat_root_id": mine}
        for refused in ({"client_scope": OTHER}, {"client_scope": None}, {"persona_instance_id": "personainst_nobody"}):
            await rpc(STAMP, refused=True, **{**stamp, **refused})
        return mine, untagged

    mine, untagged = authority.run(made())
    authority.turn("hello", session_id=mine)  # the turn's own config writes leave the stamp
    authority.turn("hello", session_id=untagged)

    async def after():
        rpc, _ = await authority.client()
        # a chat already used is nobody's to take
        await rpc(STAMP, refused=True, session_id=untagged, persona_instance_id=seat, client_scope=OTHER)
        return [(await rpc(READABLE, session_ids=[untagged, mine, "gone"], client_scope=who))["session_ids"]
                for who in (MINE, OTHER)]

    assert authority.run(after()) == [[untagged, mine], [untagged]]
    with open_persistence_reader(authority.home) as db:
        assert chat_owner_refusal(mine, MINE, session_db=db) is None
        assert chat_owner_refusal(mine, OTHER, session_db=db)["error_kind"] == "conversation_owner_changed"
    assert readable_profile_chats(authority.home, [mine], client_scope=OTHER) == frozenset()
