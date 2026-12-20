"""``hermes harness serve`` — the package map (program rule 16).

Entry points (what calls in):

* ``commands._cmd_serve`` / ``commands._cmd_serve_connect`` — the two CLI verbs
  the parser wires through ``harness_parts.parser.machine``'s trampolines (lazily,
  so no other verb pays serve's import).
* ``session.serve_loop`` — the dispatch loop over explicit streams; every serve test
  and the two field tools drive it directly.
* ``argv_lane.ArgvLane`` / ``argv_lane.ServeHarness`` — one argv request through the harness the
  serve's entry hands in (``harness=``: the ``serve`` trampoline, the phone's entry through
  ``EmbeddedServe``; its parser tree, error envelope and mission-chat door binding), so no part of
  this package imports the parser package, the error envelope or the door binding.
* ``frames.current_serve_request_id`` — read by the harness verbs to learn the
  request they run under.
* ``queued_turn_origin.serve_turn_request`` — the ``TurnRequest`` a harness verb
  hands the chat turn it starts (its serve request and send origin, read here).
* ``gateway_listener.gateway_listen_config`` — the devices feature's listen config, re-exported; ``boot_sockets``
  boots the gateway lane with it.
* ``in_memory.EmbeddedServe`` / ``in_memory.configure_app_folder`` — the third
  transport, for a runtime embedded in its host app (the phone profile's shim).

Modules, lowest layer first (no module imports one above it — W0-G6):

Models:

- ``constants``: the serve wire protocol (documented in its docstring), the ``OPS`` vocabulary and every serve
  constant.

Policy:

- ``manifest``: the ops manifest and pairing block a serve advertises on its greeting, and the refusal of ops a
  gateway caller may not use.

Stores:

- ``end_reason``: records why a serve ended: the service-stop signal, console-ctrl and signal handlers, and the
  reason holder written to its sidecar.
- ``frames``: the frame lane's I/O: the frame writer, per-line stdout and stderr proxies, the poll cache, request
  ids and deferred replies.

Lanes:

- ``shell``: the host-process seam: which host concerns (registry, logs, build stamp, auth) a serve owns, with
  the embedded serve's shell.
- ``daemon_shell``: the desktop serve's host shell: the pid registry, its sidecars, the git build stamp and the
  token (lazy; never imported by this package map).
- ``argv_lane``: runs one argv request through the harness parser its serve was handed, with its three typed exits.
- ``gateway_listener``: describes the gateway setting on a serve that does not own the desktop socket.
- ``boot``: one-time boot helpers: logging repoint, the boot fault seam, the runtime-state fingerprint, the
  prewarms and the skill install.
- ``drain``: the drain: its state, the deadline policy and the lane that sends the one terminal frame and
  watches the exit.
- ``request_pool``: the serve's request workers, and the rule that one handler takes each chat turn's client
  message id.
- ``lanes``: runs one argv request end to end on the pool, and lets the method lane put a chat turn or a
  deferred reply on it.
- ``settle_push``: pushes every chat-turn settle to Eternia on the control channel until it acks, then retires it.
- ``settle_commands``: ``harness serve settles`` and ``settles rearm``: the argv fallback over the settle outbox.
- ``queued_turns``: streams a queued chat turn on the control channel like a sent one, and starts the serve's
  work engine, scheduler and tickers.
- ``queued_turn_origin``: records who sent a queued chat send and where its turn answers when it runs.
- ``subscriptions``: the socket lanes' plumbing: per-connection sinks, broadcast, disconnect and socket teardown.
- ``handshake``: the handshake and identity ops: hello, version, connections, subscribe, and the ``hello_ok``
  greeting.
- ``drain_ops``: answers the drain asks and ``shutdown``: the ops that end this process.
- ``request_dispatch``: dispatches a frame no op claims to the method or argv lane, and answers ``cancel``.
- ``handle_message``: the one op table every transport dispatches a message through.
- ``liveness``: the pump that sends the ``busy`` frame and per-request silence reports, and ``ping``'s answer.
- ``launcher_supervision``: answers Eternia's ``launcher_beat`` op and drains the serve when its parent app is
  gone.
- ``operator_interrupt``: interrupts exactly one operator chat turn found in the serve's in-flight table.
- ``reverse_lanes``: opens and closes the serve's reverse lanes to a paired phone or computer beside the pool.
- ``suggestion_wiring``: hands console drafts a process-liveness probe for a left-over attempt and this
  install's id.
- ``recover_command``: ``harness serve recover``: reconciles this runtime's service and optionally restarts or
  stops it.
- ``boot_steps``: the boot's rule for bookkeeping steps: a step that raises is logged and never fails the boot.
- ``boot_greeting``: reads the store root and the build, auth and install blocks a serve greets with before
  ``ready``.
- ``boot_records``: the serve's records on disk: its registry row, boot prunes, stderr log and end reason.
- ``boot_sweeps``: the repair sweeps a serve runs before ``ready`` (orphaned turns, dead steers, lost dispatches
  and calls), each fail-open and timed.
- ``ready_frame``: builds the ``ready`` frame a serve announces and starts the prewarm thread just before it.
- ``serve_homes``: captures the serve's homes at boot, opens its chat registry and publishes the root anchor.
- ``boot_sockets``: opens the serve's sockets at boot: the loopback lane or embedded call door, the gateway lane
  and the discussion service.
- ``background_workers``: starts the workers that run beside the request lanes after ``ready`` and joins them
  at the end.
- ``serve_ending``: how a serve ends: the stdio reader's loop, the drain's terminal, the plain shutdown.
- ``session``: ``ServeSession``: one serve process's state and boot order, and ``serve_loop`` that builds and
  runs it.
- ``commands``: ``harness serve`` and ``serve connect``: the two CLI entry points and the stdio pipe claim.
- ``in_memory``: the third transport: an in-memory pipe and embedded serve for a runtime inside its host app.

Stores written: ``<store_root>/serve_instances/`` (through ``instance_row``),
the end-reason sidecar (through ``end_records``), the device and pairing
stores (through ``serve_gateway_credentials`` -> ``serve_gateway_auth`` /
``gateway_peers``), the settle-push outbox ``<store_root>/chat_turn_settles/``
(through ``chat_turn_settles``). Never imported from here: ``hermes_cli.harness_parts.entry``.

Only PUBLIC names are re-exported below; a private helper is imported from the
module that owns it.

The protocol itself is documented once, in ``constants``' module docstring.
"""

from __future__ import annotations

from agent_runtime.chat_tools import EARLY, ensure_lifecycle_placeholders

# RPC registration imports turn history and course authoring before a transport starts.
ensure_lifecycle_placeholders(EARLY)

from hermes_cli.harness_parts.serve.constants import (
    HELLO_OP,
    OPS,
    READER_STOP,
    DEFAULT_DRAIN_DEADLINE_SECONDS,
    DEFAULT_POOL_SIZE,
    DRAINING_EXIT_CODE,
    DRAIN_TIMEOUT_EXIT_CODE,
    GATEWAY_TRANSPORT,
    OPS_CONTRACT_VERSION,
    OPS_EVERY_TRANSPORT,
    OPS_GATEWAY_DENIED,
    OPS_STDIO_ONLY,
    SERVE_SCHEMA_VERSION,
    SUBSCRIBE_LANES,
)
from hermes_cli.harness_parts.serve.manifest import (
    ops_manifest,
)
from hermes_cli.harness_parts.serve.end_reason import (
    EndReason,
    CONSOLE_CTRL_END_REASONS,
    END_REASON_UNCAUGHT_PREFIX,
    END_REASON_UNKNOWN,
    END_REASON_VOCABULARY,
    SIGNAL_END_REASONS,
)
from hermes_cli.harness_parts.serve.frames import (
    current_serve_request_id,
)
from hermes_cli.harness_parts.serve.queued_turn_origin import (
    serve_turn_request,
)
from hermes_cli.harness_parts.serve.drain import (
    DrainLane,
)
from hermes_cli.harness_parts.serve.argv_lane import (
    ARGV_ROOT,
    ArgvLane,
    ArgvRootUnsupported,
    HandlerExit,
    ServeHarness,
)
from hermes_cli.harness_parts.serve.gateway_listener import (
    GATEWAY_OUTCOME_SOCKET_UNAVAILABLE,
    gateway_block_when_no_listener,
    gateway_listen_config,
)
from hermes_cli.harness_parts.serve.boot import (
    BOOT_FAULT_ENV_VAR,
    install_harness_skills_at_boot,
)
from hermes_cli.harness_parts.serve.lanes import (
    ArgvLanes,
)
from hermes_cli.harness_parts.serve.subscriptions import (
    SubscriptionLanes,
)
from hermes_cli.harness_parts.serve.handle_message import (
    OP_HANDLERS,
    MessageHandling,
)
from hermes_cli.harness_parts.serve.session import (
    ServeSession,
    serve_loop,
)
from hermes_cli.harness_parts.serve.shell import (
    EmbeddedShell,
    ServeShell,
)
from hermes_cli.harness_parts.serve.in_memory import (
    EmbeddedServe,
    InMemoryPipe,
    configure_app_folder,
)
from hermes_cli.harness_parts.serve.commands import (
    SERVE_CONNECT_NO_SERVICE_EXIT_CODE,
    SERVE_CONNECT_REJECTED_EXIT_CODE,
    SERVE_CONNECT_TRANSPORT_EXIT_CODE,
)

__layer__ = "lanes"

__all__ = [
    "ARGV_ROOT",
    "BOOT_FAULT_ENV_VAR",
    "CONSOLE_CTRL_END_REASONS",
    "DEFAULT_DRAIN_DEADLINE_SECONDS",
    "DEFAULT_POOL_SIZE",
    "DRAINING_EXIT_CODE",
    "DRAIN_TIMEOUT_EXIT_CODE",
    "END_REASON_UNCAUGHT_PREFIX",
    "END_REASON_UNKNOWN",
    "END_REASON_VOCABULARY",
    "GATEWAY_OUTCOME_SOCKET_UNAVAILABLE",
    "GATEWAY_TRANSPORT",
    "HELLO_OP",
    "OPS",
    "OPS_CONTRACT_VERSION",
    "OPS_EVERY_TRANSPORT",
    "OPS_GATEWAY_DENIED",
    "OPS_STDIO_ONLY",
    "OP_HANDLERS",
    "READER_STOP",
    "SERVE_CONNECT_NO_SERVICE_EXIT_CODE",
    "SERVE_CONNECT_REJECTED_EXIT_CODE",
    "SERVE_CONNECT_TRANSPORT_EXIT_CODE",
    "SERVE_SCHEMA_VERSION",
    "SIGNAL_END_REASONS",
    "SUBSCRIBE_LANES",
    "ArgvLane",
    "ArgvLanes",
    "ArgvRootUnsupported",
    "DrainLane",
    "EmbeddedServe",
    "EmbeddedShell",
    "EndReason",
    "HandlerExit",
    "InMemoryPipe",
    "MessageHandling",
    "ServeHarness",
    "ServeSession",
    "ServeShell",
    "SubscriptionLanes",
    "configure_app_folder",
    "current_serve_request_id",
    "gateway_block_when_no_listener",
    "gateway_listen_config",
    "install_harness_skills_at_boot",
    "ops_manifest",
    "serve_loop",
    "serve_turn_request",
]
