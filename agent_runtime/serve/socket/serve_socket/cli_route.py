"""One CLI-to-serve route: relay a ``harness …`` argv to the live serve, with one fallback rule.

Plan: ``docs/agent-runtime-harness/archive/cli-serve-route-2026-10-15.md``. Before this
module two callers each carried the same dial/auth/hello/frame loop
(``harness_parts.query_serve_route.query_via_serve`` and
``hermes_cli.harness_parts.persona.chat_serve_route.relay_send_via_serve``), and each
decided for itself when a failure meant "run it here instead". Now there is one loop,
:func:`relay_argv`, returning a typed :class:`RelayOutcome`, and one rule,
:meth:`RelayOutcome.runs_locally`, keyed by the caller's :class:`FallbackPolicy`:

* ``READ`` — any failure runs the verb locally (a read cannot split anything).
* ``WRITE`` — only NO live serve runs it locally (no socket target, or this process is
  the serve; the store's own lock then guards the write). A live serve that could not be
  reached, refused the request, timed out or failed mid-request is a non-zero exit with
  the reason, never a local run: a write the serve does not see, or a double write.
* ``TURN_HANDOFF`` — ``mission-chat message``'s documented rule: before the argv is sent
  the turn may still run here; once it is sent the turn is the serve's and is never
  re-run here.
"""

from __future__ import annotations

import logging
import os
import socket
import uuid
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

__layer__ = "lanes"

logger = logging.getLogger(__name__)

__all__ = [
    "FallbackPolicy",
    "RelayKind",
    "RelayOutcome",
    "lent_local_model",
    "lent_turn_token",
    "turn_chat",
    "realm_only_read_on_the_serve",
    "relay_argv",
]


class FallbackPolicy(str, Enum):
    READ = "read"
    WRITE = "write"
    TURN_HANDOFF = "turn_handoff"


class RelayKind(str, Enum):
    #: The serve ran the argv; ``code`` is its exit code.
    SERVED = "served"
    #: No live serve for this root (no socket target), or this process IS the serve.
    NO_SERVE = "no_serve"
    #: A live serve exists but nothing was sent: no auth token, dial or hello failed.
    UNREACHED = "unreached"
    #: The argv was sent and the request ended without an exit: an error frame, a
    #: draining refusal, a closed connection or a broken lane.
    REFUSED = "refused"


#: The frames that end one request. ``draining`` answers a request the serve will not run.
_TERMINAL_EVENTS = frozenset({"exit", "error", "draining"})


@dataclass(frozen=True, slots=True)
class RelayOutcome:
    kind: RelayKind
    reason: str = ""
    code: int | None = None
    lines: tuple[str, ...] = ()
    request_id: str = ""
    pid: int | None = None
    boot_id: str | None = None

    def runs_locally(self, policy: FallbackPolicy) -> bool:
        """The one fallback rule (module docstring). ``SERVED`` never runs locally."""

        if self.kind is RelayKind.SERVED:
            return False
        if policy is FallbackPolicy.READ:
            return True
        if policy is FallbackPolicy.TURN_HANDOFF:
            return self.kind in (RelayKind.NO_SERVE, RelayKind.UNREACHED)
        return self.kind is RelayKind.NO_SERVE


def _this_pid() -> int:
    """This process's pid — one name, so the self-dial guard is testable."""

    return os.getpid()


def relay_argv(
    argv: Sequence[str],
    *,
    client: str,
    sink: Callable[[str], Any] | None = None,
    err_sink: Callable[[str], Any] | None = None,
    dial_seconds: float = 10.0,
    read_lap_seconds: float | None = None,
    request_prefix: str = "relay",
    on_sent: Callable[[str], Any] | None = None,
    self_pid: Callable[[], int] | None = None,
    refuse_self_dial: bool = True,
    turn_authority: str | None = None,
) -> RelayOutcome:
    """Send *argv* to this root's live serve and read its reply to the end.

    ``sink`` receives each ``line`` frame as it arrives (then the outcome carries no
    lines); without one the lines are collected on the outcome. ``err_sink`` receives
    ``stderr`` frames. ``read_lap_seconds`` turns the read into idle laps — a lap that
    times out reads again, for a request that may run as long as it runs; without it the
    ``dial_seconds`` timeout bounds every read and a timeout is a ``REFUSED`` outcome.
    ``on_sent`` is called with the request id the moment the argv is on the wire.
    ``self_pid`` answers "which process am I" for the self-dial guard (default: this pid);
    ``refuse_self_dial=False`` turns the guard off for a caller whose argv cannot recurse
    (``harness query … --direct``), where asking its own serve over the socket is harmless.
    ``KeyboardInterrupt`` propagates to the caller, which owns what a detach means.
    """

    from agent_runtime.install_roots import roots
    from agent_runtime.serve.registry.serve_auth import read_token
    from agent_runtime.serve.socket.serve_socket.client import ServeSocketClient
    from agent_runtime.serve.socket.serve_socket.target import resolve_socket_target

    store_root = roots.store_root()
    target = resolve_socket_target(store_root)
    if target is None:
        return RelayOutcome(RelayKind.NO_SERVE, "no_live_serve_socket")
    pid, boot_id = target.pid, target.boot_id
    if refuse_self_dial and pid is not None and int(pid) == (self_pid or _this_pid)():
        return RelayOutcome(RelayKind.NO_SERVE, "this_process_is_the_serve", pid=pid, boot_id=boot_id)
    token = read_token(store_root)
    if not token:
        return RelayOutcome(RelayKind.UNREACHED, "no_auth_token", pid=pid, boot_id=boot_id)
    connection = ServeSocketClient(target.host, target.port, timeout_seconds=dial_seconds)
    rid = f"{request_prefix}-{uuid.uuid4().hex[:12]}"
    try:
        try:
            connection.connect()
            # No client_build: computing the stamp shells out to git (2.9 s measured
            # 2026-10-01); the serve answers ``None`` (not comparable) for a client
            # that names none.
            hello = connection.hello(token=token, client=client)
        except Exception as exc:  # health: allow BLE001 -- a dial/hello failure of any kind is the UNREACHED outcome, logged with its traceback
            logger.debug("cli route: dial/hello to the serve failed", exc_info=True)
            return RelayOutcome(RelayKind.UNREACHED, f"transport_failed:{type(exc).__name__}",
                                request_id=rid, pid=pid, boot_id=boot_id)
        if not isinstance(hello, dict) or hello.get("event") != "hello_ok":
            return RelayOutcome(RelayKind.UNREACHED, "hello_rejected", request_id=rid, pid=pid, boot_id=boot_id)
        if read_lap_seconds is not None:
            connection.set_timeout(read_lap_seconds)
        try:
            # ``turn_authority``: an agent turn's token, so the serve runs the verb as that turn's requester.
            frame = {"id": rid, "argv": [str(item) for item in argv]}
            if turn_authority is not None:
                frame["turn_authority"] = turn_authority
            connection.send(frame)
        except Exception as exc:  # health: allow BLE001 -- a send failure of any kind is the REFUSED outcome (it may have landed), logged with its traceback
            logger.debug("cli route: send to the serve failed", exc_info=True)
            return RelayOutcome(RelayKind.REFUSED, f"transport_failed:{type(exc).__name__}",
                                request_id=rid, pid=pid, boot_id=boot_id)
        if on_sent is not None:
            on_sent(rid)
        return _read_to_end(connection, rid, sink=sink, err_sink=err_sink,
                            idle_laps=read_lap_seconds is not None, pid=pid, boot_id=boot_id)
    finally:
        connection.close()


def _read_to_end(
    connection: Any,
    rid: str,
    *,
    sink: Callable[[str], Any] | None,
    err_sink: Callable[[str], Any] | None,
    idle_laps: bool,
    pid: int | None,
    boot_id: str | None,
) -> RelayOutcome:
    lines: list[str] = []

    def refused(reason: str) -> RelayOutcome:
        return RelayOutcome(RelayKind.REFUSED, reason, lines=tuple(lines), request_id=rid, pid=pid, boot_id=boot_id)

    while True:
        try:
            frame = connection.read_frame()
        except socket.timeout as exc:  # noqa: UP041 - an idle lap on a long request, else a real timeout
            if idle_laps:
                continue
            return refused(f"transport_failed:{type(exc).__name__}")
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # health: allow BLE001 -- a broken lane after the send is the REFUSED outcome, logged with its traceback
            logger.debug("cli route: the serve lane broke mid-request", exc_info=True)
            return refused(f"transport_failed:{type(exc).__name__}")
        if frame is None:
            return refused("serve_closed_connection")
        if frame.get("id") != rid:
            continue
        event = frame.get("event")
        if event == "line":
            text = str(frame.get("line") or "")
            if sink is None:
                lines.append(text)
            else:
                sink(text)
        elif event == "stderr":
            if err_sink is not None:
                err_sink(str(frame.get("line") or ""))
        elif event in _TERMINAL_EVENTS:
            if event == "draining":
                return refused("serve_draining")
            error = frame.get("error")
            if error:
                return refused(str(error))
            return RelayOutcome(RelayKind.SERVED, code=int(frame.get("code") or 0), lines=tuple(lines),
                                request_id=rid, pid=pid, boot_id=boot_id)


#: How long a turn, and a command of its shell, waits for the serve on a busy computer: without an answer the turn's
#: changes are refused. A serve that is not running answers at once.
_TURN_WAIT_SECONDS = 10.0


@contextmanager
def _asked(method: str, params: dict[str, Any], timeout_seconds: float) -> Iterator[dict[str, Any] | None]:
    """This root's live serve's answer to one call from THIS process (the session owner's), on a connection kept open
    for the block: what the serve lends lasts as long. ``None`` when no serve runs."""

    from agent_runtime.install_roots import roots
    from agent_runtime.serve.registry.serve_auth import read_token
    from agent_runtime.serve.socket.serve_socket.client import ServeSocketClient
    from agent_runtime.serve.socket.serve_socket.target import resolve_socket_target

    store_root = roots.store_root()
    target, auth = resolve_socket_target(store_root), read_token(store_root)
    if target is None or not auth:
        yield None
        return
    connection = ServeSocketClient(target.host, target.port, timeout_seconds=timeout_seconds)
    try:
        connection.connect()
        connection.hello(token=auth, client="session-owner-turn")
        connection.send({"jsonrpc": "2.0", "id": method, "method": method, "params": params})
        while (frame := connection.read_frame()) is not None and frame.get("id") != method:
            pass
        yield frame or {}
    finally:
        connection.close()


def realm_only_read_on_the_serve(realm_id: str) -> bool:
    """Whether this root's live serve knows that this computer's account may only read the realm: Eternia tells the
    serve alone. ``False`` in the serve itself, with none running, and when it does not answer: the add goes on."""

    from agent_runtime.install_roots import roots
    from agent_runtime.serve.socket.serve_socket.target import resolve_socket_target

    try:
        target = resolve_socket_target(roots.store_root())
        if target is None or target.pid == _this_pid():
            return False
        with _asked("runtime.realm.rights.get", {"realm_id": realm_id}, 3.0) as frame:
            return ((frame or {}).get("result") or {}).get("only_read") is True
    except Exception:  # health: allow BLE001 -- no answer is not a missing right
        logger.warning("no serve said whether this account may publish the realm; the agent is added", exc_info=True)
        return False


@contextmanager
def lent_turn_token(origin: str, session_id: str) -> Iterator[str]:
    """The token this root's live serve lends a turn that runs in THIS process (the session owner's), for the turn:
    it is good while the connection stays open, so the turn's end, or this process's, ends it. The serve keeps
    *session_id*, the turn's chat, with it. ``""`` when no serve lends one: the turn runs, and its shell's ``harness`` changes are refused. ``origin``: the RPC's word."""

    with ExitStack() as connection:
        lent = ""
        try:
            frame = connection.enter_context(_asked(
                "runtime.gateway.turn_token", {"origin": origin, "session_id": session_id}, _TURN_WAIT_SECONDS))
            lent = str(((frame or {}).get("result") or {}).get("token") or "")
            if not lent:
                logger.warning("no serve lent this turn a token (%s); its harness changes are refused",
                               "none is running" if frame is None else "it answered without one")
        except Exception:  # health: allow BLE001 -- no token is the closed answer: the turn's shell is refused
            logger.warning("no serve lent this turn a token; its harness changes are refused", exc_info=True)
        yield lent


def turn_chat(token: str) -> tuple[str, str]:
    """The chat this root's live serve lent a turn's *token* for and the kind of caller who started it; two
    ``""`` once the turn has ended, for a token it never lent, and when no serve answers."""

    try:
        with _asked("runtime.gateway.turn_chat", {"token": token}, _TURN_WAIT_SECONDS) as frame:
            told = (frame or {}).get("result") or {}
            return str(told.get("session_id") or ""), str(told.get("started_by") or "")
    except Exception:  # health: allow BLE001 -- no answer is the closed one: nobody is named
        logger.warning("no serve said which chat this turn's token is for", exc_info=True)
        return "", ""


@contextmanager
def lent_local_model(model_id: str, turn_id: str, persona_instance_id: str) -> Iterator[dict[str, Any]]:
    """The route of a saved local model this root's live serve lends a turn that runs in THIS process (the session
    owner's), held while the connection stays open. The serve's own refusal is raised here in its words."""

    from agent_runtime.local_llm import LocalLlamaError

    with ExitStack() as connection:
        frame, cause = None, None
        try:
            frame = connection.enter_context(_asked("runtime.local_llama.lend", {
                "model_id": model_id, "persona_instance_id": persona_instance_id, "turn_id": turn_id}, 15.0))
        except Exception as exc:
            logger.warning("the serve that holds the local models did not answer", exc_info=True)
            cause = exc
        refusal = (frame or {}).get("error") or {}
        details = dict(refusal.get("data") or {})
        if reason := details.pop("reason", None):
            raise LocalLlamaError(reason, str(refusal.get("message") or reason), code=refusal.get("code", -32000), **details)
        if not (runtime := (frame or {}).get("result")):
            raise LocalLlamaError("manager_unavailable", "The Hermes service that runs local models does not answer. "
                                  "Open Eternia on this computer, then send the message again.", code=-32000) from cause
        yield runtime
