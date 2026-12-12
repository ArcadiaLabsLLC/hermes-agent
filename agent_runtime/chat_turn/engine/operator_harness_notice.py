"""Keep harness notices out of an operator chat's turns, and stop one delivery repeating into a chat.

Holds what a harness notice opens with (``_HARNESS_NOTICE_PREFIXES``) and :func:`is_harness_notice`;
:func:`drop_harness_steer`, which drops the notices left in a turn's ``pending_steer``; and the loop breaker on a
chat's deliveries (``_repeat_refused`` with its limit, window and recent deliveries).
"""

from __future__ import annotations

import logging
from collections import deque
from typing import Any

from agent_runtime.chat_turn.engine.operator_gateway_records import _lock

__layer__ = "lanes"
__all__ = ["drop_harness_steer", "is_harness_notice"]

logger = logging.getLogger(__name__)

#: What a harness notice's text opens with: the steer line (``profile_runner/mcp_lane.py``,
#: ``turn_budget``) and the envelope a timeline notification rides in (``agent_runtime.upstream_doors.steering``).
_HARNESS_NOTICE_PREFIXES = ("[harness]", "- [harness]", "[Runtime note: background event, not a user instruction]")


def is_harness_notice(text: str) -> bool:
    """Whether ``text`` is a notice the harness steered into a turn, not something anyone sent the chat."""

    return str(text or "").lstrip().startswith(_HARNESS_NOTICE_PREFIXES)


def drop_harness_steer(result: Any, sid: str = "") -> Any:
    """Drop the harness notices left in an operator turn's ``pending_steer``; keep what a person steered.

    A notice the harness steers into a turn (MCP tools unavailable, the wall-budget checkpoint) is
    delivered on the turn's next tool result. A turn that calls no tool never needed it, and the
    finalizer hands it back as ``pending_steer``, which the gateway requeues as the chat's next user
    prompt (``tui_gateway.prompt_turn._run_post_turn_followups``). On an operator chat that prompt is
    then delivered as a new turn, which raises the same notice: on 2026-11-23 the owner's serve ran 85
    turns of it in six minutes (RT-FU-A-TOOL-AVAILABILITY-NOTICE-RE-SENDS-ITSELF-AS-A-NEW-CHAT-TURN-EVERY-
    FEW-SECONDS). The notice ends with the turn that raised it.
    MUTATION: return ``result`` at the top and test_operator_gateway_turn's "a notice left over at a
    turn's end is never requeued as the chat's next prompt" reddens.
    """

    steer = result.get("pending_steer") if isinstance(result, dict) else None
    if not steer:
        return result
    inputs = getattr(steer, "inputs", None)
    if inputs is None:  # a plain string: provenance lost, so read the text
        if is_harness_notice(str(steer)):
            result.pop("pending_steer", None)
            logger.warning("operator_gateway_notice_steer_dropped sid=%s inputs=1", sid)
        return result
    kept = tuple(item for item in inputs if item.kind == "steer" and not is_harness_notice(item.text))
    if len(kept) == len(inputs):
        return result
    if kept:
        from agent_runtime.upstream_doors import PendingSteer

        result["pending_steer"] = PendingSteer(kept)
    else:
        result.pop("pending_steer", None)
    logger.warning("operator_gateway_notice_steer_dropped sid=%s inputs=%d", sid, len(inputs) - len(kept))
    return result


#: The loop breaker on a chat's deliveries: the same text delivered this many times inside the window
#: stops there, and says so in the log.
_REPEAT_LIMIT = 3
_REPEAT_WINDOW_SECONDS = 120.0
_recent_deliveries: dict[tuple[str, str], deque[float]] = {}


def _repeat_refused(root: str, text: str) -> bool:
    """Record a delivery of ``text`` to ``root``; True when it is a repeat past the limit.

    The backstop under :func:`drop_harness_steer`: whatever else re-sends one message to a chat, it can
    not bill a model more than :data:`_REPEAT_LIMIT` times in :data:`_REPEAT_WINDOW_SECONDS`.
    MUTATION: return False at the top and test_operator_gateway_turn's "the same delivery to a chat
    stops at the repeat limit" reddens.
    """

    import hashlib
    import time

    now = time.monotonic()
    key = (root, hashlib.sha256(text.strip().encode("utf-8", "replace")).hexdigest())
    with _lock:
        stamps = _recent_deliveries.setdefault(key, deque())
        while stamps and now - stamps[0] > _REPEAT_WINDOW_SECONDS:
            stamps.popleft()
        if len(stamps) >= _REPEAT_LIMIT:
            return True
        stamps.append(now)
        for stale in [k for k, v in _recent_deliveries.items() if v and now - v[-1] > _REPEAT_WINDOW_SECONDS]:
            _recent_deliveries.pop(stale, None)
    return False
