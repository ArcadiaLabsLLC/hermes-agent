"""The notices the harness steers into a running turn: their kind, their codes, and the one way one is sent and kept."""

from __future__ import annotations

from typing import Any

__layer__ = "policy"
__all__ = [
    "PERSONA_RUNTIME_NOTICE_KIND",
    "RUNTIME_NOTICE_TOKEN_BUDGET",
    "RUNTIME_NOTICE_TOOL_AVAILABILITY",
    "RUNTIME_NOTICE_WALL_CHECKPOINT",
    "runtime_notice",
    "steer_runtime_notice",
]


# Typed kind for a harness notice steered into a running turn (``display_kind:
# runtime_notice``: the wall-budget checkpoint, an MCP availability update, the
# tool-iteration limit). The runtime wrote it, nobody typed it; the transcript
# carries its operator title (``display_title``) and its note without the model
# envelope (RT-RUNTIME-NOTICE-ROW-SHIPS-RAW-NOTE).
#
# Wire fields of a projected ``runtime_notice`` row (role ``system``, actor
# ``harness``): ``display_title`` (the operator title), ``display_text`` (the note),
# ``notification_category``, ``turn_id`` / ``turn_seq``, and ``notice_code`` — WHICH
# notice it is, one of ``RUNTIME_NOTICE_CODES``, so a client places it without
# matching its title (RT-RUNTIME-NOTICE-CODE-ON-ROW). ``notice_code`` is additive: a
# client reads a row without it as an unclassified notice. A stored row written
# before the code existed gets it from its stored title on read.
PERSONA_RUNTIME_NOTICE_KIND = "runtime_notice"

#: The turn's wall-budget checkpoint engaged (``profile_runner/budget.py``).
RUNTIME_NOTICE_WALL_CHECKPOINT = "wall_checkpoint"
#: An MCP server's tools went unavailable mid-turn (``profile_runner/mcp_lane.py``).
RUNTIME_NOTICE_TOOL_AVAILABILITY = "tool_availability"
#: The turn's armed token ceiling nudged or landed it (``agent_runtime/chat_turn/record/turn_token_budget.py``).
RUNTIME_NOTICE_TOKEN_BUDGET = "token_budget"


def runtime_notice(text: str, *, title: str, code: str):
    """A harness notice to steer into a running turn: a diagnostic ``runtime_notice``
    TimelineNotification carrying its ``notice_code`` (read by ``agent_runtime.upstream_doors.steering``)."""

    from agent.completion_notices.rendering import TimelineNotification

    notice = TimelineNotification(text, title, PERSONA_RUNTIME_NOTICE_KIND, "diagnostic")
    notice.notice_code = code
    return notice


def steer_runtime_notice(agent: Any, text: str, *, title: str, code: str) -> bool:
    """Steer a harness notice into the turn ``agent`` runs and keep it (the latest per code) for that turn's
    facts line (``agent_runtime.turn_run.record_turn_facts`` takes them). False when the agent takes no steer
    or the steer failed: a notice never fails a turn."""

    steer, tickets = getattr(agent, "steer", None), getattr(agent, "_turn_notice_tickets", ())
    if not callable(steer) or tickets is None:  # None: its turn is over
        return False
    ticket = {}
    if isinstance(tickets, list):
        ticket["ticket"] = f"notice:{code}:{len(tickets)}"
        tickets.append(ticket["ticket"])
    try:
        steer(runtime_notice(text, title=title, code=code), **ticket)
        kept = getattr(agent, "_turn_runtime_notices", None) or {}
        setattr(agent, "_turn_runtime_notices", {**kept, code: {"code": code, "title": title, "text": text}})
    except Exception:
        return False
    return True
