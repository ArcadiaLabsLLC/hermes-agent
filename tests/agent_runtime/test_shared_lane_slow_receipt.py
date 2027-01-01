"""A deferred reply that waited on the shared lane says so (lane w1123k-chatissues).

Live 2026-11-23 (owner box): Eternia's ``runtime.operator.conversation.list`` and
``history.pending`` reads came back ``rpc_timeout`` and the serve's agent.log held no
line for either, so nothing said whether they waited for a worker or ran slow.
"""

from __future__ import annotations

import threading

from agent_runtime.serve_process.request_pool import RequestPool


class _Sink:
    def __init__(self) -> None:
        self.frames: list[dict] = []
        self.arrived = threading.Event()

    def emit(self, frame: dict) -> None:
        self.frames.append(frame)
        self.arrived.set()


def _answer_with_the_shared_lane_hung(call):
    """``call(context)`` with both shared workers parked; the frame it answered, or None after 5 s."""

    from functools import partial

    from agent_runtime.serve_methods import DEFERRED, RpcContext
    from agent_runtime.serve_process.lanes import ArgvLanes
    from agent_runtime.vocabulary import STDIO_OWNER

    pool = RequestPool(2)
    hung = threading.Event()
    lanes = type("Lanes", (), {"pool": pool, "drain_state": None})()
    sink = _Sink()
    try:
        for _ in range(2):
            pool.submit(hung.wait, 30, label="argv:persona.instance.open-chat")
        answer = call(RpcContext(caller=STDIO_OWNER, spawn_reply=partial(ArgvLanes._spawn_reply, lanes, sink)))
        assert answer is DEFERRED
        return sink.frames[0] if sink.arrived.wait(5) else None
    finally:
        hung.set()
        pool.shutdown()


def test_a_hung_shared_lane_never_starves_the_chat_list(monkeypatch):
    """Every shared worker parked (argv work waiting on a chat whose turns never end): the chat
    list, a deferred read, still answers at once, on the read lane."""

    from agent_runtime.rpc_methods import instance_history as list_rpc

    monkeypatch.setattr("agent_runtime.chat_history.list_instance_conversations",
                        lambda params: {"conversations": [], "next_cursor": None})
    frame = _answer_with_the_shared_lane_hung(lambda context: list_rpc.list_conversations(
        "req-list", {"install_id": "install-1", "client_scope": "a" * 64}, context))
    assert frame is not None, "the chat list waited behind the hung shared lane"
    assert frame["id"] == "req-list" and "result" in frame, frame


def test_a_hung_shared_lane_never_starves_history_recovery(monkeypatch):
    """The console's recovery read (``history.pending``, Eternia's "Recovery information could not be
    loaded" when it times out) answers with the shared lane hung too."""

    from agent_runtime.serve_methods import handle_request

    monkeypatch.setattr("agent_runtime.chat_undo.operator_history_pending", lambda params: {"pending": None})
    frame = _answer_with_the_shared_lane_hung(lambda context: handle_request({
        "jsonrpc": "2.0", "id": "req-pending", "params": {},
        "method": "runtime.operator.conversation.history.pending"}, context))
    # MUTATION: give the call ``_inspect_off_reader`` in ``operator_history._CALLS`` and this reddens (None: it waited).
    assert frame is not None and frame["id"] == "req-pending", frame
    assert frame["result"] == {"pending": None}, frame


def test_a_job_says_what_it_computed_what_it_waited_and_what_its_answer_took_to_write():
    """Waiting inside a job is not computing, and a slow reader of the answer is neither."""

    import time

    from agent_runtime.serve_process.frames import _emit_deferred_reply

    pool, said = RequestPool(1), []
    pool.rollup.record = lambda *record, now: said.append(record)

    class _SlowReader:
        def emit(self, _frame) -> None:
            time.sleep(0.12)

    def build() -> dict:
        until = time.thread_time() + 0.04
        while time.thread_time() < until:
            pass
        time.sleep(0.06)
        return {}

    try:
        pool.submit_read(_emit_deferred_reply, build, _SlowReader(), label="list", origin="test").result(5)
    finally:
        pool.shutdown()
    ((lane, label, origin, queue_ms, run_ms, cpu_ms, write_ms),) = said
    assert (lane, label, origin) == ("read", "list", "test") and queue_ms >= 0
    # MUTATION: read the thread's clock after the answer is written, or take the answer's writing for work.
    assert 40 <= cpu_ms <= run_ms - 55 and write_ms >= 115, (run_ms, cpu_ms, write_ms)
