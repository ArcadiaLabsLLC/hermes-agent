"""Run two independent Hermes stdio servers against the same isolated home."""
from contextlib import contextmanager
import json
import multiprocessing
import os

import pytest

from tests.agent_runtime.test_discussion_runtime import ExecutionContext
from agent_runtime.discussions import DiscussionService


class _Frames:
    def __init__(self, pipe):
        self.pipe, self.pending = pipe, ""

    def write(self, data):
        self.pending += data
        while "\n" in self.pending:
            line, self.pending = self.pending.split("\n", 1)
            if line:
                frame = json.loads(line)
                if frame.get("event") == "ready" or frame.get("id") == "rpc":
                    self.pipe.send(frame)
        return len(data)

    def flush(self):
        pass


def _serve(pipe, root, paused, release):
    from hermes_cli.harness_parts.serve.session import ServeSession

    if isinstance(root, tuple):
        from agent_runtime.discussions import NativeContext
        from tests.agent_runtime.test_operator_session_models import _refuse_closed_port
        from hermes_cli import inventory, models
        inventory._prewarm_pricing_async = lambda *args, **kwargs: None
        models._urlopen_model_catalog_request = _refuse_closed_port(models._urlopen_model_catalog_request)
        service = DiscussionService(NativeContext(*root))
        service.start()
    else:
        service = DiscussionService(ExecutionContext(root))
    turns, attempts = service.turns, service.attempts
    coords = ("run", "task", 1)

    def cancel():
        update = attempts.update

        def contested(row, **kwargs):
            paused.set()
            assert release.wait(25)
            return update(row, **kwargs)

        attempts.update = contested
        try:
            return turns.interrupt(attempts.get(*coords))
        finally:
            attempts.update = update

    connect = service.definitions._connect

    def barrier():
        def observe():
            conn = connect()

            def trace(sql):
                if "INSERT INTO mc_discussion_edits" in sql:
                    paused.set()
                    release.wait(20)
            conn.set_trace_callback(trace)
            return conn
        service.definitions._connect = observe

    def lines():
        while (request := pipe.recv()) is not None:
            if request in ("before", "after"):
                from agent_runtime.agents.identity.persona_assignments import store
                original = store.atomic_json_write

                def crash(path, value, **kwargs):
                    if "chat_model_resets" in value:
                        if fault == "after":
                            original(path, value, **kwargs)
                        raise OSError("fault at the atomic rename")
                    return original(path, value, **kwargs)

                fault = request
                store.atomic_json_write = crash
                pipe.send(True)
            elif request == "pause":
                barrier()
                pipe.send(True)
            elif request == "begin":
                attempts.begin(*coords, {"member_id": "m", "session_id": "session"}, "question")
                pipe.send(True)
            elif request == "cancel":
                pipe.send(cancel())
            elif request == "claim":
                pipe.send(attempts.claim(attempts.get(*coords), pid=turns.pid, started=turns.started))
            elif request == "settle":
                row = attempts.get(*coords)
                pipe.send(attempts.update(row, stage="terminal", receipt={"status": "settled", "text": "saved"}))
            elif request == "read":
                pipe.send(attempts.get(*coords)["receipt"])
            else:
                yield json.dumps(request) + "\n"

    class TestServe(ServeSession):
        def _boot_embedded_discussions(self):
            self.discussion_owner = service

    TestServe(lines(), _Frames(pipe), pool_size=2).run()


def _receive(client):
    assert client.poll(40), "Hermes did not reply"
    return client.recv()


def _request(client, request):
    client.send(request)
    return _receive(client)


@contextmanager
def _pair(root):
    ctx = multiprocessing.get_context("spawn")
    paused, release = ctx.Event(), ctx.Event()
    processes, clients = [], []
    try:
        for _ in range(2):
            client, child = ctx.Pipe()
            process = ctx.Process(target=_serve, args=(child, root, paused, release))
            process.start()
            child.close()
            clients.append(client)
            processes.append(process)
            assert _receive(client)["event"] == "ready"
        assert len({p.pid for p in processes} | {os.getpid()}) == 3
        yield (*clients, paused, release)
    finally:
        release.set()
        for client, process in zip(clients, processes):
            if process.is_alive() and not client.closed:
                client.send(None)
            process.join(10)
            if process.is_alive():
                process.kill()
                process.join()
            client.close()


@pytest.mark.timeout(150)
def test_cancel_cannot_erase_a_winning_claim(tmp_path):
    with _pair(tmp_path) as (a, b, paused, release):
        assert _request(a, "begin")
        b.send("cancel")
        assert paused.wait(10)
        assert _request(a, "claim")
        release.set()
        assert _receive(b) is False
        assert _request(a, "settle")
        assert _request(b, "read") == {"status": "settled", "text": "saved"}


def test_stale_worker_cannot_clear_a_question_or_cancel_a_continuation(tmp_path):
    service = DiscussionService(ExecutionContext(tmp_path))
    try:
        attempts = service.attempts
        coords = ("run", "task", 1)
        row = attempts.begin(*coords, {"member_id": "m", "session_id": "s"}, "question")
        assert attempts.claim(row, pid=1, started=2)
        running = attempts.get(*coords)
        assert attempts.update(running, stage="waiting_input", question={"question": "A?"})
        assert not attempts.update(running, stage="uncertain")
        waiting = attempts.get(*coords)
        assert waiting["question"] == {"question": "A?"}
        next_row = attempts.answer(*coords, expected_native_id=row["native_id"], key="answer", answer="A")
        assert not attempts.update(waiting, stage="terminal", receipt={"status": "cancelled"})
        assert attempts.get(*coords) == next_row
        assert service.turns.interrupt(next_row)
        assert not attempts.claim(next_row, pid=1, started=2)
    finally:
        service.close()


@pytest.mark.timeout(150)
def test_two_serves_edit_and_replay_one_commit(tmp_path):
    from tests.agent_runtime.test_discussion_definitions import table_value

    def edit(key, name, expected):
        return {"jsonrpc": "2.0", "id": "rpc", "method": "runtime.discussion.table.save",
                "params": {"client_scope": "a"*64, "workspace_id": "ws", "table_id": "table",
                           "expect_revision": expected, "idempotency_key": key, "spec": dict(table_value(), name=name)}}

    with _pair(tmp_path) as (a, b, paused, release):
        initial = _request(a, edit("initial", "Topic", 0))
        assert "result" in initial, initial
        assert initial["result"]["record"]["revision"] == 1
        assert _request(a, "pause")
        win = edit("one", "Left", 1)
        a.send(win)
        assert paused.wait(10)
        b.send(edit("two", "Right", 1))
        assert not b.poll(0.25)
        release.set()
        committed, refused = _receive(a), _receive(b)
        assert committed["result"]["record"]["revision"] == 2
        assert refused["error"]["data"] == {"reason": "stale_revision", "field": "expect_revision",
                                             "current_revision": 2}
        assert _request(b, win) == committed
        assert _request(b, edit("one", "Changed", 1))["error"]["data"]["reason"] == "idempotency_conflict"
        listing = {"jsonrpc": "2.0", "id": "rpc", "method": "runtime.discussion.table.list",
                   "params": {"client_scope": "a"*64, "workspace_id": "ws"}}
        assert _request(b, listing)["result"]["definition_seq"] == 2
