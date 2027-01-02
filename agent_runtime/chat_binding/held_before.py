"""Which agents held a chat before it moved to the one that has it now, for the names and faces on its older answers."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import ChatNotFound, open_chat, row_metadata

__layer__ = "lanes"
__all__ = ["MOVES_CONFIG_KEY", "former_holders"]

#: Transcript ``model_config`` key: the moves this chat has made, oldest first.
MOVES_CONFIG_KEY = "persona_instance_moves"


def former_holders(session_id: str | None) -> list[dict[str, Any]]:
    """``{id, name, until}`` of each agent that held the chat, oldest first: its instance, the name it has, or had when
    it was deleted (``None`` when nobody can say), and when the chat left it, in Unix seconds as a message's
    ``timestamp``."""

    try:
        with open_chat(str(session_id or "")) as (chat, _db):
            moves = row_metadata(chat.root).get(MOVES_CONFIG_KEY)
    except ChatNotFound:
        return []
    held = []
    for move in moves if isinstance(moves, list) else ():
        try:
            holder = str(move["from"])
            held.append({"id": holder, "name": _name(holder),
                         "until": datetime.fromisoformat(move["at"]).timestamp()})
        except (KeyError, TypeError, ValueError):
            continue
    return held


def _name(instance_id: str) -> str | None:
    store = PersonaInstanceStore()
    try:
        row = store.get(instance_id)
    except (OSError, ValueError):
        row = store.retired_instance_row(instance_id)
    return row.display_name or None if row is not None else None
