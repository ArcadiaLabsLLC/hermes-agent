"""The handshake half of ``ServeSocketServer``: TLS wrap, the mandatory hello,
authentication, the typed rejection, and the post-hello read loop.

Functions that take the server rather than methods on it: the server owns the
listener, the connection table and the counters; this module owns the protocol
steps a single accepted socket walks. Split out so ``server`` reads as the
lifecycle (bind, accept, admit, drain, close) and this file as the wire.
"""

from __future__ import annotations

import secrets
import socket
import time
from typing import TYPE_CHECKING, Any

from agent_runtime.serve.socket.serve_socket.vocabulary import (
    AUTH_FAILURE_REJECT_REASONS,
    HELLO_PROOF_ALGORITHM,
    NONCE_BYTES,
    REJECT_ACCOUNT_SIGNED_OUT,
    REJECT_BAD_PROOF,
    REJECT_HELLO_MALFORMED,
    REJECT_HELLO_REQUIRED,
    REJECT_HELLO_TIMEOUT,
    REJECT_HELLO_TOO_LONG,
    _REJECT_LINGER_SECONDS,
)
from agent_runtime.serve.socket.serve_socket.hello import (
    HELLO_CONTRACT_VERSION,
    HelloAuthOutcome,
    verify_hello_proof,
)
from agent_runtime.serve.socket.serve_socket.connection import SocketConnection
from agent_runtime.serve.socket.serve_socket.wire import _LineReader, _LineTooLong, _client_text, _parse_object

__layer__ = "lanes"

__all__ = ["authenticate_hello", "handshake", "read_loop", "reject", "wrap_tls"]

if TYPE_CHECKING:
    from agent_runtime.serve.socket.serve_socket.chat_frames import AuthenticatedRequestReader
    from agent_runtime.serve.socket.serve_socket.admit import ConnectionAdmitter as ServeSocketServer


def handshake(
    server: ServeSocketServer,
    connection: SocketConnection,
    sock: socket.socket,
    key: str,
    *,
    binding: Any = None,
    initial_bytes: bytes = b"",
) -> _LineReader | None:
    """Challenge, verify, admit. Returns the reader, or None on rejection.

    The SERVER speaks first — one ``server_hello`` carrying a nonce minted
    for THIS connection — and the client answers with an HMAC over it. The
    token never appears on the wire in either direction, so a captured
    transcript authenticates nothing and cannot be replayed: the next
    connection demands a proof over a different nonce.

    What an unauthenticated peer learns is deliberately bounded to the
    challenge itself (nonce, boot id, contract numbers, algorithm). No
    build, no runtime root, no answer to any op — the boot id is disclosed
    because a client must be able to tell "the service I was talking to
    restarted" from "a different service answered" BEFORE it commits to a
    handshake, and it is a per-boot random value that authorises nothing.
    """

    reader = _LineReader(sock, initial=initial_bytes)
    nonce = secrets.token_hex(NONCE_BYTES)
    message = _challenge(server, connection, reader, nonce)
    if message is None:
        return None
    # `binding` — the port this server actually listens on, or the lane id a
    # phone minted for the lane it dialled — never a value from the peer's
    # frame, which is the whole point of the binding.
    if binding is None:
        binding = server._port or 0
    if not server.admission_open:
        connection.close("listener_retired")
        return None
    outcome = authenticate_hello(server, message, nonce, binding)
    if not outcome.ok:
        # ONE typed frame, and nothing else: a rejected connection never
        # learns anything about the runtime it failed to reach. On the
        # gateway lane every credential failure — no device named, unknown
        # id, revoked row, wrong proof — collapses into this single reason,
        # so a peer cannot map which device ids exist by watching it change.
        reject(server, connection, outcome.reject_reason, detail=outcome.refusal_detail)
        return None
    _bind_identity(connection, outcome)
    server._rate_limiter.record_success()
    # Symmetry the first pass missed: a completed handshake proves the lane
    # is reachable and answering, so the SILENCE throttle has nothing left
    # to protect against either. Cleared only by time, a burst of abandoned
    # connections went on refusing the client holding the right credential —
    # the same "the server's own state locks out a good client" shape the
    # auth limiter was given `record_success` to retire.
    server._timeout_limiter.record_success()
    connection.client = _client_text(message.get("client"))
    connection.client_build = _client_text(message.get("client_build"))
    if not _admit_hello(server, connection, reader, message, key):
        return None
    try:
        sock.settimeout(server._io_timeout)
    except OSError:
        pass
    server._emit_log(_open_log(server, connection, key))
    try:
        connection.emit(server._hello_payload(message, connection))
    except Exception:
        server._drop_connection(connection, reason="hello_write_failed")
        return None
    return reader


def _challenge(
    server: ServeSocketServer, connection: SocketConnection, reader: _LineReader, nonce: str
) -> dict[str, Any] | None:
    """Send the ``server_hello`` challenge and read the client's hello; None once rejected or closed."""
    try:
        connection.emit(
            {
                "event": "server_hello",
                "nonce": nonce,
                "boot_id": server._boot_id,
                "contract": server._frame_contract,
                "hello_contract": HELLO_CONTRACT_VERSION,
                "algorithm": HELLO_PROOF_ALGORITHM,
            }
        )
    except Exception:
        connection.close("server_hello_write_failed")
        return None
    try:
        hello_line = reader.read_line(deadline_seconds=server._hello_deadline)
    except _LineTooLong:
        # A peer that FLOODED is not a peer that was silent. Charging this
        # to the timeout throttle accounted an attack as an absence, and
        # let it consume the budget reserved for genuinely quiet clients.
        reject(server, connection, REJECT_HELLO_TOO_LONG)
        return None
    except Exception:
        hello_line = None
    if hello_line is None:
        # NOT an auth failure: a peer that said nothing presented no
        # credential to be wrong about. It gets its own throttle instead,
        # so silence can still be bounded without locking out clients that
        # hold the right secret.
        with server._lock:
            server._hello_timeouts += 1
        server._timeout_limiter.record_failure()
        reject(server, connection, REJECT_HELLO_TIMEOUT)
        return None
    message = _parse_object(hello_line)
    if message is None:
        reject(server, connection, REJECT_HELLO_MALFORMED)
        return None
    if message.get("op") != "hello":
        reject(server, connection, REJECT_HELLO_REQUIRED)
        return None
    return message


def _bind_identity(connection: SocketConnection, outcome: HelloAuthOutcome) -> None:
    """Copy who the hello proved onto the connection."""
    connection.machine_id = outcome.machine_id
    connection.namespace = _own_namespace()
    connection.device_id = outcome.device_id
    connection.device_tier = outcome.device_tier
    connection.device_kind = outcome.device_kind
    connection.bound_instances = tuple(outcome.bound_instances or ())
    connection.pairing_token = outcome.issued_token
    connection.peer_install_id = outcome.peer_install_id
    connection.peer_secret = outcome.issued_peer_secret
    connection.peer_secret_expires_at = outcome.issued_peer_secret_expires_at
    connection.computer_id = outcome.computer_id
    connection.computer_grant = outcome.computer_grant
    connection.computer_binding = outcome.computer_binding


def _admit_hello(
    server: ServeSocketServer, connection: SocketConnection, reader: _LineReader, message: dict[str, Any], key: str
) -> bool:
    """Revalidate admission and join the connection table; False when retired or handed off."""
    # Authentication can block on a credential store. Revalidate the same
    # generation at the point where this socket becomes usable or is transferred.
    with server.admission_lock:
        if not server.admission_open or server._draining or server._stop.is_set():
            connection.close("listener_retired")
            return False
        handoff = server._handoff
        if handoff is not None and handoff(server, connection, reader, message):
            # The hook TOOK the socket (a call opened or attached to): it never
            # joins this table and no read loop runs on it here.
            return False
        connection.authenticated = True
        with server._lock:
            server._connections[key] = connection
            server._accepted += 1
    if not _still_paired(server, connection):
        server._drop_connection(connection, reason="unpaired")
        return False
    return True


def _still_paired(server: ServeSocketServer, connection: SocketConnection) -> bool:
    """Whether the row this hello proved is still there, asked once the connection is in the table: a removal takes
    the row first and then closes what the table holds, so one of the two sees the other."""

    if connection.device_id is None and connection.peer_install_id is None:
        return True
    from agent_runtime.devices import credential_stands

    # MUTATION: answer True and test_a_line_opened_as_the_row_goes_is_closed keeps the connection.
    return credential_stands(server._store_root, device_id=connection.device_id,
                             peer_install_id=connection.peer_install_id)


def _open_log(server: ServeSocketServer, connection: SocketConnection, key: str) -> dict[str, Any]:
    """The ``serve_socket_connection_open`` log row for an admitted connection."""
    open_log: dict[str, Any] = {
        "event": "serve_socket_connection_open",
        "connection": key,
        "client": connection.client,
        "client_build": connection.client_build,
        "peer": connection.peer,
    }
    if connection.device_id is not None:
        # Additive on a gateway row only, so every existing consumer of this
        # line reads the shape it was written against. A device id is the
        # one thing that makes a remote connection auditable after the fact;
        # the credential that proved it appears here as it appears
        # everywhere else, which is nowhere.
        open_log["transport"] = server._transport_name
        open_log["device_id"] = connection.device_id
        open_log["device_tier"] = connection.device_tier
        if connection.device_kind == "channel":
            open_log["device_kind"] = connection.device_kind
    if connection.peer_install_id is not None:
        # The peer half of the same line, and the reason is the same one:
        # an install id is what makes a cross-install connection auditable
        # after the fact. The credential that proved it appears here as it
        # appears everywhere else, which is nowhere.
        open_log["transport"] = server._transport_name
        open_log["peer_install_id"] = connection.peer_install_id
    return open_log


def authenticate_hello(
    server: ServeSocketServer, message: dict[str, Any], nonce: str, port: Any
) -> HelloAuthOutcome:
    """Who is this? The per-root token by default; a device when injected.

    The DEFAULT arm is the loopback lane's original code, moved and not
    rewritten: read this root's shared secret, recompute the proof over the
    nonce and the listening port, compare in constant time. A server built
    with no ``authenticator`` therefore behaves byte-for-byte as it did
    before this seam existed, which is the invariant Stage 1 owes the local
    launcher and the CLI.

    An authenticator that RAISES is a refusal, never an admission. The
    gateway lane's reads a store off disk on a path an unauthenticated peer
    drives, so the failure is ordinary rather than exotic — and the one
    answer that must never come out of an exception handler here is "yes".
    """

    if server._authenticator is not None:
        try:
            outcome = server._authenticator(message, nonce, port)
        except Exception:
            with server._lock:
                server._handshake_errors += 1
                server._last_handshake_error = "authenticator_failed"
            return HelloAuthOutcome(ok=False, reject_reason=REJECT_BAD_PROOF)
        if not isinstance(outcome, HelloAuthOutcome):  # pragma: no cover
            return HelloAuthOutcome(ok=False, reject_reason=REJECT_BAD_PROOF)
        from agent_runtime.agents import account_said_to_be_out

        # Every paired caller of every lane proves itself here; this computer's own window has the token below.
        # MUTATION: skip this and test_a_paired_device_comes_in_while_the_account_is_signed_in is greeted.
        if outcome.ok and account_said_to_be_out():
            return HelloAuthOutcome(ok=False, reject_reason=REJECT_ACCOUNT_SIGNED_OUT)
        return outcome
    try:
        token = server._token_provider()
    except Exception:
        token = None
    if not isinstance(port, int):
        # The per-root token is bound to a listening port; a lane id is no port,
        # and a lane is always admitted by an authenticator.
        return HelloAuthOutcome(ok=False, reject_reason=REJECT_BAD_PROOF)
    ok = verify_hello_proof(message.get("proof"), nonce, token, port=port)
    del token
    # The per-root token lives on THIS machine, so its holder (the local console: this computer's own
    # Eternia) routes under this serve's own machine id (owner 2026-11-24: "Yes, use it").
    # MUTATION: stamp `None` here and test_the_local_console_routes_under_this_machines_own_id reads
    # the unproven marker.
    return HelloAuthOutcome(ok=ok, reject_reason=REJECT_BAD_PROOF, machine_id=_own_machine_id() if ok else None)


def _own_namespace() -> str:
    from agent_runtime.devices import own_namespace

    return own_namespace()


def _own_machine_id() -> str | None:
    from agent_runtime.devices import install_address

    return install_address().get("machine_id")


def wrap_tls(
server: ServeSocketServer, sock: socket.socket) -> Any | None:
    """Server-side TLS handshake. Returns the wrapped socket, or ``None``.

    Never raises: a peer that cannot speak TLS — a port scanner, a browser,
    a client that has not been told this lane is encrypted — is an ordinary
    event on a listener bound beyond loopback, and an exception escaping
    here would land on the pre-auth path the module docstring says must have
    no uncaught calls on it.

    The raw socket is closed by the caller's rejection path; this only
    reports.
    """

    try:
        return server._ssl_context.wrap_socket(sock, server_side=True)
    except Exception:
        return None


def read_loop(
server: ServeSocketServer, connection: SocketConnection, reader: AuthenticatedRequestReader) -> None:
    with connection.reading():
        _read_requests(server, connection, reader)


def _read_requests(
server: ServeSocketServer, connection: SocketConnection, reader: AuthenticatedRequestReader) -> None:
    from agent_runtime.serve.socket.serve_socket.chat_frames import AttachmentReadTimeout

    reason = "client_disconnect"
    try:
        while not server._stop.is_set() and not connection.closed:
            try:
                line = reader.read_line(deadline_seconds=None)
            except AttachmentReadTimeout:
                reason = "attachment_read_timeout"
                break
            except socket.timeout:  # noqa: UP041 - alias differs across versions
                continue
            except OSError as exc:
                reason = f"read_error:{type(exc).__name__}"
                break
            if line is None:
                break
            if not line or line.isspace():
                continue
            try:
                server._dispatch_line(line, connection)
            except Exception as exc:  # a handler fault is not a process fault
                server._emit_log(
                    {
                        "event": "serve_socket_dispatch_error",
                        "connection": connection.key,
                        "client": connection.client,
                        "reason": type(exc).__name__,
                    }
                )
            finally:
                del line  # an idle socket must not retain the previous large frame
                reader.release_frame()
    except _LineTooLong:
        reason = "line_too_long"
    finally:
        reader.release_frame()
        server._drop_connection(connection, reason=reason)


def reject(
server: ServeSocketServer, connection: SocketConnection, reason: str, *, detail: str | None = None) -> None:
    """Refuse one connection, typed, and charge the RIGHT counter.

    Whether this counts as an authentication failure is derived from the
    reason (:data:`AUTH_FAILURE_REJECT_REASONS`) and from nothing else. It
    used to be a boolean the caller passed, defaulting to True, so capacity
    and drain refusals were charged as attacks — and a ``rate_limited``
    refusal re-armed the very window that produced it. That is a permanent,
    server-sustaining lockout: proven live, 12 polite retries with the RIGHT
    credential over 12 seconds, never recovering. A refusal caused by the
    SERVER's own state can never extend a block against the client.
    """

    if reason in AUTH_FAILURE_REJECT_REASONS:
        server._rate_limiter.record_failure()
    with server._lock:
        server._rejected += 1
        server._rejected_by_reason[reason] = (
            server._rejected_by_reason.get(reason, 0) + 1
        )
    connection.try_emit({"event": "hello_rejected", "reason": reason})
    server._emit_log(
        {
            "event": "serve_socket_connection_rejected",
            "connection": connection.key,
            "client": connection.client,
            "peer": connection.peer,
            "reason": reason,
            # The typed local word behind a collapsed wire reason (``hello_machine_mismatch`` …):
            # the serve's own log keeps the distinction, the peer never sees it.
            **({"detail": detail} if detail else {}),
        }
    )
    if server._reject_penalty > 0:
        # Charged here, on the rejected connection's own thread — the accept
        # loop stays responsive for legitimate clients.
        time.sleep(server._reject_penalty)
    # Lingering close: a rejected client has almost always pipelined its
    # next op already, and closing on top of that unread data would RST the
    # connection and can destroy the rejection frame in flight. The typed
    # reason IS the observability of an auth failure; losing it would leave
    # the peer with an unexplained disconnect.
    connection.close(reason, linger_seconds=_REJECT_LINGER_SECONDS)
