"""What Hermes remembers for the agent at this message: lines of past chats, in a chat set to remember that way.

They go in this turn's requests alone. Kept in the chat they would fill a small model message by message, and would
still be sent after the person switched remembering off. The stored message says from which chats they came, for the chat's
context panel and never for the model. A chat on any other setting pays for the read of that setting and nothing else.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from agent_runtime.chat_binding import with_a_guest
from agent_runtime.chat_history import recalled_lines
from agent_runtime.chat_settings import chat_setup
from agent_runtime.chats import ChatNotFound, open_chat
from agent_runtime.turn_context.turn_pieces import turn_talk, unread_line
from hermes_constants import get_hermes_home

__layer__ = "lanes"
__all__ = ["PAST_CHATS", "REMEMBERED_FROM", "remembered"]

logger = logging.getLogger(__name__)

#: In the stored message's ``display_metadata``: ``[{session_id, day}]``, or ``None`` when the past chats did not read.
REMEMBERED_FROM = "remembered_from"
#: What did not read then, as the agent and the panel are told.
PAST_CHATS = "past chats"


def remembered(session_id: str, ctx: Any, history: Iterable[Any], api_mode: Any) -> str:
    """The text for the requests of the turn *ctx* in chat root *session_id*, or ``""``; marks the message *ctx* stores
    with where it came from. Never raises: a failure is said in the text and costs only the lines."""

    try:
        text, sources = _asked(session_id, turn_talk(ctx.message, history), api_mode)
    except Exception:
        # MUTATION: raise it and test_a_recall_that_fails_costs_only_itself has no answer.
        logger.warning("the past chats could not be read for this turn", exc_info=True)
        text, sources = unread_line([PAST_CHATS]), None
    if text:
        ctx.persist_user_display_metadata = {**(ctx.persist_user_display_metadata or {}), REMEMBERED_FROM: sources}
    # Codex's own app server is sent no text of ours beside the message, and a turn whose text did not go out fails.
    return "" if api_mode == "codex_app_server" else text


def _asked(session_id: str, talk: Any, api_mode: Any) -> tuple[str, list[dict[str, str]]]:
    try:
        with open_chat(session_id, likely_home=get_hermes_home()) as (chat, db):
            # MUTATION: go on for every setting and test_only_a_chat_set_to_it_is_reminded adds the line on "tools".
            if chat_setup(db, session_id)["memory"] not in ("automatic", "both"):
                return "", []
            if api_mode == "codex_app_server":
                raise RuntimeError("Codex's app server takes no text beside the message")
            return recalled_lines(
                chat, db, with_a_guest=with_a_guest, new=talk.new,
                earlier=[words for role, words in talk.recent if role == "user"],
                standing=[words for _role, words in talk.recent])
    except ChatNotFound as exc:
        if exc.reason != "session_not_found":
            raise
        return "", []  # not saved yet
