"""The chat binding lane's unbind and refusal steps: refuse an unbindable instance, clear a binding and roll
back a chat-root bind.

The bind actions (open a chat, create an operator chat, add an instance, the durable chat root) are chats'
(``chats.sessions.chat_bind``, owner ruling 2026-12-21).

Functions taking the ``PersonaInstanceStore`` writer as their first argument. Every write goes through
``store.update`` and every announcement through ``store.event``.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from agent_runtime.vocabulary import InstanceMode, PersonaInstance, holds_chat, safe_assignment_text, safe_assignment_token
from agent_runtime.agents.identity.persona_assignments.chat_moves import chat_session_is_held_elsewhere
from agent_runtime.agents.identity.persona_assignments.errors import RetiredPersonaInstanceError
from agent_runtime.vocabulary import (
    _normalize_instance_source_persona,
    canonical_persona_instance_id,
    chat_session_owner_instance_id,
    persona_instance_id_for,
)
from agent_runtime.agents.identity.persona_assignments.retired_ids import retired_instance_archive_path

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

__all__ = [
    "assert_bindable",
    "clear_chat_session_binding",
    "rollback_chat_root_bind",
]


def clear_chat_session_binding(
    store: PersonaInstanceStore,
    instance: PersonaInstance,
    *,
    session_id: str,
    reason: str,
) -> dict[str, Any] | None:
    """THE write path that reaps one STALE binding of an instance to a chat session.

    Nulls the chat pointer when it names ``session_id``, demotes a chat-holding
    mode to ``configured``, writes once and emits
    ``persona_instance.chat_binding_cleared``. Returns the repair record, or
    ``None`` when the instance never pointed at that session. The ``persona chat
    delete`` verb and the ``repair_missing_chat_session_bindings`` sweep both go
    through here.

    :func:`rollback_chat_root_bind` is the one other unbind: it RESTORES the
    pointer a failed mint replaced and must never raise inside its caller's
    failure handler, so it cannot route through here. The count is fenced by
    ``test_only_two_paths_may_move_an_instances_chat_pointers``.
    """

    target = safe_assignment_text(session_id, limit=200)
    if not target or safe_assignment_text(instance.default_chat_session_id, limit=200) != target:
        return None
    mode_before = instance.mode
    instance.default_chat_session_id = None
    if holds_chat(instance):
        instance.mode = InstanceMode.CONFIGURED.value
    updated = store.update(instance)
    payload = {
        "persona_id": updated.persona_id,
        "session_id": target,
        "cleared_fields": ["default_chat_session_id"],
        "mode_before": mode_before,
        "mode_after": updated.mode,
        "reason": reason,
    }
    store.event("persona_instance.chat_binding_cleared", updated, payload)
    return {"persona_instance_id": updated.id, **payload}


def assert_bindable(
    store: PersonaInstanceStore,
    *,
    persona_id: str,
    session_id: str | None = None,
    persona_instance_id: str | None = None,
) -> str:
    """Everything :func:`~agent_runtime.chats.sessions.chat_bind.bind_chat` refuses, asserted WITHOUT writing; returns the instance id it would bind.

    A pre-flight caller (a mint about to make a titled root) asks here before its
    first durable write, and gets the same derivation and the same refusals the
    bind itself applies:

    - a session minted for, or moved to, ANOTHER instance is never bound here
      (the sibling steal that folded two instances onto one channel, live
      2026-07-18); the move ledger, not the minted id, says who holds a moved chat;
    - a retired instance (no live row plus a ``*_retire`` tombstone) is refused.

    ``session_id`` is optional, so "is this instance bindable at all?" can be asked
    before a root exists.
    """

    instance_id = _bind_target_id(persona_id, persona_instance_id)
    normalized_session = safe_assignment_text(session_id, limit=200)
    if normalized_session and chat_session_is_held_elsewhere(normalized_session, instance_id):
        owner = chat_session_owner_instance_id(normalized_session)
        raise ValueError(
            f"chat session {normalized_session!r} belongs to instance {owner!r}; "
            f"it cannot be bound onto {instance_id!r} — open that instance's own "
            "chat lane instead of adopting a sibling's session"
        )
    retired_archive = retired_instance_archive_path(store, instance_id)
    if retired_archive is not None:
        raise RetiredPersonaInstanceError(instance_id, archive_path=retired_archive)
    return instance_id


def _bind_target_id(persona_id: str, persona_instance_id: str | None) -> str:
    """The one spelling of the instance id a bind targets: the named instance, else the persona's channel."""

    normalized_persona = _normalize_instance_source_persona(persona_id)
    if not normalized_persona:
        raise ValueError("persona_id is required")
    return (
        canonical_persona_instance_id(persona_instance_id, persona_id=normalized_persona)
        if persona_instance_id
        else None
    ) or persona_instance_id_for(normalized_persona)


def rollback_chat_root_bind(
    store: PersonaInstanceStore,
    *,
    persona_instance_id: str,
    root_session_id: str,
    previous: PersonaInstance | None,
) -> bool:
    """Retract a ``bind_chat`` bind whose transcript row never landed; returns whether it wrote.

    ``mint_chat_root`` binds BEFORE its first session-visible write (the bind proves
    the target live); when that write then fails, this puts back the row's
    ``previous`` pointer and mode (``None`` when the bind made the row: no pointer,
    ``configured``), so the next mint makes a fresh root. It retracts on IDENTITY —
    only while the live pointer still names ``root_session_id`` — and never raises:
    it runs inside a failure handler that already holds the real cause.
    """

    instance_id = safe_assignment_token(persona_instance_id)
    root = safe_assignment_text(root_session_id, limit=200)
    if not instance_id or not root:
        return False
    try:
        live = store.get(instance_id)
    except Exception:
        return False
    if safe_assignment_text(live.default_chat_session_id, limit=200) != root:
        return False
    live.default_chat_session_id = previous.default_chat_session_id if previous else None
    # The mode moves with the pointer: a row left ``chat`` with no chat out-ranks an idle sibling in Eternia.
    live.mode = (previous.mode if previous else None) or InstanceMode.CONFIGURED.value
    try:
        store.update(live)
    except Exception:
        logging.getLogger(__name__).warning(
            "could not retract the chat-root bind for %s; "
            "its default chat pointer may name an unwritten transcript",
            instance_id,
            exc_info=True,
        )
        return False
    return True
