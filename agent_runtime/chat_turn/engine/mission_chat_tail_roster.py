"""The volatile tail's roster: the facts that must be true THIS turn, each with its own byte budget.

Holds the roster's contributor names (``TAIL_*``) and their budgets (:data:`TAIL_BUDGET_BYTES`), and
``_compose_volatile_tail``, which renders each contributor into one :class:`VolatileTail` (the countdown,
the capability account, the MCP admission line and the dismissed-question note); a context line that cannot
be read degrades to no line, never a failed turn.

Pinned semantics (do not "tidy" these)
--------------------------------------
* **The MCP admission line is a SEPARATE voice from the capability block.** Its
  denials are resolved at a different lifecycle point (execution-time
  degradations reach the agent through ``agent.steer``, after this envelope is
  sealed) and it is gated on the admission kill switch. Folding it into the
  capability account would give one fact two voices, which is how an agent
  learns to discount both.
* **Wall-budget visibility rides the volatile tail** (``8e7a37d6d``) — never the
  hashed HUD body, which a cached ``unchanged`` delivery would serve stale.
* **Capability drops and envelope grants/refusals ride the volatile tail too**
  (``ddc5af110``), and simultaneously the HUD dict, so the operator's CONTEXT
  peek shows the SAME account the agent was told.
"""

from __future__ import annotations

import logging
from typing import Any

from agent_runtime.chat_turn.engine.mission_chat_turn_resolvers import MissionChatTurnResolvers
from agent_runtime.console import render_capability_block
from agent_runtime.chat_turn.engine.turn_budget import TurnWallBudget, render_turn_budget_line
from agent_runtime.chat_turn.engine.volatile_tail import VolatileTail, VolatileTailBuilder

__layer__ = "lanes"

logger = logging.getLogger(__name__)

__all__ = [
    "TAIL_BUDGET_BYTES",
    "TAIL_CAPABILITY",
    "TAIL_CLARIFY_DISMISSED",
    "TAIL_MCP_ADMISSION",
    "TAIL_TURN_BUDGET",
    "_compose_volatile_tail",
]


# ── volatile-tail roster ─────────────────────────────────────────────────────
#
# The tail is the ONE channel emitted on every delivery, so what may ride it —
# and how much room each fact gets — is a contract, not an accident of whatever
# each renderer happened to produce. Budgets are per contributor so a long
# capability account cannot squeeze out the countdown and a chatty admission
# line cannot squeeze out the capability account.
#
# Each budget is set several times the realistic maximum of its renderer (all
# three are hard-capped upstream: the capability block caps each name list at
# ``SITUATIONAL_HUD_CAPABILITY_CAP``; the admission line emits one entry per
# declared server; the budget line is a fixed two sentences). So on any standard
# turn the composed tail is byte-identical to the hand-joined list this replaced.
# The budgets exist for the day a policy widens — and when that day comes the
# shortfall is stated in band and recorded, never silently swallowed.

TAIL_TURN_BUDGET = "turn_budget"
TAIL_CAPABILITY = "capability"
TAIL_MCP_ADMISSION = "mcp_admission"
TAIL_CLARIFY_DISMISSED = "clarify_dismissed"

TAIL_BUDGET_BYTES: dict[str, int] = {
    TAIL_TURN_BUDGET: 1024,
    TAIL_CAPABILITY: 4096,
    TAIL_MCP_ADMISSION: 2048,
    # One sentence naming a question of at most 200 characters.
    TAIL_CLARIFY_DISMISSED: 512,
}


def _compose_volatile_tail(
    *,
    persona: Any,
    session_id: str,
    wall_budget: TurnWallBudget | None,
    capability: dict[str, Any],
    resolvers: MissionChatTurnResolvers,
) -> VolatileTail:
    """The registered roster of facts that must be true THIS turn.

    Every contributor here describes something a cached ``unchanged`` delivery
    (or an ``unavailable`` one, which drops the HUD body entirely) must not be
    allowed to serve stale: how much wall clock is left, what this lane's policy
    took away and what its envelope will refuse, and which declared MCP servers
    this turn did not get. Each renderer returns ``""`` when it has nothing to
    report, so a lane with no drops and no denials pays no line.

    The MCP line stays a SEPARATE contributor from the capability account on
    purpose — see this module's docstring.
    """

    builder = VolatileTailBuilder()
    builder.add(
        TAIL_TURN_BUDGET,
        render_turn_budget_line(wall_budget),
        budget_bytes=TAIL_BUDGET_BYTES[TAIL_TURN_BUDGET],
    )
    builder.add(
        TAIL_CAPABILITY,
        render_capability_block(capability),
        budget_bytes=TAIL_BUDGET_BYTES[TAIL_CAPABILITY],
    )
    builder.add(
        TAIL_MCP_ADMISSION,
        _safe_admission_line(persona, session_id=session_id, resolvers=resolvers),
        budget_bytes=TAIL_BUDGET_BYTES[TAIL_MCP_ADMISSION],
    )
    builder.add(
        TAIL_CLARIFY_DISMISSED,
        _safe_clarify_dismissal_line(session_id=session_id, resolvers=resolvers),
        budget_bytes=TAIL_BUDGET_BYTES[TAIL_CLARIFY_DISMISSED],
    )
    return builder.build()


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
