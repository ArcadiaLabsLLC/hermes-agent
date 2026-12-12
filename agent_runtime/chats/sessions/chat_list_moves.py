"""A listed chat's move, written once on the event log, from whichever process made it.

A new chat (``created``, the mint: ``persona_chat_durability.ensure_persona_chat_session``) and a chat archived,
unarchived, renamed or auto-titled (the saved-chat verbs, the turn's automatic title) each append one
``persona_chat.metadata_updated`` here (:func:`announce_chat_list_move`); a delete writes its own
``persona_chat.deleted``. The serve's ``serve.list_changes`` follows the log and tells the subscribed connections,
so a chat moved by the command line is heard like one moved by Eternia (rows
RT-PKG-THE-CHATS-LIST-PUSH-ALSO-FIRES-WHEN-A-CHAT-IS-DELETED-RENAMED-OR-ARCHIVED,
RT-PKG-A-CHAT-MADE-FROM-THE-COMMAND-LINE-REACHES-ETERNIAS-CHAT-LIST-PUSH).

At the stores layer, beside the mint that calls it.
"""

from __future__ import annotations

import logging
from typing import Any

__layer__ = "stores"

__all__ = ["CHAT_LIST_MOVES", "announce_chat_list_move"]

#: ``persona_chat.metadata_updated``'s ``change_kind`` -> the ``change`` word the chats list push says.
#: ``created`` is the mint; ``auto_title_updated`` is the turn's automatic title (``chat_turn_commit.settle``); the
#: rest are the saved-chat verbs (``chat_verbs.archive``, ``chat_verbs.rename``). A delete is ``persona_chat.deleted``.
CHAT_LIST_MOVES = {"created": "created", "archived": "archived", "unarchived": "unarchived", "renamed": "renamed",
                   "auto_title_updated": "titled"}


def announce_chat_list_move(*, session_id: str, persona_instance_id: str | None, persona_id: str | None,
                            change_kind: str, client_scope: str | None) -> bool:
    """Append the one ``persona_chat.metadata_updated`` a listed chat's move writes, carrying the chat's
    recorded owner (``client_scope``, ``None`` for an untagged chat) so the push reaches only its readers.
    Fail-safe: the move already landed; a lost notice leaves the list until its next read."""

    from hermes_time import now

    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event

    payload: dict[str, Any] = {"persona_instance_id": persona_instance_id, "root_chat_session_id": session_id,
                               "change_kind": change_kind}
    if client_scope is not None:
        payload["client_scope"] = client_scope
    try:
        EventLog().append(Event(type="persona_chat.metadata_updated", task_id=None, run_id=None,
                                persona_id=persona_id or None, ts=now(), payload=payload, session_id=session_id))
    except Exception:  # health: allow BLE001 -- the move landed; its notice is best effort
        logging.getLogger(__name__).warning("chat list move %s of %s not announced", change_kind, session_id,
                                            exc_info=True)
        return False
    return True
