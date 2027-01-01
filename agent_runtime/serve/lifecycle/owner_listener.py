"""The chat owner's listener (uvicorn) sleeps until it is told. It looked ten times a second whether it ends, and wrote
the date of its answers once a second: it waits for ``should_exit`` to be set, and the date is made when an answer
needs it.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import time
from collections.abc import Callable
from email.utils import formatdate
from typing import Any

from agent_runtime.serve.lifecycle.owner_sleep import wrap_once

__layer__ = "lanes"
__all__ = ["let_the_listener_sleep"]


def let_the_listener_sleep(lifecycle: Any) -> None:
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

    wrap_once(lifecycle, "build_listener_server", make)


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
