"""The chat-turn verbs' method names, a send's origin keys and states, and the refusal a request raises, spelled once.

Below ``chat_turn`` (which lowers and performs the sends) and the modules it runs (the first send's
start, the operator execution), so they name a verb or refuse a request without importing it back.
"""

from __future__ import annotations

from agent_runtime.vocabulary import Refusal

__layer__ = "models"

#: The two method names, spelled once so the manifest test, the serve wiring and
#: the handlers cannot drift.
CHAT_MESSAGE_METHOD = "runtime.chat.message"
CHAT_STEER_METHOD = "runtime.chat.steer"
#: Gateway Stage 7. The THIRD chat verb, and the only one whose provenance the
#: server derives from the connection rather than reading off params — see
#: ``chat_turn.lower_peer_chat``.
PEER_CHAT_EXECUTE_METHOD = "peer.agent_chat.execute"
#: D1.07. The peer verb that asks the install RUNNING a dispatch's turn to stop
#: it. Not a chat-turn verb (it ends in no ``chat_turn.perform_chat_turn``), so it is
#: not in :data:`CHAT_TURN_METHODS`.
PEER_CHAT_CANCEL_METHOD = "peer.agent_chat.cancel"
#: THE chat-turn vocabulary: every method whose handler ends in
#: ``chat_turn.perform_chat_turn``. Minted with the peer verb at gateway Stage 7 and
#: readerless until 2026-09-01, when it was given the reader the three constants
#: above already claim to serve ("spelled once so the manifest test, the serve
#: wiring and the handlers cannot drift").
#:
#: That claim was only half true. The manifest and tier assertions were written
#: PER VERB and in two different files — ``test_serve_rpc_chat_turn`` names the
#: first two, ``test_peer_chat_execute`` names the third — so a fourth chat verb
#: would have joined the lane with no manifest assertion at all and nothing
#: would have said so. ``test_serve_rpc_chat_turn`` now enumerates FROM this
#: tuple, against a live ``serve_rpc.manifest()``, so the day a verb is added
#: here it is advertised and tiered or the suite reds.
#:
#: Add a verb HERE when you add its ``@method`` registration, not after.
CHAT_TURN_METHODS: tuple[str, ...] = (
    CHAT_MESSAGE_METHOD,
    CHAT_STEER_METHOD,
    PEER_CHAT_EXECUTE_METHOD,
)

#: Whether a send that is not over waits for its chat or runs in it.
STATE_QUEUED = "queued"
STATE_RUNNING = "running"
#: Who sent the send, ``{"owner": <connection key> | "stdio" | None, "gateway": bool}``:
#: the serve's queued-turn stream binds the link a direct run would and answers a
#: paired-device sender (``agent_runtime/serve_process/queued_turn_origin.py``).
ORIGIN_ARG = "send_origin"
#: The origin key a scheduler fire carries (``work_store/serve_scheduler.py``); the ``scheduled_turn``
#: running-work lane reads the sends that name it.
SCHEDULE_ORIGIN_KEY = "schedule"
#: The origin block a platform message carries (``messaging/bridge.py``); the ``messaging_turn`` lane and the
#: serve's idle-drain hold read the entries that name it.
MESSAGING_ORIGIN_KEY = "messaging"

#: The one refusal for a peer's ``clarify_token`` this install will not take: unknown, or not that
#: peer's. One kind for both, so a peer cannot tell whether a ticket exists (review w1127m.47).
CLARIFY_TOKEN_FOREIGN = "clarify_token_foreign"


class ChatTurnInvalid(Refusal, Exception):
    """A refusable request. ``reason`` is what the client branches on; always a bad request (-32602)."""

    code = "invalid_params"

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message
