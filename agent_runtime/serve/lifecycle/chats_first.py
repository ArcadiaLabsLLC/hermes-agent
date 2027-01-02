"""An owner's chats can be written in first; the engine and the other agents' tool servers are got ready right then.

Python computes one thing at a time. Upstream begins to warm the engine, and we to look for every agent's tool servers,
while the line to the chats is still being made, so that line waited its turn among them: a second and a third of each
start, in which nobody could send. They begin now when the first chat is made, or :data:`A_CHAT_WITHIN_S` after the line
is there when nobody makes one. A message sent in that very moment finds the engine under way, as it did before, and its
model is asked no later than it was.
"""

from __future__ import annotations

import asyncio
import functools
import threading
from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import register_process_state, when_whole

__layer__ = "lanes"
__all__ = ["CHATS", "open_the_chats_before_the_engine"]

#: A start whose line never comes gets ready all the same.
WAITS_S = 20.0
#: Eternia makes its chat a third of a second after the line is there.
A_CHAT_WITHIN_S = 2.0


class _ChatsOpen:
    """Whether a chat can be written in, and who is told when it can."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._lock, self._open, self._told = threading.Lock(), False, []
        self._late: threading.Timer | None = None

    def when_open(self, go: Callable[[], object]) -> None:
        """*go* is called once: now, when it is, or after :data:`WAITS_S`; on any thread, and it may not take long."""
        with self._lock:
            if not self._open:
                self._told.append(go)
                if self._late is None:
                    self._at_the_latest(WAITS_S)
                return
        go()

    def _at_the_latest(self, seconds: float) -> None:
        if self._late is not None:
            self._late.cancel()
        self._late = threading.Timer(seconds, self.opened)
        self._late.daemon, self._late.name = True, "owner-chats-open-late"
        self._late.start()

    def line_is_there(self) -> None:
        """A person's first chat is made next."""
        with self._lock:
            if not self._open:
                self._at_the_latest(A_CHAT_WITHIN_S)

    def opened(self) -> None:
        with self._lock:
            self._open, told, self._told = True, self._told, []
            if self._late is not None:
                self._late.cancel()
        for go in told:
            go()


CHATS = _ChatsOpen()
register_process_state(__name__, CHATS.reset, holds=("CHATS",))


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
        CHATS.line_is_there()
        return answer

    @functools.wraps(warm)
    async def once_the_chats_are_open(self: Any) -> None:
        # MUTATION: drop the check and test_a_full_gateway_warms_its_engine_at_once waits.
        if runner_sessions_only(self):
            loop, opened = asyncio.get_running_loop(), asyncio.Event()

            def tell() -> None:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(opened.set)

            CHATS.when_open(tell)
            await opened.wait()
        await warm(self)

    def a_chat_is_there(account: Any) -> None:
        reached = account.first_reached

        def and_begin(name: str) -> int:
            at = reached(name)
            CHATS.opened()
            return at

        account.first_reached = and_begin

    once_the_chats_are_open.after_the_chats = True
    when_whole("agent_runtime.chat_binding.acting_account", "first-chat", a_chat_is_there)
    runtime.publish_gateway_runtime_ready, gateway._warm_turn_prerequisites = and_say_so, once_the_chats_are_open
