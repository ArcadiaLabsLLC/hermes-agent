"""The MCP admission lane's in-run notice: the steer notice."""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest

__layer__ = "lanes"

__all__ = [
    "_steer_mcp_admission_notice",
]


def _steer_mcp_admission_notice(agent: Any, request: AgentRunRequest, outcome: Any) -> bool:
    """In-band backstop for admission failures the turn's ENVELOPE could not carry.

    Design §D3 says the agent's own turn context must state a denial, and the
    guaranteed lane for that is the runtime-context envelope's volatile tail —
    rendered before the turn by the mission-chat command, which is why it can
    only carry RESOLUTION-time denials (``mcp_admission_disabled``,
    ``mcp_server_not_configured``, the machine-roots codes).

    EXECUTION-time degradations (``mcp_admission_timeout``,
    ``mcp_admission_lane_busy``, and "admitted but did not register") are only
    known here, after that envelope was sealed. They ride ``agent.steer`` — the
    same in-band lane ``turn_budget``'s checkpoint nudge uses, appended to the
    next tool result — so an agent that starts reaching for tools it does not
    have is told why on its next iteration instead of improvising. An agent that
    calls no tool never needed them.
    """

    if outcome is None or not getattr(outcome, "degraded", False):
        return False
    steer = getattr(agent, "steer", None)
    if not callable(steer):
        return False
    from agent_runtime.mcp import render_mcp_admission_line

    # ``admission=None`` on purpose: only the EXECUTION half belongs here. The
    # policy half is already on this turn's envelope, and repeating it in a
    # second voice teaches the model to discount both.
    line = render_mcp_admission_line(None, outcome=outcome)
    if not line:
        return False
    try:
        from agent_runtime.chats import RUNTIME_NOTICE_TOOL_AVAILABILITY, runtime_notice
        steer(runtime_notice(f"[harness] {line.removeprefix('- ')}", title="Tool availability update",
                             code=RUNTIME_NOTICE_TOOL_AVAILABILITY))
    except Exception:  # pragma: no cover - a notice must never fail a turn
        return False
    return True
