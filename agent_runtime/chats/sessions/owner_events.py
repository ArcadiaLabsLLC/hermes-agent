"""What happens to a chat inside the session owner, told in the runtime's event log for the serve to hear.

The owner runs a chat's turn and holds its open prompts; the serve that lists chats, lights an agent and answers
webhooks is another process. The ``eternia-harness`` plugin's hooks call these in the owner, and each appends the
event the turn's engine in the serve appends for its own turns (``persona_chat.turn_*``, ``running_work.approval_*``),
marked :data:`FROM_OWNER` so the serve tells its listeners (``serve.socket.owner_activity``): events name chats and
prompts, never their text. A lost append is logged; it never touches the turn.
"""

from __future__ import annotations

import logging
from typing import Any

__layer__ = "lanes"
__all__ = ["FROM_OWNER", "owner_prompt_opened", "owner_prompt_settled", "owner_turn_ended", "owner_turn_started"]

logger = logging.getLogger(__name__)

#: The payload mark of an event the owner wrote. No contract declares it, so no webhook carries it.
FROM_OWNER = "session_owner"


def owner_turn_started(*, session_id: str = "", turn_id: str = "", **_hook: Any) -> None:
    """``pre_llm_call``: a turn of a chat began. A turn of the serve's own engine, a helper's and a side call's are
    not the owner's."""

    if _is_the_owners_turn(session_id):
        _tell("persona_chat.turn_started", session_id, turn_id, client_message_id=str(turn_id))


def owner_turn_ended(*, session_id: str = "", turn_id: str = "", completed: bool = False, interrupted: bool = False,
                     failure_class: str | None = None, **_hook: Any) -> tuple[str, str] | None:
    """``on_session_end``: the turn left, by whatever exit; ``state`` is the turn records' own ended word. Its chat
    and agent, None for a turn that is not the owner's."""

    if not _is_the_owners_turn(session_id):
        return None
    state = "projected" if completed and not interrupted else "provider_refused" if failure_class else "interrupted"
    return _tell("persona_chat.turn_ended", session_id, turn_id, client_message_id=str(turn_id), state=state)


def owner_prompt_opened(*, session_id: str = "", kind: str = "", prompt_id: str = "", **_hook: Any) -> None:
    """``on_session_prompt``: a chat's approval or question waits for a person."""

    if kind == "approval":
        _tell("running_work.approval_raised", session_id, None, approval_id=prompt_id)
    elif kind == "clarify":
        _tell("persona_chat.question_asked", session_id, None, question_id=prompt_id)


def owner_prompt_settled(*, session_id: str = "", kind: str = "", prompt_id: str = "", reason: str = "",
                         **_hook: Any) -> None:
    """``on_session_prompt_settled``: it was answered, timed out or withdrawn."""

    if kind == "approval":
        _tell("running_work.approval_settled", session_id, None, approval_id=prompt_id, reason=str(reason) or None)
    elif kind == "clarify":
        _tell("persona_chat.question_settled", session_id, None, question_id=prompt_id)


def _is_the_owners_turn(session_id: str) -> bool:
    from gateway.session_ingress import executing_admission

    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    return bool(executing_admission.get() and agent is not None and agent.session_id == session_id)


def _tell(event_type: str, session_id: str, turn_id: str | None, **facts: Any) -> tuple[str, str]:
    """Append the event under the root chat and agent the chat's own row names; those two."""

    root, agent, persona = session_id, "", None
    try:
        from hermes_constants import get_hermes_home
        from hermes_time import now
        from persistence_assembly import open_persistence_reader

        from agent_runtime.chats.sessions.chat_record import row_metadata, chat_in
        from agent_runtime.store import EventLog
        from agent_runtime.vocabulary import Event

        with open_persistence_reader(get_hermes_home()) as db:
            chat = chat_in(db, session_id)
        if chat is not None:
            root, agent, persona = chat.root["id"], chat.instance_id or "", row_metadata(chat.root).get("persona_id")
        payload = {"persona_instance_id": agent, "root_chat_session_id": root, **facts, FROM_OWNER: True}
        if turn_id is not None:
            payload.update(turn_id=str(turn_id), active_session_id=session_id)
        EventLog().append(Event(type=event_type, task_id=None, run_id=None, persona_id=persona,
                                ts=now(), payload=payload, session_id=root, turn_id=turn_id))
    except Exception:
        logger.warning("the session owner's %s of chat %s was not told", event_type, session_id, exc_info=True)
    return root, agent
