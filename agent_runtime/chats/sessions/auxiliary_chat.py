"""Trusted auxiliary conversations share native admission, not the default pointer.

Only an in-process owner may bind a particular (instance, session) pair. Nothing
in the CLI/RPC arguments enables this scope. Room turns must not save the stale
instance row they read before an operator selected a different chat.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Iterator

__layer__ = "policy"


@dataclass(frozen=True, slots=True)
class AuxiliaryChat:
    instance_id: str
    session_id: str


_SCOPE: ContextVar[AuxiliaryChat | None] = ContextVar("native_auxiliary_chat", default=None)


@contextmanager
def auxiliary_chat(instance_id: str, session_id: str) -> Iterator[None]:
    from agent_runtime.vocabulary import chat_session_owner_instance_id

    if not instance_id or chat_session_owner_instance_id(session_id) != instance_id:
        raise ValueError("auxiliary chat must name its exact native owner")
    token = _SCOPE.set(AuxiliaryChat(instance_id, session_id))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def is_auxiliary_chat(instance_id: str | None, session_id: str | None) -> bool:
    scope = _SCOPE.get()
    return scope is not None and (scope.instance_id, scope.session_id) == (instance_id, session_id)


def independent_chat_scope(session_db, instance_id: str, session_id: str):
    """Use the existing non-selecting turn scope for a native independent root.

    The mint stamps this fact in SessionDB. A caller-supplied flag cannot enable
    it, and the same scope covers admission, execution and finalization.
    """
    from agent_runtime.upstream_doors import session_store

    independent = session_store(session_db).sessions.get_model_config_value(
        session_id, "independent_conversation", False)
    return auxiliary_chat(instance_id, session_id) if independent is True else nullcontext()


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
    # The operator closed the question unanswered (``runtime.chat.clarify.dismiss``): the asking record's own mark.
    if isinstance(raw.get("dismissed_at"), str) and raw["dismissed_at"].strip():
        kept["dismissed_at"] = raw["dismissed_at"].strip()[:80]
    return {"clarify": kept}


def auxiliary_result_metadata(instance_id: str, session_id: str, raw: Any,
                              requested_by: str | None = None) -> dict[str, Any]:
    """The native commit's ``auxiliary_result``: always in an auxiliary chat; in any other chat only a question
    the turn asked (with who sent the turn, which is who may answer it by token). The asking turn's journal
    record is the one place a chat's waiting question lives."""
    if not is_auxiliary_chat(instance_id, session_id):
        asked = raw.get("clarify_request") if isinstance(raw, dict) else None
        result = safe_auxiliary_result({"clarify": asked}) if asked else None
        if not result or not result["clarify"]:
            return {}
        return {"auxiliary_result": result, **({"requested_by": requested_by} if requested_by else {})}
    result = safe_auxiliary_result({"clarify": raw.get("clarify_request") if isinstance(raw, dict) else None})
    if result is None:
        raise ValueError("invalid native auxiliary result")
    return {"auxiliary_result": result}
