"""The serve's queued-send runner: run each idle root's waiting send.

Owner ruling 2026-10-10 (``docs/agent-runtime-harness/archive/busy-root-queue-2026-10-10.md``):
an operator send to a busy chat root is queued (``chat_root_send_queue``) and runs
after the current turn, in arrival order per root. This is the half that runs it:
a dispatcher thread in every serve hands the HEAD entry of each root whose
chat-root lease is free to a bounded worker pool — one turn at a time per root,
roots independent of each other — which runs it as a real mission-chat turn
through the door
(``mission_chat_door.run_mission_chat_turn``),
tells the serve's Work executor its settle (:attr:`RunnerPolicy.on_settle`) and deletes the entry; the turn's own END
event (``persona_chat.turn_ended``) tells Eternia. When the serve supplies a stream
(:attr:`RunnerPolicy.stream`), the turn runs STREAMED, so its frames reach the
launcher the way a directly sent turn's do.

Every run says who asked for it (coordinator ruling, row
``RT-PKG-A-CHAT-TURNS-ADMIT-RUN-AND-SETTLE-LIVE-IN-THE-CHAT-TURN-FEATURE``): a streamed turn runs under
the request its stream names (:attr:`TurnStream.request`, built by the serve from the frames it binds
for the turn); an unstreamed one under :meth:`TurnRequest.unserved`.

A run that loses the lease to a newer turn comes back "queued" (the enqueue
converges on its own entry) and stays the head. An entry left ``running`` by a
serve that died is run again at the next boot: the turn journal dedupes the
``client_message_id`` (a replay of a committed reply, or ``chat_turn_may_have_run``), so
it is never a second turn.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, ContextManager, Protocol

import agent_runtime.chat_turn.engine.chat_root_send_queue as queue
from agent_runtime.chat_turn.engine.send_runner_wake import WAKE, wake_queued_send_runner
from agent_runtime.chat_turn.engine.turn_request import TurnRequest
from agent_runtime.chats import chat_root_is_busy
from agent_runtime.install_roots import session_owner_chats

__layer__ = "lanes"

logger = logging.getLogger(__name__)

#: How often the runner looks for a freed root when nothing woke it.
RUNNER_TICK_SECONDS = 1.0
#: The stream's request id prefix: the turn was not a serve request, so it is
#: named after the message it runs.
SETTLE_REQUEST_PREFIX = "queued:"
#: Roots whose queued turns may run at the same time. One turn per root always.
MAX_CONCURRENT_ROOTS = 4
#: The owner the busy check names while it probes a root for the runner.
QUEUED_SEND_PROBE_OWNER = "queued-send-probe"

def _root_is_idle(root_session_id: str) -> bool:
    return not chat_root_is_busy(root_session_id, probe_owner=QUEUED_SEND_PROBE_OWNER)


def _run_turn(args: Any, request: TurnRequest) -> tuple[int, dict | None]:
    from agent_runtime.chat_turn.engine.mission_chat_door import run_mission_chat_turn

    return run_mission_chat_turn(args, request=request)


class TurnStream(Protocol):
    """Where a streamed queued turn's frames go (the serve's control channel)."""

    #: Who the streamed turn runs as: the serve request the stream binds and the send's origin.
    request: TurnRequest

    def finish(self, exit_code: int, payload: dict | None) -> None:
        """Emit the turn's terminal frames: ``chat.final`` and the ``exit``."""


def queued_request_id(client_message_id: str) -> str:
    return f"{SETTLE_REQUEST_PREFIX}{client_message_id}"


@dataclass(frozen=True)
class RunnerPolicy:
    """The runner's seams, injected: is the root free, run one turn, and — when
    the host has a transport — the stream a turn's frames go to."""

    root_is_idle: Callable[[str], bool] = _root_is_idle
    #: ``(args, request)`` -> ``(exit_code, payload)``: one turn, run as *request*.
    run_turn: Callable[[Any, TurnRequest], tuple[int, dict | None]] = _run_turn
    stream: Callable[[queue.QueuedSend], ContextManager[TurnStream]] | None = None
    #: Told once per TERMINAL settle (never for a "queued" answer):
    #: ``(entry, exit_code, payload)``. The serve answers an agent request's and a platform message's settle here
    #: (``serve_process/queued_turns.py::_work_settled``).
    on_settle: Callable[[queue.QueuedSend, int, dict | None], None] | None = None

    #: One pass over what is owed between chats on the session owner, given the pool's ``submit``: this runner's whole
    #: work while they run there.
    on_owner: Callable[[Callable[..., Any]], None] | None = None


DEFAULT_RUNNER_POLICY = RunnerPolicy()


def _run_entry(entry: queue.QueuedSend, policy: RunnerPolicy) -> None:
    root, cmid = entry.root_session_id, entry.client_message_id
    queue.mark(root, cmid, state=queue.STATE_RUNNING)
    try:
        exit_code, payload = _run_streamed(entry, policy)
    except Exception as exc:
        # A turn that raises settles on this first raise: its failure is the agent loop's, and the journal
        # already answers ``chat_turn_may_have_run`` (RT-SM-A-QUEUED-TURN-THAT-RAISES-SETTLES-ON-THE-FIRST-RAISE).
        # MUTATION: re-queue the entry here and test_busy_root_send_queue's "settles on the first raise" reddens.
        logger.warning("queued send %s raised: %s", cmid, type(exc).__name__, exc_info=True)
        _tell_settled(policy, entry, 2, None)
        queue.remove(root, cmid)
        return
    if (payload or {}).get("queued") is True:
        # A newer turn took the lease between the probe and the run; the enqueue
        # converged on this entry, which stays the head for the next pass.
        queue.mark(root, cmid, state=queue.STATE_QUEUED)
        return
    _tell_settled(policy, entry, int(exit_code), payload)
    queue.remove(root, cmid)


def _tell_settled(policy: RunnerPolicy, entry: queue.QueuedSend, exit_code: int, payload: dict | None) -> None:
    """``policy.on_settle`` after a terminal settle; its failure is logged, never the runner's."""

    if policy.on_settle is None:
        return
    try:
        policy.on_settle(entry, exit_code, payload)
    except Exception:
        logger.warning("on_settle for queued send %s failed", entry.client_message_id, exc_info=True)


def _run_streamed(entry: queue.QueuedSend, policy: RunnerPolicy) -> tuple[int, dict | None]:
    if policy.stream is None:
        return policy.run_turn(_turn_args(entry, stream=False), TurnRequest.unserved())
    with policy.stream(entry) as stream:
        # MUTATION: run it as TurnRequest.unserved() and test_busy_root_send_queue's
        # test_a_queued_send_gets_the_same_app_function_tools_as_a_direct_send reddens (request id None).
        exit_code, payload = policy.run_turn(_turn_args(entry, stream=True), stream.request)
        if (payload or {}).get("queued") is not True:
            stream.finish(int(exit_code), payload)
        return exit_code, payload


def _turn_args(entry: queue.QueuedSend, *, stream: bool) -> SimpleNamespace:
    args = SimpleNamespace(**entry.args)
    args.session_id = entry.root_session_id
    args.client_message_id = entry.client_message_id
    # The root was resolved when the send was accepted; a queued turn never mints.
    args.new_session = False
    # Streamed exactly as a direct send is when the host gave it a stream; the
    # terminal payload still comes back through the door's sink for the Work executor.
    args.stream = stream
    args.json = True
    setattr(args, queue.QUEUED_RUN_ARG, True)
    return args


class QueuedSendRunner:
    """Dispatch each idle root's head to a bounded pool; roots never wait on each other.

    A root with a turn in a worker is skipped until that worker ends, so a root
    runs one queued turn at a time and in its arrival order, while a long turn
    on one root holds no other root back (up to ``max_workers`` roots at once).
    """

    def __init__(
        self,
        policy: RunnerPolicy | None = None,
        *,
        home: Path | str | None = None,
        max_workers: int = MAX_CONCURRENT_ROOTS,
    ) -> None:
        self.policy = policy or DEFAULT_RUNNER_POLICY
        self.home = home
        self._pool = ThreadPoolExecutor(
            max_workers=max(1, int(max_workers)), thread_name_prefix="harness-serve-queued-send"
        )
        #: root -> the client message id its worker is running.
        self._active: dict[str, str] = {}
        self._lock = threading.Lock()
        self.thread: threading.Thread | None = None

    def dispatch_once(self) -> dict[str, int]:
        """Hand every idle, unoccupied root's head to a worker. Never raises."""

        tally = {"dispatched": 0, "busy": 0, "occupied": 0}
        # MUTATION: drop this and test_no_route_starts_an_old_engine_turn's waiting send is refused and lost.
        if session_owner_chats():  # what waited before the switch stays in its file: a refused entry is dropped
            if self.policy.on_owner is not None:
                with self._home():
                    self.policy.on_owner(self._in_background)
            return tally
        try:
            with self._home():
                roots = queue.roots_with_entries()
        except Exception:
            logger.warning("queued-send runner could not read the queue", exc_info=True)
            return tally
        for root in roots:
            with self._lock:
                if root in self._active:
                    tally["occupied"] += 1
                    continue
            try:
                with self._home():
                    entry = queue.head(root)
                    idle = entry is not None and self.policy.root_is_idle(entry.root_session_id)
            except Exception:
                logger.warning("queued send on root %s could not be probed", root, exc_info=True)
                continue
            if entry is None:
                continue
            if not idle:
                tally["busy"] += 1
                continue
            with self._lock:
                self._active[root] = entry.client_message_id
            future = self._pool.submit(self._work, entry)
            # A future cancelled by shutdown never reaches ``_work``'s release.
            future.add_done_callback(
                lambda done, root=root: done.cancelled() and self._release(root)
            )
            tally["dispatched"] += 1
        return tally

    def _in_background(self, call: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        def run() -> None:
            try:
                with self._home():
                    call(*args, **kwargs)
            except Exception:
                logger.warning("a call for the session owner's requests failed", exc_info=True)

        self._pool.submit(run)

    def busy_roots(self) -> set[str]:
        with self._lock:
            return set(self._active)

    def inflight_request_ids(self) -> list[str]:
        """The ``queued:<client_message_id>`` of every turn a worker is running.

        The serve's drain counts these as chat turns in flight, so a drain never
        recycles the process over a queued turn it is still running.
        """

        with self._lock:
            return sorted(queued_request_id(cmid) for cmid in self._active.values())

    def _release(self, root: str) -> None:
        with self._lock:
            self._active.pop(root, None)

    def shutdown(self, *, wait: bool = False) -> None:
        self._pool.shutdown(wait=wait, cancel_futures=True)

    def _work(self, entry: queue.QueuedSend) -> None:
        try:
            with self._home():
                _run_entry(entry, self.policy)
        except Exception:
            logger.warning("queued send %s could not run", entry.client_message_id, exc_info=True)
        finally:
            self._release(entry.root_session_id)
            wake_queued_send_runner()  # the root is free: its next send may go

    def _home(self) -> ContextManager[None]:
        if self.home is None:
            return contextlib.nullcontext()
        from agent_runtime.install_roots import process_home_scope

        return process_home_scope(self.home)


def start_queued_send_runner(
    *,
    stop_event: threading.Event,
    home: Path | str | None = None,
    tick_seconds: float = RUNNER_TICK_SECONDS,
    policy: RunnerPolicy | None = None,
    max_workers: int = MAX_CONCURRENT_ROOTS,
) -> QueuedSendRunner:
    """Run the dispatcher on a daemon thread until *stop_event* is set.

    Returns the runner (its dispatcher thread is ``runner.thread``): the serve's
    drain reads :meth:`QueuedSendRunner.inflight_request_ids` from it.

    *home* is the serve's request home, captured at boot and bound for every
    read and every worker, so the queue is read and written where the serve's
    requests look — never
    wherever a persona turn has mirrored ``HERMES_HOME`` to. *policy* carries
    the serve's stream, so queued turns stream on its control channel.
    """

    runner = QueuedSendRunner(policy, home=home, max_workers=max_workers)

    def _loop() -> None:
        try:
            while not stop_event.is_set():
                WAKE.clear()  # before the pass, so a wake during it is not lost
                try:
                    runner.dispatch_once()
                except Exception:  # pragma: no cover - the dispatcher must never die
                    logger.warning("queued-send pass failed", exc_info=True)
                WAKE.wait(tick_seconds)
        finally:
            runner.shutdown(wait=False)

    thread = threading.Thread(target=_loop, name="harness-serve-queued-sends", daemon=True)
    runner.thread = thread
    thread.start()
    return runner
