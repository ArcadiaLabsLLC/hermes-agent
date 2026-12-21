"""Whose chat a chat made on upstream's session authority is: its agent and its account, stamped once when it is made
and read back through the one owner rule (``conversation_owner``).

``session.create`` takes neither, so the client that made the chat stamps it at once, in the authority's own process
(``plugin.eternia-harness.chat_owner.stamp``): Eternia for its own chats with its signed-in account, the serve's relay
for a paired device's with the account the pairing bound, never one the device sent. The stamp is the four keys an
agent's chat has always carried in ``model_config`` (:data:`STAMP_KEYS`), so the owner rule, the compression child
(``compression_metadata``) and every reader of them hold unchanged.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from agent_runtime.chats.sessions.chat_owners import readable_chat_ids
from agent_runtime.chats.sessions.conversation_owner import (
    ConversationOwnerError, request_client_scope, require_session_owner, session_client_scope)
from agent_runtime.chats.sessions.episode_marks import owner_row

__layer__ = "lanes"
__all__ = ["STAMP_KEYS", "readable_chats_rpc", "readable_profile_chats", "stamp_chat_owner"]

STAMP_KEYS = ("client_scope", "mission_chat_root_id", "persona_id", "persona_instance_id")


def stamp_chat_owner(params: dict[str, Any], *, session_id: str | None,
                     agent: tuple[str, str] | None) -> dict[str, Any]:
    """RPC ``chat_owner.stamp {session_id, persona_instance_id, client_scope?}`` -> the stamp. Only a chat with no
    message and no owner takes one; the same stamp again answers it; any other is refused. ``agent``: the
    ``(persona id, instance id)`` the asked instance is in this profile (``agents.profile_agent``)."""

    from persistence_assembly import open_persistence, profile_scope

    from agent_runtime.store import chat_root_config_lock

    scope, home = request_client_scope(params), _profile_home()
    if agent is None:  # unknown, or another profile's agent, which has no chat here
        raise ConversationOwnerError("persona_instance_not_found")
    persona_id, instance_id = agent
    stamp = {"client_scope": scope, "mission_chat_root_id": session_id, "persona_id": persona_id,
             "persona_instance_id": instance_id}
    with open_persistence(profile_scope(home=home)) as db, chat_root_config_lock(str(session_id or "")):
        row = owner_row(db, session_id) if session_id else None
        if row is None:
            raise ConversationOwnerError("session_not_found")
        # MUTATION: skip this call and test_authority_chat_owner's other account takes the chat.
        require_session_owner(row, scope)
        config = db.sessions.get(session_id).model_config
        held = {key: config.get(key) for key in STAMP_KEYS}
        if held == stamp:
            return {"session_id": session_id, **stamp}
        # Using an untagged chat never tags it (``require_session_owner``): only a new one is stamped.
        # MUTATION: drop this and test_authority_chat_owner's used chat is taken by whoever stamps it.
        if any(held.values()) or session_client_scope(row) or row.get("message_count"):
            raise ConversationOwnerError("conversation_owner_changed")
        db.sessions.patch_model_config(session_id, {key: value for key, value in stamp.items() if value})
    return {"session_id": session_id, **stamp}


def readable_chats_rpc(params: dict[str, Any], **_context: Any) -> dict[str, Any]:
    """RPC ``chat_owner.readable {session_ids, client_scope}`` -> ``{session_ids}``: those of this profile's chats the
    account may read, for a list upstream answers unfiltered (``session.list``)."""

    ids = params.get("session_ids")
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        raise ValueError("chat_owner.readable names the chats it asks about: session_ids")
    readable = readable_profile_chats(_profile_home(), ids, client_scope=request_client_scope(params))
    return {"session_ids": [item for item in ids if item in readable]}


def readable_profile_chats(home: Path, session_ids: Iterable[str], *, client_scope: str | None) -> frozenset[str]:
    """The chats of the profile at ``home`` that ``client_scope`` may read under the one owner rule: its account's and
    the untagged ones, never a Lens Episode's, a paired install's or one whose row does not read. A continuation
    is judged with the chat it continues, so one that lost its stamp is no more open than its root."""

    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(home) as db:
        roots = {item: next(iter(db.lineage.lineage(item)), item) for item in {*session_ids} if item}
        readable = readable_chat_ids({*roots, *roots.values()}, client_scope=client_scope, session_db=db)
    return frozenset(item for item, root in roots.items() if item in readable and root in readable)


def _profile_home() -> Path:
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home())
