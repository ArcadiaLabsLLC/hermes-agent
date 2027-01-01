"""Discussion consumer contracts over the real run, hosted-task and receipt stores."""
from __future__ import annotations

from contextlib import closing
import sqlite3
import time

import pytest

from tests.agent_runtime.discussion_principal import call as discussion_call
from agent_runtime.serve import DISCUSSION_PUSHES
from gateway import hosted_room_driver as driver
from tests.agent_runtime.test_discussion_runtime import ExecutionContext, begin, room_service


@pytest.fixture
def controlled_room(tmp_path, monkeypatch):
    """The worker stays asleep: only the test moves the room."""
    context = ExecutionContext(tmp_path)
    service = room_service(context, feed=DISCUSSION_PUSHES)
    monkeypatch.setattr(service.runtime, "start", lambda: None)  # asked at the start, and with each discussion
    service.start()
    run = begin(service)
    binding, = service.bindings()
    try:
        yield service, context, run["run_id"], binding
    finally:
        service.close()


def _read(service, operation, run_id, **extra):
    args = {"client_scope": "a"*64, "workspace_id": "ws", **extra}
    if operation == "run.get":
        args["run_id"] = run_id
    response = discussion_call(service, operation, args, actor_id="console")
    return response["rooms"][0] if operation == "run.active" else response


@pytest.mark.parametrize("operation", ("run.get", "run.active"))
def test_an_active_discussion_read_does_not_write_sqlite(controlled_room, monkeypatch, operation):
    """Killing mutation: settle a dead turn from ``RoomState``'s task read instead of from the room's commands."""
    service, _context, run_id, binding = controlled_room
    service.prepare(binding)
    queued = driver.list_tasks(service.store, placement=service.state.placement, room_id=run_id)[0]
    lease = service.runtime._ensure_lease(binding)
    attempt = driver.start_task(service.store, queued["identity"], lease, placement=service.state.placement,
                                expected_cancel_generation=queued["cancel_generation"], clock=time.time)
    driver.mark_attempt_indeterminate(service.store, attempt, lease, placement=service.state.placement, clock=time.time)

    statements, writes = [], []
    connect = sqlite3.connect
    write_actions = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
                     sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_ALTER_TABLE}

    def observe_sql(action, subject, _detail, _database, _source):
        if action in write_actions:
            writes.append((action, subject))
        return sqlite3.SQLITE_OK

    def traced_connect(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connection.set_trace_callback(statements.append)
        connection.set_authorizer(observe_sql)
        return connection

    # An independent connection also detects writes committed through a connection the store already
    # had open before tracing began.
    with closing(connect(service.db_path)) as reader:
        before = reader.execute("PRAGMA data_version").fetchone()
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", traced_connect)
            payload = _read(service, operation, run_id)
        after = reader.execute("PRAGMA data_version").fetchone()

    assert payload["run"]["phase"] == "open"
    assert payload["tasks"][0]["attempt_stage"] == "uncertain"
    assert payload["progress"]["label"] and payload["members"][0]["display"]["code"]
    if operation != "run.get":
        assert "log" not in payload
    assert any("mc_discussion_runs" in sql.lower() for sql in statements)
    assert before == after
    assert writes == []
    assert not [sql for sql in statements if sql.lstrip().upper().startswith(("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE"))]


def test_progress_uses_durable_outcomes_even_when_tasks_and_transcript_page_are_empty(controlled_room):
    from gateway import hosted_rooms

    service, _context, run_id, _binding = controlled_room
    first, second = service.runs.members(run_id)

    def append(event_id, kind, payload, *, member=None):
        actor = {"kind": "gateway", "id": service.context.install_id}
        if member is not None:
            actor = {"kind": "member", "id": member}
        return hosted_rooms.append_event(
            service.store, placement=service.state.placement, room_id=run_id,
            event_id=event_id, kind=kind, actor=actor, payload=payload,
            authority_gateway_id=service.context.install_id, authority_epoch=1)

    append("reply", "message.member", {"text": "A considered reply.", "member_id": second["member_id"]},
           member=second["member_id"])
    last = append("failure", "turn.failed", {"member_id": first["member_id"], "round_index": 1})
    detail = _read(service, "run.get", run_id, since_seq=last["seq"])
    summary = _read(service, "run.active", run_id)
    assert detail["log"]["events"] == [] and detail["tasks"] == []
    assert detail["progress"] == summary["progress"]
    assert detail["members"][0]["display"] == {"code": "failed", "label": "Could not answer"}
    assert detail["progress"]["failed_member_ids"] == [first["member_id"]]
    assert detail["progress"]["round"] == 2
    assert detail["progress"]["detail"].endswith("Other replies are kept.")

    first_completion = append("first-completion", "room.activity", {
        "status": "settled", "reason_code": "silent_round",
    })
    service.state.append_user(service.runs.get(run_id), "next-topic", "Next question", actor_id="operator")
    second_completion = append("second-completion", "room.activity", {
        "status": "bounded", "reason_code": "max_rounds",
    })
    first_words = "No further contributions were scheduled. Send a message to continue."
    second_words = "The selected round limit was reached. Send a message to continue."

    # The first page has the first topic's words even after the second has finished.
    with closing(sqlite3.connect(service.db_path)) as reader:
        before = reader.execute("PRAGMA data_version").fetchone()
        first_page = _read(service, "run.get", run_id, since_seq=last["seq"], limit=1)
        second_page = _read(service, "run.get", run_id, since_seq=second_completion["seq"] - 1, limit=1)
        reopened = _read(service, "run.get", run_id)
        assert reader.execute("PRAGMA data_version").fetchone() == before

    assert first_page["log"]["cursor"] == first_completion["seq"]
    assert first_page["log"]["has_more"] is True
    assert first_page["log"]["events"][0]["completion_detail"] == first_words
    assert second_page["log"]["events"][0]["completion_detail"] == second_words
    assert reopened["progress"]["detail"] == second_words
    assert [event["completion_detail"] for event in reopened["log"]["events"]
            if event["kind"] == "room.activity"] == [first_words, second_words]
    persisted = hosted_rooms.read_events(service.store, placement=service.state.placement, room_id=run_id)
    assert all("completion_detail" not in event for event in persisted["events"])


def test_a_turn_that_ends_while_the_rooms_close_starts_no_new_worker(tmp_path, monkeypatch):
    service = room_service(ExecutionContext(tmp_path), feed=DISCUSSION_PUSHES)
    service.start()
    monkeypatch.setattr(service, "prepare", lambda _binding: None)  # its stores are closed by then
    service.close()
    service.published(None, {})
    assert not service.runtime.status()["running"]
