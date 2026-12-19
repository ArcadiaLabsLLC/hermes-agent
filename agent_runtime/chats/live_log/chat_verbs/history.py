"""``persona chat history`` / ``runtime.persona.chat.history`` — one transcript page.

The fetch that replaces the message tail S2 evicts from the frame: the frame
carries the recency pointer, this returns the messages. ``chat_scope`` rides
every envelope so a ``count: 0`` says WHICH state.db answered (the 2026-08-12
ambient chat-history incident).
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = [
    "HISTORY_PAGE_MAX",
    "clamp_history_limit",
    "persona_chat_history_page",
    "persona_chat_history_search",
    "persona_chat_send_queue",
    "persona_chat_tool_io",
]

#: The page ceiling both doors clamp to (the argv verb's ``--limit`` help).
HISTORY_PAGE_MAX = 40


def clamp_history_limit(limit: Any) -> int:
    """``1..40``; absent, zero or unparseable reads as a full page."""
    try:
        value = int(limit or HISTORY_PAGE_MAX)
    except (TypeError, ValueError):
        value = HISTORY_PAGE_MAX
    return max(1, min(HISTORY_PAGE_MAX, value))


def persona_chat_history_page(session_id: str, *, limit: Any = HISTORY_PAGE_MAX, before: str | None = None,
                              client_scope: str | None = None) -> dict:
    """The page row: ``ok``, ``messages``, ``count``, the ``before`` cursor,
    ``resolution`` and ``chat_scope``; ``ok: false`` with ``error_kind`` when
    the read did not happen (never rendered as an empty conversation), or when
    ``client_scope`` names an account that does not own the chat
    (``conversation_owner_changed``)."""
    from agent_runtime.chats.sessions.persona_chat_history import persona_chat_session_messages
    from agent_runtime.install_roots import attach_root_observability
    from agent_runtime.chats.sessions.chat_session_scope import resolve_process_chat_scope

    return attach_root_observability(
        persona_chat_session_messages(session_id=session_id, limit=clamp_history_limit(limit), before=before,
                                      client_scope=client_scope),
        chat_scope=resolve_process_chat_scope,
    )


def persona_chat_history_search(session_id: str, query: str, *, limit: Any = None, before: str | None = None,
                                client_scope: str | None = None) -> dict:
    """One page of hits in this conversation's history, each openable by the page read above
    (:mod:`agent_runtime.chats.sessions.persona_chat_history.search`); the same ``chat_scope`` stamp."""
    from agent_runtime.chats.sessions.persona_chat_history.search import persona_chat_session_search
    from agent_runtime.install_roots import attach_root_observability
    from agent_runtime.chats.sessions.chat_session_scope import resolve_process_chat_scope

    return attach_root_observability(
        persona_chat_session_search(session_id=session_id, query=query, limit=limit, before=before,
                                    client_scope=client_scope),
        chat_scope=resolve_process_chat_scope,
    )


def persona_chat_send_queue(session_id: str, *, client_scope: str | None = None) -> dict:
    """``runtime.persona.chat.queue`` — the sends still waiting on this chat, in the order they run.

    ``session_id`` is the chat root the sends were queued on, taken as given, as the page read above
    takes it. The owner rule is the history page's (:func:`chat_owner_refusal`): a scoped caller
    reads its account's chat or an untagged one and is refused another account's
    (``conversation_owner_changed``). The row: ``ok``, ``session_id``, ``root_chat_session_id`` and
    ``entries`` (``chat_turn.queued_send_listing``; ``[]`` when nothing waits).
    """
    from agent_runtime.chat_turn import queued_send_listing
    from agent_runtime.chats.sessions.persona_chat_history.messages import chat_owner_refusal

    # MUTATION: drop this refusal and test_queue_listing_refuses_another_accounts_chat answers a listing.
    if (refusal := chat_owner_refusal(session_id, client_scope)) is not None:
        return refusal
    return {"ok": True, "session_id": session_id, "root_chat_session_id": session_id,
            "entries": queued_send_listing(session_id)}


def persona_chat_tool_io(session_id: str, tool_call_id: str, *, offset: Any = 0) -> dict:
    """``persona chat tool-io`` — one tool call's FULL input and result, joined by ``tool_call_id``.

    A turn element's ``tool_input`` / ``tool_result`` is head-cut under the
    event cap; SessionDB keeps the call's arguments and its tool row whole,
    keyed by the same id the element carries. This is the argv door onto the
    one join that already serves ``runtime.persona.chat.content`` (kinds
    ``tool_input`` / ``tool_result``): each half is one bounded, redacted
    window with its ``next_offset``, or that half's typed refusal.
    """
    from agent_runtime.chats.sessions.persona_chat_history.content import read_chat_content
    from agent_runtime.install_roots import attach_root_observability
    from agent_runtime.chats.sessions.chat_session_scope import resolve_process_chat_scope

    try:
        start = int(offset or 0)
    except (TypeError, ValueError):
        start = -1
    halves = {
        kind: read_chat_content({
            "session_id": session_id,
            "content_ref": {"kind": kind, "id": tool_call_id},
            "offset": start,
        })
        for kind in ("tool_input", "tool_result")
    }
    return attach_root_observability(
        {
            "ok": any(half.get("ok") for half in halves.values()),
            "session_id": session_id,
            "tool_call_id": tool_call_id,
            **halves,
        },
        chat_scope=resolve_process_chat_scope,
    )
