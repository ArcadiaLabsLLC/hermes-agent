"""The volatile tail: the facts that must be true THIS turn, one line each, joined in a fixed order.

``_compose_volatile_tail`` renders the countdown, the capability account, the MCP admission line and the
dismissed-question note into one string; a context line that cannot be read degrades to no line, never a failed turn.

The tail rides every delivery, never the hashed HUD body (a cached ``unchanged`` delivery would serve it stale). The MCP
admission line stays a SEPARATE voice from the capability block: its denials resolve at a different lifecycle point
and are gated on the admission kill switch.
"""

from __future__ import annotations

import logging
from typing import Any

from agent_runtime.chat_turn.engine.mission_chat_turn_resolvers import MissionChatTurnResolvers
from agent_runtime.console import render_capability_block
from agent_runtime.chat_turn.engine.turn_budget import TurnWallBudget, render_turn_budget_line

__layer__ = "lanes"

logger = logging.getLogger(__name__)

__all__ = ["_compose_volatile_tail"]


def _compose_volatile_tail(
    *,
    persona: Any,
    session_id: str,
    wall_budget: TurnWallBudget | None,
    capability: dict[str, Any],
    resolvers: MissionChatTurnResolvers,
) -> str:
    """The lines that must be true THIS turn, newline-joined; each renderer returns ``""`` when it has nothing to say."""

    lines = (
        render_turn_budget_line(wall_budget),
        render_capability_block(capability),
        _safe_admission_line(persona, session_id=session_id, resolvers=resolvers),
        _safe_clarify_dismissal_line(session_id=session_id, resolvers=resolvers),
    )
    return "\n".join(line for line in lines if line)


def _safe_clarify_dismissal_line(*, session_id: str, resolvers: MissionChatTurnResolvers) -> str:
    try:
        return str(resolvers.clarify_dismissal_line(session_id) or "")
    except Exception:  # pragma: no cover - a context line must never fail a turn
        logger.debug("clarify dismissal note unavailable for this turn", exc_info=True)
        return ""


def _safe_admission_line(
    persona: Any, *, session_id: str, resolvers: MissionChatTurnResolvers
) -> str:
    try:
        return str(resolvers.admission_line(persona, session_id=session_id) or "")
    except Exception:  # pragma: no cover - a context line must never fail a turn
        logger.debug("MCP admission line unavailable for this turn", exc_info=True)
        return ""
