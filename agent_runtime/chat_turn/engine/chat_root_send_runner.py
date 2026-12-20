"""The serve's queued-send runner: run each idle root's waiting send, record its settle.

Owner ruling 2026-10-10 (``docs/agent-runtime-harness/archive/busy-root-queue-2026-10-10.md``):
an operator send to a busy chat root is queued (``chat_root_send_queue``) and runs
after the current turn, in arrival order per root. This is the half that runs it:
a dispatcher thread in every serve hands the HEAD entry of each root whose
chat-root lease is free to a bounded worker pool — one turn at a time per root,
roots independent of each other — which runs it as a real mission-chat turn
through the door
(``mission_chat_door.run_mission_chat_turn``, the dispatch drain's forge path),
records the turn's settle in ``chat_turn_settles`` — the serve's pusher sends it as
``turn_settled`` — and deletes the entry. When the serve supplies a stream
(:attr:`RunnerPolicy.stream`), the turn runs STREAMED, so its frames reach the
launcher the way a directly sent turn's do.

Every run says who asked for it (coordinator ruling, row
``RT-PKG-A-CHAT-TURNS-ADMIT-RUN-AND-SETTLE-LIVE-IN-THE-CHAT-TURN-FEATURE``): a streamed turn runs under
the request its stream names (:attr:`TurnStream.request`, built by the serve from the frames it binds
for the turn); an unstreamed one, and a lane entry's, under :meth:`TurnRequest.unserved`.

A run that loses the lease to a newer turn comes back "queued" (the enqueue
converges on its own entry) and stays the head. An entry left ``running`` by a
serve that died is run again at the next boot: the turn journal dedupes the
``client_message_id`` (a replay of a committed reply, or ``chat_turn_may_have_run``), so
it is never a second turn.

An entry whose origin names an :class:`EntryLane` (:data:`ORIGIN_LANES`: a finished
dispatch's delivery, ``chat_root_send_queue.DISPATCH_ORIGIN_KEY``) is another
feature's send riding the same queue: the lane builds its turn and settles it, the
turn runs unstreamed with no ``turn_settled`` push and no ``on_settle``, and its root
must also show no turn in flight in the turn journal — a dead turn with a free lease
is not stacked on. A failed lane turn goes to the back of its root's queue and waits
:data:`LANE_RETRY_SECONDS` before its next start; the lane's own cap ends it.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, ContextManager, Mapping, Protocol

from hermes_time import now

import agent_runtime.chat_turn.engine.chat_root_send_queue as queue
from agent_runtime.chat_turn.engine.chat_turn_settles import TurnOutcome, outcome_from_payload, record_settle
from agent_runtime.running_work import DispatchDeliveryLane
from agent_runtime.chat_turn.engine.mission_chat_outcome import ChatErrorKind
from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_records
from agent_runtime.chat_turn.engine.mission_chat_turns.states import INFLIGHT_TURN_STATES
from agent_runtime.chat_turn.engine.send_runner_wake import WAKE, wake_queued_send_runner
from agent_runtime.chat_turn.engine.turn_request import TurnRequest
from agent_runtime.chats import chat_root_is_busy

__layer__ = "lanes"

logger = logging.getLogger(__name__)

#: How often the runner looks for a freed root when nothing woke it.
RUNNER_TICK_SECONDS = 1.0
#: A run that RAISES (never a refused or failed turn — those settle) is retried
#: this many times, then settled ``chat_turn_may_have_run`` and removed.
MAX_RUN_EXCEPTIONS = 3
#: The settle's ``request_id`` prefix, and the stream's request id: the turn was
#: not a serve request, so it is named after the message it runs.
SETTLE_REQUEST_PREFIX = "queued:"
#: Roots whose queued turns may run at the same time. One turn per root always.
MAX_CONCURRENT_ROOTS = 4
#: The owner the busy check names while it probes a root for the runner.
QUEUED_SEND_PROBE_OWNER = "queued-send-probe"
#: How long a lane entry whose turn failed waits before its next start.
LANE_RETRY_SECONDS = 5.0

def _root_is_idle(root_session_id: str) -> bool:
    return not chat_root_is_busy(root_session_id, probe_owner=QUEUED_SEND_PROBE_OWNER)


def _no_turn_in_flight(root_session_id: str) -> bool:
    """The turn journal shows no turn in flight on this root. A turn whose executor died leaves
    the lease free while its record stays in flight; an unreadable journal proves nothing (False)."""

    try:
        records = mission_chat_turn_records(session_id=root_session_id)
    except Exception:
        logger.debug("turn journal of root %s unreadable", root_session_id, exc_info=True)
        return False
    return not any(str((record or {}).get("state") or "") in INFLIGHT_TURN_STATES for record in records or [])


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


class EntryLane(Protocol):
    """Another feature's send riding the queue: it builds the turn and owns the settle."""

    def turn_args(self, entry: queue.QueuedSend) -> dict[str, Any] | None:
        """The turn's arguments as the entry starts, or None: the entry is spent and removed unrun."""

    def settled(self, entry: queue.QueuedSend, exit_code: int, payload: dict | None) -> bool:
        """The turn ended (``payload`` None when it raised); True removes the entry, False retries it."""

    def lost_race(self, entry: queue.QueuedSend) -> None:
        """The turn answered "queued": another turn took the root first, so the start did not count."""


#: Origin key -> the lane that runs entries naming it (:data:`chat_root_send_queue.ORIGIN_ARG`).
ORIGIN_LANES: Mapping[str, EntryLane] = {queue.DISPATCH_ORIGIN_KEY: DispatchDeliveryLane()}


def entry_lane(entry: queue.QueuedSend, lanes: Mapping[str, EntryLane]) -> EntryLane | None:
    origin = entry.args.get(queue.ORIGIN_ARG)
    if not isinstance(origin, dict):
        return None
    return next((lane for key, lane in lanes.items() if origin.get(key)), None)


@dataclass(frozen=True)
class RunnerPolicy:
    """The runner's seams, injected: is the root free, run one turn, and — when
    the host has a transport — the stream a turn's frames go to."""

    root_is_idle: Callable[[str], bool] = _root_is_idle
    #: ``(args, request)`` -> ``(exit_code, payload)``: one turn, run as *request*.
    run_turn: Callable[[Any, TurnRequest], tuple[int, dict | None]] = _run_turn
    stream: Callable[[queue.QueuedSend], ContextManager[TurnStream]] | None = None
    #: Told once per TERMINAL settle, after it is recorded (never for a "queued" answer):
    #: ``(entry, exit_code, payload)``. The serve's Work executor reads its runs' endings here
    #: (``agent_runtime/work/boards/work_store/persona_turn.py::PersonaTurnExecutor.settled``).
    on_settle: Callable[[queue.QueuedSend, int, dict | None], None] | None = None
    #: The lanes by origin key, and the journal half of a lane entry's idle check.
    lanes: Mapping[str, EntryLane] = field(default_factory=lambda: ORIGIN_LANES)
    #: Run after every dispatcher pass, under the runner's home; its failure is logged, never the runner's. The
    #: serve hangs the parked chat-goal waker here (``queued_turns._parked_goal_waker``).
    on_pass: Callable[[], None] | None = None
    no_turn_in_flight: Callable[[str], bool] = _no_turn_in_flight


DEFAULT_RUNNER_POLICY = RunnerPolicy()


def _run_entry(entry: queue.QueuedSend, policy: RunnerPolicy) -> None:
    lane = entry_lane(entry, policy.lanes)
    if lane is not None:
        _run_lane_entry(entry, lane, policy)
        return
    root, cmid = entry.root_session_id, entry.client_message_id
    queue.mark(root, cmid, state=queue.STATE_RUNNING)
    try:
        exit_code, payload = _run_streamed(entry, policy)
    except Exception as exc:
        attempts = entry.attempts + 1
        logger.warning("queued send %s raised (attempt %d)", cmid, attempts, exc_info=True)
        if attempts < MAX_RUN_EXCEPTIONS:
            queue.mark(root, cmid, state=queue.STATE_QUEUED, attempts=attempts)
            return
        _settle(entry, 2, TurnOutcome(
            session_id=root,
            turn_id=cmid,
            refusal_class=str(ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN),
            summary=f"the queued turn raised {attempts} times: {type(exc).__name__}",
        ))
        _tell_settled(policy, entry, 2, None)
        queue.remove(root, cmid)
        return
    if (payload or {}).get("queued") is True:
        # A newer turn took the lease between the probe and the run; the enqueue
        # converged on this entry, which stays the head for the next pass.
        queue.mark(root, cmid, state=queue.STATE_QUEUED)
        return
    _settle(entry, int(exit_code), outcome_from_payload(payload))
    _tell_settled(policy, entry, int(exit_code), payload)
    queue.remove(root, cmid)


def _run_lane_entry(entry: queue.QueuedSend, lane: EntryLane, policy: RunnerPolicy) -> None:
    root, cmid = entry.root_session_id, entry.client_message_id
    try:
        stated = lane.turn_args(entry)
    except Exception:
        logger.warning("queued %s send %s could not start", type(lane).__name__, cmid, exc_info=True)
        _retry_later(entry)
        return
    if stated is None:
        queue.remove(root, cmid)
        return
    queue.mark(root, cmid, state=queue.STATE_RUNNING)
    args = SimpleNamespace(**{**stated, queue.ORIGIN_ARG: entry.args.get(queue.ORIGIN_ARG)})
    args.session_id, args.client_message_id, args.new_session, args.stream, args.json = root, cmid, False, False, True
    setattr(args, queue.QUEUED_RUN_ARG, True)
    try:
        exit_code, payload = policy.run_turn(args, TurnRequest.unserved())
    except Exception:
        logger.warning("queued %s turn %s raised", type(lane).__name__, cmid, exc_info=True)
        exit_code, payload = 2, None
    if (payload or {}).get("queued") is True:
        lane.lost_race(entry)
        queue.mark(root, cmid, state=queue.STATE_QUEUED)
        return
    if lane.settled(entry, int(exit_code), payload):
        queue.remove(root, cmid)
        return
    _retry_later(entry)


def _retry_later(entry: queue.QueuedSend) -> None:
    """To the back of the root's queue, so the sends behind it are not held while it waits to retry."""

    root, cmid = entry.root_session_id, entry.client_message_id
    queue.remove(root, cmid)
    queue.enqueue(root, cmid, entry.args)
    queue.mark(root, cmid, state=queue.STATE_QUEUED, attempts=entry.attempts + 1)


def _lane_entry_due(entry: queue.QueuedSend) -> bool:
    """A lane entry whose last turn failed starts again only :data:`LANE_RETRY_SECONDS` after it."""

    if entry.attempts <= 0:
        return True
    try:
        failed_at = datetime.fromisoformat(entry.updated_at.replace("Z", "+00:00"))
    except ValueError:
        return True
    return now().astimezone(UTC) >= failed_at + timedelta(seconds=LANE_RETRY_SECONDS)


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
    # terminal payload still comes back through the door's sink for the settle.
    args.stream = stream
    args.json = True
    setattr(args, queue.QUEUED_RUN_ARG, True)
    return args


def _settle(entry: queue.QueuedSend, exit_code: int, outcome: TurnOutcome) -> None:
    record_settle(
        client_message_id=entry.client_message_id,
        session_id=entry.root_session_id,
        request_id=queued_request_id(entry.client_message_id),
        exit_code=exit_code,
        outcome=outcome,
        root_chat_session_id=entry.root_session_id,
    )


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
                    idle = entry is not None and self._ready(entry)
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

    def _ready(self, entry: queue.QueuedSend) -> bool:
        root = entry.root_session_id
        if entry_lane(entry, self.policy.lanes) is None:
            return self.policy.root_is_idle(root)
        # MUTATION: drop the journal check and test_a_dead_turn_with_a_free_lease_is_not_stacked_on reddens.
        return _lane_entry_due(entry) and self.policy.root_is_idle(root) and self.policy.no_turn_in_flight(root)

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

    def after_pass(self) -> None:
        """``policy.on_pass``, under the runner's home. Never raises."""

        if self.policy.on_pass is None:
            return
        try:
            with self._home():
                self.policy.on_pass()
        except Exception:
            logger.warning("queued-send runner's after-pass hook failed", exc_info=True)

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
    read and every worker, so the queue and the settle outbox are read and
    written where the serve's requests and its settle pusher look — never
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
                runner.after_pass()
                WAKE.wait(tick_seconds)
        finally:
            runner.shutdown(wait=False)

    thread = threading.Thread(target=_loop, name="harness-serve-queued-sends", daemon=True)
    runner.thread = thread
    thread.start()
    return runner
