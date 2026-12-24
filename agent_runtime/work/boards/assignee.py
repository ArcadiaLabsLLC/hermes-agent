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


def _told(instance: Any, reads: Any) -> bool | None:
    return True if reads is None else reads(instance.workspace_id)


def _unchecked() -> WorkRefused:
    return WorkRefused(Reason.UNAVAILABLE, "Membership could not be checked; try again.")


def resolve_assignee(token: str, reads: Any = None) -> Assignee:
    """Instance first, then a persona id with at least one instance; else ``assignee_unknown``. ``reads``
    (``account_fence.workspace_reader``): only agents of a workspace the caller's account may read are there for it."""

    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    try:
        named = [store.get(token)]
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError):
        named = [instance for instance in store.list_all() if instance.persona_id == token]
    # MUTATION: hand ``reads`` nothing here and test_paired_account_writes' stranger files a task for the team's agent.
    told = {_told(instance, reads) for instance in named}
    if True in told:
        return Assignee(token)
    if None in told:
        raise _unchecked()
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


def _instance_exists(instance: str, reads: Any = None) -> None:
    """Refuses an instance there is not, and as such one, one ``reads`` does not admit (:func:`resolve_assignee`)."""

    from agent_runtime.agents import PersonaInstanceStore

    try:
        told = _told(PersonaInstanceStore().get(instance), reads)
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError) as exc:
        raise WorkRefused(Reason.ASSIGNEE_UNKNOWN, instance) from exc
    if told is None:
        raise _unchecked()
    if not told:
        raise WorkRefused(Reason.ASSIGNEE_UNKNOWN, instance)
