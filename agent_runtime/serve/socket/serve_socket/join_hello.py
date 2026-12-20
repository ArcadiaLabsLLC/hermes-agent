"""One ``peers join`` candidate's join hello: connect with the payload's pin, send the hello, answer the reply.

The transport half of ``devices.gateway_peers_join``, which dials through the ``dial_hello`` its caller (the serve's
``runtime.gateway.peers.join``) hands it, because the devices feature sits below the socket.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.devices import JoinPinMismatch
from agent_runtime.serve.socket.serve_socket import client as _client
from agent_runtime.serve.socket.serve_socket.hello import ServeCertificatePinMismatch

__layer__ = "lanes"

__all__ = ["peer_join_hello"]


def peer_join_hello(
    host: Any,
    port: Any,
    *,
    cert_fingerprint: str | None,
    timeout_seconds: float,
    hello: dict[str, Any],
) -> dict[str, Any] | None:
    """Dial one candidate and send the join hello; the far install's reply frame.

    A certificate that is not the pinned one is raised as the devices feature's ``JoinPinMismatch`` (it ends the
    candidate walk); any other failure propagates as it is (the walk records it and moves on). The connection is
    closed either way.
    """

    # Read off its module at call time, so a stand-in client put there is the one dialled.
    connection = _client.ServeSocketClient(
        host,
        port,
        timeout_seconds=timeout_seconds,
        tls=True,
        cert_fingerprint=cert_fingerprint,
    )
    try:
        connection.connect()
        return connection.peer_join_hello(**hello)
    except ServeCertificatePinMismatch as exc:
        raise JoinPinMismatch(str(exc), error_class=type(exc).__name__) from exc
    finally:
        connection.close()
