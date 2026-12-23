"""The persona-chat projection's vocabulary: message kinds, terminal and silent turn markers, read statuses, limits.

Separate because every other module in the package — and ``operator_channels``,
``snapshot`` outside it — reads these names, and a
vocabulary imports nothing that reads it. Layer ``policy``, not ``models``: the
two client-message-id functions here call the assignment token policy.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.vocabulary import TEXT_SECRET_ASSIGNMENT_RE

__layer__ = "policy"
__all__ = [
    "CHAT_READ_FAILED",
    "CHAT_READ_UNAVAILABLE",
    "CHAT_REDACTION_UNKNOWN",
    "DEFAULT_PERSONA_CHAT_MESSAGE_TAIL",
    "PERSONA_RUNTIME_NOTICE_KIND",
    "RUNTIME_NOTICE_TOOL_AVAILABILITY",
    "RUNTIME_NOTICE_WALL_CHECKPOINT",
    "_CHAT_MODEL_OVERRIDE_CONFIG_KEY",
    "_SECRET_RE",
    "ChatReadStatus",
    "canonical_chat_persona_id",
    "logical_persona_chat_client_message_id",
    "steer_runtime_notice",
]


def canonical_chat_persona_id(value: Any) -> str | None:
    """The persona id a chat-history row carries, in its one spelling.

    A bounded token matching the catalog's ``profile_<name>`` IDs.
    ``safe_assignment_token`` is the fold (punctuation becomes ``_``). Raw instance IDs use the catalog form.
    Pure, so every projection that keys on a history row's persona reads
    it from here rather than from the SessionDB reader that first needed it.
    """
    raw = safe_assignment_text(value, limit=160)
    if not raw:
        return None
    token = safe_assignment_token(raw)
    return token or None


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
    facts line (``agent_runtime.chat_turn.record_turn_facts`` takes them). False when the agent takes no steer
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


# ── "we did not read the transcript" is its own answer ──────────────────────
#
# A failed SessionDB read used to return ``[], "safe"`` — byte-identical to a
# genuinely empty conversation, right down to a ``redaction_status`` asserting
# the content had been verified when none of it was ever loaded. An operator
# reads that as "my messages are gone"; an agent hunting a missing turn is told
# authoritatively there are none.
#
# The vocabulary is the one ``persona_assignments.py`` already uses for exactly
# this condition (``None, "session_db_unavailable"``), and the shape follows the
# orphan sweep in ``cron/executions.py``: a typed unknown, never a plausible
# default.
class ChatReadStatus(StrEnum):
    """Why a chat read answered with no transcript — the closed ``error_kind``
    vocabulary of a read that did not happen (program rule 14). The values are
    the launcher contract and never change spelling."""

    UNAVAILABLE = "session_db_unavailable"  # no SessionDB to read from
    FAILED = "session_db_read_failed"  # the read itself raised
    SCOPE_UNRESOLVED = "chat_scope_unresolved"  # ambient rung on a chat read
    INVALID_CURSOR = "invalid_history_cursor"  # a ``before`` cursor that does not resolve


CHAT_READ_UNAVAILABLE = ChatReadStatus.UNAVAILABLE  # no SessionDB to read from
CHAT_READ_FAILED = ChatReadStatus.FAILED  # the read itself raised



# The ``redaction_status`` an unread body reports. Not a redaction verdict —
# the absence of one. "safe" here is a claim about content nobody loaded.
CHAT_REDACTION_UNKNOWN = "unknown"


# ── the transcript's roles ───────────────────────────────────────────────────
#
# SessionDB rows carry the WIRE role (``user`` / ``assistant`` / ``system``, and
# the fork's own ``operator`` / ``agent`` spellings); the transcript speaks in
# three roles. ``WIRE_ROLES`` is the one lookup between them, and a wire role it
# does not name (``tool``, ``function``, empty) has no transcript role at all.


DEFAULT_PERSONA_CHAT_MESSAGE_TAIL = 40

_CHAT_MODEL_OVERRIDE_CONFIG_KEY = "mission_control_chat_model_override"


# Single-homed in ``agent_runtime.vocabulary.redaction`` — see the header there for the
# JSON blind spot every local spelling shared. Detection here (a matching line
# is dropped/blocked whole), so the shared pattern's group(2) is inert.
# ``snapshot`` imports this name; it stays a module attribute on purpose.
_SECRET_RE = TEXT_SECRET_ASSIGNMENT_RE


_ASSISTANT_CLIENT_MESSAGE_ID_RE = re.compile(r"^(.+):assistant:\d+$")


def logical_persona_chat_client_message_id(value: Any) -> str | None:
    """Return the durable operator-turn identity for a persisted chat row."""

    client_message_id = safe_assignment_text(value, limit=240)
    if not client_message_id:
        return None
    match = _ASSISTANT_CLIENT_MESSAGE_ID_RE.fullmatch(client_message_id)
    return match.group(1) if match else client_message_id

