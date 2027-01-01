"""Connects a Chrome of its own to one chat or closes it, for the person at this computer (``chat_tools.chat_chrome``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.agent_readiness import persona_profile_context
from agent_runtime.chat_history import OperatorConversationRefused, inspection_identity, operator_session_read
from agent_runtime.chat_tools import note_chats_chrome, refused_chrome
from agent_runtime.chat_verbs.chat_level import persona_and_binding
from agent_runtime.install_roots import roots
from agent_runtime.turn_requests import AuthorityClient

__layer__ = "lanes"
__all__ = ["connect_chat_chrome"]


def connect_chat_chrome(params: dict, *, in_a_discussion: Callable[[str], bool]) -> dict[str, Any]:
    """``connect`` true starts it, false closes it. Answers what the chat then has: ``chrome {state, code, text}``.
    ``in_a_discussion``: whether a chat is a discussion member's."""
    chat, connect = params.get("session_id"), params.get("connect")
    if type(connect) is not bool:
        raise OperatorConversationRefused("invalid_connect")
    with operator_session_read(params) as (instance, session):
        persona, binding = persona_and_binding(instance)
        identity = inspection_identity(params, session.owner)
    if connect and in_a_discussion(chat):
        return {**identity, "chrome": refused_chrome("chat_in_a_discussion")}
    with persona_profile_context(binding, runtime_root=roots.store_root()):
        answer = AuthorityClient().connect_chrome(binding.profile_home, chat, persona.id, connect)
    note_chats_chrome(chat, answer["runs"])
    return {**identity, "chrome": answer["chrome"]}
