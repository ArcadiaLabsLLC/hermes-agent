"""An agent's older chat, in the chat head's store, moves into its own profile's and runs on the session authority,
its account and goal with it (``chats.adopt_chat``, ``plugin.eternia-harness.chat_owner.adopt``)."""

from __future__ import annotations

import dataclasses
import os
import threading
from pathlib import Path

import pytest

from agent_runtime import rpc_methods  # noqa: F401 - registers the methods
from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER, _call, _reason
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 - the real-authority fixture


@pytest.fixture
def older(persona_turns, monkeypatch):  # noqa: F811
    """Two older chats of agent ``neko`` in the chat head: :data:`MINE`'s and a retired copy's."""
    from agent_runtime.agents import PersonaInstanceStore
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.fixtures.storage_seed import seed_session

    head = Path(os.environ["HERMES_HOME"])
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    seat = mint_instance("neko")
    seats = [seat, dataclasses.replace(seat, id=f"{seat.id}_copy")]
    PersonaInstanceStore().write(seats[1])
    chats = [f"persona_chat_{seat.id}_0123456789ab" for seat in seats]
    with open_persistence(profile_scope(home=head)) as db:
        for seat, chat in zip(seats, chats):
            seed_session(db, chat, "persona_chat", model_config={
                "client_scope": MINE, "persona_id": "neko", "persona_instance_id": seat.id,
                "mission_chat_root_id": chat})
            db.messages.append(chat, NewMessage(role="user", content="remember the lighthouse"))
            db.messages.append(chat, NewMessage(role="assistant", content="I will"))
    PersonaInstanceStore().retire(seats[1].id, reason="test")
    return head, chats


@pytest.mark.timeout(180)  # a real gateway start and three turns
def test_an_older_chat_moves_whole_while_its_owner_works_and_goes_on_there(persona_turns, older):  # noqa: F811
    from agent_runtime.chats import PersonaChatBusyError, adopt_chat, persona_chat_root_lease
    from gateway.owner_identity import host_owner_subject
    from hermes_cli.profiles import create_profile, get_profile_dir

    authority, model, _persona = persona_turns
    head, (chat, retired) = older
    assert "result" in _call("runtime.chat.goal.set", session_id=chat, goal="ship it", client_scope=MINE)
    create_profile("other", no_alias=True, no_skills=True)
    assert not adopt_chat(get_profile_dir("other"), chat) and not adopt_chat(authority.home, "gone")

    # A turn of the chat holds its lease: nothing moves under it.
    with persona_chat_root_lease(retired):
        with pytest.raises(PersonaChatBusyError), pytest.MonkeyPatch.context() as patch:
            patch.setattr("agent_runtime.chats.sessions.legacy_adoption._WAIT_S", 0.0)
            adopt_chat(authority.home, retired)

    # The profile's owner is in the middle of another chat's turn, and two callers ask at once.
    model.script = [{"text": "slow", "sleep": 4}]
    turn = threading.Thread(target=lambda: answers.append(authority.turn("take your time").outcome))
    answers, moved = [], []
    turn.start()
    callers = [threading.Thread(target=lambda: moved.append(adopt_chat(authority.home, chat))) for _ in range(2)]
    [caller.start() for caller in callers]
    [caller.join(30) for caller in callers]
    assert moved == [True, True] and turn.is_alive()
    turn.join(60)
    assert answers == ["completed"]

    async def adopt():
        rpc, _ = await authority.client()
        return [await rpc("plugin.eternia-harness.chat_owner.adopt") for _ in range(2)]

    # The list's call takes the retired copy's chat too, and nothing twice.
    assert authority.run(adopt()) == [{"adopted": [retired], "waiting": []}, {"adopted": [], "waiting": []}]

    authority.identity = {"provider": "local", "user_id": host_owner_subject()}  # this computer's own Eternia
    model.script = [{"text": "the lighthouse"}]
    assert authority.turn("what was it?", session_id=chat).outcome == "completed"
    assert "remember the lighthouse" in str(model.requests[-1]["messages"])
    assert _call("runtime.chat.goal.status", session_id=chat, client_scope=MINE)["result"]["goal"]["goal"] == "ship it"
    for session_id in (chat, retired):
        assert "result" in _call("runtime.persona.chat.get", session_id=session_id, client_scope=MINE)
        assert _reason(_call("runtime.persona.chat.get", session_id=session_id, client_scope=OTHER)) \
            == "session_not_found"
