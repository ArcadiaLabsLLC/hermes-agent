"""A paired install's chat send as a checked, typed value: what ``peer.agent_chat.execute`` carries once its params
are read. Every field is already checked (``agent_runtime.rpc_methods.chat_send_params``).

Layer: ``models``. Stdlib only.
"""

from __future__ import annotations

from dataclasses import dataclass

__layer__ = "models"
__all__ = ["PeerChatSend"]


@dataclass(frozen=True)
class PeerChatSend:
    """A paired install's agent asking one of this install's agents (``peer.agent_chat.execute``).

    ``peer_install_id`` is never a param: the RPC handler reads it off the authenticated connection.
    """

    peer_install_id: str
    turn_request_id: str
    target: str
    message: str
    session_id: str = ""
    title: str = ""
    new_session: bool = False
    max_seconds: float | None = None
    clarify_token: str = ""
    correlation_id: str | None = None
