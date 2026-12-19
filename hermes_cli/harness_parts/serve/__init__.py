"""``hermes harness serve`` — the package map (program rule 16).

Entry points (what calls in):

* ``commands._cmd_serve`` / ``commands._cmd_serve_connect`` — the two CLI verbs
  the parser wires through ``harness_parts.parser.machine``'s trampolines (lazily,
  so no other verb pays serve's import).
* ``session.serve_loop`` — the dispatch loop over explicit streams; every serve test
  and the two field tools drive it directly.
* ``argv_lane.dispatch_argv`` — one argv request through the harness parser,
  which the ``serve`` trampoline binds (``bind_harness_parser``) so no part of
  this package imports the parser package.
* ``frames.current_serve_request_id`` — read by the harness verbs to learn the
  request they run under.
* ``queued_turn_origin.serve_turn_request`` — the ``TurnRequest`` a harness verb
  hands the chat turn it starts (its serve request and send origin, read here).
* ``gateway_listener.gateway_listen_config`` — read by ``gateway_commands``.
* ``in_memory.EmbeddedServe`` / ``in_memory.configure_app_folder`` — the third
  transport, for a runtime embedded in its host app (the phone profile's shim).

Modules, lowest layer first (no module imports one above it — W0-G6):

==================  ======  ====================================================
module              layer   owns
==================  ======  ====================================================
constants           models  the wire protocol (its docstring), the ``OPS``
                            vocabulary and every constant
manifest            policy  ``ops_manifest``, the pairing block, the gateway test
end_reason          stores  ``EndReason``; signal / console-ctrl hooks; recorder
shell               lanes   ``ServeShell``: the host-process seam, ``EmbeddedShell``
daemon_shell        lanes   ``DaemonShell``: pid registry, sidecars, git stamp,
                            token (lazy; never imported by this package map)
frames              stores  frame writer, line proxies, poll cache, request ids
argv_lane           lanes   ``_ArgvRequest``, the parser binding, ``dispatch_argv``
gateway_listener    lanes   listen config, non-owner greeting
boot                lanes   fingerprint, prewarms, skill install, boot fault
drain               lanes   ``_DrainState``, deadline policy, ``DrainLane``
request_pool        lanes   ``RequestPool`` (the shared and the chat-turn lane),
                            ``TurnClaims`` (one handler per client message id)
lanes               lanes   ``ArgvLanes``: ``_run`` and the two pool seams
settle_push         lanes   ``SettlePush``: record, push and retire chat-turn
                            settles (``settle_ack``) on the control channel
settle_commands     lanes   ``harness serve settles`` / ``settles rearm``: the
                            argv fallback over the settle outbox (D2.05)
queued_turns        lanes   a queued chat turn's stream on the control channel
                            (the busy-root send queue's runner policy)
subscriptions       lanes   ``SubscriptionLanes``: per-connection sinks, disconnect, socket teardown
handshake           lanes   ``HandshakeOps``: hello, version, connections,
                            subscribe; the ``hello_ok`` greeting frame
drain_ops           lanes   ``DrainOps``: the drain asks and ``shutdown``
request_dispatch    lanes   ``RequestDispatch``: the method and argv lanes, cancel
handle_message      lanes   ``MessageHandling`` and the ``OP_HANDLERS`` table
boot_steps          lanes   ``best_effort`` / ``start_or_warn``: a boot step never
                            fails the boot
boot_greeting       lanes   the store root; the build, auth and install blocks
boot_records        lanes   the registry row, boot prunes, service stderr log,
                            end-reason recorder
boot_sweeps         lanes   the pre-ready sweeps and the keys they earn
ready_frame         lanes   the ``ready`` frame and the prewarm thread
serve_homes         lanes   the captured homes, the root anchor, skill install
boot_sockets        lanes   ``SocketBoot``: loopback lane, call door, gateway lane
background_workers  lanes   ``BackgroundWorkers``: the workers beside the lanes
serve_ending        lanes   ``ServeEnding``: the reader loop and every ending
session             lanes   ``ServeSession``: fields, boot order, the pool;
                            ``serve_loop`` (builds a session, runs it)
commands            lanes   ``_cmd_serve``, ``_cmd_serve_connect``, pipe claim
in_memory           lanes   ``InMemoryPipe``, ``EmbeddedServe``, the app folder
==================  ======  ====================================================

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
    ArgvRootUnsupported,
    HandlerExit,
    dispatch_argv,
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
    "ArgvLanes",
    "ArgvRootUnsupported",
    "DrainLane",
    "EmbeddedServe",
    "EmbeddedShell",
    "EndReason",
    "HandlerExit",
    "InMemoryPipe",
    "MessageHandling",
    "ServeSession",
    "ServeShell",
    "SubscriptionLanes",
    "configure_app_folder",
    "current_serve_request_id",
    "dispatch_argv",
    "gateway_block_when_no_listener",
    "gateway_listen_config",
    "install_harness_skills_at_boot",
    "ops_manifest",
    "serve_loop",
    "serve_turn_request",
]
