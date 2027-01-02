"""An owner's chats can be written in first; the engine, the other agents' tool servers and what a page only shows come
right then.

Python computes one thing at a time. Upstream begins to warm the engine, and we to look for every agent's tool servers,
while the line to the chats is still being made, so that line waited its turn among them: a second and a third of each
start, in which nobody could send. They begin now when the first chat is made, or :data:`A_CHAT_WITHIN_S` after the line
is there when nobody makes one. A message sent in that very moment finds the engine under way, as it did before; all the
rest waits until its model is asked (``vocabulary.stand_back``, which also knows how long a start goes on).
"""

from __future__ import annotations

import asyncio
import functools
from typing import Any

from agent_runtime.vocabulary import start_ends_in, start_left, when_whole

__layer__ = "lanes"
__all__ = ["open_the_chats_before_the_engine"]

#: Eternia makes its chat a third of a second after the line is there.
A_CHAT_WITHIN_S = 2.0


def open_the_chats_before_the_engine(runtime: Any, gateway: Any) -> None:
    """*runtime* is ``gateway.run_runtime``, *gateway* upstream's start. A full gateway warms up as before: its bots'
    messages wait for the engine anyway."""
    from gateway.run_sessions_only import runner_sessions_only

    publish, warm = runtime.publish_gateway_runtime_ready, gateway._warm_turn_prerequisites
    if getattr(warm, "after_the_chats", False):  # Insights times both: ``__wrapped__`` would not say whose it is
        return

    @functools.wraps(publish)
    def and_say_so(runner: Any) -> Any:
        answer = publish(runner)
        start_ends_in(A_CHAT_WITHIN_S)
        return answer

    @functools.wraps(warm)
    async def once_the_chats_are_open(self: Any) -> None:
        # MUTATION: drop the check and test_a_full_gateway_warms_its_engine_at_once waits.
        while runner_sessions_only(self) and (left := start_left()) > 0:
            await asyncio.sleep(min(left, 0.02))
        await warm(self)

    def a_chat_is_there(account: Any) -> None:
        reached = account.first_reached

        def and_begin(name: str) -> int:
            at = reached(name)
            start_ends_in(0)
            return at

        account.first_reached = and_begin

    once_the_chats_are_open.after_the_chats = True
    when_whole("agent_runtime.chat_binding.acting_account", "first-chat", a_chat_is_there)
    runtime.publish_gateway_runtime_ready, gateway._warm_turn_prerequisites = and_say_so, once_the_chats_are_open
