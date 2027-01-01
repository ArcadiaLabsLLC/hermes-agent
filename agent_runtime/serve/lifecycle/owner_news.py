"""The chats' process tells the serve that something moved, on the control line the serve asks it on.

The serve asks "what rang since I heard this?" and the answer waits until something rings, or :data:`WAIT_SECONDS`. So
one standing question takes the place of looking twice a second, and a line that breaks says at once that the owner is
gone. It carries no content and decides nothing: a cancel, a restart or an approval asks the owner itself.
"""

from __future__ import annotations

import functools
import threading
from pathlib import Path
from typing import Any

from agent_runtime.store import (
    RING_LOG,
    RING_OWED,
    RING_SCHEDULES,
    owner_in_this_process,
    ring,
    rings_heard,
    wait_for_a_ring,
)

__layer__ = "lanes"
__all__ = ["NEWS_VERB", "answer_when_something_rings", "hear_the_owner", "let_the_askers_go"]

NEWS_VERB = "eternia-what-rang"
WAIT_SECONDS = 25.0
#: How often an owner is looked for that is not there, or gives no answer.
LOOK_SECONDS = 5.0
_ALL = (RING_LOG, RING_OWED, RING_SCHEDULES)


def answer_when_something_rings(params: dict[str, Any]) -> dict[str, Any]:
    heard = params.get("heard")
    return wait_for_a_ring(heard, WAIT_SECONDS) if isinstance(heard, dict) else rings_heard()


def let_the_askers_go(server: Any) -> None:
    """An open question holds a thread the process waits for when it ends."""
    stop = server.stop
    if hasattr(stop, "__wrapped__"):
        return

    @functools.wraps(stop)
    async def stops(self: Any) -> None:
        # MUTATION: leave it out and its_end_is_known_at_once takes as long as the question.
        ring("ending")
        await stop(self)

    server.stop = stops


def hear_the_owner(stop: threading.Event, home: Path) -> None:
    """Ring here what rings there, until *stop*. A thread of the serve. Everything rings when the owner comes, goes or
    does not answer: what it wrote meanwhile is not known."""
    from gateway.control_socket import query_gateway_control_checked
    from hermes_constants import get_default_hermes_root

    root, heard = get_default_hermes_root(home=home), None
    while not stop.is_set() and owner_in_this_process() is None:
        params = {"heard": heard} if heard else None
        said, reached = query_gateway_control_checked(root, NEWS_VERB, params=params, timeout=WAIT_SECONDS + LOOK_SECONDS)
        if said is None:
            if reached or heard:  # it does not answer, or it just went
                _ring(_ALL)
            heard = None
            stop.wait(LOOK_SECONDS)
            continue
        if not _said_here(said):
            same_life = heard is not None and heard.get("life") == said.get("life")
            _ring(what for what in _ALL if not same_life or heard.get(what) != said.get(what))
        heard = said


def _said_here(said: dict[str, Any]) -> bool:
    """An owner inside the serve: what it says has rung here already, and rung again it would be said again, for ever."""
    # MUTATION: answer no and test_an_owner_in_the_serve_itself_is_not_rung_after reddens.
    return said.get("life") == rings_heard()["life"]


def _ring(what: Any) -> None:
    for one in what:
        ring(one)
