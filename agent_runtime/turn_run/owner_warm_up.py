"""A chat owner takes chats first and warms its first turn's machinery beside them.

Upstream warms it (the agent's modules, the tool list, the Python probe) before its gateway is ready, about 1.6 s in
which nobody can open a chat. An owner is ready first. What upstream's order gave stays: a turn that comes meanwhile
waits for the warm-up's end, so its first request carries the whole tool list.
"""

from __future__ import annotations

import asyncio
import contextvars
import functools
import threading
import time
from collections.abc import Callable

__layer__ = "lanes"
__all__ = ["wait_for_the_warm_up", "warm_up_once_ready"]

#: As long as upstream's own start waits: one that hangs keeps nobody from their chat. Counted from its beginning.
_TURN_WAITS_S = 20.0


class _WarmUp:
    """One owner's warm-up, not begun yet. Begun on its loop, in the start's own context: a turn's is one agent's."""

    def __init__(self, runner, start: Callable[[], None]) -> None:
        self._runner, self._start = runner, start
        self._loop, self._context = asyncio.get_running_loop(), contextvars.copy_context()
        self._lock, self._asked, self._since, self._over = threading.Lock(), False, 0.0, threading.Event()

    def begin(self) -> None:
        with self._lock:
            if self._asked:
                return
            self._asked, self._since = True, time.monotonic()
        self._loop.call_soon_threadsafe(self._begin, context=self._context)

    def _begin(self) -> None:
        try:
            self._start()
            task = getattr(self._runner, "_startup_warmup_task", None)
        except BaseException:
            self._over.set()
            raise
        if task is None:  # switched off by the person
            self._over.set()
        else:
            task.add_done_callback(lambda _task: self._over.set())  # a failed one too: the turn does the rest itself

    def wait(self, stopped: Callable[[], bool]) -> None:
        self.begin()  # a turn taken up again from before the restart comes before the owner is ready
        while not self._over.wait(0.05) and time.monotonic() < self._since + _TURN_WAITS_S and not stopped():
            pass


def warm_up_once_ready(startup, runtime) -> None:
    """*startup* is upstream's start-up mixin, *runtime* its ``gateway.run_runtime``. A full gateway warms as before: a
    messaging platform's queue waits for it there."""
    from gateway.run_sessions_only import runner_sessions_only

    start, ready = getattr(startup, "_start_startup_warmup", None), runtime.publish_gateway_runtime_ready
    if start is None or hasattr(start, "__wrapped__"):
        return

    @functools.wraps(start)
    def later(self) -> None:
        # MUTATION: drop the check and test_a_full_gateway_warms_up_before_it_is_ready reddens.
        if not runner_sessions_only(self):
            return start(self)
        self.warm_up_beside_the_chats = _WarmUp(self, functools.partial(start, self))

    @functools.wraps(ready)
    def then_warm_up(runner) -> None:
        ready(runner)
        if (warm_up := getattr(runner, "warm_up_beside_the_chats", None)) is not None:
            warm_up.begin()

    startup._start_startup_warmup, runtime.publish_gateway_runtime_ready = later, then_warm_up


def wait_for_the_warm_up(runner, stopped: Callable[[], bool]) -> None:
    """On the turn's own thread, before anything of its agent is built. ``stopped``: somebody ended the turn."""
    # MUTATION: leave the wait out and test_a_first_message_sent_at_once_has_every_tool reddens.
    if (warm_up := getattr(runner, "warm_up_beside_the_chats", None)) is not None:
        warm_up.wait(stopped)
