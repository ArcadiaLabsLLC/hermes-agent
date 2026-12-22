"""The old engine's auto-title of a persona chat."""

from __future__ import annotations

__layer__ = "stores"
__all__ = ["_maybe_auto_title_persona_chat"]


def _maybe_auto_title_persona_chat(*, session_db, session_id: str, user_message: str, assistant_response: str) -> None:
    """Title a persona chat by upstream's own stateless rule, ``maybe_auto_title``, and wait for it.

    Upstream decides from the chat's saved record: an untitled chat always gets another try, a
    provisional (``derived``) title gets turns 2-3, and a model or user title is final, so a failing
    title model costs at most three calls per chat. The record is the chat's transcript, read here;
    nothing is kept in this process. Runs in the turn's deferred tail, off the chat-root lease, so
    it waits for the upgrade thread and the caller can compare the title before and after.
    """
    if session_db is None or not session_id or not assistant_response:
        return
    try:
        from agent.title_generator import maybe_auto_title, start_title_upgrade
        from agent_runtime.upstream_doors import session_store, transcript_rows

        upgrade = maybe_auto_title(
            session_db, session_id, user_message, conversation_history=transcript_rows(session_db, session_id),
            persistence=session_store(session_db),
        )
        if upgrade is not None:
            start_title_upgrade(upgrade)
            upgrade.join()
    except Exception:
        return
