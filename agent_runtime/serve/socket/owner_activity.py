"""What a chat's turn logged of it (``chats``' ``owner_events``), told to this service's listeners: the chat list's notice,
the agent's working light, the approvals watchers.

The event-log follower (``list_changes``) hands each event to :func:`hear_turns`. A turn's end is logged once its chat is
let go, so a client that re-reads on the notice reads the chat idle.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chats import ChatActivity

__layer__ = "lanes"
__all__ = ["hear_turns"]

#: What a running turn logs of its chat, as the change its listeners know.
_TOLD = {
    "persona_chat.turn_ended": ChatActivity.TURN_ENDED,
    "persona_chat.turn_started": ChatActivity.TURN_STARTED,
    "persona_chat.question_asked": ChatActivity.ASKED,
    "persona_chat.question_settled": ChatActivity.ANSWERED,
    "running_work.approval_raised": ChatActivity.APPROVALS_CHANGED,
    "running_work.approval_settled": ChatActivity.APPROVALS_CHANGED,
}


def hear_turns(event: Any) -> None:
    from agent_runtime.chats import FROM_OWNER, tell_chat_activity
    from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS

    payload = event.payload if event is not None and isinstance(event.payload, dict) else {}
    if payload.get(FROM_OWNER) is not True or (change := _TOLD.get(event.type)) is None:
        return
    root, agent = str(payload["root_chat_session_id"]), str(payload.get("persona_instance_id") or "")
    tell_chat_activity(root, change, agent)
    if change is ChatActivity.TURN_STARTED:
        _ready(agent)
    if change in (ChatActivity.TURN_STARTED, ChatActivity.TURN_ENDED):
        _light(agent)
    elif change is ChatActivity.APPROVALS_CHANGED:
        CHAT_APPROVAL_SUBSCRIPTIONS.publish(root, {"session_id": root})


def _ready(agent: str) -> None:
    """An agent's first message readies it: the agent list checks it from now on (owner 2026-11-22)."""

    from agent_runtime.agents import mark_readied, persona_id_from_instance_id

    if agent:
        # MUTATION: leave it out and test_the_serve_hears_an_owners_turn_and_its_approval's agent is never checked.
        mark_readied(persona_id_from_instance_id(agent))


def _light(agent: str) -> None:
    from agent_runtime.agents import instance_may_have_changed

    if agent:
        instance_may_have_changed(agent)
