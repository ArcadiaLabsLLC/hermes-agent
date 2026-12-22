"""The turn-end hook of a chat shared into workspaces: export the turn into every home it is shared
into, then fold each home's store from its remote.

It sits above both the export (``workspace_chat_export``) and the fold (``workspace_chat_fold``),
which builds on the export's homes, so neither of them reaches back into the other.
"""

from __future__ import annotations

import threading
from typing import Any

from agent_runtime.shared_chats.workspace_chat_export import export_session, shared_homes_of
from agent_runtime.shared_chats.workspace_chat_fold import fold_from_remote

__layer__ = "stores"


def export_after_turn(session_db: Any, session_id: str | None, *, persona_instance_id: str | None = None,
                      background: bool = True, workspace_id: str | None = None) -> threading.Thread | None:
    """The turn-end hook: export ``session_id`` into every home it is shared into, off the turn thread.

    It also stamps the turn on the workspace card's "last active" (``work_store.activity.record_chat_turn``):
    ``workspace_id`` — the workspace the turn's persona instance is placed in — and every home."""

    homes = shared_homes_of(session_id) if session_id else []
    from agent_runtime.work import record_chat_turn

    record_chat_turn([workspace_id, *(home.id for home in homes)])
    if not homes:
        return None

    def run() -> None:
        from agent_runtime.observability import receipts

        for home in homes:
            try:
                export_session(home, str(session_id), session_db, persona_instance_id=persona_instance_id)
                fold_from_remote(home)  # the store carries this machine's turns and every peer's pushed ones
            except Exception as exc:  # a failed export retries from its cursor on the next turn end
                receipts.emit("workspace_chat.export_failed", **home.tag(), session_id=session_id,
                              error=type(exc).__name__, reason=getattr(exc, "reason", None))

    if not background:
        run()
        return None
    thread = threading.Thread(target=run, name="project-chat-export", daemon=True)
    thread.start()
    return thread


def export_after_owner_turn(session_id: str, persona_instance_id: str) -> None:
    """:func:`export_after_turn` for the turn that just ended in this thread on the session owner."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.vocabulary import NotFound, current_persona_turn_agent

    try:
        workspace_id = PersonaInstanceStore().get(persona_instance_id).workspace_id if persona_instance_id else None
    except NotFound:
        workspace_id = None
    export_after_turn(current_persona_turn_agent()._session_db, session_id,
                      persona_instance_id=persona_instance_id or None, workspace_id=workspace_id)
