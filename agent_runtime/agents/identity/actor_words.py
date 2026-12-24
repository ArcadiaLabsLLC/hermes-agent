"""How a record names who asked for a write: the actor's word, and that word said to a person.

:func:`removal_activity` is the one sentence a removal's record and event carry ("You removed Base Agent from
testv4"). Which actor a request has when an agent's own chat session runs it is ``request_actor``'s, above the
instance store; this module reads names only through the store its caller hands it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from agent_runtime.vocabulary import (
    CALLER_COMPUTER,
    CALLER_DEVICE,
    CALLER_LOCAL_CONSOLE,
    CALLER_PEER,
    CALLER_STDIO_OWNER,
    safe_assignment_text,
)

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"
__all__ = [
    "OPERATOR_ACTOR",
    "REALM_SYNC_ACTOR",
    "UNKNOWN_ACTOR",
    "actor_from_caller",
    "actor_label",
    "capped",
    "is_operator_actor",
    "named_actor",
    "removal_activity",
]

#: The machine owner: at its own shell, over the install's socket (Eternia), or on the serve's pipe.
OPERATOR_ACTOR = "operator"
#: Nobody named an actor and no transport proved one.
UNKNOWN_ACTOR = "unknown"
#: A removal another machine made, arriving through the realm's sync.
REALM_SYNC_ACTOR = "realm_sync"
#: The record's cap, the length the retire receipt always kept.
_ACTOR_LIMIT = 80


def _named(prefix: str, field: str) -> Callable[[Any], str]:
    def actor(caller: Any) -> str:
        value = getattr(caller, field, None)
        return capped(f"{prefix}:{value}") if value else UNKNOWN_ACTOR

    return actor


#: Caller kind -> the actor it is. A kind not listed (``unknown``) is :data:`UNKNOWN_ACTOR`.
_CALLER_ACTORS: dict[str, Callable[[Any], str]] = {
    CALLER_LOCAL_CONSOLE: lambda _caller: OPERATOR_ACTOR,
    CALLER_STDIO_OWNER: lambda _caller: OPERATOR_ACTOR,
    CALLER_DEVICE: _named("device", "device_id"),
    CALLER_PEER: _named("install", "peer_install_id"),
    CALLER_COMPUTER: _named("computer", "computer_id"),
}


def actor_from_caller(caller: Any) -> str:
    """The actor a transport-proven caller is; :data:`UNKNOWN_ACTOR` for none or an unplaced one."""

    actor = _CALLER_ACTORS.get(getattr(caller, "kind", None) or "")
    return actor(caller) if actor is not None else UNKNOWN_ACTOR


def named_actor(requested_by: Any = None, *, caller: Any = None) -> str:
    """The actor a write records when no agent's chat session runs it: the named one, else the proven one, else
    :data:`UNKNOWN_ACTOR`."""

    # MUTATION: return requested_by unchanged and test_a_removal_nobody_named_records_unknown reddens.
    named = safe_assignment_text(requested_by, limit=_ACTOR_LIMIT) if requested_by is not None else ""
    return named or actor_from_caller(caller)


def is_operator_actor(actor: str | None) -> bool:
    """Whether *actor* is the person at this computer's own console, by any of the names its doors record."""

    from agent_runtime.agents.coordinator_permissions import OPERATOR_ACTORS

    return actor in OPERATOR_ACTORS


def actor_label(actor: str | None, *, store: PersonaInstanceStore) -> str:
    """How a record names ``actor`` to a person: "You", the asking agent's name, a device, or "Someone"."""

    text = str(actor or "").strip()
    if not text or text == UNKNOWN_ACTOR:
        return "Someone"
    if is_operator_actor(text):
        return "You"
    if text == REALM_SYNC_ACTOR:
        return "A realm sync"
    if text.startswith("device:"):
        return f"A paired device ({text.split(':', 1)[1]})"
    if text.startswith("install:"):
        return f"Another install ({text.split(':', 1)[1]})"
    if text.startswith("personainst_"):
        return _instance_name(store, text) or text
    return text


def removal_activity(
    actor: str | None, *, agent_name: str | None, workspace_id: str | None, store: PersonaInstanceStore,
) -> str:
    """"<who> removed <agent> from <workspace>" — the line a removal's record and event carry."""

    who = actor_label(actor, store=store)
    agent = str(agent_name or "").strip() or "an agent"
    workspace = _workspace_name(workspace_id)
    return f"{who} removed {agent} from {workspace}" if workspace else f"{who} removed {agent}"


def capped(text: str) -> str:
    return text[:_ACTOR_LIMIT]


def _instance_name(store: PersonaInstanceStore, instance_id: str) -> str | None:
    """The asking instance's name — live, else as it was archived; ``None`` when neither reads."""

    try:
        return store.get(instance_id).display_name or None
    except Exception:
        pass
    try:
        import json

        tombstone = store.retired_instance_archive_path(instance_id)
        if tombstone is not None:
            return json.loads(tombstone.read_text(encoding="utf-8")).get("display_name") or None
    except Exception:
        pass
    return None


def _workspace_name(workspace_id: str | None) -> str | None:
    if not workspace_id:
        return None
    try:
        from agent_runtime.store import WorkspaceStore

        return WorkspaceStore().get(workspace_id).name or workspace_id
    except Exception:
        return workspace_id
