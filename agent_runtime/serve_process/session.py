"""``ServeSession`` — one serve process's state and its boot order.

The fields are what ``serve_loop``'s closures used to capture; the methods sit on modules by what
they do: this one (the fields, the boot order, the request state, the pool), ``boot_greeting`` (the
store root and greeting blocks), ``boot_sockets`` (the socket lane, call door and gateway lane),
``boot_records`` (the registry row, the prunes, the end-reason recorder), ``boot_sweeps``,
``ready_frame``, ``serve_homes`` (the captured homes and machine declarations),
``background_workers``, ``serve_ending`` (the reader loop and every ending), ``handle_message`` (the
op table and the dispatcher), ``lanes`` (the pool), ``subscriptions`` (the socket lanes' plumbing),
``drain``, ``settle_push`` and ``liveness``. ``serve_loop`` builds one and runs it; nothing else
constructs one.

``serve_loop`` — the entry point every caller and test drives — lives here, at the end of the
module: it builds one session and runs it, and the loop's contract (transports, drain, service mode,
the stdout discipline) is the class docstring.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import uuid
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Callable, TextIO

from agent_runtime.serve_process.argv_lane import ArgvLane, ServeHarness, _ArgvRequest
from agent_runtime.serve_process.background_workers import BackgroundWorkers
from agent_runtime.serve_process.boot import (
    _annotate_import_tax,
    _maybe_inject_boot_fault,
    _repoint_logging_root_stderr,
    _runtime_state_fingerprint,
)
from agent_runtime.serve_process.boot_greeting import GreetingBlocks, read_greeting
from agent_runtime.serve_process.boot_records import (
    arm_end_reason,
    open_service_stderr_log,
    prune_revoked_devices,
    prune_stale_rows,
    register_row,
)
from agent_runtime.serve_process.boot_sockets import SocketBoot
from agent_runtime.serve_process.boot_steps import best_effort
from agent_runtime.serve_process.boot_sweeps import run_boot_sweeps
from agent_runtime.serve_process.constants import (
    _DRAIN_POLL_INTERVAL_SECONDS,
    _DRAIN_SOCKET_MINIMUM_DEADLINE_SECONDS,
    _READ_CACHE_MAX_AGE_SECONDS,
    DEFAULT_DRAIN_DEADLINE_SECONDS,
    DEFAULT_POOL_SIZE,
    SERVE_SCHEMA_VERSION,
)
from agent_runtime.serve_process.drain import DrainLane, _DrainState
from agent_runtime.serve_process.end_reason import EndReason
from agent_runtime.serve_process.frames import (
    _FrameWriter,
    _LineFrameProxy,
    _PollResponseCache,
    _SafeSink,
)
from agent_runtime.serve_process.handle_message import MessageHandling
from agent_runtime.serve_process.lanes import ArgvLanes
from agent_runtime.serve_process.launcher_supervision import LauncherSupervision
from agent_runtime.serve_process.liveness import LivenessPump
from agent_runtime.serve_process.ready_frame import ready_frame, start_prewarms
from agent_runtime.serve_process.request_pool import RequestPool, TurnClaims
from agent_runtime.serve_process.serve_ending import ServeEnding
from agent_runtime.serve_process.serve_homes import capture_serve_homes, install_skills, publish_root_anchor
from agent_runtime.serve_process.settle_push import SettlePush
from agent_runtime.serve_process.shell import ServeShell, default_shell
from agent_runtime.serve_process.subscriptions import SubscriptionLanes
from agent_runtime.serve_process.suggestion_wiring import suggestion_install_id, suggestion_process_probe
from agent_runtime.install_roots import namespace_stamp, runs_here
from agent_runtime.serve import TurnRequesters
from agent_runtime.vocabulary import ServeScope, serve_scope_bound

__layer__ = "lanes"

__all__ = ["ServeSession", "serve_loop"]


class ServeSession(
    SocketBoot, ServeEnding, BackgroundWorkers, MessageHandling, SubscriptionLanes, ArgvLanes, DrainLane,
    SettlePush, LivenessPump, LauncherSupervision,
):
    """Core dispatch loop over explicit streams. stdio is transport #1; the localhost socket is
    transport #2, and both feed THIS dispatcher.

    Every process-level lever is injected and OFF by default, so a ``serve_loop`` unit test observes
    the byte-identical stdio loop and never touches the machine; the real entry points
    (``_cmd_serve``, ``EmbeddedServe``) turn on what they need:

    * ``socket_lane``: race for the per-root socket lock, bind a loopback port before ``ready`` (so
      the ready frame and the registry row carry it), accept once the pool exists (``boot_sockets``).
    * ``service`` (L-h): the runtime's lifetime stops being the stdin's. EOF then means only **the
      starter detached**: the loop logs ``stdio_owner_detached``, swaps the stdio sink for a null
      sink, keeps both socket lanes serving and parks on a stop event that only a forced ``drain``
      over the socket, ``SIGTERM`` or a stdio ``shutdown`` before EOF can set. When the park ends,
      the finalization runs exactly as for a stdio EOF (``serve_ending``).
    * ``record_end_reason`` (RL-16): an ``atexit`` hook, a console control handler and signal
      dispositions ON THE HOST PROCESS, which in a unit test is pytest; the reasons are proven
      against spawned children (``test_serve_ended_sidecar_child_e2e.py``) (``boot_records``).
    * ``drain_wakeup`` / ``hard_exit``: unblock a reader parked on an idle pipe once the drain has
      finished, and take the process down when in-flight work outlived the deadline (a plain return
      would hang on ``concurrent.futures``' atexit join of a stuck worker).
    * ``root_anchor`` and ``skill_install`` write machine-global config and skills (``serve_homes``);
      ``default_model_reconcile`` writes ``config.yaml`` once after ``ready`` on its own thread
      (``background_workers``).
    * ``provider_prewarm``, ``actor_prewarm`` and ``toolset_census`` ride one prewarm thread in that
      order (``ready_frame.start_prewarms``): the SDK import, queued agent constructions and plugin
      discovery a unit test must never pay.
    * ``harness``: what the entry lends the serve from the command line (``ServeHarness``): the tree
      its argv lane parses with (the ``serve`` trampoline's whole tree, the phone's two turn verbs),
      the error envelope and the mission-chat door binding, bound at boot. ``None``: an argv request
      ends ``HarnessParserUnbound`` and nothing is bound.
    * ``boot_timeline``: the caller's already-running :class:`BootTimeline` (``_cmd_serve`` starts
      one at the first hermes instruction, so ``interpreter_ms`` covers the import tax).
    """
    def __init__(
        self,
        reader: TextIO,
        writer: TextIO,
        *,
        pool_size: int = DEFAULT_POOL_SIZE,
        harness: ServeHarness | None = None,
        dispatch: Callable[[list[str]], int] | None = None,
        fingerprint: Callable[[], tuple | None] = _runtime_state_fingerprint,
        read_cache_max_age: float = _READ_CACHE_MAX_AGE_SECONDS,
        liveness_pump_interval_seconds: float = 5.0,
        boot_timeline: Any = None,
        provider_prewarm: Callable[[], None] | None = None,
        actor_prewarm: Callable[[], None] | None = None,
        toolset_census: Callable[[], Any] | None = None,
        root_anchor: Callable[[], Any] | None = None,
        skill_install: Callable[[], str] | None = None,
        default_model_reconcile: Callable[[], Any] | None = None,
        drain_deadline_seconds: float = DEFAULT_DRAIN_DEADLINE_SECONDS,
        drain_socket_minimum_deadline_seconds: float = (
            _DRAIN_SOCKET_MINIMUM_DEADLINE_SECONDS
        ),
        drain_poll_interval_seconds: float = _DRAIN_POLL_INTERVAL_SECONDS,
        drain_wakeup: Callable[[], None] | None = None,
        hard_exit: Callable[[int], None] | None = None,
        socket_lane: bool = False,
        service: bool = False,
        record_end_reason: bool = False,
        parent_pid: int | None = None,
        shell: ServeShell | None = None,
        phone_account_scope: Callable[[], str | None] | None = None,
        call_door_dir: str | Path | None = None,
    ) -> None:
        #: The host-process concerns (registry row, sidecars, build stamp, token): ``shell``.
        #: Checked FIRST: a lever the shell cannot honour is refused before anything is set up.
        self.shell: ServeShell = shell if shell is not None else default_shell()
        self.shell.refuse_levers(socket_lane=socket_lane, service=service,
                                 record_end_reason=record_end_reason, parent_pid=parent_pid)
        self.phone_account_scope = phone_account_scope
        #: The folder the embedded serve's call door is bound in, named by the host (its app
        #: folder): a phone's store root sits too deep for an AF_UNIX path
        #: (``boot_sockets._open_call_door``). None: the store root.
        self.call_door_dir = None if call_door_dir is None else Path(call_door_dir)
        self.reader = reader
        self._suggestions = None
        self._provider_signins = None
        self._speech = None
        self.writer = writer
        self.pool_size = pool_size
        #: What this serve's entry lent it from the command line (``harness``).
        self.harness = harness
        #: The argv lane over the harness tree this serve's entry handed in;
        #: ``dispatch`` replaces only its run step (a test's stand-in), never its parser.
        self.argv_lane = ArgvLane(harness)
        #: This serve's live turn tokens (``serve.authorization.turn_tokens``): a token minted here is unknown to
        #: any other serve in the process, and goes with this session.
        self.turn_requesters = TurnRequesters()
        #: This serve's scope (``vocabulary.serve_scope``): its features' owner objects, made on first use, bound
        #: around this serve's run, each frame it answers and each piece of pool work, and closed when it stops.
        self.scope = ServeScope("serve")
        self.dispatch = dispatch if dispatch is not None else self.argv_lane.dispatch
        self.fingerprint = fingerprint
        self.read_cache_max_age = read_cache_max_age
        self.liveness_pump_interval_seconds = liveness_pump_interval_seconds
        self.boot_timeline = boot_timeline
        self.provider_prewarm = provider_prewarm
        self.actor_prewarm = actor_prewarm
        self.toolset_census = toolset_census
        self.root_anchor = root_anchor
        self.skill_install = skill_install
        self.default_model_reconcile = default_model_reconcile
        self.drain_deadline_seconds = drain_deadline_seconds
        self.drain_socket_minimum_deadline_seconds = drain_socket_minimum_deadline_seconds
        self.drain_poll_interval_seconds = drain_poll_interval_seconds
        self.drain_wakeup = drain_wakeup
        self.hard_exit = hard_exit
        self.socket_lane = socket_lane
        self.service = service
        self.record_end_reason = record_end_reason
        #: ``--parent-pid``: the owner whose exit (a crash included) drains this runtime; ``None``
        #: until a launcher beats, and each ``launcher_beat`` re-targets the watch to its pid.
        self.parent_pid = parent_pid
        self.launcher_watchdog: Any = None
        #: What the boot found about itself (``boot_greeting``); ``None`` until the boot reads it.
        self.greeting: GreetingBlocks | None = None
        self._owner_admission = threading.Lock()
        self._owner_end_before_admission: str | None = None
        self._owner_admitted = False

    @property
    def store_root_path(self) -> Path | None:
        return None if self.greeting is None else self.greeting.store_root

    @property
    def runtime_root(self) -> str | None:
        return None if self.greeting is None else self.greeting.runtime_root

    @property
    def build_block(self) -> dict[str, Any]:
        return self.greeting.build

    @property
    def auth_block(self) -> dict[str, Any]:
        return self.greeting.auth

    @property
    def install_block(self) -> dict[str, Any]:
        return self.greeting.install

    def run(self) -> int:
        """Boot, serve until the reader ends, unwind, all bound to this serve's scope; then close the scope.
        The process's exit code."""

        # MUTATION: run unbound and test_two_serves_in_one_process_each_keep_their_own_scope reddens.
        with serve_scope_bound(self.scope):
            try:
                return self._run_in_scope()
            finally:
                self.scope.close()

    def _run_in_scope(self) -> int:
        if self.parent_pid is not None:
            self._arm_launcher_supervision()
        self._boot_prelude()
        from agent_runtime.install_roots import namespace_manifest

        refused = namespace_manifest.refuse_newer_store(self.frames.emit)  # before any store write
        if refused is not None:
            return refused
        self._boot_anchor_and_skills()
        self._init_request_state()
        self._swap_stdio()
        try:
            return self._boot_and_serve()
        except KeyboardInterrupt:
            # Somebody interrupted this runtime: the same fact the console table spells ``ctrl_c``,
            # named rather than folded into ``uncaught:`` because it is not a fault. First-wins.
            self._note_end(EndReason.CTRL_C)
            raise
        except Exception as exc:
            # The type name turns "it crashed" into a grep, where a hard kill leaves only a stale
            # row. ``SystemExit``/``GeneratorExit`` are not caught: an orderly exit that set no
            # reason is what ``unknown_exit`` is for. Re-raised unchanged: this arm only records.
            self._note_end(f"uncaught:{type(exc).__name__}")
            # RL-19: an uncaught exception out of a serve child produces no traceback on ANY channel
            # (measured 2026-09-06: the harness dispatch turns it into an error envelope the
            # ``--ndjson`` serve never emits), so this line is the traceback's only author.
            if self.service_stderr_log is not None:
                try:
                    import traceback as _traceback

                    rendered = _traceback.format_exc()
                    self.service_stderr_log.write(
                        rendered if rendered else f"{type(exc).__name__}: {exc}\n"
                    )
                except Exception:  # pragma: no cover - a dying process, best effort
                    pass
            raise
        finally:
            if self.launcher_watchdog is not None:
                self.launcher_watchdog.stop()
            sys.stdout, sys.stderr = self.original_stdout, self.original_stderr
            try:
                if self.discussion_owner is not None:
                    self.discussion_owner.close()
            finally:
                if self.local_llama_bound_root is not None and runs_here("agent_runtime.providers.local_llama"):
                    from agent_runtime.providers import shutdown_local_llama
                    shutdown_local_llama(root=self.local_llama_bound_root)

    def _boot_and_serve(self) -> int:
        """Everything between the stdio swap and the unwind, in boot order."""
        if self.harness is not None:
            self.harness.bind_doors()  # ruling Q10: bound before any request can run a turn
        self.greeting = read_greeting(self.shell, mark=self.timeline.mark)
        exit_code = self._boot_socket_lane()
        if exit_code is not None:
            return exit_code
        self._boot_embedded_discussions()
        self._write_records()
        earned = run_boot_sweeps(self.timeline.mark)
        self._bind_subscription_lanes()
        self._start_pool()
        self._boot_gateway_lane()
        self._announce_ready(earned)
        self._start_background_workers()
        self._start_loopback()
        self._arm_parent_watch()
        return self._serve_until_eof()

    def _write_records(self) -> None:
        """The registry row, the service stderr log, the row prune, the end-reason recorder and the
        revoked-device prune, in that order (``boot_records`` says why each sits where it does)."""

        root = self.store_root_path
        self.instance_block = register_row(
            self.shell, root, transport=self.socket_transport, build=self.build_block, boot_id=self.boot_id,
            socket_server=self.socket_server, service=self.service, starter_pid=self.starter_pid)
        self.service_stderr_log = open_service_stderr_log(
            self.shell, root, service=self.service, boot_id=self.boot_id, build=self.build_block)
        if self.service_stderr_log is not None:
            self.stderr_proxy.set_mirror(self.service_stderr_log)
            _repoint_logging_root_stderr(
                self.service_stderr_log, previous=(self.original_stderr, sys.__stderr__, self.stderr_proxy))
            # What ``sys.stderr`` becomes again when this loop unwinds: everything written after it
            # (an interpreter message, a late ``atexit`` hook) lands in the log. Never closed on
            # purpose; line-buffered, so nothing is owed a flush.
            self.original_stderr = self.service_stderr_log
        prune_stale_rows(self.shell, root, log=self._service_log, boot_id=self.boot_id)
        self.end_reason = arm_end_reason(self.shell, root, record=self.record_end_reason, boot_id=self.boot_id)
        prune_revoked_devices(root)
        self.timeline.mark("service_foundations_ms")

    def _announce_ready(self, earned: dict[str, Any]) -> None:
        """Start the prewarms, emit ``ready``, and log the boot timeline (``ready_frame``)."""

        frame = ready_frame(
            self.greeting, boot_id=self.boot_id, service=self.service, starter_pid=self.starter_pid,
            parent_pid=self.parent_pid, instance=self.instance_block, socket=self.socket_block,
            gateway=self.gateway_block, earned=earned)
        stamps = best_effort(self.timeline.stamps)
        if stamps is not None:
            frame["boot_timeline"] = stamps
        # The chat turn's provider costs, the persona-chat actor prewarm (it queues agent
        # constructions, which then skip the SDK import) and the ``toolset_census`` receipt last.
        start_prewarms((self.provider_prewarm, self.actor_prewarm, self.toolset_census))
        self.frames.emit(frame)
        # RL-16's test seam, inert without ``HERMES_SERVE_BOOT_FAULT``: after ``ready`` because every
        # arm needs a booted runtime with its recorder armed and its row on disk.
        _maybe_inject_boot_fault()
        import logging

        best_effort(lambda: logging.getLogger(__name__).info(self.timeline.log_line("harness serve boot timeline:")))

    def _boot_prelude(self) -> None:
        from agent_runtime.serve import BootTimeline

        self.timeline = self.boot_timeline if self.boot_timeline is not None else BootTimeline()
        _annotate_import_tax(self.timeline)
        self.frames = _FrameWriter(self.writer, detachable=self.service)
        # Before ANY heavy boot work, so a supervisor tells a live cold boot from a wedged child by
        # this frame alone (killing a cold boot respawns into another, 2026-07-26 kill-loop
        # incident). ``boot`` (T9) is the interpreter and CLI import tax no one can see otherwise;
        # the ``ready`` frame carries the per-phase breakdown of everything after it.
        self.frames.emit({
            "event": "booting", "pid": os.getpid(), "schema_version": SERVE_SCHEMA_VERSION,
            "boot": self.timeline.stamps(),
        })
        homes = capture_serve_homes(self.timeline.mark)
        self.serve_request_home, self.serve_head_home, self.serve_suggestion_home = (
            homes.request, homes.head, homes.suggestion)

    def _console_suggestions_service(self):
        from agent_runtime.chats import validate_operator_conversation
        from agent_runtime.console import ConsoleSuggestions

        with self.inflight_lock:
            if self._suggestions is None:
                self._suggestions = ConsoleSuggestions(self.serve_suggestion_home, probe=suggestion_process_probe(),
                                                       install_id=suggestion_install_id,
                                                       validate=validate_operator_conversation)
            return self._suggestions

    def _provider_signins_service(self):
        from agent_runtime.providers import ProviderSignIns

        with self.inflight_lock:
            if self._provider_signins is None:
                self._provider_signins = ProviderSignIns()
            return self._provider_signins

    def _speech_service(self):
        from agent_runtime.speech import SpeechService

        with self.inflight_lock:
            if self._speech is None:
                self._speech = SpeechService()
            return self._speech

    def _boot_anchor_and_skills(self) -> None:
        publish_root_anchor(self.root_anchor, self.frames.emit)
        self.timeline.mark("root_anchor_ms")
        install_skills(self.skill_install)
        self.timeline.mark("skill_install_ms")

    def _init_request_state(self) -> None:
        self.stdout_proxy = _LineFrameProxy(self.frames, "line")
        self.stderr_proxy = _LineFrameProxy(self.frames, "stderr")
        self.read_cache = _PollResponseCache(self.read_cache_max_age)

        self.inflight: dict[str, _ArgvRequest] = {}
        # Futures by request id, so ``cancel`` drops work still queued behind the pool (a running
        # request is uninterruptible, and the client is told its side effect may still land).
        self.inflight_futures: dict[str, Future] = {}
        self.inflight_lock = threading.Lock()
        #: One handler per chat turn (``request_pool.TurnClaims``).
        self.turn_claims = TurnClaims()

        # ``None`` until a `drain` op arrives; then the one answer to "are we still accepting work".
        self.drain_state: _DrainState | None = None
        self.drain_exit_code = 0
        self.drain_finished = threading.Event()
        #: Latched the instant a drain DECIDES how it ended: its one terminal frame, so a mid-drain
        #: EOF never publishes ``drain_abandoned`` after ``drain_complete`` (and exits 3 on it).
        self.drain_terminal_published = threading.Event()
        self.drain_terminal_lock = threading.Lock()
        self.reader_unwound = threading.Event()
        self.pool_shutdown_wait = True
        self.boot_id = uuid.uuid4().hex
        #: WHO started this runtime, read NOW and never again (a parent read later names the
        #: reaper that adopted us). On the greeting frames and the registry row, so a client tells
        #: RL-4's ``started by this launcher`` from ``attached``; ``None`` when the boot parent only
        #: ADOPTED this process (``agent_runtime.serve.registry.serve_starter``).
        from agent_runtime.serve import boot_starter_pid

        self.starter_pid: int | None = boot_starter_pid()
        #: The service park's only wakeup: the drain's terminal path, or SIGTERM where delivered.
        self.service_stop = threading.Event()
        #: RL-16's recorder (``boot_records.arm_end_reason``), armed once the store root is known
        #: AND the caller asked for it. ``None`` until then — and forever, in every ``serve_loop``
        #: unit test — which is why every use goes through ``_note_end`` / ``_write_end``.
        self.end_reason: Any = None
        #: RL-19's file handle (``boot_records.open_service_stderr_log``), for the ``--service``
        #: arm only and ``None`` in every other serve and every unit test. Held as a name because
        #: ``run``'s uncaught arm writes the one thing the rest of the wiring cannot deliver.
        self.service_stderr_log: Any = None

        # ── socket lane state (all None unless ``socket_lane`` is on AND this
        # serve wins the per-root ownership lock) ────────────────────────────────
        self.socket_server: Any = None
        self.socket_lock: Any = None
        self.socket_block: dict[str, Any] = {"outcome": "disabled"}
        self.socket_transport = "stdio"
        self.instance_block: dict[str, Any] = {"outcome": "error:root_unresolved"}
        self.gateway_listener: Any = None
        self._inactive_gateway_block = {"outcome": "socket_unavailable"}
        #: The reverse lanes (``reverse_lanes.open_reverse_lanes``), opened beside the pool.
        self.reverse_lanes: Any = None
        #: ONE lock over the lane handles above, which the drain, shutdown and EOF paths all
        #: release exactly once. Held for the SWAP only, never across a join: two closers cannot
        #: both take the same handle; teardown itself is not serialised.
        self.lane_lock = threading.Lock()

    def _swap_stdio(self) -> None:
        self.original_stdout, self.original_stderr = sys.stdout, sys.stderr
        self.local_llama_bound_root = None
        self.discussion_owner = None
        self.queued_send_runner = None
        sys.stdout, sys.stderr = self.stdout_proxy, self.stderr_proxy

    def _bind_subscription_lanes(self) -> None:
        """The per-connection sinks; inert on a stdio-only serve, where no connection ever exists."""

        self.connection_sinks: dict[str, _SafeSink] = {}
        self.connection_sinks_lock = threading.Lock()

    def _start_pool(self) -> None:
        self.pool = RequestPool(self.pool_size, scope=self.scope)
        # Beside the pool, for the reason the socket waits for it: a computer's call over a
        # reverse lane dispatches into this pool. Opens no socket by itself.
        from agent_runtime.serve_process.reverse_lanes import open_reverse_lanes

        with self.lane_lock:
            self.reverse_lanes = open_reverse_lanes(self)

    def _start_loopback(self) -> None:
        """Start ACCEPTING only now: the listener was bound before ``ready`` (so the port could be
        published), but a request that landed before the pool existed would have nowhere to go."""

        if self.socket_server is None:
            return
        try:
            self.socket_server.start_accepting()
        except Exception as exc:
            self._service_log({
                "event": "serve_socket_accept_start_failed", "boot_id": self.boot_id, "reason": type(exc).__name__,
            })
            self._close_socket_lane(reason="accept_start_failed")

    def _service_log(self, payload: dict[str, Any]) -> None:
        """One structured line per transport event, on the serve's own stderr.

        It reaches the supervisor as an ordinary ``{"id":null,"event":"stderr","line":…}`` frame: no
        new frame type, correlatable by ``boot_id`` against the ready frame, and every line names its
        store (``namespace``, RT-NAMESPACE-STAMP).
        """

        best_effort(lambda: sys.stderr.write(
            json.dumps({"namespace": namespace_stamp(), **payload}, ensure_ascii=False, default=str) + "\n"))


def serve_loop(reader: TextIO, writer: TextIO, **options: Any) -> int:
    """Serve NDJSON frames from *reader* to *writer* until EOF, shutdown or drain.

    *options* are :class:`ServeSession`'s keyword arguments (pool size, the
    injected seams, ``socket_lane``, ``service``, …) with the same defaults.
    """

    from agent_runtime.install_roots import apply_model_download_switch

    apply_model_download_switch()  # before any speech loader imports huggingface_hub
    return ServeSession(reader, writer, **options).run()
