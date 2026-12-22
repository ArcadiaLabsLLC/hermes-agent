"""While an agent replies on upstream's session authority, Hermes counts it as working: it is not retired and no
checkpoint is restored under it (row RT-FRONT-DOOR-HERMES-KNOWS-WHICH-AGENTS-ARE-WORKING-ON-THE-NEW-ROUTE).

The turn is a real one on a sessions-only gateway; the guards ask that gateway over its control socket."""

from __future__ import annotations

import threading
import time

import pytest

from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)


pytestmark = pytest.mark.timeout(240)


@pytest.fixture
def two_nekos(persona_turns):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import PersonaInstance

    store = PersonaInstanceStore()
    for name in ("one", "two"):
        store.write(PersonaInstance(id=f"personainst_neko_{name}", persona_id="neko", role="agent", display_name=name,
                                    runtime_root="", workspace_id="ws1"))
    return (*persona_turns[:2], store)


def _name_the_chats_agent(authority, session_id, instance_id):
    import sqlite3

    with sqlite3.connect(authority.home / "state.db", timeout=20) as db:
        db.execute("UPDATE sessions SET model_config=json_object('persona_instance_id', ?) WHERE id=?",
                   (instance_id, session_id))


def test_an_agent_replying_on_the_session_owner_is_guarded_as_working(two_nekos):
    from agent_runtime.agents import PersonaInstanceRetireError
    from agent_runtime.chat_undo import restore_operator_checkpoint
    from agent_runtime.chats import OperatorConversationRefused

    authority, model, store = two_nekos
    restore = {"operation_id": "op" * 10, "selected_paths": ["a.txt"]}

    def replying(instance_id):
        """A turn waiting on the model, in a chat that names ``instance_id`` (None: names no agent)."""
        model.requests.clear()
        model.script = [{"sleep": 4, "text": "late"}]
        name = (lambda sid: _name_the_chats_agent(authority, sid, instance_id)) if instance_id else None
        turn = threading.Thread(target=authority.turn, kwargs={"before": name})
        turn.start()
        while not model.requests:
            time.sleep(0.02)
        return turn

    turn = replying("personainst_neko_one")
    # MUTATION: answer OwnerWork() from store.owner_work and every refusal here goes through.
    with pytest.raises(PersonaInstanceRetireError, match="instance_active"):
        store.retire("personainst_neko_one")
    with pytest.raises(OperatorConversationRefused, match="workspace_busy"):
        restore_operator_checkpoint(restore)
    assert store.retire("personainst_neko_two")["persona_instance_id"] == "personainst_neko_two"  # the other is idle
    turn.join(60)

    turn = replying(None)  # a chat that names no agent holds every instance of its profile's agent
    with pytest.raises(PersonaInstanceRetireError, match="instance_active"):
        store.retire("personainst_neko_one")
    turn.join(60)

    assert store.retire("personainst_neko_one")["persona_instance_id"] == "personainst_neko_one"


def test_an_owner_that_does_not_answer_counts_as_working(two_nekos, monkeypatch):
    from agent_runtime.agents import PersonaInstanceRetireError

    _authority, _model, store = two_nekos
    monkeypatch.setattr("gateway.control_socket.query_gateway_control_checked", lambda *a, **k: (None, True))

    with pytest.raises(PersonaInstanceRetireError, match="instance_active"):
        store.retire("personainst_neko_one")


def test_a_message_sent_while_files_are_restored_waits_or_is_refused(two_nekos, monkeypatch, caplog):
    from agent_runtime.chat_turn.engine.profile_runner import workdir
    from agent_runtime.store import workspace_writer_lock

    authority, model, _store = two_nekos
    turn = threading.Thread(target=authority.turn)
    with workspace_writer_lock():  # as another process's restore holds it
        turn.start()
        time.sleep(3)
        assert model.requests == []  # the agent reads no half-restored file
    turn.join(60)
    assert len(model.requests) == 1  # and then answers

    monkeypatch.setattr(workdir, "WRITER_WAIT_SECONDS", 0.5)
    with workspace_writer_lock():
        assert authority.turn().outcome == "failed"
    assert len(model.requests) == 1 and "Eternia is changing files right now" in caplog.text
