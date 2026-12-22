"""A chat renamed, archived or deleted on the session owner, told as the serve's own verbs tell it.

There the app sends upstream's ``session.mutate``, which knows no agent's chat. Every such change is one write
(``gateway.session_mutations.write_mutation``), so the owner's process says it from there: the one line of
``chat_list_moves`` on the event log, and for a deleted chat the agents that still name it as theirs let go of it.
"""

from __future__ import annotations

import asyncio
import functools
import logging
from collections.abc import Callable, Mapping
from typing import Any

__layer__ = "lanes"
__all__ = ["tell_chat_moves"]

logger = logging.getLogger(__name__)


def tell_chat_moves(let_go: Callable[[str], list[str]]) -> None:
    """Called by the eternia-harness plugin's registration, so every owner has it, a phone's too. Once a process.
    ``let_go``: the agents that named a deleted chat as theirs, none of which does any more (``agents.let_go_of_chat``)."""
    from gateway import session_mutations

    write = session_mutations.write_mutation
    if getattr(write, "tells_chat_moves", False):
        return

    @functools.wraps(write)
    async def write_and_tell(authority: Any, ref: Any, params: Mapping[str, Any], *args: Any, **kwargs: Any) -> Any:
        moves = _moves(params["operation"], params["payload"])
        # A deleted chat's row says whose it was only until then.
        chat = await asyncio.to_thread(_moved_chat, authority, ref.session_id) if moves else None
        result = await write(authority, ref, params, *args, **kwargs)
        if chat is not None:
            await asyncio.to_thread(_tell_moves, *chat, moves, let_go)
        return result

    write_and_tell.tells_chat_moves = True
    session_mutations.write_mutation = write_and_tell


def _moves(operation: str, payload: Mapping[str, Any]) -> list[str]:
    if operation == "delete":
        return ["deleted"]
    if operation not in ("rename", "archive", "sidebar"):
        return []
    archived = {True: ["archived"], False: ["unarchived"]}.get(payload.get("archived"), [])
    return archived + (["renamed"] if payload.get("title") is not None else [])


def _moved_chat(authority: Any, session_id: str) -> tuple[str, str, str | None, str | None] | None:
    """``(root, instance id, persona id, account)`` of an agent's chat; None for any other session. Never raises."""
    from gateway.session_persistence import authority_persistence

    from agent_runtime.chats.sessions.chat_list_moves import recorded_chat
    from agent_runtime.chats.sessions.chat_record import chat_in

    try:
        chat = chat_in(authority_persistence(authority), session_id)
        told = recorded_chat(chat)
    except Exception:
        logger.warning("whose chat %s is could not be read; its move is not told", session_id, exc_info=True)
        return None
    return None if told is None else (str(chat.root["id"]), *told)


def _tell_moves(root: str, instance_id: str, persona_id: str | None, account: str | None, moves: list[str],
                let_go: Callable[[str], list[str]]) -> None:
    from agent_runtime.chats.sessions.chat_list_moves import announce_chat_deleted, announce_chat_list_move

    for move in moves:
        if move == "deleted":
            announce_chat_deleted(session_id=root, persona_instance_id=instance_id, persona_id=persona_id,
                                  client_scope=account, cleared_bindings=let_go(root), requested_by="session_owner")
        else:
            announce_chat_list_move(session_id=root, persona_instance_id=instance_id, persona_id=persona_id,
                                    change_kind=move, client_scope=account)
