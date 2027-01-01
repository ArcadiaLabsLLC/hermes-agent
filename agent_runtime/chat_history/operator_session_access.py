"""Which operator chat a console call addresses, and the checked read and write handles on it.

Resolves an explicit console reference (install, agent, instance, session, workspace) without selecting, minting or
rebinding (``exact_operator_target``; ``validate_operator_conversation`` also reads that it can be read), opens the addressed chat's session for reading (``operator_session_read``) or
its session db for an owner-checked write (``operator_session_writer``), and refuses with
``OperatorConversationRefused``. The console, history and agents read the same answer.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
from typing import Any

from agent_runtime.chats import owner_row
from agent_runtime.install_roots import roots
from agent_runtime.install_roots import read_install_identity
from agent_runtime.agents import PersonaInstanceStore, resolve_default_chat_session_id_for_instance
from agent_runtime.agents import effective_workspace_id
from agent_runtime.vocabulary import (
    ERR_INVALID_PARAMS, PersonaInstance, Refusal, safe_assignment_token,
)
from agent_runtime.chats import chat_session_db
from agent_runtime.chats import ChatNotFound, open_chat
from agent_runtime.chats import ConversationOwnerError, request_client_scope, require_session_owner
from agent_runtime.chat_history.agent_reach import level_change_refusal
from agent_runtime.chat_history.messages import (
    ChatSessionReadRefused, ExistingChatSession, existing_chat, existing_chat_session,
)

__layer__ = "lanes"


class OperatorConversationRefused(Refusal, ValueError):
    wire_codes = {"changes_required": ERR_INVALID_PARAMS, "conversation_identity_required": ERR_INVALID_PARAMS}

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


_AGENT_KEYS = ("install_id", "persona_id", "persona_instance_id")


def exact_operator_agent(params: dict[str, Any]) -> PersonaInstance:
    """The agent a reference that names no chat addresses. It proves nothing about who asks: the caller does."""
    return _exact_agent(params, _AGENT_KEYS)


def _exact_agent(params: dict[str, Any], keys: tuple[str, ...]) -> PersonaInstance:
    try:
        request_client_scope(params)
    except ConversationOwnerError as exc:
        raise OperatorConversationRefused(exc.reason) from exc
    if any(not isinstance(params.get(key), str) or not params[key].strip() for key in keys):
        raise OperatorConversationRefused("conversation_identity_required")
    for key in ("workspace_id", "persona_instance_id"):
        if key == "workspace_id" and params.get(key) is None:
            continue
        if safe_assignment_token(params[key]) != params[key]:
            raise OperatorConversationRefused("conversation_identity_invalid")
    if read_install_identity(roots.store_root()).install_id != params["install_id"]:
        raise OperatorConversationRefused("installation_changed")
    store = PersonaInstanceStore()
    instance = store.get(params["persona_instance_id"])
    if instance.id != params["persona_instance_id"] or instance.persona_id != params["persona_id"]:
        raise OperatorConversationRefused("agent_changed")
    if effective_workspace_id(instance, active_workspace_id=None) != params.get("workspace_id"):
        raise OperatorConversationRefused("workspace_changed")
    if store.retired_instance_archive_path(instance.id, persona_id=instance.persona_id) is not None:
        raise OperatorConversationRefused("agent_retired")
    return instance


def exact_operator_target(params: dict[str, Any]) -> PersonaInstance:
    """Resolve an explicit reference without selecting, minting or rebinding."""
    instance = _exact_agent(params, (*_AGENT_KEYS, "session_id"))
    store = PersonaInstanceStore()
    default = resolve_default_chat_session_id_for_instance(
        store, persona_id=instance.persona_id, persona_instance_id=instance.id)
    if params["session_id"] == default:
        return instance
    try:
        with open_chat(params["session_id"]) as (chat, _):
            # MUTATION: skip this and test_authority_chat_verbs' other agent is answered.
            if not chat.is_root or chat.instance_id != instance.id:
                raise OperatorConversationRefused("foreign_session")
    except ChatNotFound as exc:
        raise OperatorConversationRefused(exc.reason) from exc
    return instance


def validate_operator_conversation(params: dict[str, Any]) -> dict:
    """Control-path validation must not scan transcript or admission history."""
    exact_operator_target(params)
    history = existing_chat(params["session_id"], client_scope=params.get("client_scope"))
    if not history.get("ok"):
        raise OperatorConversationRefused(str(history.get("error_kind") or "history_unavailable"))
    return history


@contextmanager
def operator_session_read(
    params: dict[str, Any], *, change: bool = False,
) -> Iterator[tuple[PersonaInstance, ExistingChatSession]]:
    """``change``: for a caller that goes on to change how much the agent may do in the chat (``level_change_refusal``)."""
    instance = exact_operator_target(params)
    try:
        with existing_chat_session(session_id=params["session_id"],
                                   client_scope=params.get("client_scope")) as session:
            if change and (reason := level_change_refusal(instance, params.get("client_scope"))):
                raise OperatorConversationRefused(reason)
            yield instance, session
    except ChatSessionReadRefused as exc:
        raise OperatorConversationRefused(exc.envelope["error_kind"]) from exc


def inspection_identity(params: dict[str, Any], owner: str | None) -> dict[str, Any]:
    return {**{key: params.get(key) for key in (
        "install_id", "workspace_id", "persona_id", "persona_instance_id", "session_id")},
        "client_scope": owner}


@contextmanager
def operator_session_writer(params):
    """The owner-checked write handle on the addressed chat's session db: the one writer every operator
    history, undo and model-selection write takes."""
    with operator_session_read(params) as (_, session):
        scope = session.scope
    db = chat_session_db.open_chat_session_db(scope, access=chat_session_db.SessionDbAccess.WRITE)
    if db is None:
        raise OperatorConversationRefused("session_db_unavailable")
    with closing(db):
        require_session_owner(owner_row(db, params["session_id"]), params.get("client_scope"))
        yield db
