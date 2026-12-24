"""The paired-computer chat verbs' names, a run's origin keys and states, and the refusal a request raises, spelled
once."""

from __future__ import annotations

from agent_runtime.vocabulary import Refusal

__layer__ = "models"

#: A paired install's agent asks one of this install's; the server reads who asks off the connection, never off params.
PEER_CHAT_EXECUTE_METHOD = "peer.agent_chat.execute"
#: D1.07. Asks the install running a request's turn to stop it.
PEER_CHAT_CANCEL_METHOD = "peer.agent_chat.cancel"

#: Whether a send that is not over waits for its chat or runs in it.
STATE_QUEUED = "queued"
STATE_RUNNING = "running"
#: What a run was sent for, by the keys below and an agent request's own.
ORIGIN_ARG = "send_origin"
#: The origin key a scheduler fire carries (``work_store/serve_scheduler.py``); the ``scheduled_turn``
#: running-work lane reads the sends that name it.
SCHEDULE_ORIGIN_KEY = "schedule"
#: The origin block a platform message carries (``messaging/upstream_gateway/channel_turns.py``); the ``messaging_turn`` lane
#: reads the runs that name it.
MESSAGING_ORIGIN_KEY = "messaging"

#: The one refusal for a peer's ``clarify_token`` this install will not take: unknown, or not that
#: peer's. One kind for both, so a peer cannot tell whether a ticket exists (review w1127m.47).
CLARIFY_TOKEN_FOREIGN = "clarify_token_foreign"

#: The longest ``turn_request_id`` and ``clarify_token`` a paired install may send.
MAX_TURN_REQUEST_ID_LENGTH = 200
MAX_CLARIFY_TOKEN_LENGTH = 240


class ChatTurnInvalid(Refusal, Exception):
    """A refusable request. ``reason`` is what the client branches on; always a bad request (-32602)."""

    code = "invalid_params"

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message
