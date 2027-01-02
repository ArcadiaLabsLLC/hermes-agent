"""An agent's current chat follows the person: the one its schedules, Work runs and other agents go on in.
A chat with somebody on a messaging app never is (``bind_chat``)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_binding.chat_bind import bind_chat, never_an_agents_own
from agent_runtime.chats import ConversationOwnerError
from agent_runtime.store import owner_work

__layer__ = "lanes"
__all__ = ["make_current", "move_chat_rpc"]

logger = logging.getLogger(__name__)


#: ``staff.reuse_or_place``: an idle copy of an agent, or one placed now, by its id, else why there is none.
Placing = Callable[..., tuple[str | None, Any]]


def make_current(chat: Any, *, place: Placing) -> bool:
    """Make ``chat`` (a ``ChatRecord``) its agent's current one, for the person's message in it. One held by an agent's
    bare name moves onto the copy of that agent ``place`` answers first (:func:`_move_onto_a_copy`); True then. A chat that is current already costs
    one small read, and nothing raises: the caller is the person's own turn, and their message goes first."""

    if chat is None or chat.instance_id is None:
        return False
    root = str(chat.root["id"])
    try:
        store = PersonaInstanceStore()
        try:
            agent = store.get(chat.instance_id)
        except FileNotFoundError:
            if (persona_id := store.hidden_copy_agent(chat.instance_id)) is None:
                raise
            return _move_onto_a_copy(store, root, persona_id, place)
        if agent.default_chat_session_id != root:
            bind_chat(store, persona_id=agent.persona_id, persona_instance_id=agent.id, session_id=root)
    except Exception:  # a removed agent's chat, a record that does not read
        logger.warning("chat %s was not made its agent's current one", chat.session_id, exc_info=True)
    return False


def _move_onto_a_copy(store: PersonaInstanceStore, root: str, persona_id: str, place: Placing) -> bool:
    """Chat *root*, held by the bare name of *persona_id*, becomes the chat of an idle copy of that agent in the Default
    workspace, in place of the one that copy had, else of a copy placed there (owner 2026-11-22)."""

    from agent_runtime.chats import open_chat_writer
    from agent_runtime.chat_binding.persona_chat_move import move_chat

    # MUTATION: place it with a chat and test_an_old_chat_on_a_bare_name_goes_on_with_an_idle_copy lists an empty one.
    placed, refusal = place(persona_id, without_chat=True)
    if placed is None:
        logger.warning("chat %s stays under %s's bare name: %s", root, persona_id, refusal)
        return False
    with open_chat_writer(root) as db:
        move_chat(session_db=db, session_id=root, to_instance_id=placed, requested_by="operator", store=store,
                  in_its_turn=True)
    return True


def _replying_in(root: str) -> bool:
    return any(chat.session_id == root for chat in owner_work().chats)


def move_chat_rpc(params: dict[str, Any], *, session_id: str | None = None, **_context: Any) -> dict[str, Any]:
    """RPC ``chat_owner.move {session_id, persona_instance_id, client_scope}`` -> ``{session_id, persona_instance_id}``:
    the saved chat becomes the current one of that copy of its own agent, moved there when another copy, a removed one
    or the agent's bare name has it (``persona_chat_move``). Asked at each opening, so the copy's own current chat costs
    three small reads and changes nothing.

    Refused, everything as it was: another account's chat, one whose owner does not read, and for a signed-out caller
    (``client_scope`` null) any account's; another agent's copy or one that is gone; ``chat_busy`` while a reply runs in
    the chat; ``persona_instance_busy`` while the copy replies in another chat, which stays its current one, unless it
    replies in this one too (another agent's request, a schedule): that is looked at where it runs."""

    from agent_runtime.chat_binding.authority_chat_owner import named_account
    from agent_runtime.chats import ChatNotFound, open_chat, open_chat_writer
    from agent_runtime.chats import PersonaChatBusyError
    from agent_runtime.chat_binding.persona_chat_move import ChatMoveRefused, move_chat

    scope, store = named_account(params), PersonaInstanceStore()
    try:
        with open_chat(str(session_id or "")) as (chat, _store):
            # MUTATION: drop it and test_a_chat_moves_for_its_own_account_alone moves the other account's chat.
            if chat.require_owner(scope) not in (scope, None):
                raise ConversationOwnerError("conversation_owner_changed")
        root = str(chat.root["id"])
        try:
            copy = store.get(str(params.get("persona_instance_id") or ""))
        except (OSError, ValueError):
            raise ConversationOwnerError("persona_instance_not_found") from None
        if chat.instance_id != copy.id or (copy.default_chat_session_id != root and not never_an_agents_own(root)):
            # MUTATION: drop it and test_a_running_reply_keeps_its_chat_and_its_copy's copy loses the chat it replies in.
            if store.turn_in_flight(copy, but_in=root) and not (chat.instance_id == copy.id and _replying_in(root)):
                raise ConversationOwnerError("persona_instance_busy")
            with open_chat_writer(root) as db:
                move_chat(session_db=db, session_id=root, to_instance_id=copy.id, requested_by="operator", store=store)
    except (ChatNotFound, ChatMoveRefused) as refused:
        raise ConversationOwnerError(getattr(refused, "reason", None) or str(refused.error_kind)) from refused
    except PersonaChatBusyError as busy:
        raise ConversationOwnerError("chat_busy") from busy
    return {"session_id": root, "persona_instance_id": copy.id}
