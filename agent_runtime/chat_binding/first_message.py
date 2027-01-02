"""Whether what every first message needs is loaded, told to each connection of Eternia.

A person may send before it is, and that message goes first as always; it only takes longer. So the message box can say so, a
connection that names its account hears ``loading`` or ``loaded`` in that answer, and who heard ``loading`` is told
``loaded`` once.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"
__all__ = ["FIRST_MESSAGE", "first_message_for", "loading_begins", "loading_is_over", "part_of_loading"]

logger = logging.getLogger(__name__)

#: The event's type. Its ``payload`` is ``{"state": "loaded"}``, as the answer's ``first_message``.
FIRST_MESSAGE = "plugin.eternia-harness.first_message"
#: A part that hangs holds no box at ``loading`` for longer. The first message goes as well as it can then.
_AT_MOST_S = 120.0


class _Loading:
    lock = threading.Lock()
    state: str | None = None  # None: this program loads nothing ahead, and nobody is told anything
    waiting: list[Any] = []
    limit: threading.Timer | None = None
    parts = 0  # what is still at work


def _forget() -> None:
    if _Loading.limit is not None:
        _Loading.limit.cancel()
    _Loading.state, _Loading.waiting, _Loading.limit, _Loading.parts = None, [], None, 0


register_process_state(__name__, _forget)


def loading_begins() -> None:
    with _Loading.lock:
        if _Loading.state is None:
            _Loading.state, _Loading.parts = "loading", 1
            _Loading.limit = threading.Timer(_AT_MOST_S, _over_all_the_same)
            _Loading.limit.daemon = True
            _Loading.limit.start()


def _over_all_the_same() -> None:
    logger.warning("what a first message needs is not loaded after %.0f s; nobody waits for it any longer", _AT_MOST_S)
    _ends(all_of_it=True)


def loading_is_over() -> None:
    """Loaded, or as much of it as this install has. Called from any thread."""

    _ends(all_of_it=False)


@contextmanager
def part_of_loading() -> Iterator[None]:
    """What runs inside belongs to it when it begins before the rest is loaded: the agent of the chat Eternia opens first,
    whose message would wait for it. Later it is no part of anything."""

    with _Loading.lock:
        if mine := _Loading.state == "loading":
            _Loading.parts += 1
    try:
        yield
    finally:
        if mine:
            _ends(all_of_it=False)


def _ends(*, all_of_it: bool) -> None:
    with _Loading.lock:
        if _Loading.state != "loading":
            return
        _Loading.parts = 0 if all_of_it else _Loading.parts - 1
        # MUTATION: leave the count out and test_a_connection_hears_when_the_first_message_is_loaded hears it too early.
        if _Loading.parts:
            return
        _Loading.state, told, _Loading.waiting = "loaded", _Loading.waiting, []
    if _Loading.limit is not None:
        _Loading.limit.cancel()
    for transport in told:
        try:
            transport.write({"jsonrpc": "2.0", "method": "event",
                             "params": {"type": FIRST_MESSAGE, "payload": {"state": "loaded"}}})
        except Exception:  # its window was closed meanwhile
            logger.debug("a connection was not told that the first message is loaded", exc_info=True)


def first_message_for(transport: Any) -> dict[str, str]:
    """For the answer to *transport*, which is told once it moves on: nothing that ends between the two is lost."""

    with _Loading.lock:
        # MUTATION: leave the transport out and test_a_connection_hears_when_the_first_message_is_loaded is told nothing.
        if _Loading.state == "loading" and not any(each is transport for each in _Loading.waiting):
            _Loading.waiting.append(transport)
        return {} if _Loading.state is None else {"first_message": _Loading.state}
