"""The words of reading a chat back: a row's persona and message ids in their one spelling, why a read has no
transcript, and how many messages a page carries."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token

__layer__ = "policy"
__all__ = [
    "CHAT_READ_FAILED",
    "CHAT_READ_UNAVAILABLE",
    "CHAT_REDACTION_UNKNOWN",
    "DEFAULT_PERSONA_CHAT_MESSAGE_TAIL",
    "ChatReadStatus",
    "canonical_chat_persona_id",
    "logical_persona_chat_client_message_id",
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


DEFAULT_PERSONA_CHAT_MESSAGE_TAIL = 40


_ASSISTANT_CLIENT_MESSAGE_ID_RE = re.compile(r"^(.+):assistant:\d+$")


def logical_persona_chat_client_message_id(value: Any) -> str | None:
    """Return the durable operator-turn identity for a persisted chat row."""

    client_message_id = safe_assignment_text(value, limit=240)
    if not client_message_id:
        return None
    match = _ASSISTANT_CLIENT_MESSAGE_ID_RE.fullmatch(client_message_id)
    return match.group(1) if match else client_message_id
