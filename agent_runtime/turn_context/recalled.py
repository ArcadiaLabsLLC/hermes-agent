"""What Hermes remembers for the agent at this message: lines of past chats, in a chat set to remember that way.

They go in this turn's requests alone, and the chat keeps none of them; a request that fails for good is written to
``sessions/request_dump_*.json`` by upstream, with them in it. Kept in the chat they would fill a small model message by
message, and would still be sent after the person switched remembering off. The stored message says from which chats they
came, for the chat's context panel and never for the model. A chat on any other setting costs nothing: the setting stands
in the record the turn holds.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import time
from collections.abc import Callable, Iterable, Mapping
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


def remembered(chat: Any, store: Any, ctx: Any, history: Iterable[Any], runtime: Mapping[str, Any],
               a_person_sent_it: Callable[[], bool]) -> str:
    """The text for the requests of the turn *ctx* in *chat* (``chats.ChatRecord``; ``None``: not saved), or ``""``;
    marks the message *ctx* stores with where it came from. *store* is the one the turn holds, *runtime* what its model
    runs on. A schedule, a finished command or another agent's answer that arrives in the chat reminds nobody. Never
    raises: a failure is said in the text and costs only the lines."""

    try:
        # MUTATION: go on for every setting and test_only_a_chat_set_to_it_is_reminded adds the line on "tools".
        if (chat is None or chat_setup(store, chat.root["id"], record=chat.root)["memory"] not in ("automatic", "both")
                # MUTATION: leave it out and test_a_recall_that_fails_costs_only_itself has one for a schedule.
                or not a_person_sent_it()):
            return ""
        talk = turn_talk(ctx.message, history)
        if not talk.new.strip():
            return ""
        if takes_none := _takes_no_text(runtime):
            logger.info("%s takes no text beside the message, so no past chats were looked up", takes_none)
            text, sources = "", None
        elif not (found := _asked(chat, store.scope.profile_dir, talk))[0]:
            return ""
        else:
            text, sources = found
    except Exception:
        # MUTATION: raise it and test_a_recall_that_fails_costs_only_itself has no answer.
        logger.warning("the past chats could not be read for this turn", exc_info=True)
        text, sources = unread_line([PAST_CHATS]), None
    ctx.persist_user_display_metadata = {**(ctx.persist_user_display_metadata or {}), REMEMBERED_FROM: sources}
    return text


def _takes_no_text(runtime: Mapping[str, Any]) -> str:
    """What runs the turn, where a text added to the request does not reach the model: the panel must not name chats the
    agent was told nothing of, and on Codex's app server the turn would fail for it."""

    if runtime.get("api_mode") == "codex_app_server":
        return "Codex's app server"
    # Its last model is sent the messages as they were before ours was added (``moa_loop._call_prepared_aggregator``).
    return "a mixture of agents" if runtime.get("provider") == "moa" else ""


def _asked(chat: Any, home: Path, talk: Any) -> tuple[str, list[dict[str, str]]]:
    """The lines, looked up beside the turn: a disk that stalls holds the look-up and never the message. What comes too
    late is dropped, and while it still runs no other is begun in that store."""

    # The turn needs them anyway, some 170 modules: loaded here, before the time runs, and not by the first look-up.
    from agent_runtime.upstream_doors import RUNTIME_NOTE_ENVELOPE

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
