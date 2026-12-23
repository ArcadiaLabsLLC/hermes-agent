"""One chat's lean list row (:func:`chat_list_row`), and the omitted-transcript mark of the channel reads.

A move of a listed chat (created, archived, unarchived, renamed, auto-titled) is announced once on the event log
by ``chat_list_moves.announce_chat_list_move``; the serve's ``serve.list_changes`` follows the log and tells the
subscribed connections.
"""

from __future__ import annotations


__layer__ = "lanes"

__all__ = [
    "CHAT_LIST_FIELDS",
    "chat_list_row",
]


#: The fields a chat list row shows; ``runtime_state`` is ``busy`` while the session owner runs a
#: turn of the chat, else ``cold``.
#: ``clarify_token`` is the waiting-for-your-answer flag: the chat's waiting question's token, or ``None``. ``holder_retired`` says the agent copy that held
#: the chat was retired (the full row's flag, ``summary.HistorySummary``): opening it moves it onto a
#: live copy.
CHAT_LIST_FIELDS = ("session_id", "persona_instance_id", "title", "state", "updated_at", "runtime_state",
                    "clarify_token", "holder_retired")

def chat_list_row(row: dict) -> dict:
    """One lean chat-list row: :data:`CHAT_LIST_FIELDS` off the bounded read's full row."""

    lean = {key: row.get(key) for key in CHAT_LIST_FIELDS}
    # The full row sets the flag only on a retired holder's row; the list answers it either way.
    # MUTATION: answer False here and test_chat_owner_reach's retired-holder row reddens.
    lean["holder_retired"] = lean["holder_retired"] is True
    return lean
