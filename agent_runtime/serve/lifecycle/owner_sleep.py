"""What ticked in the chat owner sleeps until it is told. Nothing here decides anything: each of upstream's loops runs as it is,
and only its wait is another.

- **The listener** (uvicorn) looked ten times a second whether it ends, and wrote the date of its answers once a second. It
  waits for ``should_exit`` to be set; the date is made when an answer needs it.
- **Housekeeping and the look at the providers' caches** slept in steps of a second, to see that the owner stops. A stop
  cancels both.
- **The terminal's tidying**, which lives on once any agent used a terminal, slept in such steps too: its stop rings.

The looks for a stop's and a pause's file, and for a restart that is due, tick as upstream made them: 300 wake-ups a minute
are not worth another way for an owner to hear that it must end.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import logging
import threading
import time
from collections.abc import Callable
from email.utils import formatdate
from typing import Any

from agent_runtime.vocabulary import when_whole

__layer__ = "lanes"
__all__ = ["sleep_until_told"]

logger = logging.getLogger(__name__)


def sleep_until_told() -> None:
    """Put on with the rest of Eternia's part (``owner_start``)."""
    when_whole("hermes_cli.web_server_lifecycle", "listener-sleeps", _let_the_listener_sleep)
    when_whole("gateway.run_watchers", "one-sleep", _sleep_once)
    when_whole("tools.terminal_tool", "tidying-sleeps", _tidy_terminals_each_minute)


def _wrap(module: Any, name: str, make: Callable[[Callable], Callable]) -> None:
    real = getattr(module, name, None)
    if real is None:
        logger.warning("%s.%s is gone upstream: its loop ticks as before", module.__name__, name)
    elif not hasattr(real, "__wrapped__"):
        setattr(module, name, functools.wraps(real)(make(real)))


# The listener.


def _let_the_listener_sleep(lifecycle: Any) -> None:
    def make(build):
        def builds(*args, **kwargs):
            config, server = build(*args, **kwargs)
            from uvicorn.server import Server

            # One that counts its requests or calls somebody back does so at its ticks.
            if type(server) is Server and config.limit_max_requests is None and config.callback_notify is None:
                server.__class__, dated = _sleeping_kinds()
                server.server_state = dated(config)
            return config, server
        return builds

    _wrap(lifecycle, "build_listener_server", make)


@functools.cache
def _sleeping_kinds() -> tuple[type, type]:
    from uvicorn.server import Server, ServerState

    class Sleeping(Server):
        _tell: Callable[[], Any] | None = None

        @property
        def should_exit(self) -> bool:
            return self.__dict__["should_exit"]

        @should_exit.setter
        def should_exit(self, exits: bool) -> None:
            self.__dict__["should_exit"] = exits
            if self._tell is not None:
                with contextlib.suppress(RuntimeError):  # its loop has ended
                    self._tell()

        async def main_loop(self) -> None:
            told = asyncio.Event()
            # MUTATION: leave it out and test_the_listener_sleeps_until_it_is_told_to_end stands.
            self._tell = functools.partial(asyncio.get_running_loop().call_soon_threadsafe, told.set)
            while not self.should_exit:
                await told.wait()
                told.clear()

    class Dated(ServerState):
        def __init__(self, config: Any) -> None:
            self._config, self._made_at, self._made = config, -1, []
            super().__init__()

        @property
        def default_headers(self) -> list[tuple[bytes, bytes]]:
            if (now := int(time.time())) != self._made_at:
                date = [(b"date", formatdate(now, usegmt=True).encode())] if self._config.date_header else []
                self._made_at, self._made = now, date + self._config.encoded_headers
            return self._made

        @default_headers.setter
        def default_headers(self, _made: list[tuple[bytes, bytes]]) -> None:
            pass

    return Sleeping, Dated


# Steps of a second.


def _sleep_once(watchers: Any) -> None:
    def make(_steps):
        async def sleeps(runner, seconds):
            if runner._running:
                await asyncio.sleep(seconds)  # ``_stop_release_runtime_state`` cancels whoever sleeps here
        return sleeps

    _wrap(watchers, "_interruptible_sleep", make)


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

    _wrap(terminal, "_cleanup_thread_worker", worker)
    _wrap(terminal, "_stop_cleanup_thread", stop)
