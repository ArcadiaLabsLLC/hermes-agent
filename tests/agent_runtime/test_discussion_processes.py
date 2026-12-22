"""Run two independent Hermes stdio servers against the same isolated home."""
from contextlib import contextmanager
import json
import multiprocessing
import os

import pytest

from tests.agent_runtime.test_discussion_runtime import ExecutionContext, room_service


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
    from agent_runtime.serve_process.session import ServeSession

    service = room_service(ExecutionContext(root))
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
            if request == "pause":
                barrier()
                pipe.send(True)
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
