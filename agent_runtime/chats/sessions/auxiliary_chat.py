"""The question a reply asked a person, as a chat's record keeps it: bounded, without credentials or tokens."""
from __future__ import annotations

from typing import Any

__layer__ = "policy"


def safe_auxiliary_result(value: Any) -> dict[str, Any] | None:
    """Bound the native commit's recovery metadata, without credentials or tokens."""
    if not isinstance(value, dict) or set(value) != {"clarify"}:
        return None
    raw = value["clarify"]
    if raw is None:
        return {"clarify": None}
    if not isinstance(raw, dict) or not isinstance(raw.get("question"), str):
        return None
    question = raw["question"].strip()[:2000]
    if not question:
        return None
    choices = raw.get("choices") or []
    if not isinstance(choices, list):
        return None
    # A choice the clarify tool accepted is recorded whole, at the tool's own limits (read when a
    # question is recorded: the tool's module loads its registry).
    from tools.clarify_tool import MAX_CHOICE_CHARS, MAX_CHOICES

    kept = {"question": question, "choices": [
        choice[:MAX_CHOICE_CHARS] for choice in choices[:MAX_CHOICES] if isinstance(choice, str) and choice.strip()]}
    # The operator closed the question unanswered before the session owner: the asking record's own mark.
    if isinstance(raw.get("dismissed_at"), str) and raw["dismissed_at"].strip():
        kept["dismissed_at"] = raw["dismissed_at"].strip()[:80]
    return {"clarify": kept}

