"""Return a child agent's distilled summary to the chat it was spawned from (the R3 continuity primitive).

The summary lands as one assistant message on the parent chat, the child records where it returned, and the
parent hears ``steer.returned`` (and ``child.returned`` when supervision's child events are on).
"""

from __future__ import annotations

from persistence.conversation.messages import NewMessage

import hashlib
from typing import Any

from hermes_time import now

from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.subagents.child_events import SUMMARY_LIMIT, bounded_refs, emit_child_returned
from agent_runtime.chats import mirrored_persona_chat_append
from agent_runtime.store import EventLog, load_root_runtime_config
from agent_runtime.vocabulary import Event, safe_assignment_text

__layer__ = "lanes"

__all__ = ["return_summary_to_parent_session"]


def return_summary_to_parent_session(
    persona_instance_id: str,
    *,
    parent_session_id: str,
    summary: str,
    proof_ids: list[str] | None = None,
    artifact_refs: list[str] | None = None,
    event_log: EventLog | None = None,
    child_events_enabled: bool | None = None,
) -> dict[str, Any]:
    """Post a bounded child summary into the parent's chat session.

    This is the R3 continuity primitive: return a distilled summary + refs, not
    the child transcript. The SessionDB row is an assistant message because it is
    information produced by the runtime/child for the parent to consume.
    """

    safe_instance = safe_assignment_text(persona_instance_id, limit=160)
    safe_session = safe_assignment_text(parent_session_id, limit=200)
    safe_summary = safe_assignment_text(summary, limit=SUMMARY_LIMIT)
    if not safe_instance:
        raise ValueError("persona_instance_id is required")
    if not safe_session:
        raise ValueError("parent_session_id is required")
    if not safe_summary:
        raise ValueError("summary is required")

    proofs = bounded_refs(proof_ids or [])
    artifacts = bounded_refs(artifact_refs or [])
    message = _format_parent_message(safe_instance, safe_summary, proof_ids=proofs, artifact_refs=artifacts)
    client_message_id = _client_message_id(safe_instance, safe_session, safe_summary)

    with _session_db(safe_session) as session_db:
        from persistence.conversation.sessions import NewSession

        from agent_runtime.upstream_doors import session_store

        session_store(session_db).sessions.create(
            NewSession(session_id=safe_session, source="agent_runtime_persona_chat")
        )
        # Wrapped in the live-log seam like every other explicit persona-chat
        # append: "the child finished, here is the distilled result" is exactly the
        # row a head agent grepping the parent thread's log is looking for, and this
        # lane writing straight to SessionDB is how it went missing from the mirror
        # in the first place.
        with mirrored_persona_chat_append(
            session_db=session_db,
            session_id=safe_session,
            role="assistant",
            text=message,
            client_message_id=client_message_id,
        ):
            message_id = session_db.messages.append(
                safe_session, NewMessage(role="assistant", content=message, platform_message_id=client_message_id)
            )

    store = PersonaInstanceStore(event_log=event_log)
    instance = store.get(safe_instance)
    instance.returned_to = safe_session
    store.update(instance)

    log = event_log or EventLog()
    log.append(
        Event(
            ts=now(),
            type="steer.returned",
            task_id=None,
            run_id=None,
            persona_id=instance.persona_id,
            session_id=safe_session,
            payload={
                "action_id": f"steer:{safe_instance}:{safe_session}:return",
                "verb": "return",
                "source_node_id": safe_instance,
                "target_node_id": safe_session,
                "result": "summary_returned",
                "persona_instance_id": safe_instance,
                "proof_ids": proofs,
                "artifact_refs": artifacts,
            },
        )
    )
    if child_events_enabled is None:
        try:
            supervision = getattr(load_root_runtime_config(), "supervision", None)
            child_events_enabled = bool(getattr(supervision, "child_events_enabled", False))
        except Exception:
            child_events_enabled = False
    if child_events_enabled:
        emit_child_returned(
            child=instance,
            summary=safe_summary,
            proof_ids=proofs,
            artifact_refs=artifacts,
            event_log=log,
        )

    return {
        "ok": True,
        "capability_id": "persona.instance.return_summary",
        "persona_instance_id": safe_instance,
        "parent_session_id": safe_session,
        "returned_to": safe_session,
        "message_id": message_id,
        "summary_chars": len(safe_summary),
        "proof_ids": proofs,
        "artifact_refs": artifacts,
        "bounded": True,
    }


def _session_db(session_id: str | None = None):
    """The OPERATOR-visible chat database — never the ambient ``HERMES_HOME`` one.

    A child returning a distilled summary to its parent runs precisely under a
    persona profile-home override, so a bare ``SessionDB()`` wrote the summary
    into the CHILD's profile database (where the projection never reads it) and
    minted a phantom parent-session row there. A phantom row is worse than a
    missing one: a misrouted presence probe reading that database answers
    "present" for a session the operator cannot see. (Defect D2 in
    ``docs/agent-runtime-harness/archive/2026-08-22-pre-consolidation/chat-session-presence-authority.md``.)
    """

    from agent_runtime.chats import (
        SessionDbAccess,
        open_chat_session_db,
    )
    from agent_runtime.chats import resolve_conversation_chat_scope

    # The PARENT conversation's head: the summary lands where that chat lives.
    scope = resolve_conversation_chat_scope(session_id=session_id)
    db = open_chat_session_db(scope, access=SessionDbAccess.WRITE)
    if db is None:
        raise RuntimeError("chat session database unavailable")
    return db


def _format_parent_message(child_id: str, summary: str, *, proof_ids: list[str], artifact_refs: list[str]) -> str:
    lines = [
        f"Continuity return from {child_id}:",
        summary,
    ]
    if proof_ids:
        lines.append("Proof refs: " + ", ".join(proof_ids))
    if artifact_refs:
        lines.append("Artifact refs: " + ", ".join(artifact_refs))
    return "\n".join(lines)


def _client_message_id(child_id: str, session_id: str, summary: str) -> str:
    digest = hashlib.sha256(f"{child_id}\0{session_id}\0{summary}".encode()).hexdigest()[:16]
    return f"continuity_return_{digest}"
