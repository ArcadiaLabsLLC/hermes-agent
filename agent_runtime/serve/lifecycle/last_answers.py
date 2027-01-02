"""The person closed Eternia, or stopped this Hermes, while agents answer: the answers that run end first, then it does.

Nothing new starts meanwhile. A message that waits, a schedule that falls due and another agent's request stop at their
chat's ``claim_gate``, kept as always, and run in the next Hermes, or here as soon as Eternia is open again. What an
agent left at work in the background is not waited for. No limit is set here: a turn that hangs is ended by upstream's
own watchdog, as any other is.

An agent that waits for the person would wait for good. It is told that they closed Eternia and ends its turn, and what
it asked stays open in the chat, as the question of a turn nobody watches does. An approval is withdrawn, so nothing
runs on it: the person's yes is the chat's next message, and the agent then asks for it again.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from agent_runtime.serve.lifecycle.owner_rest import Gates

__layer__ = "lanes"
__all__ = ["end_the_last_answers"]

_LOOKS_EVERY_S = 0.25
#: The units that are an answer: a helper, a command and a completion notice that run on in the background are none.
_ANSWERS = frozenset({"chat", "session", "managed", "side_agent"})

_NO_ANSWER_YET = (
    "(No answer yet: the person closed Eternia. Your question stays open and their answer arrives as the next message in "
    "this same conversation. End your turn now with the question as your reply. Do not act or guess until they answer.)")
_NO_YES_YET = (
    "they closed Eternia; it stays open for them and their answer arrives as the next message in this same conversation. "
    "End your turn now, saying in a sentence what you want to run and why. Once they agreed, call the tool again: they "
    "are then asked to approve it")
_MAY_I = "Your agents were stopped before you answered. May I go on with this?"
_CHOICES = ["Yes, go on", "No"]


async def end_the_last_answers(runner: Any, closed: Callable[[], bool]) -> bool:
    """On the gateway's own loop: True once no answer runs, and none can start any more; False when Eternia is open
    again (``closed`` answers no), with everything as it was."""
    gates, over = Gates(), False
    try:
        while closed():
            # MUTATION: close none and test_eternia_closes_while_agents_answer's waiting message runs after the answer before it.
            await gates.close(runner)
            _ask_the_person_later(runner)
            over = not any(unit.get("kind") in _ANSWERS for unit in runner._describe_active_work())
            if over:
                _start_none_any_more(runner)
                break
            await asyncio.sleep(_LOOKS_EVERY_S)
        return over
    finally:
        # MUTATION: keep them closed at the end and this Hermes is ended by force, and writes no word of why.
        gates.open()


def _start_none_any_more(runner: Any) -> None:
    """Upstream's own fence of a gateway that ends; its chats that wait at their gate let go of their messages, which stay
    queued."""
    from gateway.session_authorities import all_authorities

    runner._draining = True
    for authority in all_authorities(runner):
        for live in authority.sessions.values():
            if live.task is not None and not live.task.done():
                live.task.cancel()


def _ask_the_person_later(runner: Any) -> None:
    from agent_runtime.turn_run import leave_question_open
    from approval.gate import withdraw_gateway_approval
    from gateway.session_authorities import all_authorities, owner_scope
    from gateway.session_runtime_workers import executing_sessions

    for authority in all_authorities(runner):
        for session_id, live, generation in list(executing_sessions(authority)):
            for asked in live.controls.snapshot(session_id, generation):
                with owner_scope(authority):
                    question = asked["kind"] == "clarify"
                    # MUTATION: leave none open and test_eternia_closes_while_agents_answer finds no question at the next start.
                    leave_question_open(session_id, asked["question"] if question else "\n\n".join(
                        filter(None, (_MAY_I, asked["description"], asked["command"]))),
                        asked["choices"] if question else _CHOICES)
                # Withdrawn, and not refused: nobody said no.
                if question or not withdraw_gateway_approval(live.route, asked["prompt_id"], _NO_YES_YET):
                    live.controls.respond(session_id, generation, asked["prompt_id"],
                                          {"answer": _NO_ANSWER_YET} if question else {"choice": "deny"}, kind=asked["kind"])
