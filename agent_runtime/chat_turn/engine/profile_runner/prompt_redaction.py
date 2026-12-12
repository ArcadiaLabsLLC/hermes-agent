"""Prompt redaction: secrets scrubbed out of the final model prompt before it is captured for observability.

Holds ``_PROMPT_SECRET_PATTERNS`` (the single-homed assignment rule plus the bare provider-key shapes) and
``_redact_prompt_text``, read by the model-input record's message previews and the system-prompt section receipts.
"""

from __future__ import annotations

import re

from agent_runtime.vocabulary import TEXT_SECRET_VALUE_ASSIGNMENT_RE

__layer__ = "models"

__all__ = ["_PROMPT_SECRET_PATTERNS", "_redact_prompt_text"]


# The assignment rule is single-homed in ``agent_runtime.vocabulary.redaction`` (see the
# header there for the JSON blind spot every local spelling shared). This lane
# captures the FINAL MODEL PROMPT for observability, so a JSON-encoded
# credential inside a prompt used to be persisted verbatim. The two-group
# contract is preserved — ``_redact_prompt_text`` branches on ``lastindex >= 2``
# to decide between ``key=<redacted>`` and a whole-match ``<redacted>``.
_PROMPT_SECRET_PATTERNS = [
    TEXT_SECRET_VALUE_ASSIGNMENT_RE,
    re.compile(r"(?i)\b(sk-[A-Za-z0-9_-]{12,})\b"),
    re.compile(r"(?i)\b(xox[baprs]-[A-Za-z0-9-]{12,})\b"),
]


def _redact_prompt_text(value: str) -> str:
    text = value
    for pattern in _PROMPT_SECRET_PATTERNS:
        text = pattern.sub(lambda match: f"{match.group(1)}=<redacted>" if match.lastindex and match.lastindex >= 2 else "<redacted>", text)
    return text
