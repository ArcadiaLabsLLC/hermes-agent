"""h-pool-starve: a chat turn never queues behind requests parked on the shared lane, and a
re-sent turn runs one handler.

Live case (2026-10-06 12:04, base agent.log): the boot build's worker (generation 1)
never answered and was given up at the 120 s timeout; four ``harness stream``
hydrates parked on that build held the four pool workers, Neko turn ``b00deebf``
queued 24 s (``queue_ms=24111``), the launcher re-sent it, and the original then ran
a second handler (anchored 12:04:47.297 beside the re-send's 12:04:45.700).
"""

from __future__ import annotations

import logging
import threading
from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import turn_activity
from hermes_cli.harness_parts.serve.argv_lane import _ArgvRequest
from hermes_cli.harness_parts.serve.lanes import ArgvLanes, submit_accepted
from hermes_cli.harness_parts.serve.request_pool import RequestPool, TurnClaims
from agent_runtime.serve import TurnRequesters


def _messages(caplog, prefix: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(prefix)]


def _fields(message: str) -> dict[str, str]:
    return dict(token.split("=", 1) for token in message.split() if "=" in token)


# ── the cold worker: a grandchild never inherits the request pipe ─────────────


# ── the cold worker: silent or idle is given up in seconds ────────────────────


# ── the pool: a chat turn has a lane the parked riders cannot take ────────────


def _session(dispatch, pool):
    frames: list = []
    session = SimpleNamespace(
        inflight_lock=threading.RLock(), inflight={}, inflight_futures={}, drain_state=None,
        pool=pool, turn_claims=TurnClaims(),
        turn_requesters=TurnRequesters(),
        frames=SimpleNamespace(emit=frames.append), dispatch=dispatch,
        serve_request_home=None, read_cache=None,
        stdout_proxy=SimpleNamespace(
            flush_request=lambda rid: None,
            begin_capture=lambda rid, keep_last=None: None,
            end_capture=lambda rid: [],
        ),
        stderr_proxy=SimpleNamespace(flush_request=lambda rid: None),
        # The settle push records a chat turn's settle in ``_reply_exit``; this
        # fake's subject is the pool, so the record is a no-op here.
        _record_turn_settle=lambda request, lines, code, **_kw: None,
        _owner_of=lambda connection: "stdio",
        _bind_launcher_link=lambda request, sink: None,
    )
    for name in ("_run", "_execute_request", "_dispatch_guarded", "_reply_exit", "_refuse_duplicate_turn"):
        setattr(session, name, getattr(ArgvLanes, name).__get__(session))
    return session, frames


@pytest.mark.timeout(60)
def test_four_parked_riders_do_not_delay_a_chat_turns_anchor(caplog):
    caplog.set_level(logging.INFO, logger=turn_activity.__name__)
    build_done = threading.Event()
    anchored = threading.Event()
    parked = threading.Semaphore(0)

    def dispatch(argv):
        if argv[1] == "rider":  # a shared-lane rider, parked on slow work
            parked.release()
            build_done.wait(30)
            return 0
        with turn_activity.admitted_turn():
            anchored.set()
        return 0

    pool = RequestPool(4)
    session, _frames = _session(dispatch, pool)
    try:
        for index in range(4):
            submit_accepted(pool, session._run, _ArgvRequest(f"ride-{index}", ["harness", "rider"]))
        for _ in range(4):
            assert parked.acquire(timeout=10), "a rider never reached a worker"
        ArgvLanes._spawn_chat_turn(
            session, SimpleNamespace(emit=_frames.append), None, "chat-turn-1",
            ["harness", "mission-chat", "message", "--client-message-id", "m-1"], "",
        )
        assert anchored.wait(5), "the chat turn queued behind the parked riders"
    finally:
        build_done.set()
        pool.shutdown(wait=True)
    receipt = _messages(caplog, "chat_turn_accept_to_anchor request=chat-turn-1 ")
    assert receipt and int(_fields(receipt[0])["queue_ms"]) < 1000, receipt


@pytest.mark.timeout(60)
def test_a_re_sent_turn_runs_one_handler(caplog):
    caplog.set_level(logging.INFO)
    first_running = threading.Event()
    finish = threading.Event()
    handlers: list[str] = []

    def dispatch(argv):
        handlers.append(argv[-1])
        first_running.set()
        finish.wait(10)
        return 0

    pool = RequestPool(4)
    session, frames = _session(dispatch, pool)
    argv = ["harness", "mission-chat", "message", "--message", "hi", "--client-message-id", "send-b00d"]
    try:
        # The launcher's re-send (argv lane) reaches a worker first ...
        resend = _ArgvRequest("req-9", argv + ["resend"])
        submit_accepted(pool, session._run, resend)
        assert first_running.wait(5)
        # ... and the original method-lane presentation reaches one while it runs.
        original = _ArgvRequest("chat-8920", argv + ["original"])
        session._run(original)
    finally:
        finish.set()
        pool.shutdown(wait=True)
    assert handlers == ["resend"], handlers
    refused = [f for f in frames if f.get("id") == "chat-8920" and f.get("event") == "error"]
    assert refused and refused[0]["error"] == "chat_turn_duplicate_in_flight"
    exits = [f for f in frames if f.get("id") == "chat-8920" and f.get("event") == "exit"]
    assert exits and exits[0]["code"] == 2
    receipt = _messages(caplog, "chat_turn_duplicate_refused ")
    assert receipt and _fields(receipt[0])["twin"] == "req-9"
    # The claim ends with its turn: a later presentation is the journal's to answer.
    finish.set()
    later_pool = RequestPool(1)
    session.pool = later_pool
    try:
        session._run(_ArgvRequest("req-10", argv + ["later"]))
    finally:
        later_pool.shutdown(wait=True)
    assert handlers == ["resend", "later"]
