"""One serve process (fork feature ``serve-process``): boot, lanes, drain, request pool, queued turns and settle
push; ``hermes harness serve`` is only its entry in harness-cli.

Entry points (what calls in; ``__all__`` is the door, production names only):

* ``serve_loop`` (``session``) — the dispatch loop over explicit streams, which ``hermes harness serve``
  (``hermes_cli/harness_parts/serve_commands.py``, harness-cli's entry) runs with the boot prewarms
  (``boot``: ``install_harness_skills_at_boot``, ``_prewarm_persona_chat_actors``, ``_prewarm_provider_runtime``)
  and ``DEFAULT_POOL_SIZE``.
* ``ServeHarness`` (``argv_lane``) — what the serve's entry hands in (its parser tree, error envelope and
  mission-chat door binding), so no part of this package imports the parser package, the error envelope or
  the door binding.
* ``current_serve_request_id`` (``frames``) — read by the harness verbs to learn the request they run under.
* ``serve_turn_request`` / ``send_origin`` (``queued_turn_origin``) — the ``TurnRequest`` a harness verb hands
  the chat turn it starts (its serve request and send origin, read here).
* ``EmbeddedServe`` / ``configure_app_folder`` / ``delete_namespace`` (``in_memory``) — the third transport, for
  a runtime embedded in its host app (Eternia's phone entry).

Registration at start-up: this door imports the ``rpc-methods`` feature, whose verb families register their
handlers with the serve's method registry, before any transport starts.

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
- ``gateway_verbs``: what a paired device may send the session owner, verb by verb and parameter by parameter.
- ``gateway_view``: what a paired device is shown of the owner's events and replies.
- ``embedded_authority``: a phone's chats on upstream's session authority inside the app, over the embedded pipe.
- ``gateway_gate``: one device's gate: each frame of its chat link checked in both directions, no socket.
- ``gateway_relay``: a device's chat link over its own connection: dials the owner, runs the gate, ends with either side.
- ``gateway_listener``: describes the gateway setting on a serve that does not own the desktop socket.
- ``boot``: one-time boot helpers: logging repoint, the boot fault seam, the
  prewarms and the skill install.
- ``drain``: the drain: its state, the deadline policy and the lane that sends the one terminal frame and
  watches the exit.
- ``request_pool``: the serve's request workers, and the rule that one handler takes each chat turn's client
  message id.
- ``lanes``: runs one argv request end to end on the pool, and lets the method lane put a chat turn or a
  deferred reply on it.
- ``queued_turns``: streams a queued chat turn on the control channel like a sent one.
- ``work_engine``: starts the serve's Work executor, scheduler, shared-chat fold and messaging bridge.
- ``lens_session_turn``: runs a Lens Episode's turn on the session authority: its own private chat, its limits lent.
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
- ``suggestion_wiring``: hands console drafts this install's id.
- ``boot_steps``: the boot's rule for bookkeeping steps: a step that raises is logged and never fails the boot.
- ``boot_greeting``: reads the store root and the build, auth and install blocks a serve greets with before
  ``ready``.
- ``boot_records``: the serve's records on disk: its registry row, boot prunes, stderr log and end reason.
- ``boot_sweeps``: the repair sweeps a serve runs before ``ready`` (orphaned accept receipts, dead steers, lost dispatches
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
- ``in_memory``: the third transport: an in-memory pipe and embedded serve for a runtime inside its host app.

Stores written: ``<store_root>/serve_instances/`` (through ``instance_row``),
the end-reason sidecar (through ``end_records``), the device and pairing
stores (through ``serve_gateway_credentials`` -> ``serve_gateway_auth`` /
``gateway_peers``). Never imported from here: anything in ``hermes_cli.harness_parts``.

Only the names harness-cli and Eternia's phone entry import are on the door; tests import the modules that own
the rest.

The protocol itself is documented once, in ``constants``' module docstring.
"""

from __future__ import annotations

from agent_runtime.chat_tools import EARLY, ensure_lifecycle_placeholders

# RPC registration imports turn history and course authoring before a transport starts.
ensure_lifecycle_placeholders(EARLY)

import agent_runtime.rpc_methods  # noqa: E402,F401  (registration at start-up: every verb family registers)

from agent_runtime.serve_process.constants import DEFAULT_POOL_SIZE  # noqa: E402
from agent_runtime.serve_process.frames import current_serve_request_id  # noqa: E402
from agent_runtime.serve_process.queued_turn_origin import send_origin, serve_turn_request  # noqa: E402
from agent_runtime.serve_process.argv_lane import ServeHarness  # noqa: E402
from agent_runtime.serve_process.boot import (  # noqa: E402
    _prewarm_persona_chat_actors,
    _prewarm_provider_runtime,
    install_harness_skills_at_boot,
)
from agent_runtime.serve_process.session import serve_loop  # noqa: E402
from agent_runtime.serve_process.in_memory import (  # noqa: E402
    EmbeddedServe,
    configure_app_folder,
    delete_namespace,
)

__layer__ = "lanes"

__all__ = [
    "DEFAULT_POOL_SIZE",
    "EmbeddedServe",
    "ServeHarness",
    "_prewarm_persona_chat_actors",
    "_prewarm_provider_runtime",
    "configure_app_folder",
    "current_serve_request_id",
    "delete_namespace",
    "install_harness_skills_at_boot",
    "send_origin",
    "serve_loop",
    "serve_turn_request",
]
