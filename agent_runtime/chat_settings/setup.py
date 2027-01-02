"""A chat's setup: how the chat remembers and which narrators it has. Hermes obeys it, so it is a short fixed list.

Kept on the chat as one fact (``chat_facts``), always whole. A chat that goes on from this one (a branch, ``/new``, a
helper's) starts with it (``chats``' ``KEPT_BY_CONTINUATIONS``) and has its own from then on.

* :func:`chat_setup` — the setup a turn and a read go by.
* :func:`set_chat_setup` — the one writer.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from agent_runtime.chat_settings.chat_facts import ChatFact, ChatFactRefused, fact_in, set_chat_fact, stored_config
from agent_runtime.vocabulary import ERR_INVALID_PARAMS

__layer__ = "stores"
__all__ = ["chat_setup", "set_chat_setup"]

logger = logging.getLogger(__name__)

#: How a chat remembers: with its memory tools, by what Hermes looks up for it, by both, or not at all.
_MEMORY_WAYS = ("tools", "automatic", "both", "off")


class SetupRefused(ChatFactRefused):
    """A refused setup; a refused save is ``chat_facts``' own."""

    wire_codes = {"invalid_params": ERR_INVALID_PARAMS}


def _never_set() -> dict[str, Any]:
    return {"memory": "tools", "narrators": []}


def _setup(stored: Mapping[str, Any]) -> dict[str, Any]:
    memory, narrators = stored.get("memory"), stored.get("narrators")
    if memory not in _MEMORY_WAYS or not isinstance(narrators, list):
        raise ValueError("stored setup is malformed")
    return {"memory": memory, "narrators": narrators}


_SETUP = ChatFact("setup", "setup", "setup_changed", _setup)


def chat_setup(session_db: Any, root_session_id: str, *, record: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """``{"memory", "narrators", "revision"}`` of chat root *root_session_id*, its own or the one it goes on with, stamped
    or not. Never set, and for a chat nobody has: the memory tools, no narrators, revision 0. One that does not read is
    ``off``, never the tools. ``record``: the root's row where it is in hand, settled as ``ChatRecord.root`` is; nothing is
    opened then."""

    from agent_runtime.chats import owner_row

    row = owner_row(session_db, root_session_id) if record is None else record
    try:
        kept = None if row is None else fact_in(_SETUP, stored_config(row.get("model_config")))
    except ValueError:
        # MUTATION: answer None and test_a_setup_goes_along_and_a_scene_does_not's unreadable one has the tools.
        logger.warning("the setup of chat %s does not read, so it remembers nothing", root_session_id, exc_info=True)
        kept = {"memory": "off", "narrators": [], "revision": 0}
    return kept or {**_never_set(), "revision": 0}


def _checked(setup: Any) -> dict[str, Any]:
    if setup is None:
        return _never_set()
    if not isinstance(setup, dict) or set(setup) != {"memory", "narrators"}:
        raise SetupRefused("invalid_params", "A setup is memory and narrators, both, or null.", field="setup")
    if setup["memory"] not in _MEMORY_WAYS:
        raise SetupRefused("invalid_params", f"memory is one of {', '.join(_MEMORY_WAYS)}.", field="memory")
    if setup["narrators"] != []:
        raise SetupRefused("invalid_params", "A chat can have no narrators yet.", field="narrators")
    return setup


def set_chat_setup(*, session_id: str, setup: Any, expected_revision: int, client_scope: str | None) -> dict[str, Any]:
    """Set chat root *session_id*'s whole setup (``None``: as one that was never set) when its revision is still
    *expected_revision*. Answers ``{"ok", "session_id", "setup"}``; raises ``invalid_params`` and what
    ``chat_facts.set_chat_fact`` does (``setup_revision_conflict``, ``setup_unreadable``)."""

    saved = set_chat_fact(_SETUP, _checked(setup), session_id=session_id, expected_revision=expected_revision,
                          client_scope=client_scope)
    return {"ok": True, "session_id": session_id, "setup": saved}
