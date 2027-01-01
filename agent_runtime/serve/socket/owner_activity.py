"""What the session owner logged about its chats (``chats``' ``owner_events``), told to the listeners a turn of
this process tells: the chat list's notice, the agent's working light, the approvals watchers.

The event-log follower (``list_changes``) hands each event to :meth:`OwnerActivity.hear` and calls
:meth:`OwnerActivity.settle` after each read. A turn's end is logged from inside the turn, a moment before the owner
lets go of the chat, so its notice waits until the owner no longer runs it (or its next turn began): a client that
re-reads on the notice then reads the chat idle.

An owner that dies logs no end. While a chat has a turn the follower heard begin, or found running when it started, the
owner is asked now and then whether it still runs it.
"""

from __future__ import annotations

import time
from typing import Any

from agent_runtime.chats import ChatActivity

__layer__ = "lanes"
__all__ = ["OwnerActivity"]

_ENDED = "persona_chat.turn_ended"
#: How often the owner is asked for its running turns while one runs. A dead owner's turn ends within two of these.
LOOK_SECONDS = 5.0
#: Every other event the owner logs, as the change its listeners know.
_TOLD = {
    "persona_chat.turn_started": ChatActivity.TURN_STARTED,
    "persona_chat.question_asked": ChatActivity.ASKED,
    "persona_chat.question_settled": ChatActivity.ANSWERED,
    "running_work.approval_raised": ChatActivity.APPROVALS_CHANGED,
    "running_work.approval_settled": ChatActivity.APPROVALS_CHANGED,
}


class OwnerActivity:
    """One follower's hearing: the ended turns whose chat the owner had not let go of yet, and the running ones, each
    ``root -> agent``."""

    def __init__(self) -> None:
        self._ending: dict[str, str] = {}
        self._running: dict[str, str] = {}
        self._missing: set[str] = set()  # the running ones the owner did not name when it was last asked
        self._next_look = 0.0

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
            if change is ChatActivity.TURN_STARTED:
                if root in self._ending:
                    self._tell_ended(root)
                self._running[root] = agent
                self._missing.discard(root)
            tell_chat_activity(root, change, agent)
            if change is ChatActivity.TURN_STARTED:
                _ready(agent)
                _light(agent)
            elif change is ChatActivity.APPROVALS_CHANGED:
                CHAT_APPROVAL_SUBSCRIPTIONS.publish(root, {"session_id": root})

    def settle(self) -> None:
        """Tell each ended turn whose chat the owner has let go of, and each running one it no longer runs."""

        from agent_runtime.running_work import owner_turns
        from agent_runtime.store import owner_speaks_again

        if owner_speaks_again():
            _tell_what_was_not_known(owner_turns()[0])
        look = time.monotonic() >= self._next_look and (self._running or not self._next_look)
        if not self._ending and not look:
            return
        turns, answered = owner_turns()
        if look:
            self._next_look = time.monotonic() + LOOK_SECONDS
        if not answered:
            return
        held = {name for turn in turns for name in (turn.session_id, turn.chat.session_id)}
        for root in self._ending.keys() - held:
            self._tell_ended(root)
        if look:
            gone = self._running.keys() - held
            # Missing twice: a turn is logged as begun a moment before the owner names it.
            # MUTATION: tell none and test_a_turn_whose_owner_died ends for nobody.
            for root in gone & self._missing:
                self._tell_ended(root)
            self._missing = gone - self._missing
            # MUTATION: keep only what was heard and the reply that ran before this follower never ends.
            self._running = {turn.session_id: turn.instance_id for turn in turns if turn.session_id} | self._running

    def seconds_to_next_look(self) -> float | None:
        """None: nothing to look for until the log has another line."""

        from agent_runtime.store import owner_is_not_known

        # Nobody tells when the owner lets go of a chat, a moment after its turn ended.
        return 0.5 if self._ending else LOOK_SECONDS if self._running else 2.0 if owner_is_not_known() else None

    def _tell_ended(self, root: str) -> None:
        from agent_runtime.chats import tell_chat_activity

        running = self._running.pop(root, "")
        agent = self._ending.pop(root, running)
        tell_chat_activity(root, ChatActivity.TURN_ENDED, agent)
        _light(agent)


def _tell_what_was_not_known(turns: Any) -> None:
    """The owner was silent while somebody looked at a list: every agent's light and every running chat, once."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import tell_chat_activity

    # MUTATION: tell nobody and test_a_silent_owners_agents_and_chats_are_not_said_to_be_idle stays at "not known".
    for turn in turns:
        if turn.session_id:
            tell_chat_activity(turn.session_id, ChatActivity.TURN_STARTED, turn.instance_id)
    for agent in PersonaInstanceStore().list_all():
        _light(agent.id)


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
