"""Full-body text shared by spoken replies and persisted persona messages."""

import re
from typing import Any

from agent_runtime.vocabulary import TEXT_SECRET_ASSIGNMENT_RE

__layer__ = "policy"
__all__ = ["redact_persona_chat_text", "stopped_partial_reply"]

#: Upstream's account of where a stop landed, the ``final_response`` of a turn stopped before a word: "Operation
#: interrupted: waiting for …", "Operation interrupted during retry (…", "Operation interrupted.".
_STOP_ACCOUNT = re.compile(r"Operation interrupted(?::| during retry \(|\.$)")


def redact_persona_chat_text(value) -> str:
    """The whole body, its secret values masked: upstream's rule (a bearer token, a bare key), then the display
    lane's (an assignment inside a sentence)."""
    from agent.redact import redact_sensitive_text

    # Upstream's first: the assignment rule alone takes the word "Bearer" for the value and leaves the token.
    text = redact_sensitive_text(str(value or "").replace("\x00", " "), force=True)
    return TEXT_SECRET_ASSIGNMENT_RE.sub(r"\1: [redacted]", text)


def stopped_partial_reply(raw: Any) -> str:
    """The text the model had written when the stop landed, else ``""``: an interrupted run's ``final_response`` that is
    neither upstream's account of the stop nor its repetition-loop notice."""

    from agent.repetition_guard import REPETITION_LOOP_INTERRUPTED

    text = raw.get("final_response") if isinstance(raw, dict) else None
    text = text.strip() if isinstance(text, str) else ""
    return "" if text == REPETITION_LOOP_INTERRUPTED or _STOP_ACCOUNT.match(text) else text
