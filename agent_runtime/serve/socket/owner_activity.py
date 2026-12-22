"""What the session owner logged about its chats (``chats``' ``owner_events``), told to the listeners a turn of
this process tells: the chat list's notice, the agent's working light, the approvals watchers.

The event-log follower (``list_changes``) hands each event to :meth:`OwnerActivity.hear` and calls
:meth:`OwnerActivity.settle` after each read. A turn's end is logged from inside the turn, a moment before the owner
lets go of the chat, so its notice waits until the owner no longer runs it (or its next turn began): a client that
re-reads on the notice then reads the chat idle.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chats import ChatActivity

__layer__ = "lanes"
__all__ = ["OwnerActivity"]

_ENDED = "persona_chat.turn_ended"
#: Every other event the owner logs, as the change its listeners know.
_TOLD = {
    "persona_chat.turn_started": ChatActivity.TURN_STARTED,
    "persona_chat.question_asked": ChatActivity.ASKED,
    "persona_chat.question_settled": ChatActivity.ANSWERED,
    "running_work.approval_raised": ChatActivity.APPROVALS_CHANGED,
    "running_work.approval_settled": ChatActivity.APPROVALS_CHANGED,
}


class OwnerActivity:
    """One follower's hearing: the ended turns whose chat the owner had not let go of yet, ``root -> agent``."""

    def __init__(self) -> None:
        self._ending: dict[str, str] = {}

    def hear(self, event: Any) -> None:
        from agent_runtime.chats import FROM_OWNER, tell_chat_activity
        from agent_runtime.running_work import CHAT_APPROVAL_SUBSCRIPTIONS

        payload = event.payload if event is not None and isinstance(event.payload, dict) else {}
        if payload.get(FROM_OWNER) is not True:  # a turn of this process told its listeners itself
            return
        root, agent = str(payload["root_chat_session_id"]), str(payload.get("persona_instance_id") or "")
        if event.type == _ENDED:
            self._ending[root] = agent
        elif (change := _TOLD.get(event.type)) is not None:
            if change is ChatActivity.TURN_STARTED and root in self._ending:
                self._tell_ended(root)
            tell_chat_activity(root, change, agent)
            if change is ChatActivity.TURN_STARTED:
                _ready(agent)
                _light(agent)
            elif change is ChatActivity.APPROVALS_CHANGED:
                CHAT_APPROVAL_SUBSCRIPTIONS.publish(root, {"session_id": root})

    def settle(self) -> None:
        """Tell each ended turn whose chat the owner has let go of."""

        if not self._ending:
            return
        from agent_runtime.store import owner_work

        work = owner_work()
        if work.answered:
            for root in self._ending.keys() - {chat.session_id for chat in work.chats}:
                self._tell_ended(root)

    def _tell_ended(self, root: str) -> None:
        from agent_runtime.chats import tell_chat_activity

        agent = self._ending.pop(root)
        tell_chat_activity(root, ChatActivity.TURN_ENDED, agent)
        _light(agent)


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
