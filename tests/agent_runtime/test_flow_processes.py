"""Two live Hermes stdio dispatchers sharing one isolated installation."""
import json
import multiprocessing
import os
from contextlib import contextmanager
from pathlib import Path

import pytest

from agent_runtime.flow_charts import FlowGraphStore
from tests.agent_runtime.test_flow_chart_and_steering_reads import _chart
from tests.agent_runtime.test_flow_graph import _three_instances
from tests.agent_runtime.test_flow_graph_sync_pull import GRAPH_ID, OWNER, _baseline, _body, _publish


def _serve(pipe, acquired, competed, resume):
    from agent_runtime.serve_process.session import serve_loop
    from agent_runtime.realm_families.flow_graph_sync import apply_flow_graph_pull
    from agent_runtime.vocabulary import file_locks

    # Let an independent writer meet the real OS lock before releasing the first.
    take = file_locks.try_lock_exclusive

    def observe(handle):
        path = Path(handle.name)
        try:
            take(handle)
        except file_locks.LockUnavailable:
            if path.name == "realm_writer.lock" and acquired.is_set():
                competed.set()
            raise
        if path.parent.name == "flow_graphs" and not acquired.is_set():
            acquired.set()
            assert resume.wait(15)

    file_locks.try_lock_exclusive = observe

    def lines():
        while (instruction := pipe.recv()) is not None:
            if "pull" in instruction:
                result = apply_flow_graph_pull("realm_a", Path(instruction["pull"]), live_instance_ids={OWNER})
                pipe.send(result.as_dict())
            else:
                yield json.dumps(instruction) + "\n"

    class Frames:
        pending = ""

        def write(self, data):
            self.pending += data
            while "\n" in self.pending:
                line, self.pending = self.pending.split("\n", 1)
                if line:
                    frame = json.loads(line)
                    if frame.get("event") == "ready" or frame.get("id") == "save":
                        pipe.send(frame)
            return len(data)

        def flush(self):
            pass

    serve_loop(lines(), Frames(), pool_size=2)


def _receive(pipe):
    assert pipe.poll(35), "serve did not respond"
    return pipe.recv()


@contextmanager
def _pair():
    ctx = multiprocessing.get_context("spawn")
    acquired, competed, resume = (ctx.Event() for _ in range(3))
    processes, clients = [], []
    try:
        for _ in range(2):
            client, worker = ctx.Pipe()
            process = ctx.Process(target=_serve, args=(worker, acquired, competed, resume))
            process.start()
            worker.close()
            clients.append(client)
            processes.append(process)
        for client in clients:
            assert _receive(client)["event"] == "ready"
        assert len({p.pid for p in processes} | {os.getpid()}) == 3

        def race(first, second):
            acquired.clear()
            competed.clear()
            resume.clear()
            clients[0].send(first)
            try:
                assert acquired.wait(8), "first writer did not lock its chart"
                clients[1].send(second)
                assert competed.wait(8), "no contention with first writer"
            finally:
                resume.set()
            return [_receive(c) for c in clients]

        yield race, clients
    finally:
        resume.set()
        for client, process in zip(clients, processes):
            if process.is_alive():
                client.send(None)
            process.join(8)
            if process.is_alive():
                process.kill()
                process.join()
            client.close()


def _save(chart, expected=None, key=None):
    params = {"graph": chart, "expected_revision": expected}
    if key:
        params["request_id"] = key
    return {"jsonrpc": "2.0", "id": "save", "method": "runtime.flow.apply", "params": params}


@pytest.mark.timeout(150)
def test_two_serves_compose_and_replay_then_contend_with_pull(tmp_path):
    store, a, b, c = _three_instances()
    with _pair() as (race, clients):
        first = _save(_chart(a.id, c.id), key="lost")
        one, two = race(first, _save(_chart(b.id, c.id)))
        assert one["result"]["revision"] == two["result"]["revision"] == 1
        assert store.get(c.id).steered_by == [a.id, b.id]
        clients[1].send(first)
        assert _receive(clients[1]) == one

        win, stale = race(_save(dict(_chart(a.id, c.id), zoom=2), 1), _save(_chart(a.id), 1))
        assert win["result"]["revision"] == 2
        assert stale["error"]["data"]["reason"] == "stale_revision"
        assert stale["error"]["data"]["current_revision"] == 2
        assert store.get(c.id).steered_by == [a.id, b.id]

        graphs = FlowGraphStore()
        clients[0].send(_save(_body()))
        assert _receive(clients[0])["result"]["revision"] == 1
        _baseline("realm_a", _body())
        pull = {"pull": str(_publish(tmp_path, _body(x=20)))}
        adopted, stale = race(pull, _save(_body(x=30), 1))
        assert adopted["adopted"] == [GRAPH_ID]
        assert stale["error"]["data"]["current_revision"] == 2
        assert graphs.get(GRAPH_ID)["doc"] == _body(x=20)
        pull = {"pull": str(_publish(tmp_path, _body(x=40)))}
        saved, held = race(_save(_body(x=50), 2), pull)
        assert saved["result"]["revision"] == 3
        assert held["held"] == [GRAPH_ID]
        assert graphs.get(GRAPH_ID)["doc"] == _body(x=50)
