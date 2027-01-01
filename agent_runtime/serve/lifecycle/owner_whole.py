"""Whether a chat owner runs with the whole of Eternia's part, and where that part is put on the gateway.

Upstream loads the first profile's plugins on a thread of its own while the main thread still imports the gateway, and
starts without a plugin that failed. So what the eternia-harness plugin changes in the gateway goes on in one place,
once the gateway is whole, and the chats run only when nothing of it is missing (:func:`missing_in_this_process`).

That another process answers for the engine folders now is told once, by the new one, as soon as it is whole.
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.providers import tell_engine_changes
from agent_runtime.vocabulary import when_whole

__layer__ = "lanes"
__all__ = ["BOTS", "missing_in_this_process", "put_on_the_owner"]

logger = logging.getLogger(__name__)

#: In the ``identify`` answer: how the agents' bots on chat apps stand (``messaging.bots_here``); absent on a phone, which has none.
BOTS = "eternia_bots"

#: What the gateway still lacks (None: nothing).
_lacks: list[str | None] = ["Eternia's part was not put on the gateway"]


def put_on_the_owner(changes: Callable[[], None]) -> None:
    """Run ``changes`` once ``gateway.run`` is whole; a process that never imports it needs none of them. Each must
    bear being put on again: every profile's registration calls this."""

    def put(_gateway: Any) -> None:
        try:
            changes()
            _tell_of_the_bots()
            tell_engine_changes()
            _lacks[0] = None
        except Exception as exc:  # said by the attach; raised here it would end whatever imports the gateway
            _lacks[0] = f"{type(exc).__name__}: {exc}"
            logger.exception("Eternia's part could not be put on the gateway")

    when_whole("gateway.run", "eternias-part", put)


def missing_in_this_process(home: Path) -> str | None:
    """What the owner in this process lacks of Eternia's part, ``home`` being its main profile; None when whole."""
    from agent_runtime.turn_run import harness_guard_loaded
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    if _lacks[0] is not None:
        return _lacks[0]
    token = set_hermes_home_override(home)
    try:
        # What the profile really holds, never that its registration ran to the end: one that upstream gave up as too
        # slow runs on, and what it registers is thrown away.
        return None if harness_guard_loaded() else "the eternia-harness plugin did not load"
    finally:
        reset_hermes_home_override(token)


def _tell_of_the_bots() -> None:
    """The control socket answers programs of this computer's user alone, never a ticket, a paired device or a
    messaging user."""
    from gateway import control_socket

    from agent_runtime.install_roots import runs_here

    identify = control_socket.build_identify_payload
    if hasattr(identify, "__wrapped__") or not runs_here("agent_runtime.messaging.platforms"):
        return

    @functools.wraps(identify)
    def with_the_bots() -> dict[str, Any]:
        from agent_runtime.messaging import bots_here

        return {**identify(), BOTS: bots_here()}

    control_socket.build_identify_payload = with_the_bots
