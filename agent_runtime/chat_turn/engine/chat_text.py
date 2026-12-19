"""Full-body text shared by spoken replies and persisted persona messages."""

from agent_runtime.vocabulary import TEXT_SECRET_ASSIGNMENT_RE

__layer__ = "policy"
__all__ = ["redact_persona_chat_text"]


def redact_persona_chat_text(value) -> str:
    """Retain the whole body and the display lane's full secret-value masking."""
    text = str(value or "").replace("\x00", " ")
    return TEXT_SECRET_ASSIGNMENT_RE.sub(r"\1: [redacted]", text)
