"""A chat renamed, archived or deleted on the session owner, told as the serve's own verbs tell it; a deleted one's own
folder goes with it when the client asked for that. A branch made there says for itself what it keeps of its chat.

There the app sends upstream's ``session.mutate``, which knows no agent's chat. Every such change is one write
(``gateway.session_mutations.write_mutation``), so the owner's process says it from there: the one line of
``chat_list_moves`` on the event log.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import threading
from collections.abc import Mapping
from typing import Any

__layer__ = "lanes"
__all__ = ["tell_chat_moves"]

logger = logging.getLogger(__name__)


def tell_chat_moves() -> None:
    """Called by the eternia-harness plugin's registration, so every owner has it, a phone's too. Once a process."""
    from gateway import session_mutations

    write = session_mutations.write_mutation
    if getattr(write, "tells_chat_moves", False):
        return

    @functools.wraps(write)
    async def write_and_tell(authority: Any, ref: Any, params: Mapping[str, Any], *args: Any, **kwargs: Any) -> Any:
        params, files_too = _files_asked(params)
        moves = _moves(params["operation"], params["payload"])
        # A deleted chat's row says whose it was only until then.
        chat = await asyncio.to_thread(_moved_chat, authority, ref.session_id) if moves else None
        if chat is not None and moves == ["deleted"]:
            from agent_runtime.chat_turn import files_go_with, files_stay_of

            # MUTATION: note it after the write and test_an_owner_stopped_after_a_delete_finishes_it_at_its_next_start
            # reddens. An older note of a chat whose files now stay goes.
            await asyncio.to_thread(files_go_with if files_too else files_stay_of, chat[0])
        try:
            result = await write(authority, ref, params, *args, **kwargs)
        except Exception:
            if chat is not None and files_too:
                await asyncio.to_thread(files_stay_of, chat[0])
            raise
        if params["operation"] == "branch":
            # MUTATION: leave it out and test_a_storys_branch_stays_one_when_the_story_is_deleted reddens.
            await asyncio.to_thread(_keep_on_its_branch, authority, result["branched_session_id"])
        if chat is not None:
            await asyncio.to_thread(_tell_moves, *chat, moves)
            # MUTATION: do it before the write and test_a_deleted_chats_own_folder_goes_when_the_client_says_so loses a refused chat's.
            if files_too:
                from agent_runtime.chat_turn import delete_chat_files

                gone = await asyncio.to_thread(delete_chat_files, chat[0])
                result = {**result, "chat_files": "deleted" if gone else "some_left"}
        return result

    write_and_tell.tells_chat_moves = True
    session_mutations.write_mutation = write_and_tell
    _finish_deletes()


def _keep_on_its_branch(authority: Any, branch: str) -> None:
    """Never raises: the branch is made, and reads what it keeps from its chat until one of the two is stamped or gone."""
    from gateway.session_persistence import authority_persistence

    from agent_runtime.chats import keep_what_it_goes_on_from

    try:
        keep_what_it_goes_on_from(authority_persistence(authority), branch)
    except Exception:
        logger.warning("what branch %s keeps of its chat could not be written on it", branch, exc_info=True)


def _finish_deletes() -> None:
    """Delete the files of the chats whose delete was written just before the last owner stopped, beside the start."""
    from agent_runtime.chat_turn import noted_chats

    if noted := noted_chats():
        threading.Thread(target=_delete_noted, args=(noted,), name="deleted-chats-files", daemon=True).start()


def _delete_noted(noted: list[str]) -> None:
    from agent_runtime.chat_turn import delete_chat_files, files_stay_of
    from agent_runtime.chats import ChatNotFound, open_chat

    for session_id in noted:
        try:
            with open_chat(session_id):
                files_stay_of(session_id)  # the delete was never written
        except ChatNotFound as exc:
            # MUTATION: ask no reason and test_files_noted_for_a_chat_that_may_still_be_there_stay reddens.
            if exc.reason == "session_not_found":
                delete_chat_files(session_id)
        except Exception:
            logger.warning("whether a chat is deleted could not be read; its files stay for now", exc_info=True)


def _files_asked(params: Mapping[str, Any]) -> tuple[Mapping[str, Any], bool]:
    """``(params as upstream takes them, whether the chat's own folder goes too)``: a delete's payload may say
    ``chat_files: "delete"``. One that says nothing keeps them: that client's question did not name them."""
    from persistence.core.errors import AuthorityRefusal

    payload = params["payload"]
    if params["operation"] != "delete" or "chat_files" not in payload:
        return params, False
    if payload["chat_files"] != "delete":
        raise AuthorityRefusal("invalid_params")
    return {**params, "payload": {key: value for key, value in payload.items() if key != "chat_files"}}, True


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

    from agent_runtime.chat_binding.chat_list_moves import recorded_chat
    from agent_runtime.chats import chat_in

    try:
        chat = chat_in(authority_persistence(authority), session_id)
        told = recorded_chat(chat)
    except Exception:
        logger.warning("whose chat %s is could not be read; its move is not told", session_id, exc_info=True)
        return None
    return None if told is None else (str(chat.root["id"]), *told)


def _tell_moves(root: str, instance_id: str, persona_id: str | None, account: str | None, moves: list[str]) -> None:
    from agent_runtime.chat_binding.chat_list_moves import announce_chat_deleted, announce_chat_list_move
    from agent_runtime.store import RING_SCHEDULES, ring

    if not {"deleted", "archived"}.isdisjoint(moves):
        ring(RING_SCHEDULES)  # those of the chat pause
    for move in moves:
        if move == "deleted":
            announce_chat_deleted(session_id=root, persona_instance_id=instance_id, persona_id=persona_id,
                                  client_scope=account, requested_by="session_owner")
        else:
            announce_chat_list_move(session_id=root, persona_instance_id=instance_id, persona_id=persona_id,
                                    change_kind=move, client_scope=account)
