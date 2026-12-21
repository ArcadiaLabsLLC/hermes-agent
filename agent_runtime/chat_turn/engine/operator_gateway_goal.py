"""The operator chat's turn on the turn engine is let go once the operator lane has settled it.

Holds the turns waiting for the operator lane's settle (``_unreleased``) and :func:`release_turn`, the operator
lane's settle: the gateway's after-turn work (upstream's goal judge and continuation) waits for it.
"""

from __future__ import annotations

from agent_runtime.chat_turn.engine.operator_gateway_records import _lock, _Turn

__layer__ = "lanes"
__all__ = ["RELEASE_WAIT_SECONDS", "release_turn"]

#: How long the gateway's turn waits for the operator lane to settle the turn before it judges anyway.
RELEASE_WAIT_SECONDS = 120.0
#: Turns waiting for the operator lane's settle, by client message id.
_unreleased: dict[str, _Turn] = {}


def release_turn(client_message_id: str | None) -> None:
    """The operator lane settled the turn ``client_message_id``: the gateway may go on and judge it."""

    if not client_message_id:
        return
    with _lock:
        turn = _unreleased.pop(str(client_message_id), None)
    if turn is not None:
        turn.released.set()
