"""What ticked in the chat owner sleeps until it is told. Nothing here decides anything: each of upstream's loops runs as it is,
and only its wait is another.

- **The listener** is ``owner_listener``'s.
- **Housekeeping and the look at the providers' caches** slept in steps of a second, to see that the owner stops. A stop
  cancels both.
- **The terminal's tidying**, which lives on once any agent used a terminal, slept in such steps too: its stop rings.

The looks for a stop's and a pause's file, and for a restart that is due, tick as upstream made them: 300 wake-ups a minute
are not worth another way for an owner to hear that it must end.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import threading
from collections.abc import Callable
from typing import Any

from agent_runtime.install_roots import runs_here
from agent_runtime.vocabulary import when_whole

__layer__ = "lanes"
__all__ = ["sleep_until_told"]

logger = logging.getLogger(__name__)


def sleep_until_told() -> None:
    """Put on with the rest of Eternia's part (``owner_start``)."""
    if runs_here("hermes_cli.web_server_lifecycle"):  # a phone listens on no port and ships no uvicorn
        from agent_runtime.serve.lifecycle.owner_listener import builds_one_that_sleeps

        when_whole("hermes_cli.web_server_lifecycle", "listener-sleeps",
                   lambda lifecycle: _wrap_once(lifecycle, "build_listener_server", builds_one_that_sleeps))
    when_whole("gateway.run_watchers", "one-sleep", _sleep_once)
    when_whole("tools.terminal_tool", "tidying-sleeps", _tidy_terminals_each_minute)


def _wrap_once(module: Any, name: str, make: Callable[[Callable], Callable]) -> None:
    """*module*'s *name*, made over by *make*; once, however often it is asked."""
    real = getattr(module, name, None)
    if real is None:
        logger.warning("%s.%s is gone upstream: its loop ticks as before", module.__name__, name)
    elif not hasattr(real, "__wrapped__"):
        setattr(module, name, functools.wraps(real)(make(real)))


# Steps of a second.


def _sleep_once(watchers: Any) -> None:
    def make(_steps):
        async def sleeps(runner, seconds):
            if runner._running:
                await asyncio.sleep(seconds)  # ``_stop_release_runtime_state`` cancels whoever sleeps here
        return sleeps

    _wrap_once(watchers, "_interruptible_sleep", make)


def _tidy_terminals_each_minute(terminal: Any) -> None:
    bell = threading.Event()

    def worker(_steps):
        def tidies():
            bell.clear()
            while terminal._cleanup_running:
                with terminal._quiet("Error in cleanup thread", level=logging.WARNING):
                    terminal._cleanup_inactive_envs(terminal._get_env_config()["lifetime_seconds"])
                bell.wait(60)
        return tidies

    def stop(real):
        def stops():
            terminal._cleanup_running = False
            # MUTATION: do not ring and test_the_terminals_tidying_ends_at_once waits for five seconds.
            bell.set()
            real()
        return stops

    _wrap_once(terminal, "_cleanup_thread_worker", worker)
    _wrap_once(terminal, "_stop_cleanup_thread", stop)
