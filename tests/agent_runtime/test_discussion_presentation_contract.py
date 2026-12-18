"""Discussion consumer contracts over the real run, hosted-task and receipt stores."""
from __future__ import annotations

from contextlib import ExitStack, closing
from queue import Queue
import sqlite3
import time
from types import SimpleNamespace

import pytest

from tests.agent_runtime.discussion_principal import call as discussion_call
from agent_runtime.chats import ChatPrincipal
from agent_runtime.discussions import rpc
from agent_runtime.serve.rpc.serve_rpc import discussion as discussion_methods
from agent_runtime.discussions import DiscussionService
from agent_runtime.serve import DISCUSSION_SUBSCRIPTIONS
from gateway import hosted_room_driver as driver
from tests.agent_runtime.test_discussion_runtime import ExecutionContext, begin, room_timings


@pytest.fixture
def controlled_room(tmp_path, monkeypatch):
    """Keep the worker asleep until the test supplies exact attempt evidence."""
    context = ExecutionContext(tmp_path)
    service = DiscussionService(context, feed=DISCUSSION_SUBSCRIPTIONS, **room_timings())
    with monkeypatch.context() as patch:
        patch.setattr(service.runtime, "start", lambda: None)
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


def _start_attempt(service, run_id, binding):
    queued = driver.list_tasks(service.store, placement=service.state.placement, room_id=run_id)[0]
    lease = service.runtime._ensure_lease(binding)
    attempt = driver.start_task(service.store, queued["identity"], lease, placement=service.state.placement,
                                expected_cancel_generation=queued["cancel_generation"], clock=time.time)
    member = service.runs.members(run_id)[0]
    row = service.attempts.begin(run_id, queued["identity"].task_id, attempt.execution_generation, member, "Go")
    return attempt, lease, row


@pytest.mark.parametrize("operation", ("run.get", "run.active"))
def test_an_active_discussion_read_does_not_write_sqlite(controlled_room, monkeypatch, operation):
    """Killing mutation: turn the shared attempt fold back to record=True."""
    service, context, run_id, binding = controlled_room
    service.prepare(binding)
    attempt, lease, row = _start_attempt(service, run_id, binding)
    assert service.attempts.claim(row, pid=service.turns.pid, started=service.turns.started)
    driver.mark_attempt_indeterminate(service.store, attempt, lease, placement=service.state.placement, clock=time.time)
    committed = {"native_committed": True, "auxiliary_result": {"clarify": None}, "stored_reply": "Verified"}
    monkeypatch.setattr(context, "journal", lambda session_id, native_id, **_: committed)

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

    # An independent connection to each database also detects writes committed
    # through a connection the store already had open before tracing began.
    with ExitStack() as stack:
        readers = [stack.enter_context(closing(connect(path))) for path in
                   (service.db_path, service.attempts.db_path)]
        before = [reader.execute("PRAGMA data_version").fetchone() for reader in readers]
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", traced_connect)
            payload = _read(service, operation, run_id)
        after = [reader.execute("PRAGMA data_version").fetchone() for reader in readers]

    assert payload["run"]["phase"] == "open"
    assert payload["tasks"][0]["attempt_stage"] == "terminal"
    assert payload["progress"]["label"] and payload["members"][0]["display"]["code"]
    if operation == "run.get":
        assert payload["tasks"][0]["recovery_actions"] == []
    else:
        assert "log" not in payload and "recovery_actions" not in payload["tasks"][0]
    assert any("mc_discussion_attempt" in sql.lower() for sql in statements)
    assert before == after
    assert writes == []
    assert not [sql for sql in statements if sql.lstrip().upper().startswith(("BEGIN IMMEDIATE", "BEGIN EXCLUSIVE"))]
    assert service.attempts.get(run_id, row["task_id"], row["generation"])["stage"] == "running"


def test_subscribed_discussion_hears_attempt_changes_at_an_unchanged_watermark(controlled_room, monkeypatch):
    """Killing mutation: omit attempts from announce's mark, or drop the runtime's maintenance binding."""
    service, _context, run_id, binding = controlled_room
    handlers = {}
    def method(name, *, tier):
        return lambda handler: handlers.setdefault(name, handler)

    discussion_methods.register(method, lambda _rid, result: result, lambda *args: pytest.fail(str(args)))
    changes = Queue()
    key = object()
    from agent_runtime.vocabulary import STDIO_OWNER
    peer = SimpleNamespace(principal=ChatPrincipal(client_scope="a"*64), caller=STDIO_OWNER,
                           connection_key=key, emit=changes.put, discussions=lambda: service)
    try:
        subscribed = handlers["runtime.discussion.subscribe"]("watch", {"client_scope": "a"*64, "workspace_id": "ws"}, peer)
        watermark, = subscribed["runs"]
        service.announce((run_id,))
        assert changes.get(timeout=2)["params"] == watermark

        service.prepare(binding)
        assert changes.get(timeout=2)["params"] == watermark
        assert _read(service, "run.get", run_id)["tasks"][0]["display"]["code"] == "queued"

        attempt, lease, row = _start_attempt(service, run_id, binding)
        owner_stamp = 100
        observed = owner_stamp
        from gateway import status
        monkeypatch.setattr(status, "get_process_start_time", lambda _pid: observed)
        monkeypatch.setattr(status, "_pid_exists", lambda _pid: True)  # the faked owner is alive; only its stamp moves
        assert service.attempts.claim(row, pid=123456, started=owner_stamp)
        # Use the actual supervisor's maintenance callback, with scheduling frozen so
        # nothing else can write a journal event or emit the tested invalidations.
        monkeypatch.setattr(service.runtime, "_run_cycle", lambda: None)
        service.runtime.start()
        assert changes.get(timeout=5)["params"] == watermark
        detail = _read(service, "run.get", run_id)
        summary = _read(service, "run.active", run_id)
        displayed = detail["tasks"][0]["display"]
        assert displayed["code"] == "working"
        assert detail["members"][0]["display"]["label"] == displayed["label"]
        assert detail["progress"] == summary["progress"]
        assert summary["progress"]["working_member_ids"] == [row["member_id"]]

        coords = run_id, row["task_id"], row["generation"]
        row = service.attempts.get(*coords)
        assert service.attempts.update(row, stage="waiting_input", question={"question": "Which one?", "choices": ["A", "B"]})
        service.runtime.wakeup()
        assert changes.get(timeout=5)["params"] == watermark
        assert _read(service, "run.get", run_id)["tasks"][0]["display"]["code"] == "waiting_input"

        row = service.attempts.answer(*coords, expected_native_id=row["native_id"], key="resume", answer="A")
        assert service.attempts.claim(row, pid=123456, started=owner_stamp)
        row = service.attempts.get(*coords)
        assert service.attempts.update(row, stage="uncertain")
        service.runtime.wakeup()
        assert changes.get(timeout=5)["params"] == watermark
        assert _read(service, "run.get", run_id)["tasks"][0]["display"]["code"] == "uncertain"

        driver.mark_attempt_indeterminate(service.store, attempt, lease, placement=service.state.placement, clock=time.time)
        service.runtime.wakeup()
        assert changes.get(timeout=5)["params"] == watermark
        assert _read(service, "run.get", run_id)["tasks"][0]["recovery_actions"] == []

        # The last worker disappeared and the OS has reused its PID. There is no
        # attempt write or callback to distinguish this case from a live process.
        observed = owner_stamp + 1
        service.runtime.wakeup()
        assert changes.get(timeout=5)["params"] == watermark
        offers = _read(service, "run.get", run_id)["tasks"][0]["recovery_actions"]
        assert [(offer["operation"], offer["label"]) for offer in offers] == [
            ("retry", "Retry task"), ("abandon", "Leave unresolved")]
        assert all(offer["generation"] == row["generation"] and offer["task_id"] == row["task_id"]
                   and offer["confirm"] is True for offer in offers)
        assert offers[-1]["native_id"] == row["native_id"]
        service.announce((run_id,))
        assert changes.empty()

        def abandon(key, generation, native_id):
            view = _read(service, "run.get", run_id)
            params = {"client_scope": "a"*64, "workspace_id": "ws", "run_id": run_id, "expect_revision": view["run"]["revision"],
                      "idempotency_key": key, "task_id": row["task_id"], "generation": generation,
                      "native_id": native_id, "confirm": True}
            return discussion_call(service, "run.abandon", params, actor_id="console")

        for key, generation, native_id in (
                ("old-generation", row["generation"] + 1, row["native_id"]),
                ("old-native-id", row["generation"], "some-other-attempt")):
            from agent_runtime.discussions import DiscussionError
            with pytest.raises(DiscussionError, match="stale attempt"):
                abandon(key, generation, native_id)
            refused = _read(service, "run.get", run_id, idempotency_key=key)
            assert refused["command_result"]["reason"] == "stale_attempt"
            assert next(c["state"] for c in refused["commands"] if c["command_key"] == key) == "failed:stale_attempt"
            assert refused["tasks"][0]["recovery_actions"] == offers
        abandon("confirmed-abandon", row["generation"], row["native_id"])
        saved = service.attempts.get(run_id, row["task_id"], row["generation"])
        assert saved["receipt"]["error"] == "indeterminate_outcome_explicitly_abandoned"
    finally:
        DISCUSSION_SUBSCRIPTIONS.release(key)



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
