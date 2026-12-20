"""The argv lane: one request's record, :class:`ServeHarness` — what the entry that starts a serve
lends it from the command line — and :class:`ArgvLane`, the harness parser tree its serve was handed
and ``dispatch`` with its three typed exits (RL-24).
"""

from __future__ import annotations

import argparse
import threading
import time
from dataclasses import dataclass
from agent.interrupt_scope import InterruptScope
from typing import Any, Callable

from hermes_cli.harness_parts.serve.constants import (
    _CHAT_TURN_COMMANDS,
    _LONG_RUN_COMMANDS,
)

__layer__ = "lanes"

__all__ = [
    "ARGV_ROOT",
    "ArgvLane",
    "ArgvRootUnsupported",
    "HandlerExit",
    "HarnessParserUnbound",
    "ServeHarness",
    "_ArgvRequest",
    "_clean_argv_root",
    "_system_exit_code",
]


class _ArgvRequest:
    __slots__ = (
        "accepted",
        "argv",
        "cancel_event",
        "from_gateway",
        "interrupt_scope",
        "is_chat_turn",
        "is_long_run",
        "key",
        "owner",
        "principal",
        "progress_monotonic",
        "relayed_session",
        "requester",
        "rid",
        "secrets",
        "sink",
        "started_monotonic",
        "submitted_monotonic",
        "turn_request_id",
    )

    def __init__(
        self,
        rid: str,
        argv: list[str],
        *,
        owner: str = "stdio",
        sink: Any = None,
        turn_request_id: str | None = None,
        from_gateway: bool = False,
    ):
        self.principal = None
        #: The turn's secrets the method lane handed over (``chat_turn.turn_secrets``), bound for its run only.
        self.secrets: dict[str, Any] = {}
        #: The ``RpcCaller`` this request runs as (``serve.authorization.turn_tokens``): the connection's, or the
        #: turn requester a relayed verb's token names. ``None`` runs as before (a direct dispatch in a test).
        self.requester = None
        #: The session a relayed verb's turn shell named, bound for the record (``requested_by``) only.
        self.relayed_session = None
        self.rid = rid
        self.argv = argv
        tail = argv[1:] if argv and argv[0] == "harness" else argv
        self.is_chat_turn = any(
            tuple(tail[: len(shape)]) == shape for shape in _CHAT_TURN_COMMANDS
        )
        #: A generate verb that runs for minutes. Derived from the same argv
        #: tail, by the same prefix match, so the two marks cannot disagree
        #: about where a command name starts — and a sibling flag rather than a
        #: `holds_drain` union because the drain frame reports the two
        #: separately: an operator asking why a restart is waiting needs to know
        #: WHICH kind of work is holding it, and the counts have different
        #: cures (a chat turn ends in seconds; a generation may be fifteen
        #: minutes from done).
        self.is_long_run = any(
            tuple(tail[: len(shape)]) == shape for shape in _LONG_RUN_COMMANDS
        )
        self.cancel_event = threading.Event()
        self.interrupt_scope = InterruptScope()
        #: Which connection asked. ``stdio`` for the inherited pipe.
        self.owner = owner
        #: The inflight-table key. Request ids are chosen by CLIENTS, so two
        #: connections may legitimately both use ``req-1``; the table is keyed
        #: per owner so neither can collide with — or cancel — the other's work.
        #: Stdio keeps the bare id, so its frames and its drain reports are
        #: byte-identical to the single-transport loop.
        self.key = rid if owner == "stdio" else f"{owner}:{rid}"
        #: Where this request's frames go. None means stdout.
        self.sink = sink
        #: Set only for a turn started by the METHOD lane (gateway Stage 3): the
        #: ``turn_request_id`` whose accept receipt this worker settles when it
        #: exits. ``None`` for every argv request, including the argv chat turns
        #: a local launcher sends — the receipt exists to close the RPC lane's
        #: accept window and a local send never opens one.
        self.turn_request_id = turn_request_id
        #: The turn was started by a paired device or peer over the gateway
        #: lane. Read by the app-function link: the Launcher is told the
        #: caller's origin on every app-function request it answers.
        self.from_gateway = from_gateway
        #: When the dispatcher took it. Set HERE rather than in ``_run``,
        #: because the gap between the two is the whole point: it is the time
        #: the request spent in the pool's queue, and that time is invisible to
        #: the worker that eventually runs it.
        self.submitted_monotonic = time.monotonic()
        #: When a pool worker entered ``_run``, or ``None`` while still queued.
        #: This single field is the difference between "the pool is full and
        #: your request has not started" and "your request is running and its
        #: side effects may already have landed" — which used to be the same
        #: silence on the wire.
        self.started_monotonic: float | None = None
        #: When the liveness pump last described this request, so a long turn
        #: is reported on a cadence rather than on every pump tick.
        self.progress_monotonic: float | None = None
        #: A chat turn's accepted-not-anchored hold (``turn_activity.AcceptedTurn``),
        #: taken by the lane that submits it; ``None`` for every other request.
        self.accepted: Any = None


class HarnessParserUnbound(RuntimeError):
    """An argv request reached a lane whose serve was handed no harness parser tree."""


def _system_exit_code(exc: SystemExit) -> int:
    """``SystemExit.code`` as an int, by the interpreter's own conventions.

    ``None`` is success and a non-int (a message string, the shape
    ``sys.exit("usage: …")`` produces) is the shell's generic failure — the
    normalisation the request loop has always applied, written once now that
    two call sites need it.
    """

    raw = exc.code
    if isinstance(raw, int):
        return raw
    return 0 if raw is None else 2


#: The ONE argv root this lane owns. ``ArgvLane.parser`` builds the
#: harness tree and nothing else, so every other root — ``profile``, ``agent``,
#: ``gateway`` — reaches the parser only to be rejected by it (RL-24/R-C11).
ARGV_ROOT = "harness"


def _clean_argv_root(value: Any) -> str:
    """The rejected root, safe to put on a frame: printable, one line, bounded.

    The value came off the wire, and a refusal that echoes an unbounded caller
    string is how a rejection becomes a write amplifier. Sixteen characters is
    longer than every root this CLI has.
    """

    text = "".join(ch for ch in str(value or "") if ch.isprintable()).strip()
    return text[:16]


class HandlerExit(SystemExit):
    """A ``SystemExit`` raised by a request HANDLER, after the parser bound it.

    The distinction this type exists to make is the whole of RL-24. The
    launcher's stale-child fallback re-runs an ``argv_parse_failed`` argv on a
    fresh CLI, and it is allowed to do that only because that word is supposed
    to mean "the parser refused this before anything ran". A handler that calls
    ``sys.exit()`` has already had its effect; reporting it with the parser's
    word invites a SECOND effect. So the handler's exit is converted here, at
    the only place that knows which of the two raised, and :func:`serve_loop`
    answers it with its own terminal frame.

    A ``SystemExit`` subclass on purpose: every other caller of
    :meth:`ArgvLane.dispatch` — ``hermes_cli.main``, the test harness CLI — keeps
    the exact process behaviour it had, because to a plain ``except SystemExit``
    this IS one.
    """

    def __init__(self, code: int) -> None:
        super().__init__(code)
        #: The handler's exit code, already normalised to an int.
        self.handler_code = code


class ArgvRootUnsupported(SystemExit):
    """An argv whose root is not :data:`ARGV_ROOT`, refused BEFORE parsing.

    ``hermes profile delete <profile> --yes`` is a real CLI verb (R-C11), and
    the launcher rendered it into this lane for as long as the capability has
    existed. What it met was an argparse ``invalid choice`` — indistinguishable
    from a stale child that has not learned a new verb — so the launcher's
    fallback re-ran the identical argv the identical way, forever. Refusing by
    NAME, before a parser is built, is what lets the far side route the verb to
    the machine that owns it instead of retrying a lane that can never carry it.
    """

    def __init__(self, root: str) -> None:
        super().__init__(2)
        #: The rejected root, exactly as it arrived (bounded when framed).
        self.root = root


@dataclass(frozen=True, slots=True)
class ServeHarness:
    """What the entry that starts a serve lends it from the command line, so the serve imports no part
    of the CLI.

    ``add_tree`` adds the ``harness`` parser tree to a subparsers action (the desktop ``serve``
    trampoline's whole tree, the phone's two chat-turn verbs); ``render_error`` turns an exception a
    handler raised into the harness error envelope and its exit code (``errors.emit_harness_error``);
    ``bind_doors`` binds the CLI's handlers the mission-chat door runs, before any request can run a
    turn (``mission_chat_door_binding.bind_mission_chat_door``, ruling Q10). Built by
    ``chat_turn_argv.serve_harness``.
    """

    add_tree: Callable[[Any], None]
    render_error: Callable[..., int]
    bind_doors: Callable[[], None]


class ArgvLane:
    """One serve's argv lane: the harness its entry handed in, and ``dispatch``.

    The entry that starts the serve owns the harness: the desktop ``serve`` trampoline hands in the
    whole ``hermes harness`` tree (``serve_verbs._cmd_serve_trampoline`` → ``_cmd_serve``), the
    phone's entry the two chat-turn verbs (``chat_turn_argv.serve_harness()``, handed to
    :class:`~hermes_cli.harness_parts.serve.in_memory.EmbeddedServe`). So this package never imports
    the parser package (which imports every verb family) or the CLI's error envelope, and two serves in
    one process each parse with their own tree.
    """

    __slots__ = ("_harness",)

    def __init__(self, harness: ServeHarness | None) -> None:
        #: The entry's harness; ``None``: none was handed in.
        self._harness = harness

    def parser(self) -> argparse.ArgumentParser:
        """A fresh top-level parser holding only the harness tree. Built per
        request: cheap next to any handler, and avoids sharing one parser
        across pool threads."""

        if self._harness is None:
            raise HarnessParserUnbound(
                "the serve argv lane has no harness parser; the serve trampoline (desktop) or "
                "the phone's entry hands its harness to the serve (harness=)"
            )
        parser = argparse.ArgumentParser(prog="hermes")
        subparsers = parser.add_subparsers(dest="command")
        self._harness.add_tree(subparsers)
        return parser

    def dispatch(self, argv: list[str]) -> int:
        """Parse and run one request exactly as ``hermes <argv…>`` would,
        including the harness error-envelope contract.

        Three ways out, and they are deliberately three different exceptions
        (RL-24): :class:`ArgvRootUnsupported` before anything is built, a bare
        ``SystemExit`` from ``parse_args`` — which the loop maps to
        ``argv_parse_failed``, unchanged — and :class:`HandlerExit` from the
        handler. Only the middle one means "nothing ran".
        """
        root = argv[0] if argv else ""
        if root != ARGV_ROOT:
            raise ArgvRootUnsupported(str(root))

        # Everything from here to ``func`` is the PARSER's. A ``SystemExit`` out of
        # either ``parse_args`` call — a usage error, or the ``--help`` exit-0 for a
        # root verb with no handler — propagates as itself and is the only thing the
        # loop is allowed to call a parse failure.
        parser = self.parser()
        args = parser.parse_args(argv)
        func = getattr(args, "func", None)
        if func is None:
            parser.parse_args([*argv, "--help"])  # exits 0 after printing help
            return 0
        try:
            code = func(args)
        except SystemExit as exc:
            raise HandlerExit(_system_exit_code(exc)) from exc
        except BaseException as exc:  # mirror hermes_cli.main harness dispatch
            return self._harness.render_error(exc, args=args)
        return code if isinstance(code, int) else 0
