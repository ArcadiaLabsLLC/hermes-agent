"""What a person's answer to an approval covers beyond the one call, in every turn Eternia runs.

* "Always" is neither offered nor taken: upstream writes it to the profile's ``command_allowlist``, where it would hold
  in every chat of the profile, for every account on it and in turns no person sent.
* "In this chat" (upstream's ``session``) is offered in a person's own chat only, and holds there until the chat's mode
  is set again. In a room, for another agent's request and in a turn no person sent it is not offered and nothing given
  in that chat counts.
* An answer that was not offered is refused: the call does not run.
* The list a person keeps in their own config holds as upstream has it, but not for another agent's request: it was
  written for the agent's own work.

Hung on upstream's gate by the eternia-harness plugin's registration, where the request is made, so a button, a paired
device, a typed ``/approve always`` and a plugin's transport all meet the same rule. A turn without Eternia's approval
policy (a plain hermes) is upstream's.
"""

from __future__ import annotations

import functools
from collections.abc import Callable

__layer__ = "policy"
__all__ = ["keep_answers_to_what_they_were_given_for"]

_NOT_OFFERED = "an answer that was not offered"


def _narrowed(asked: dict) -> dict:
    from agent_runtime.chat_turn.engine.turn_attendance import in_a_persons_own_chat

    # MUTATION: offer what upstream does and test_always_is_neither_offered_nor_taken reddens.
    return {**asked, "allow_permanent": False,
            "allow_session": asked.get("allow_session", True) is not False and in_a_persons_own_chat()}


def _asks(ours, wait):
    @functools.wraps(wait)
    def ask(session_key, notify_cb, approval_data, **how):
        if not ours():
            return wait(session_key, notify_cb, approval_data, **how)
        asked = _narrowed(approval_data)
        decision = wait(session_key, notify_cb, asked, **how)
        offered = {"once", "deny"} | ({"session"} if asked["allow_session"] and not asked.get("smart_denied") else set())
        if decision.get("resolved") and decision.get("choice") is not None and decision["choice"] not in offered:
            return {**decision, "choice": _NOT_OFFERED}  # every caller refuses a word it does not know
        return decision

    return ask


def _presents(ours, present):
    @functools.wraps(present)
    def through_a_transport(**asked):
        return present(**(_narrowed(asked) if ours() else asked))

    return through_a_transport


def _persists(ours, persist):
    @functools.wraps(persist)
    def keep(session_key, choice, keys):
        if choice != "always" or not ours():
            persist(session_key, choice, keys)

    return keep


def _allowed(allowed):
    @functools.wraps(allowed)
    def allowed_for_good():
        from agent_runtime.chat_turn.engine.turn_attendance import another_agents_request

        # MUTATION: answer allowed() and test_what_a_person_allowed_an_agent_for_good's list cases run unasked.
        return allowed() if another_agents_request() is None else set()

    return allowed_for_good


def _keyed(ours, mode_since, grant_key):
    @functools.wraps(grant_key)
    def key_in_this_chat(session_key):
        from agent_runtime.chat_turn.engine.turn_attendance import in_a_persons_own_chat

        key = grant_key(session_key)
        if not ours():
            return key
        # MUTATION: answer key and the session cases of a chat set back to "ask me" and of another's request run unasked.
        return session_key, f"{key}|{mode_since()}" if in_a_persons_own_chat() else "nothing given holds here"

    return key_in_this_chat


def keep_answers_to_what_they_were_given_for(*, ours: Callable[[], bool], mode_since: Callable[[], str]) -> None:
    """Once a process. ``ours``: whether the running turn is under Eternia's approval policy; ``mode_since``: the choice
    of mode it runs under (``chat_tools.approval_surface_policy``)."""

    from agent_runtime.upstream_doors import wrap_approval_answers

    wrap_approval_answers(
        _await_gateway_decision=functools.partial(_asks, ours),
        _present_with_selected_transport=functools.partial(_presents, ours),
        _persist_choice=functools.partial(_persists, ours),
        _permanent_set=_allowed,
        _session_grant_key=functools.partial(_keyed, ours, mode_since))
