"""A chat's setup: how the chat remembers and which narrators it has. Hermes obeys it, so it is a short fixed list.

Kept on the chat as one fact (``chat_facts``), always whole.

* :func:`chat_setup` — the setup a turn and a read go by.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from agent_runtime.chat_settings.chat_facts import ChatFact, chat_fact

__layer__ = "stores"
__all__ = ["chat_setup"]

#: How a chat remembers: with its memory tools, by what Hermes looks up for it, by both, or not at all.
_MEMORY_WAYS = ("tools", "automatic", "both", "off")


def _setup(stored: Mapping[str, Any]) -> dict[str, Any]:
    memory, narrators = stored.get("memory"), stored.get("narrators")
    if memory not in _MEMORY_WAYS or not isinstance(narrators, list):
        raise ValueError("stored setup is malformed")
    return {"memory": memory, "narrators": narrators}


_SETUP = ChatFact("setup", "setup", "setup_changed", _setup)


def chat_setup(session_db: Any, root_session_id: str) -> dict[str, Any]:
    """``{"memory", "narrators", "revision"}`` of chat root *root_session_id*; never set, and for a chat nobody has: the
    memory tools, no narrators, revision 0. Raises ``ValueError`` on an unreadable record."""

    return chat_fact(_SETUP, session_db, root_session_id) or {"memory": "tools", "narrators": [], "revision": 0}
