"""A test that drives the chat turn's handler directly says who it is, as every production caller does.

The turn reads its serve request and send origin from its own input (``agent_runtime.chat_turn.TurnRequest``
on the argument namespace) and refuses a namespace that carries none. A test calling
``chat_turn_message._cmd_mission_chat_message`` stands in for a caller with no serve request (the one-shot
CLI, an L2 door caller), so it wraps its arguments in :func:`unserved_turn`; a test faking a serve request
uses :func:`served_turn`.
"""

from __future__ import annotations

from typing import Any, Mapping

__all__ = ["served_turn", "unserved_turn"]


def unserved_turn(args: Any) -> Any:
    """*args* carrying ``TurnRequest.unserved()``."""

    from agent_runtime.chat_turn import TurnRequest, with_turn_request

    return with_turn_request(args, TurnRequest.unserved())


def served_turn(args: Any, request_id: str, origin: Mapping[str, Any] | None = None) -> Any:
    """*args* carrying a served ``TurnRequest`` (*origin* defaults to the stdio starter's)."""

    from agent_runtime.chat_turn import TurnRequest, with_turn_request

    return with_turn_request(args, TurnRequest(request_id, dict(origin or {"owner": "stdio", "gateway": False})))
