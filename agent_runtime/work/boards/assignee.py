"""Who a row names and who writes it (the operator, a paired device), and whether a named instance exists."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from agent_runtime.work.boards.work_store.grammar import ASSIGNEE, Assignee
from agent_runtime.work.boards.work_store.writer import OPERATOR
from agent_runtime.vocabulary import NotFound
from agent_runtime.work.boards.model import text
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = ["resolve_assignee"]


def resolve_assignee(token: str) -> Assignee:
    """Instance first, then a persona id with at least one instance; else ``assignee_unknown``."""

    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    try:
        store.get(token)
        return Assignee(token)
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError):
        pass
    if any(instance.persona_id == token for instance in store.list_all()):
        return Assignee(token)
    raise WorkRefused(Reason.ASSIGNEE_UNKNOWN, token)


def _assignee_token(value: Any) -> str:
    match = ASSIGNEE.match(f"assignee: {text(value)}")
    if match is None:
        raise WorkRefused(Reason.INVALID, "an assignee is persona:<token>")
    return match.group(1)


def _writer_who(params: Mapping[str, Any], actor: str) -> str:
    who = params.get("who")
    if who is None:
        return actor
    who = text(who)
    if who == OPERATOR and actor != OPERATOR:
        raise WorkRefused(Reason.DENIED, "only the operator's console writes as the operator")
    return who


def _instance_exists(instance: str) -> None:
    from agent_runtime.agents import PersonaInstanceStore

    try:
        PersonaInstanceStore().get(instance)
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError) as exc:
        raise WorkRefused(Reason.ASSIGNEE_UNKNOWN, instance) from exc
