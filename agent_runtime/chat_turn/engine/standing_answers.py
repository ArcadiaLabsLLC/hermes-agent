"""What a person's answer to an approval covers beyond the one call, in every turn Eternia runs.

* "In this chat" (upstream's ``session``) is offered in a person's own chat and holds there until the chat's mode is
  set again. In a room, for another agent's request and in a turn no person sent it is not offered, and none given in
  that chat counts. A chat's ``/yolo`` is the same for another agent's request, which follows the asking chat's mode.
* "Always" is not offered. Nothing in the profile's ``command_allowlist`` counts: no entry says where it was given.
* An answer wider than what was offered counts for the one call.

Hung on upstream's gate by the eternia-harness plugin's registration, so a card, a paired device, a typed ``/approve``
and a plugin's transport meet one rule. A turn without Eternia's approval policy (a plain hermes) is upstream's.
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable

__layer__ = "policy"
__all__ = ["keep_answers_where_they_were_given"]

logger = logging.getLogger(__name__)
_said: set[str] = set()


def _say_what_is_not_read(entries: int) -> None:
    """In the log, once per profile and process, never what the entries say."""
    from hermes_constants import get_hermes_home

    home = str(get_hermes_home())
    if entries and home not in _said:
        _said.add(home)
        logger.warning("%d saved command_allowlist entries of %s do not count in Eternia's chats: they name no chat",
                       entries, home)


def keep_answers_where_they_were_given(*, ours: Callable[[], bool], mode_since: Callable[[], str]) -> None:
    """Once a process. ``ours``: whether the running turn is under Eternia's approval policy; ``mode_since``: the choice
    of mode it runs under (``chat_tools.approval_surface_policy``)."""

    from agent_runtime.chat_turn.engine.turn_attendance import answers_another_agent, in_a_persons_own_chat
    from agent_runtime.upstream_doors import wrap_approval_answers
    from agent_runtime.vocabulary import when_whole

    def narrowed(asked: dict) -> dict:
        if not ours():
            return asked
        return {**asked, "allow_permanent": False,
                "allow_session": asked.get("allow_session", True) is not False and in_a_persons_own_chat()}

    def asks(wait):
        return functools.wraps(wait)(
            lambda session_key, notify_cb, asked, **how: wait(session_key, notify_cb, narrowed(asked), **how))

    def presents(present):
        return functools.wraps(present)(lambda **asked: present(**narrowed(asked)))

    def keeps(persist):
        @functools.wraps(persist)
        def keep(session_key, choice, keys):
            if not ours() or (choice == "session" and in_a_persons_own_chat()):
                persist(session_key, choice, keys)

        return keep

    def lists(permanent):
        @functools.wraps(permanent)
        def read():
            listed = permanent()
            if not ours():
                return listed
            _say_what_is_not_read(len(listed))
            return set()

        return read

    def keyed(grant_key):
        @functools.wraps(grant_key)
        def key(session_key):
            own = grant_key(session_key)
            if not ours():
                return own
            return session_key, f"{own}|{mode_since()}" if in_a_persons_own_chat() else "none"

        return key

    def yolo(enabled):
        return functools.wraps(enabled)(
            lambda session_key: enabled(session_key) and not (ours() and answers_another_agent()))

    wrap_approval_answers(functools.partial(when_whole, wait=True), _await_gateway_decision=asks, _present_with_selected_transport=presents,
                          _persist_choice=keeps, _permanent_set=lists, _session_grant_key=keyed,
                          is_session_yolo_enabled=yolo)
