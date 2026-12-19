"""Delete a persona chat: the sequence behind ``persona chat delete`` and ``runtime.persona.chat.delete``.

One implementation, every door: the CLI verb reads its words into a :class:`DeleteChatAsk` and prints the
:class:`~agent_runtime.chats.live_log.chat_verbs.open_chat.VerbAnswer`; the method (``delete``) answers its row.
The one verb that retires a chat's history and bindings: the not-found, account and persona fences, the root
lease, the compression-lineage delete, every dangling binding cleared and the ``persona_chat.deleted`` event.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from agent_runtime.agents import (
    CHAT_BINDING_CLEARED_REASON_DELETED,
    PersonaInstanceStore,
    normalize_persona_or_template_id,
    personas_equal,
)
from agent_runtime.chats.live_log.chat_verbs.open_chat import VerbAnswer
from agent_runtime.chats.sessions.chat_heads import resolve_conversation_chat_scope
from agent_runtime.chats.sessions.chat_list_moves import announce_chat_deleted
from agent_runtime.chats.sessions.chat_session_writer import with_chat_session_writer_owner
from agent_runtime.chats.sessions.conversation_owner import ConversationOwnerError, require_session_owner
from agent_runtime.chats.sessions.persona_chat_continuity.lease import PersonaChatBusyError, persona_chat_root_lease
from agent_runtime.chats.sessions.persona_chat_continuity.runtime_registry import persona_chat_runtime_registry
from agent_runtime.chats.sessions.persona_chat_durability import (
    PersonaChatPersistenceError,
    default_persona_session_db,
    persona_session_db_for,
)
from agent_runtime.chats.sessions.persona_chat_session import persona_chat_bound_owner, persona_chat_session_owner
from agent_runtime.upstream_doors import session_record_row
from agent_runtime.vocabulary import PersonaInstance, from_jsonable, safe_assignment_text, safe_assignment_token

__layer__ = "lanes"
__all__ = ["DeleteChatAsk", "delete_chat"]

_CAPABILITY = "persona.chat.delete"


@dataclass(frozen=True)
class DeleteChatAsk:
    """What a delete asks for: the chat, the optional persona and instance pins, the asker's account (``None``
    keeps an unscoped caller's authority, as archive's does) and who asked (the lease owner and the event's
    ``requested_by``)."""

    session_id: str | None
    persona_id: str | None = None
    persona_instance_id: str | None = None
    client_scope: str | None = None
    requested_by: str | None = "cli"


def _resolve_delete_owner(owner_instance_id: str | None) -> tuple[PersonaInstance | None, bool]:
    """The chat root's owner row and whether it is RETIRED: the live store first, else the owner's ``*_retire``
    tombstone. Retirement keeps the chat on purpose, so a fence reading only the live store would refuse every
    delete of a retired instance's chat as ``foreign_chat_session``."""

    if not owner_instance_id:
        return None, False
    store = PersonaInstanceStore()
    try:
        return store.get(owner_instance_id), False
    except Exception:
        pass
    try:
        archived = store.retired_instance_archive_path(owner_instance_id)
        if archived is None:
            return None, False
        from agent_runtime.vocabulary import stored_instance_body

        raw = json.loads(archived.read_text(encoding="utf-8-sig"))
        return from_jsonable(PersonaInstance, stored_instance_body(raw)), True
    except Exception:
        return None, False


def _pin_names_owner(owner_instance: PersonaInstance, requested_instance: str | None, *, retired: bool) -> bool:
    """Does the request's instance pin (if any) name the root's owner? A retired owner has no live row to select,
    so its chat is shown under the persona's live instance: for it a pin to a live instance of the same persona
    names the owner."""

    if not requested_instance or owner_instance.id == requested_instance:
        return True
    if not retired:
        return False
    try:
        pinned = PersonaInstanceStore().get(requested_instance)
    except Exception:
        return False
    return personas_equal(owner_instance.persona_id, pinned.persona_id)


def _refused(row: dict) -> VerbAnswer:
    return VerbAnswer(2, row)


def _not_found(session_id: str, **extra) -> VerbAnswer:
    return _refused({"ok": False, "status": "not_found", "session_id": session_id, "deleted_session": False,
                     "cleared_bindings": [], "error": f"persona chat session not found: {session_id}", **extra})


@with_chat_session_writer_owner
def delete_chat(ask: DeleteChatAsk) -> VerbAnswer:
    """Delete the chat *ask* names, after its fences, under its root lease."""

    from agent_runtime.chat_turn import ChatErrorKind

    session_id = safe_assignment_text(ask.session_id, limit=200)
    if not session_id:
        return _refused({"ok": False, "error": "session_id is required"})
    requested_persona = None
    raw_persona = safe_assignment_text(ask.persona_id, limit=160)
    if raw_persona:
        try:
            requested_persona = normalize_persona_or_template_id(raw_persona)
        except Exception:
            requested_persona = safe_assignment_token(raw_persona)
    requested_instance = safe_assignment_token(ask.persona_instance_id)
    try:
        session_db = persona_session_db_for(resolve_conversation_chat_scope(session_id=session_id),
                                            process=default_persona_session_db)
    except PersonaChatPersistenceError as exc:
        return _refused({"ok": False, "session_id": session_id, "error_kind": ChatErrorKind.CHAT_SESSION_DB_UNAVAILABLE,
                         "persistence_operation": exc.operation, "error": str(exc)})
    owner_instance_id = persona_chat_session_owner(session_db, session_id) or persona_chat_bound_owner(session_id)
    owner_instance, owner_retired = _resolve_delete_owner(owner_instance_id)
    try:
        session_row = session_record_row(session_db, session_id)
    except Exception:
        session_row = None
    if owner_instance is None and session_row is None:
        return _not_found(session_id)
    # Archive's order: not found, then the account, then the persona fence. A scoped caller never deletes another
    # account's chat; an unscoped call keeps its authority. A bound owner with no session row only has its
    # bindings cleared.
    chat_owner = None  # the chat's recorded account, carried on the delete's event for the list push
    if session_row is not None:
        try:
            # MUTATION: drop this call and test_delete_refuses_another_accounts_chat reddens.
            chat_owner = require_session_owner(session_row, ask.client_scope)
        except ConversationOwnerError as exc:
            return _refused({"ok": False, "capability_id": _CAPABILITY, "error_kind": exc.reason,
                             "error": "This conversation belongs to another account.", "session_id": session_id})
    # ``personas_equal`` folds both spellings; a pin proves ownership only where the persona leg is silent.
    owner_persona = getattr(owner_instance, "persona_id", None)
    pin_proves_ownership = bool(requested_instance) and owner_instance is not None and owner_instance.id == requested_instance
    persona_ok = (not requested_persona) or personas_equal(owner_persona, requested_persona) or (
        pin_proves_ownership and not safe_assignment_token(owner_persona))
    if (owner_instance is None or not _pin_names_owner(owner_instance, requested_instance, retired=owner_retired)
            or not persona_ok):
        return _refused({"ok": False, "capability_id": _CAPABILITY, "error_kind": ChatErrorKind.FOREIGN_CHAT_SESSION,
                         "error": "chat root is not owned by the requested persona instance", "session_id": session_id,
                         "persona_instance_id": requested_instance or None})
    try:
        with persona_chat_root_lease(session_id, owner_id=safe_assignment_token(ask.requested_by),
                                     observer_kind="delete"):
            return _delete_under_lease(ask, session_db, session_id, owner_instance_id, requested_persona, chat_owner)
    except PersonaChatBusyError as exc:
        return _refused({"ok": False, "capability_id": _CAPABILITY, "error_kind": ChatErrorKind.CHAT_BUSY,
                         "session_id": session_id, "lease_owner": exc.owner, "error": str(exc)})


def _delete_under_lease(ask, session_db, session_id, owner_instance_id, requested_persona, chat_owner) -> VerbAnswer:
    from hermes_constants import get_hermes_home

    try:
        from agent_runtime.chats.sessions.session_extensions import delete_compression_lineage
        from agent_runtime.console import erase_suggestion_session, suggestions_db
        from agent_runtime.install_roots import get_hermes_head_home

        erase_suggestion_session(suggestions_db(get_hermes_head_home()), session_id)
        deleted_session = bool(
            delete_compression_lineage(session_db, session_id, sessions_dir=get_hermes_home() / "sessions"))
    except Exception as exc:
        return _refused({"ok": False, "session_id": session_id, "error": f"failed to delete persona chat session: {exc}"})
    registry = persona_chat_runtime_registry()
    if registry is not None:
        registry.evict(session_id)
    try:
        from terminal_backends.lifecycle import cleanup_vm

        cleanup_vm(session_id, force_remove=True)
    except Exception:
        pass
    # Unbind EVERY instance still pointing at the deleted chat, whichever identity was named: ownership was enforced
    # above, so anything still holding it is a dangling pointer (a permanent ``session_not_in_db`` drop otherwise).
    # One write path for every unbind (this verb and the reconcile sweep), emitting
    # ``persona_instance.chat_binding_cleared``.
    instance_store = PersonaInstanceStore()
    cleared_bindings: list[str] = []
    for instance in instance_store.list_all():
        if session_id != safe_assignment_text(getattr(instance, "default_chat_session_id", None), limit=200):
            continue
        if instance_store.clear_chat_session_binding(instance, session_id=session_id,
                                                     reason=CHAT_BINDING_CLEARED_REASON_DELETED) is not None:
            cleared_bindings.append(instance.id)
    if not deleted_session and not cleared_bindings:
        return _not_found(session_id, next_expected=(
            "refresh Harness snapshot; if the row is still visible, inspect SessionDB source and "
            "persona_instance.default_chat_session_id"))
    # The chats list push (``serve.list_changes``) reads it off the log, from any process.
    announce_chat_deleted(
        session_id=session_id,
        persona_instance_id=owner_instance_id,
        persona_id=requested_persona or "persona",
        client_scope=chat_owner,
        deleted_session=deleted_session,
        cleared_bindings=cleared_bindings,
        requested_by=safe_assignment_text(ask.requested_by, limit=120) or "cli",
    )
    return VerbAnswer(0, {
        "ok": True,
        "session_id": session_id,
        "deleted_session": deleted_session,
        "cleared_bindings": cleared_bindings,
        "cleared_binding_count": len(cleared_bindings),
        "next_expected": "refresh Harness snapshot; deleted persona chat should be absent and active bindings should be cleared",
    }, f"deleted persona chat {session_id}")
