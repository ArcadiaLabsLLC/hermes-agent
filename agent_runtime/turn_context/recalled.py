"""What Hermes remembers for the agent at this message: lines of past chats, in a chat set to remember that way.

They go in this turn's requests alone. Kept in the chat they would fill a small model message by message, and would
still be sent after the person switched remembering off. The stored message says from which chats they came, for the chat's
context panel and never for the model. A chat on any other setting costs nothing: the setting stands in the record the turn holds.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from agent_runtime.chat_binding import with_a_guest
from agent_runtime.chat_history import recalled_lines
from agent_runtime.chat_settings import chat_setup
from agent_runtime.turn_context.turn_pieces import turn_talk, unread_line
from agent_runtime.vocabulary import register_process_state
from persistence_assembly import open_persistence_reader

__layer__ = "lanes"
__all__ = ["PAST_CHATS", "REMEMBERED_FROM", "remembered"]

logger = logging.getLogger(__name__)

#: In the stored message's ``display_metadata``: ``[{session_id, day}]``, or ``None`` when the past chats did not read.
REMEMBERED_FROM = "remembered_from"
#: What did not read then, as the agent and the panel are told.
PAST_CHATS = "past chats"
#: A message waits for the lines this long and no longer; the look-up ends by itself a little before.
_SECONDS, _TO_HAND_OVER = 0.5, 0.05
#: Held by the one look-up that runs in a store, by its profile's home.
_looking: dict[Path, threading.Lock] = {}
register_process_state(__name__, _looking.clear, holds=("_looking",))


def remembered(chat: Any, store: Any, ctx: Any, history: Iterable[Any], api_mode: Any) -> str:
    """The text for the requests of the turn *ctx* in *chat* (``chats.ChatRecord``; ``None``: not saved), or ``""``;
    marks the message *ctx* stores with where it came from. *store* is the one the turn holds. Never raises: a failure
    is said in the text and costs only the lines."""

    try:
        # MUTATION: go on for every setting and test_only_a_chat_set_to_it_is_reminded adds the line on "tools".
        if chat is None or chat_setup(store, chat.root["id"], record=chat.root)["memory"] not in ("automatic", "both"):
            return ""
        text, sources = _asked(chat, store.scope.profile_dir, turn_talk(ctx.message, history), api_mode)
    except Exception:
        # MUTATION: raise it and test_a_recall_that_fails_costs_only_itself has no answer.
        logger.warning("the past chats could not be read for this turn", exc_info=True)
        text, sources = unread_line([PAST_CHATS]), None
    if text:
        ctx.persist_user_display_metadata = {**(ctx.persist_user_display_metadata or {}), REMEMBERED_FROM: sources}
    # Codex's own app server is sent no text of ours beside the message, and a turn whose text did not go out fails.
    return "" if api_mode == "codex_app_server" else text


def _asked(chat: Any, home: Path, talk: Any, api_mode: Any) -> tuple[str, list[dict[str, str]]]:
    """The lines, looked up beside the turn: a disk that stalls holds the look-up and never the message. What comes too
    late is dropped, and while it still runs no other is begun in that store."""

    if api_mode == "codex_app_server":
        raise RuntimeError("Codex's app server takes no text beside the message")
    if not talk.new.strip():  # a turn made ready before anything was written
        return "", []
    found: dict[str, Any] = {}
    one = _looking.setdefault(home, threading.Lock())
    until = time.monotonic() + _SECONDS

    def look() -> None:
        try:
            with open_persistence_reader(home) as db:  # its own connection: the turn's stay free
                db.ready()
                found["lines"] = recalled_lines(
                    chat, db, home=home, until=until - _TO_HAND_OVER, with_a_guest=with_a_guest, new=talk.new,
                    earlier=[words for role, words in talk.recent if role == "user"],
                    standing=[words for _role, words in talk.recent])
        except Exception as exc:
            found["failed"] = exc
        finally:
            one.release()

    # MUTATION: begin one always and test_a_stalled_look_up_holds_no_message has three at once.
    if not one.acquire(timeout=_SECONDS):  # another chat's may just be running
        raise TimeoutError("the look-up of a message before is still waiting for the disk")
    thread = threading.Thread(target=contextvars.copy_context().run, args=(look,), name="past-chats", daemon=True)
    try:
        thread.start()
    except RuntimeError:  # no thread to be had
        one.release()
        raise
    thread.join(max(0, until - time.monotonic()))
    if "failed" in found:
        raise found["failed"]
    if "lines" not in found:
        raise TimeoutError("the past chats were not searched in time")
    return found["lines"]
