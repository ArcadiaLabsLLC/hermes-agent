"""The serve's own queue: who waits for a request decides which one goes next, and a read nobody is left to hear is not done."""

from __future__ import annotations

import threading
from functools import partial
from types import SimpleNamespace

from agent_runtime.observability import record_work
from agent_runtime.serve_methods import defer_read, defer_or_refuse, RpcContext
from agent_runtime.serve_methods.serve_rpc.request_origin import origin_scope, origin_token
from agent_runtime.serve_process.frames import _SafeSink
from agent_runtime.serve_process.lanes import ArgvLanes
from agent_runtime.serve_process.request_pool import RequestPool


class _Client:
    closed = False

    def __init__(self, heard):
        self.heard = heard

    def emit(self, frame):
        self.heard.append(frame["id"])


def _serve(pool):
    return SimpleNamespace(pool=pool, drain_state=None, inflight={}, inflight_lock=threading.Lock(), pump_bell=threading.Event(),
                           _spawn_long_reply=None, _run_long_reply=None)


def _with_busy_workers(ask):
    """Every worker of every lane is taken while *ask(read, work, client)* puts its questions in; then they are let go."""

    pool, held, started, heard = RequestPool(1), threading.Event(), threading.Barrier(10), []

    def hold():
        started.wait(10)
        held.wait(10)

    session = _serve(pool)
    for name in ("_spawn_long_reply", "_run_long_reply"):
        setattr(session, name, partial(getattr(ArgvLanes, name), session))

    def put(door, rid, client, trigger=None, **kind):
        sink = _SafeSink(client)
        context = RpcContext(spawn_reply=partial(ArgvLanes._spawn_reply, session, sink))
        with origin_scope(origin_token({"origin": {"action": "a", "trigger": trigger}}) if trigger else "-"):
            door(rid, "m", context, lambda: done.append(rid) or {"id": rid, "result": {}}, **kind)

    done: list[str] = []
    try:
        pool.submit(hold)
        for _ in range(8):
            pool.submit_read(hold)
        started.wait(10)
        ask(partial(put, defer_read), partial(put, defer_or_refuse), heard)
    finally:
        held.set()
        pool.shutdown()
    return done, heard


def test_what_a_person_waits_for_goes_before_what_was_asked_ahead_or_takes_minutes():
    def ask(_read, work, heard):
        client = _Client(heard)
        work("ahead", client, "launch_read_ahead")
        work("minutes", client, "user:make", long_run=True)
        work("clock", client, "timer:refresh")
        work("press", client, "user:open_chat")
        work("untold", client)

    # MUTATION: give every request the first rank and it is the order they came in.
    assert _with_busy_workers(ask)[1] == ["press", "untold", "minutes", "ahead", "clock"]


def test_a_read_of_a_client_that_hung_up_is_dropped_and_its_change_is_still_made():
    def ask(read, work, heard):
        gone, here = _Client(heard), _Client(heard)
        record_work("start")
        read("lost read", gone)
        read("kept read", here)
        work("change", gone)
        gone.closed = True

    done, _heard = _with_busy_workers(ask)
    said = record_work("stop")
    # MUTATION: drop by the client alone and the change a person asked for is never made.
    assert sorted(done) == ["change", "kept read"]
    assert sorted(job[7] for job in said["jobs"] if said["names"][job[0]] == "m") == [0, 0, 1]


def test_a_cancelled_request_never_runs_and_the_ones_behind_it_do():
    pool, held, ran = RequestPool(1), threading.Event(), []
    try:
        pool.submit(held.wait, 10)
        first, second = pool.submit(ran.append, "cancelled"), pool.submit(ran.append, "next")
        assert first.cancel()
        held.set()
        second.result(5)
    finally:
        held.set()
        pool.shutdown()
    assert ran == ["next"]
