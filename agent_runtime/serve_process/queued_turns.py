"""The serve's half of the busy-root send queue: stream a queued turn like a sent one.

A directly sent turn streams on its own request: every line the handler prints —
the protocol-v2 chat frames, then ``chat.final`` — reaches the requester as
``{"id": <rid>, "event": "line", "line": ...}``, and the request ends with
``{"id": <rid>, "event": "exit", "code": ...}``. A queued turn
(``agent_runtime.chat_turn.engine.chat_root_send_runner``) has no request left: its own ended with
the "queued" answer. So it runs under a request id of its own,
``queued:<client_message_id>``, and its frames — the same frames, through the
same stdout proxy — go out on the CONTROL channel the settle push uses (the stdio
frame writer when a launcher reads it, and a broadcast to every authenticated
loopback connection). The chat frames carry ``client_message_id`` / ``turn_id``,
which is what ties them to the message the launcher shows as queued.
Contract: ``docs/agent-runtime-harness/archive/busy-root-queue-2026-10-10.md``.
"""

from __future__ import annotations

import contextlib
import functools
from typing import Any, Iterator

from agent_runtime.serve_process.frames import _request_id, _request_sink
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

__all__ = ["QueuedTurnStream", "queued_turn_runner_policy", "start_realmless_fold_ticker",
           "start_serve_scheduler",
           "start_serve_work_engine"]


class _ControlSink:
    """A request sink whose frames go out on the serve's control channel, and to the
    paired device that sent the send (``queued_turn_origin.queued_turn_peer``)."""

    __slots__ = ("_peer", "_session")

    def __init__(self, session: Any, peer: Any = None) -> None:
        self._session = session
        self._peer = peer

    def emit(self, frame: dict[str, Any]) -> None:
        """The control channel: stdio when a launcher can be reading it (not detached, not ``--service``,
        whose stdio is the launcher's ``DEVNULL``) and a broadcast to every socket connection. The gateway
        door is excluded on purpose; the paired device that sent the send is told directly."""

        session = self._session
        if not session.service and not getattr(session.frames, "detached", False):
            try:
                session.frames.emit(frame)
            except Exception:
                pass
        with session.lane_lock:
            server = session.socket_server
        if server is not None:
            try:
                server.broadcast(frame)
            except Exception:
                pass
        if self._peer is not None:
            self._peer.emit(frame)


class QueuedTurnStream:
    """One queued turn's stream: its request id, its sink, its terminal frames, and the
    ``TurnRequest`` the turn runs as (set once the stream's frames are bound)."""

    def __init__(self, session: Any, rid: str, peer: Any = None) -> None:
        self.session = session
        self.rid = rid
        self.sink = _ControlSink(session, peer)
        self.request: Any = None

    def finish(self, exit_code: int, payload: dict | None) -> None:
        # The handler hands its terminal payload to the door's sink instead of
        # printing it, so ``chat.final`` is printed here — through the same
        # proxy, in this request's context — exactly once.
        if isinstance(payload, dict):
            from agent_runtime.chat_turn import emit_chat_final

            emit_chat_final(payload)
        self.session.stdout_proxy.flush_request(self.rid)
        self.session.stderr_proxy.flush_request(self.rid)
        self.sink.emit({"id": self.rid, "event": "exit", "code": int(exit_code)})


@contextlib.contextmanager
def _queued_turn_stream(session: Any, entry: Any) -> Iterator[QueuedTurnStream]:
    from agent_runtime.chat_turn import TurnRequest, queued_request_id
    from agent_runtime.chat_tools import bind_launcher_link, reset_launcher_link
    from agent_runtime.serve_process.queued_turn_origin import queued_turn_link, queued_turn_peer, send_origin

    rid = queued_request_id(entry.client_message_id)
    stream = QueuedTurnStream(session, rid, queued_turn_peer(session, entry))
    rid_token = _request_id.set(stream.rid)
    sink_token = _request_sink.set(stream.sink)
    link_token = bind_launcher_link(queued_turn_link(session, entry))
    try:
        # Read after the binding, so the turn's request is exactly what the turn used to read from it.
        stream.request = TurnRequest(stream.rid, send_origin())
        yield stream
    finally:
        reset_launcher_link(link_token)
        _request_sink.reset(sink_token)
        _request_id.reset(rid_token)


def _work_settled(session: Any, entry: Any, exit_code: int, payload: dict | None) -> None:
    from agent_runtime.running_work import reply_to_sender

    # An agent request's turn: its answer goes back to the sender as one queued reply.
    # MUTATION: drop this call and test_a_request_reaches_its_target_and_its_reply_reaches_the_sender_once reddens.
    if reply_to_sender(entry, exit_code, payload):
        return
    executor = getattr(session, "work_executor", None)
    if executor is not None:
        executor.settled(entry, exit_code, payload)


def queued_turn_runner_policy(session: Any) -> Any:
    """The runner policy a serve starts its queued-send runner with.

    ``on_settle`` answers an agent request's settle with its reply to the sender, and hands every other
    terminal settle to the serve's Work executor when one was built (:func:`start_serve_work_engine`);
    it reads ``session.work_executor`` at settle time.
    """

    from agent_runtime.chat_turn import RunnerPolicy

    return RunnerPolicy(
        stream=lambda entry: _queued_turn_stream(session, entry),
        on_settle=lambda entry, exit_code, payload: _work_settled(session, entry, exit_code, payload),
    )


def _build_batch_dispatcher(session: Any) -> None:
    """The batch dispatcher over the serve's executor (dispatcher plan §3, B2; lanes in worktrees, B5): its
    lane executor hears every settle of the serve's persona-turn executor and reports the batch's. Kept on
    ``session.batch_dispatcher`` for the scheduler's ``StartBatch`` door (:func:`_start_batch_door`) and the
    scheduler's tick, which advances owned batches (:func:`start_serve_scheduler`)."""

    from agent_runtime.install_roots import runs_here

    if not runs_here("agent_runtime.work.boards.batch"):
        return
    from agent_runtime.work import default_dispatcher

    session.batch_dispatcher = default_dispatcher(persona=session.work_executor)


def _start_batch_door(session: Any) -> Any:
    """A ``StartBatch`` fire starts the plan through the serve's dispatcher as a SCHEDULED start (the
    dispatcher refuses ``automation_off`` below ``start``); None — ``door_unbound`` — without one."""

    dispatcher = getattr(session, "batch_dispatcher", None)
    if dispatcher is None:
        return None
    return lambda action: {"batch": dispatcher.start(action.workspace_id, action.plan_id, scheduled=True).wire()}


def start_serve_work_engine(session: Any) -> Any:
    """Build the serve's Work executor (work plan §6.3) and the row door its schedule fires call; nothing ticks.

    A claim starts its agent's turn on ``session.work_executor`` (the RPC context's ``work_executor`` door) and a
    schedule fire through the scheduler started here, on ``session.start_row`` (``work.fire_row`` bound to the
    executor and the boards) (RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-
    RUN-RECORDS). The messaging lane (``messaging.serve_lane``) starts last, on the same executor, where it runs.

    The executor starts on every install: they carry chat goals too (a direct turn's goal settle, a judge
    ``wait``'s wake on the queued-send runner's pass) and a phone keeps those. Each step over a module a bundle
    profile switches off asks ``module_presence.runs_here``. On a phone the row door is handed no board sync
    (``work.boards.serve_hooks.engine_hooks``), and the batch dispatcher, the brains' remote check and the
    messaging bridge are not built (RT-FU-A-PHONE-RUNS-A-FEATURE-ONLY-WHEN-ITS-PROFILE-SWITCHES-IT-ON). Returns
    the executor.
    """

    from agent_runtime.chat_tools import shipped
    from agent_runtime.install_roots import batch_dispatcher_runs_here, runs_here
    from agent_runtime.work import engine_hooks, fire_row, home_scope
    from agent_runtime.work import PersonaTurnExecutor

    home = getattr(session, "serve_request_home", None)
    with home_scope(home):
        session.work_executor = PersonaTurnExecutor(draining=lambda: session.drain_state is not None)
        # MUTATION: back to shipped("agent_runtime.work.boards.batch") and the phone closure check in
        # test_phone_bundle_turn_closure's work-engine case reddens; to a presence probe of the dispatcher's
        # modules and test_feature_gates_ask_the_profile's serve-start case reddens.
        if batch_dispatcher_runs_here():
            _build_batch_dispatcher(session)
        session.start_row = functools.partial(fire_row, session.work_executor, **engine_hooks())
    start_serve_scheduler(session)
    if shipped("agent_runtime.chats.workspace_shared.workspace_chat_fold"):
        # A realm-less workspace's shared chats ride no realm pull (RT-PROJECT-CHAT-FOLD-REALMLESS).
        start_realmless_fold_ticker(stop_event=session.liveness_stop, home=home)
    if runs_here("agent_runtime.messaging.platforms"):  # both bundle manifests switch it off (p10-messaging §2.6)
        from agent_runtime.messaging import start_messaging_bridge

        start_messaging_bridge(session)
    return session.work_executor


def start_serve_scheduler(session: Any) -> Any:
    """Tick the serve's ``ServeTickScheduler`` (dispatcher plan §2.3, B4) on the Work executor.

    Started with the Work executor, so a fire queues through the same executor whose settles the runner
    reports; it fires nothing once the drain begins. Its tick also advances the batches this machine owns
    (``BatchDispatcher.tick``, which rode the old Work engine's tick until that went). Returns the scheduler.
    """

    from agent_runtime.work import home_scope
    from agent_runtime.work import ServeTickScheduler, scheduler_hooks, start_schedule_ticker

    home = getattr(session, "serve_request_home", None)
    with home_scope(home):
        session.scheduler = ServeTickScheduler(executor=session.work_executor,
                                               start_batch=_start_batch_door(session),
                                               start_row=getattr(session, "start_row", None),
                                               can_dispatch=lambda: session.drain_state is None,
                                               **scheduler_hooks())
    dispatcher = getattr(session, "batch_dispatcher", None)
    session.scheduler_thread = start_schedule_ticker(stop_event=session.liveness_stop, scheduler=session.scheduler,
                                                     home=home, on_tick=dispatcher.tick if dispatcher else None)
    return session.scheduler


def start_realmless_fold_ticker(*, stop_event: Any, interval_s: float | None = None, home: Any = None) -> Any:
    """Fold this namespace's realm-less shared workspaces every ``interval_s`` on a daemon thread until ``stop_event``.

    ``agent_runtime.chats.workspace_shared.workspace_chat_fold.fold_realmless_workspaces`` is the tick (bounded, round-robin); the
    cursor lives in this loop, never in a module. A failed tick is logged, never fatal; ``home`` is the
    serve's request home, bound around every tick like the schedule ticker's.
    """

    import logging

    from agent_runtime.chats import REALMLESS_FOLD_TICK_S, fold_realmless_workspaces
    from agent_runtime.work import home_scope

    wait = REALMLESS_FOLD_TICK_S if interval_s is None else interval_s

    def _loop() -> None:
        cursor = 0
        while not stop_event.wait(wait):
            try:
                with home_scope(home):
                    cursor = int(fold_realmless_workspaces(cursor=cursor).get("next_cursor") or 0)
            except Exception:
                logging.getLogger(__name__).warning("realm-less workspace chat fold failed", exc_info=True)

    return start_serve_thread(_loop, name="harness-workspace-chat-fold")
