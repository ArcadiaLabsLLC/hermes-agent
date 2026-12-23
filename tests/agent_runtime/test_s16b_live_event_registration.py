"""An archived realm and a deleted chat reach the event log, so every screen learns of them.

``EventLog.append`` refuses an unregistered type, and both emitters swallow the refusal: without its
contract the change stays invisible until an unrelated event moves the log on.
"""

from __future__ import annotations

from agent_runtime.store import EventLog, RealmStore
from agent_runtime.vocabulary import Event, validate_event_payload
from hermes_time import now
from tests.agent_runtime.event_rows import newest_events


def test_a_deleted_chats_event_satisfies_its_contract_and_lands():
    # key for key what ``_cmd_persona_chat_delete`` sends
    payload = {
        "session_id": "persona_chat_personainst_dev_live",
        "deleted_session": True,
        "cleared_bindings": ["personainst_dev_live"],
        "requested_by": "cli",
    }
    assert validate_event_payload("persona_chat.deleted", payload) == ()

    EventLog().append(Event(ts=now(), type="persona_chat.deleted", task_id=None, run_id=None, persona_id=None,
                            payload=payload))

    assert [event.type for event in newest_events(1)] == ["persona_chat.deleted"]


def test_an_archived_realms_event_lands():
    store = RealmStore()
    realm = store.create(name="Alpha")

    store.archive(realm.id)

    event = newest_events(1)[0]
    assert event.type == "realm.archived"
    assert event.payload["realm_id"] == realm.id
    assert event.payload["name"] == "Alpha"
    assert store.get(realm.id).archived is True
