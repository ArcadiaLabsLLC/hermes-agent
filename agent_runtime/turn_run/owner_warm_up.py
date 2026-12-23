"""A chat owner is ready while its first turn's machinery is still warming up.

Upstream begins that (the agent's modules, the tool list, the Python probe) early in its start and is not ready before
it has ended. An owner need not wait: its chats can be opened and read meanwhile. What upstream's order gave stays: a
turn that comes before the end waits for it, so its first request carries the whole tool list.

It begins where upstream begins it. Put off until the owner is ready it held up the first chat longer than the start
had been shortened.
"""

from __future__ import annotations

import asyncio
import functools
import threading
import time
from collections.abc import Callable

__layer__ = "lanes"
__all__ = ["be_ready_before_warm", "wait_for_the_warm_up"]

#: As long as upstream's own start waits: one that hangs keeps nobody from their chat. Counted from its beginning.
_TURN_WAITS_S = 20.0


class _WarmUp:
    def __init__(self, task: asyncio.Task) -> None:
        self._task, self._over, self._until = task, threading.Event(), time.monotonic() + _TURN_WAITS_S
        task.add_done_callback(lambda _task: self._over.set())  # a failed one too: the turn does the rest itself

    def wait(self, stopped: Callable[[], bool]) -> None:
        while not self._over.wait(0.05) and time.monotonic() < self._until and not stopped():
            pass


def be_ready_before_warm(startup) -> None:
    """*startup* is upstream's start-up mixin. A full gateway waits as before: its messaging platforms' queue does."""
    from gateway.run_sessions_only import runner_sessions_only

    start = getattr(startup, "_start_startup_warmup", None)
    if start is None or hasattr(start, "__wrapped__"):
        return

    @functools.wraps(start)
    def with_nobody_waiting(self) -> None:
        start(self)
        # MUTATION: drop the check and test_only_a_chat_owner_is_ready_before_it_is_warm reddens.
        if runner_sessions_only(self) and (task := self._startup_warmup_task) is not None:
            self.warm_up_beside_the_chats, self._startup_warmup_task = _WarmUp(task), None

    startup._start_startup_warmup = with_nobody_waiting


def wait_for_the_warm_up(runner, stopped: Callable[[], bool]) -> None:
    """On the turn's own thread, before anything of its agent is built. ``stopped``: somebody ended the turn."""
    # MUTATION: leave the wait out and test_a_first_message_sent_at_once_has_every_tool reddens.
    if (warm_up := getattr(runner, "warm_up_beside_the_chats", None)) is not None:
        warm_up.wait(stopped)
