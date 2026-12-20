"""The socket lane — one durable, multi-client serve per runtime root (the package map, rule 16).

Entry points (what calls in):

* ``server.ServeSocketServer`` — the serve boot binds and runs it
  (``harness_parts.serve.subscriptions``); ``owner_lock.SocketOwnerLock`` decides
  which serve may.
* ``client.ServeSocketClient`` / ``target.resolve_socket_target`` — every client
  (``serve connect``, ``media_proxy``, ``agent_runtime.running_work.dispatch.agent_chat_dispatch``, peers).
* ``hello`` — the proof and the typed outcome the gateway authenticator
  (``serve_gateway_credentials``) returns.

Modules, lowest layer first (no module imports one above it — W0-G6):

- ``vocabulary``: every socket-lane constant: the loopback host, lock and owner file names, connection and hello
  limits, the hello contract version, the ``REJECT_*`` reasons, timeouts and owner states.
- ``wire``: reads bounded newline-framed lines, parses a frame's JSON object, coerces text, classifies accept
  errors and stamps ``reached_at``.
- ``chat_frames``: after the hello, reads one enlarged line for a caller allowed to send pictures, a
  ``runtime.chat.message`` with images or files, bounded so only the attachment bytes exceed the ordinary limit.
- ``hello``: the hello's checks: the per-peer rate limiter, the HMAC proof and its verification, the protocol and
  pin-mismatch errors and the typed authentication outcome.
- ``owner_lock``: decides which one serve owns a runtime root's socket, through a byte-range file lock and an
  owner record, and runs the drain handshake.
- ``connection``: one accepted, authenticated client: its framed writer, its row in the connections census and
  its close.
- ``target``: works out where a client should connect, from the owner record and the serve registry.
- ``handshake``: on each new socket, wraps TLS, requires and authenticates the hello, sends the typed rejection,
  then runs the read loop.
- ``admit``: admits authenticated connections, dispatches their frames, counts them and drops or drains them.
- ``server``: binds the serve's socket and hands each accepted connection to the admitter.
- ``client``: connects to a serve as a client: TLS wrap, any of the four hello kinds, framed send and read.
- ``join_hello``: one ``peers join`` candidate's join hello, the dial ``devices.gateway_peers_join`` is handed.
- ``cli_route``: relays one ``harness …`` command line to the live serve, with the one rule for when it may run
  locally instead.

Stores written: ``<runtime_root>/<SOCKET_LOCK_FILENAME>`` and
``<SOCKET_OWNER_FILENAME>`` (``owner_lock`` only). The protocol (hello v3,
reject reasons, drain, TLS pin) is documented once, in
``docs/agent-runtime-harness/03-transport-and-wire.md`` § "The socket lane".
"""

from __future__ import annotations

from typing import Any

#: Every exported name and the family it lives in. Resolved on first use (PEP 562), so
#: importing one family never imports the rest: a phone ships the admit, handshake and
#: client families of this package and not the listener or the owner lock
#: (``bundled-phone.yaml``, review w1118a.79).
_EXPORTS: dict[str, str] = {
    "AUTH_FAILURE_REJECT_REASONS": "vocabulary",
    "DEFAULT_MAX_CONNECTIONS": "vocabulary",
    "DEFAULT_MAX_PENDING_CONNECTIONS": "vocabulary",
    "HELLO_FAILURE_LIMIT": "vocabulary",
    "HELLO_FAILURE_WINDOW_SECONDS": "vocabulary",
    "HELLO_PROOF_ALGORITHM": "vocabulary",
    "MAX_LINE_BYTES": "vocabulary",
    "NONCE_BYTES": "vocabulary",
    "REJECT_BAD_PROOF": "vocabulary",
    "REJECT_DRAINING": "vocabulary",
    "REJECT_DEVICE_ACCOUNT_UNBOUND": "vocabulary",
    "REJECT_EXTERNAL_ACCESS_OFF": "vocabulary",
    "REJECT_HANDSHAKE_THROTTLED": "vocabulary",
    "REJECT_HELLO_MALFORMED": "vocabulary",
    "REJECT_HELLO_REQUIRED": "vocabulary",
    "REJECT_HELLO_TIMEOUT": "vocabulary",
    "REJECT_HELLO_TOO_LONG": "vocabulary",
    "REJECT_RATE_LIMITED": "vocabulary",
    "REJECT_TLS_HANDSHAKE_FAILED": "vocabulary",
    "REJECT_TOO_MANY_CONNECTIONS": "vocabulary",
    "REJECT_TOO_MANY_PENDING": "vocabulary",
    "SOCKET_HOST": "vocabulary",
    "SOCKET_LOCK_DRAIN_POLL_SECONDS": "vocabulary",
    "SOCKET_LOCK_DRAIN_WAIT_SECONDS": "vocabulary",
    "SOCKET_LOCK_FILENAME": "vocabulary",
    "SOCKET_OWNER_FILENAME": "vocabulary",
    "SocketLockResult": "owner_lock",
    "SocketOwnerLock": "owner_lock",
    "read_socket_owner": "owner_lock",
    "socket_lock_path": "owner_lock",
    "socket_owner_path": "owner_lock",
    "HELLO_CONTRACT_VERSION": "hello",
    "HelloAuthOutcome": "hello",
    "HelloRateLimiter": "hello",
    "ServeCertificatePinMismatch": "hello",
    "ServeHelloProtocolError": "hello",
    "hello_proof": "hello",
    "verify_hello_proof": "hello",
    "ServeSocketServer": "server",
    "CLASSIFICATION_OWNER_FILE_UNVERIFIED": "target",
    "SocketTarget": "target",
    "resolve_socket_target": "target",
    "ServeSocketClient": "client",
}

#: The families, importable as attributes of the package as before.
_FAMILIES = frozenset({"vocabulary", "owner_lock", "hello", "connection", "server", "admit",
                       "handshake", "target", "client", "cli_route", "wire"})


def __getattr__(name: str) -> Any:
    from importlib import import_module

    if name in _FAMILIES:
        return import_module(f"{__name__}.{name}")
    family = _EXPORTS.get(name)
    if family is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(import_module(f"{__name__}.{family}"), name)


__layer__ = "lanes"

__all__ = [
    "AUTH_FAILURE_REJECT_REASONS",
    "CLASSIFICATION_OWNER_FILE_UNVERIFIED",
    "DEFAULT_MAX_CONNECTIONS",
    "DEFAULT_MAX_PENDING_CONNECTIONS",
    "HELLO_CONTRACT_VERSION",
    "HELLO_FAILURE_LIMIT",
    "HELLO_FAILURE_WINDOW_SECONDS",
    "HELLO_PROOF_ALGORITHM",
    "MAX_LINE_BYTES",
    "NONCE_BYTES",
    "REJECT_BAD_PROOF",
    "REJECT_DRAINING",
    "REJECT_DEVICE_ACCOUNT_UNBOUND",
    "REJECT_EXTERNAL_ACCESS_OFF",
    "REJECT_HANDSHAKE_THROTTLED",
    "REJECT_HELLO_MALFORMED",
    "REJECT_HELLO_REQUIRED",
    "REJECT_HELLO_TIMEOUT",
    "REJECT_HELLO_TOO_LONG",
    "REJECT_RATE_LIMITED",
    "REJECT_TLS_HANDSHAKE_FAILED",
    "REJECT_TOO_MANY_CONNECTIONS",
    "REJECT_TOO_MANY_PENDING",
    "SOCKET_HOST",
    "SOCKET_LOCK_DRAIN_POLL_SECONDS",
    "SOCKET_LOCK_DRAIN_WAIT_SECONDS",
    "SOCKET_LOCK_FILENAME",
    "SOCKET_OWNER_FILENAME",
    "HelloAuthOutcome",
    "HelloRateLimiter",
    "ServeCertificatePinMismatch",
    "ServeHelloProtocolError",
    "ServeSocketClient",
    "ServeSocketServer",
    "SocketLockResult",
    "SocketOwnerLock",
    "SocketTarget",
    "hello_proof",
    "read_socket_owner",
    "resolve_socket_target",
    "socket_lock_path",
    "socket_owner_path",
    "verify_hello_proof",
]
