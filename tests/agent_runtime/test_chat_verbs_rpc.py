"""The chat-family method twins — one implementation each, the argv row on the wire.

``runtime.persona.chat.history``, ``runtime.persona.instance.create``,
``runtime.chat.turn.resolve``, ``runtime.chat.queue_skill`` and
``runtime.persona.chat.delete`` (argv census rows 11-15).
"""

from __future__ import annotations
from agent_runtime.chats import add_instance, bind_chat, create_operator_chat

from agent_runtime.upstream_doors import transcript_rows
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

from tests._downstream.state_db_scope import session_ids

import json
from types import SimpleNamespace

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.serve import LOCAL_CONSOLE_METHODS
from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.chats import queue_skill as queue_skill_verb
from agent_runtime.chat_verbs import turn_resolve as turn_resolve_verb
from agent_runtime.chat_turn import INSTANCE_CREATE_VERB, bind_chat_verb
from agent_runtime.chat_turn import transition_mission_chat_turn
from agent_runtime.chat_turn import mission_chat_turn_record
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.serve import ERR_CONFLICT, ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, ERR_NOT_FOUND
from hermes_cli.harness_parts.mission_chat_door_binding import bind_mission_chat_door
from hermes_cli.harness_parts.persona import (
    chat_coordinator,
    chat_tickets_commands,
    lifecycle_commands,
)
from agent_runtime.chat_verbs import chat_delete
from agent_runtime.chats.sessions import open_chat
from hermes_cli.harness_parts import runtime_commands
from tests.agent_runtime.test_persona_assignments import _TranscriptDB, _assignment_config
from tests.agent_runtime.persona_samples import save_discovered_profile_persona
from agent_runtime.workspaces import ensure_default_scope

METHODS = (
    "runtime.persona.chat.history",
    "runtime.persona.instance.create",
    "runtime.chat.turn.resolve",
    "runtime.chat.queue_skill",
    "runtime.persona.chat.delete",
)


def _rpc(method: str, params, rid: str = "cv"):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})


@pytest.fixture
def chat_db(monkeypatch, isolate_agent_runtime_root, persisted_persona_samples):
    cfg = _assignment_config()
    db = _TranscriptDB()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    for module in (chat_delete, open_chat):
        monkeypatch.setattr(module, "default_persona_session_db", lambda: db)
    monkeypatch.setattr(turn_resolve_verb, "_default_persona_session_db", lambda: db)
    bind_mission_chat_door()
    yield db


# ── registration ─────────────────────────────────────────────────────────────


def test_all_five_are_advertised_at_the_console_tier_and_remote_answerable():
    manifest = serve_rpc.manifest()
    for name in METHODS:
        assert name in manifest["methods"]
        assert manifest["tiers"][name] == TIER_CONSOLE
        assert name not in LOCAL_CONSOLE_METHODS
    assert manifest["contract"] == 1


# ── history ──────────────────────────────────────────────────────────────────


def test_history_method_and_argv_read_one_page_function(monkeypatch, capsys):
    calls: list[dict] = []

    def page(**kwargs):
        calls.append(kwargs)
        return {"ok": True, "session_id": kwargs["session_id"], "messages": [], "count": 0}

    monkeypatch.setattr("agent_runtime.chats.sessions.persona_chat_history.messages.persona_chat_session_messages", page)
    result = _rpc("runtime.persona.chat.history", {"session_id": "s1", "limit": 500, "before": "c1"})["result"]
    args = SimpleNamespace(session_id="s1", limit=500, before="c1", json=True)
    assert runtime_commands._cmd_persona_chat_history(args) == 0
    assert json.loads(capsys.readouterr().out) == json.loads(json.dumps(result))
    assert calls == [{"session_id": "s1", "limit": 40, "before": "c1", "client_scope": None}] * 2
    assert "chat_scope" in result and "resolution" in result


def test_history_refusals_are_typed(monkeypatch):
    bad = _rpc("runtime.persona.chat.history", {"session_id": "s1", "limit": True})
    assert bad["error"]["code"] == ERR_INVALID_PARAMS and bad["error"]["data"]["reason"] == "invalid_request"
    monkeypatch.setattr(
        "agent_runtime.chats.sessions.persona_chat_history.messages.persona_chat_session_messages",
        lambda **kw: {"ok": False, "error_kind": "session_db_unavailable", "error": "no db", "session_id": "s1"},
    )
    failed = _rpc("runtime.persona.chat.history", {"session_id": "s1"})["error"]
    assert failed["code"] == ERR_HANDLER_FAILED
    assert failed["data"]["reason"] == "session_db_unavailable" and failed["message"] == "no db"


# ── queue skill ──────────────────────────────────────────────────────────────


def test_queue_skill_method_and_argv_reach_one_implementation(monkeypatch, capsys):
    seen: list[dict] = []

    def queue(**kwargs):
        seen.append(kwargs)
        return {"ok": True, "skills": list(kwargs["skills"])}

    monkeypatch.setattr(queue_skill_verb, "queue_skills_next_turn", queue)
    params = {"persona_id": "dev", "session_id": "s1", "skills": ["a"], "skill": "b", "persona_instance_id": "pi"}
    assert _rpc("runtime.chat.queue_skill", params)["result"] == {"ok": True, "skills": ["b", "a"]}
    args = SimpleNamespace(persona_id="dev", session_id="s1", skills=["a"], skill=["b"], persona_instance_id="pi",
                           json=True)
    assert chat_coordinator._cmd_mission_chat_queue_skill(args) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "skills": ["b", "a"]}
    assert seen[0] == seen[1]


def test_queue_skill_refuses_unloadable_skills_and_queues_nothing(monkeypatch, isolate_agent_runtime_root):
    from agent_runtime.skills import pending_skills_for_next_turn
    from tools import skills_tool

    monkeypatch.setattr(skills_tool, "find_all_skills", list)
    error = _rpc("runtime.chat.queue_skill",
                 {"persona_id": "dev", "session_id": "s1", "skills": ["missing-skill"]})["error"]
    assert error["code"] == ERR_INVALID_PARAMS
    assert error["data"]["reason"] == "skills_not_loadable"
    assert set(error["data"]["rejected_skills"]) == {"missing-skill"}
    assert pending_skills_for_next_turn(persona_id="dev", session_id="s1") == []
    empty = _rpc("runtime.chat.queue_skill", {"persona_id": "dev", "session_id": "s1", "skills": "x"})["error"]
    assert empty["data"]["reason"] == "invalid_request"


# ── turn resolve ─────────────────────────────────────────────────────────────


def _interrupted_turn(db):
    # A named placed instance: a bind on the agent's bare id is refused
    # (RT-FU-A-CHAT-OPENED-ON-AN-AGENTS-BARE-NAME-NO-LONGER-MAKES-A-HELD-ROW).
    owner = bind_chat(PersonaInstanceStore(), persona_id="dev", persona_instance_id="personainst_dev_agent_1",
                                             session_id="persona_chat_personainst_dev_agent_1")
    foreign = add_instance(PersonaInstanceStore(), persona_id="qa", placement_id="foreign-placement_agent_2")
    db.sessions.create(
        NewSession(
            session_id=owner.default_chat_session_id,
            source="agent_runtime_persona_chat",
            model_config={"source": "agent_runtime_persona_chat", "persona_instance_id": owner.id},
        )
    )
    for state in ("executing", "interrupted"):
        transition_mission_chat_turn(session_id=owner.default_chat_session_id, client_message_id="c1", turn_id="c1", state=state)
    return owner, foreign


def _resolve_params(owner, instance_id):
    return {"session_id": owner.default_chat_session_id, "client_message_id": "c1", "turn_id": "c1", "action": "dismiss",
            "persona_instance_id": instance_id}


def test_turn_resolve_fences_the_owner_then_dismisses(chat_db):
    owner, foreign = _interrupted_turn(chat_db)
    refused = _rpc("runtime.chat.turn.resolve", _resolve_params(owner, foreign.id))["error"]
    assert refused["code"] == ERR_CONFLICT and refused["data"]["reason"] == "foreign_chat_session"
    assert mission_chat_turn_record(session_id=owner.default_chat_session_id, client_message_id="c1").get("resolution") is None
    result = _rpc("runtime.chat.turn.resolve", _resolve_params(owner, owner.id))["result"]
    assert result["journal_state"] == "interrupted" and result["resolution"] == "dismiss"
    record = mission_chat_turn_record(session_id=owner.default_chat_session_id, client_message_id="c1")
    assert record["state"] == "interrupted" and record["resolution_actor"] == owner.id
    assert _rpc("runtime.chat.turn.resolve", _resolve_params(owner, owner.id))["result"]["resolution"] == "dismiss"


def test_turn_resolve_argv_and_method_reach_one_implementation(monkeypatch, capsys):
    seen: list[dict] = []

    def resolve(**kwargs):
        seen.append(kwargs)
        return {"ok": True, "resolution": "dismiss"}

    monkeypatch.setattr(turn_resolve_verb, "resolve_chat_turn", resolve)
    fields = {"session_id": "s", "client_message_id": "c", "turn_id": "t", "action": "dismiss",
              "persona_instance_id": "pi", "reason": "r"}
    assert _rpc("runtime.chat.turn.resolve", fields)["result"] == {"ok": True, "resolution": "dismiss"}
    assert chat_tickets_commands._cmd_mission_chat_turn_resolve(SimpleNamespace(json=True, **fields)) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "resolution": "dismiss"}
    assert seen == [fields, fields]



# ── turn resolve by the sender's own id (no turn_id) ─────────────────────────
# RT-PKG-A-CHAT-TURN-IS-ABANDONED-OR-DISMISSED-BY-THE-ID-ITS-SENDER-MINTED: a sender whose accept never
# arrived knows the chat, the instance and the id it minted, never ``turn_id``. Each turn here carries a
# turn_id unlike its client_message_id, so an answer that merely echoed the caller's id would be caught.
# The journal alone decides state eligibility. See the chat21 claims in tests/mutation_claims.json.


def _turn(db, client: str, states: tuple[str, ...], *, stop: bool = False):
    from agent_runtime.chat_turn import stop_mission_chat_turn

    owner, foreign = _interrupted_turn(db)
    session = owner.default_chat_session_id
    for state in states:
        transition_mission_chat_turn(session_id=session, client_message_id=client, turn_id=f"run-{client}",
                                     state=state)
    if stop:
        stop_mission_chat_turn(session_id=session, client_message_id=client, turn_id=f"run-{client}")
    return owner, foreign, session


def _by_sender(session, owner_id, client, action="dismiss", **extra):
    return {"session_id": session, "client_message_id": client, "action": action,
            "persona_instance_id": owner_id, **extra}


def _state(session, client):
    record = mission_chat_turn_record(session_id=session, client_message_id=client)
    return record and record["state"]


def test_abandon_is_refused_and_touches_nothing(chat_db):
    # RPC revision 22 retired ``abandon``: no state needs an operator to resolve it, and no alias stands in.
    owner, _, session = _turn(chat_db, "c2", ("executing", "interrupted"))
    for action in ("abandon", "ABANDON", None):
        error = _rpc("runtime.chat.turn.resolve", _by_sender(session, owner.id, "c2", action=action))["error"]
        assert error["data"]["reason"] == "invalid_request", action
    record = mission_chat_turn_record(session_id=session, client_message_id="c2")
    assert record["state"] == "interrupted" and record.get("resolution") is None


def test_an_interrupted_turn_is_dismissed_by_the_senders_id_alone(chat_db):
    # A stopped turn, and one a repair settled (the facts differ, the action does not).
    owner, _, session = _turn(chat_db, "c3", ("executing",), stop=True)
    for state in ("executing", "interrupted"):
        transition_mission_chat_turn(session_id=session, client_message_id="c9", turn_id="run-c9", state=state)
    for client in ("c3", "c9"):
        assert _state(session, client) == "interrupted"
        result = _rpc("runtime.chat.turn.resolve", _by_sender(session, owner.id, client))["result"]
        assert result["resolution"] == "dismiss" and result["turn_id"] == f"run-{client}"
        record = mission_chat_turn_record(session_id=session, client_message_id=client)
        assert record["state"] == "interrupted" and record["resolution"] == "dismiss"


def test_a_running_turn_is_not_dismissed(chat_db):
    from agent_runtime.chats import persona_chat_root_lease

    owner, _, session = _turn(chat_db, "c4", ())
    transition_mission_chat_turn(session_id=session, client_message_id="c4", turn_id="run-c4", state="executing",
                                 metadata={"root_chat_session_id": session})
    with persona_chat_root_lease(session):  # as the running turn holds it
        error = _rpc("runtime.chat.turn.resolve", _by_sender(session, owner.id, "c4"))["error"]
        assert error["data"]["reason"] == "chat_busy" and "turn_id" not in error["data"]
        assert _state(session, "c4") == "executing"


def test_an_id_with_no_journal_record_refuses_and_touches_nothing(chat_db):
    from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD, mission_chat_turn_records
    from agent_runtime.chat_turn import read_chat_turn_receipt, reserve_chat_turn

    owner, _ = _interrupted_turn(chat_db)
    session = owner.default_chat_session_id
    # An accept receipt alone (its worker never wrote the journal): status reads it, resolve does not.
    with reserve_chat_turn(turn_request_id="c5", verb=CHAT_MESSAGE_METHOD, session_scope=session) as reservation:
        reservation.mark_accepted({"turn_request_id": "c5"}, request_id="req-c5")
    receipt = read_chat_turn_receipt("c5")
    journal = mission_chat_turn_records(session_id=session)
    for client in ("never-sent", "c5"):
        error = _rpc("runtime.chat.turn.resolve", _by_sender(session, owner.id, client))["error"]
        assert error["data"]["reason"] == "chat_turn_resolution_mismatch", client
    assert mission_chat_turn_records(session_id=session) == journal
    assert _state(session, "never-sent") is None and _state(session, "c5") is None
    assert read_chat_turn_receipt("c5") == receipt


def test_a_given_turn_id_must_still_be_the_turns_own(chat_db):
    owner, _, session = _turn(chat_db, "c6", ("executing", "interrupted"))
    for wrong in ("c6", "run-c1", "", None, "run-c6 ", ".run-c6", ["run-c6"]):
        error = _rpc("runtime.chat.turn.resolve", _by_sender(session, owner.id, "c6", turn_id=wrong))["error"]
        assert error["data"]["reason"] == "chat_turn_resolution_mismatch", wrong
    assert mission_chat_turn_record(session_id=session, client_message_id="c6").get("resolution") is None
    result = _rpc("runtime.chat.turn.resolve", _by_sender(session, owner.id, "c6", turn_id="run-c6"))["result"]
    assert result["turn_id"] == "run-c6" and result["resolution"] == "dismiss"


def test_a_foreign_instance_without_turn_id_is_still_fenced(chat_db):
    owner, foreign, session = _turn(chat_db, "c7", ("executing", "interrupted"))
    error = _rpc("runtime.chat.turn.resolve", _by_sender(session, foreign.id, "c7"))["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "foreign_chat_session"
    assert mission_chat_turn_record(session_id=session, client_message_id="c7").get("resolution") is None


def test_a_busy_chat_refuses_resolution_by_sender_id(chat_db):
    from agent_runtime.chats import persona_chat_root_lease

    owner, _ = _interrupted_turn(chat_db)
    session = owner.default_chat_session_id
    with persona_chat_root_lease(session, owner_id=owner.id):
        error = _rpc("runtime.chat.turn.resolve", _by_sender(session, owner.id, "c1"))["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "chat_busy"
    assert mission_chat_turn_record(session_id=session, client_message_id="c1").get("resolution") is None


def test_the_argv_twin_resolves_by_the_senders_id_alone(chat_db, capsys):
    owner, _, session = _turn(chat_db, "c8", ("executing", "interrupted"))
    args = SimpleNamespace(json=True, turn_id=None, reason=None, **_by_sender(session, owner.id, "c8"))
    assert chat_tickets_commands._cmd_mission_chat_turn_resolve(args) == 0
    assert json.loads(capsys.readouterr().out)["turn_id"] == "run-c8"
    assert mission_chat_turn_record(session_id=session, client_message_id="c8")["resolution"] == "dismiss"

# ── delete and create (through the mission-chat door) ───────────────────────


def test_delete_runs_the_argv_handler_and_returns_its_row(chat_db, capsys):
    instance = create_operator_chat(PersonaInstanceStore(), persona_id="profile:reviewer", display_name="Reviewer")
    chat_db.sessions.create(
        NewSession(session_id=instance.default_chat_session_id, source="agent_runtime_persona_chat")
    )
    chat_db.messages.append(instance.default_chat_session_id, NewMessage(role="user", content="delete this"))
    params = {"session_id": instance.default_chat_session_id, "persona_id": instance.persona_id,
              "persona_instance_id": instance.id}
    result = _rpc("runtime.persona.chat.delete", params)["result"]
    assert capsys.readouterr().out == ""
    assert result["deleted_session"] is True and result["cleared_bindings"] == [instance.id]
    assert instance.default_chat_session_id not in session_ids(chat_db)
    gone = _rpc("runtime.persona.chat.delete", params)["error"]
    assert gone["code"] == ERR_NOT_FOUND and gone["data"]["reason"] == "not_found"


def test_delete_refuses_a_root_owned_by_another_instance(chat_db):
    owner = create_operator_chat(PersonaInstanceStore(), persona_id="dev", display_name="Dev",
                                                         persona_instance_id="personainst_dev_agent_1")
    chat_db.sessions.create(
        NewSession(session_id=owner.default_chat_session_id, source="agent_runtime_persona_chat")
    )
    other = add_instance(PersonaInstanceStore(), persona_id="qa", placement_id="other-placement_agent_9")
    error = _rpc("runtime.persona.chat.delete",
                 {"session_id": owner.default_chat_session_id, "persona_instance_id": other.id})["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "foreign_chat_session"
    assert owner.default_chat_session_id in session_ids(chat_db)


# The delete's account fence (row RT-FU-DELETING-A-SAVED-CHAT-CHECKS-WHICH-ACCOUNT-IT-BELONGS-TO-AS-ARCHIVING-DOES).
# Mutation reds, run 2026-11-22 (hermes 9981dbd360) over these three and the retired-holder test in
# ``test_retired_holders_saved_chats.py``: drop ``require_session_owner`` -> other-account + retired red; read the
# owner from ``{}`` -> owner/unscoped + retired red; a malformed scope read as none -> malformed red; the verb
# passes ``client_scope=None`` -> other-account + retired red.
OWNER_SCOPE, OTHER_SCOPE = "a" * 64, "b" * 64


def _scoped_chat(db, scope: str = OWNER_SCOPE):
    """A saved chat whose session row names ``scope`` as its account, as a scoped open writes it."""
    instance = create_operator_chat(PersonaInstanceStore(), persona_id="profile:reviewer", display_name="Reviewer")
    db.sessions.create(
        NewSession(
            session_id=instance.default_chat_session_id,
            source="agent_runtime_persona_chat",
            model_config={"client_scope": scope},
        )
    )
    db.messages.append(instance.default_chat_session_id, NewMessage(role="user", content="keep this"))
    return instance


def _delete(instance, **params):
    return _rpc("runtime.persona.chat.delete", {"session_id": instance.default_chat_session_id,
                                                 "persona_instance_id": instance.id, **params})


def test_delete_refuses_another_accounts_chat(chat_db):
    """Row RT-FU-DELETING-A-SAVED-CHAT-CHECKS-WHICH-ACCOUNT-IT-BELONGS-TO-AS-ARCHIVING-DOES. Kill-mutation:
    drop ``require_session_owner`` in ``chat_delete.delete_chat`` -> the delete goes through, red."""
    instance = _scoped_chat(chat_db)
    error = _delete(instance, client_scope=OTHER_SCOPE)["error"]
    assert error["code"] == ERR_CONFLICT and error["data"]["reason"] == "conversation_owner_changed"
    assert instance.default_chat_session_id in session_ids(chat_db)
    assert [
        (row["role"], row["content"]) for row in transcript_rows(chat_db, instance.default_chat_session_id)
    ] == [("user", "keep this")]
    assert PersonaInstanceStore().get(instance.id).default_chat_session_id == instance.default_chat_session_id


def test_delete_by_the_owning_account_or_an_unscoped_call_goes_through(chat_db):
    """Kill-mutation: read the owner from an empty row (``require_session_owner({}, ...)`` in
    ``chat_delete``) -> the owner's own delete is refused, red. An unscoped call keeps today's authority."""
    owned = _scoped_chat(chat_db)
    result = _delete(owned, client_scope=OWNER_SCOPE)["result"]
    assert result["deleted_session"] is True and owned.default_chat_session_id not in session_ids(chat_db)
    unscoped = _scoped_chat(chat_db)
    assert _delete(unscoped)["result"]["deleted_session"] is True
    assert unscoped.default_chat_session_id not in session_ids(chat_db)


def test_delete_refuses_a_malformed_scope_before_reading_the_chat(chat_db):
    """Kill-mutation: read a malformed scope as no scope (``asker_scope = None`` in ``chat_verbs.delete``'s
    except branch) -> the call deletes with unscoped authority, red."""
    instance = _scoped_chat(chat_db)
    error = _delete(instance, client_scope="not-a-digest")["error"]
    assert error["data"]["reason"] == "invalid_client_scope"
    assert instance.default_chat_session_id in session_ids(chat_db)


@pytest.mark.xfail(strict=True, reason="RT-FU-A-NAME-ASKED-FOR-A-NEW-CHAT-IS-THE-NAME-ITS-SEAT-WEARS: "
                   "the placed seat keeps its agent's name, not the one asked")
def test_create_mints_an_agent_profile_with_its_chat_root(chat_db, capsys):
    save_discovered_profile_persona("reviewer", make_profile=True)
    ensure_default_scope(boot=True)  # the chat opens on an instance placed in the Default workspace
    reply = _rpc("runtime.persona.instance.create",
                 {"persona_id": "profile:reviewer", "display_name": "Dev two"})
    assert "result" in reply, reply
    result = reply["result"]
    assert capsys.readouterr().out == ""
    instance = PersonaInstanceStore().get(result["persona_instance_id"])
    assert result["session_id"] == instance.default_chat_session_id
    assert result["session_id"] in session_ids(chat_db)
    assert result["add_instance"] is False
    assert instance.display_name == "Dev two"


def test_create_refusals_carry_the_argv_rows_reason(chat_db):
    missing = _rpc("runtime.persona.instance.create", {"display_name": "x"})["error"]
    assert missing["code"] == ERR_INVALID_PARAMS and missing["data"]["reason"] == "invalid_request"
    unknown = _rpc("runtime.persona.instance.create", {"persona_id": "no_such_persona", "display_name": "x"})["error"]
    assert unknown["code"] == ERR_NOT_FOUND and unknown["data"]["reason"] == "persona_not_found"
    # The verb no longer places (RT-THE-OLD-CREATE-NO-LONGER-PLACES-OR-COPIES-AN-AGENT): an ask to is
    # refused before the argv row is reached, naming the door that places.
    placement = _rpc("runtime.persona.instance.create", {"persona_id": "profile:reviewer", "display_name": "x",
                                                         "add_instance": True, "placement_id": "desk"})["error"]
    assert placement["code"] == ERR_INVALID_PARAMS
    assert placement["data"]["reason"] == "placing_door_moved"
    assert placement["data"]["use"] == "runtime.agent.place"


def test_an_unbound_door_is_a_typed_refusal_not_a_silent_success(chat_db):
    bind_chat_verb(INSTANCE_CREATE_VERB, None)
    try:
        error = _rpc("runtime.persona.instance.create", {"persona_id": "dev", "display_name": "x"})["error"]
        assert error["code"] == ERR_HANDLER_FAILED
        assert error["data"]["reason"] == "mission_chat_door_unbound"
    finally:
        bind_mission_chat_door()
