"""The composer of a turn's context resolvers, bound once per process (:func:`bind_turn_resolvers`) by
``hermes_cli.harness_parts.mission_chat_door_binding`` at plugin registration and serve boot, and asked per
turn through :func:`bound_turn_resolvers`. Unbound, that raises :class:`MissionChatDoorUnbound`.

Below the door's runners (``mission_chat_door``) and the turn pipeline, which both read it, so the
pipeline asks for its resolvers without importing the door that runs it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"


class _DoorSlots:
    """What the CLI bound onto this door, one per process: it binds once per process (plugin registration, serve
    boot). The last binding wins."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Unbind it, as a fresh import left the door."""

        #: The composer of a turn's context resolvers, or None when unbound.
        self.resolvers: Callable[[], Any] | None = None


_DOOR = _DoorSlots()
register_process_state(__name__, _DOOR.reset, holds=("_DOOR",))


class MissionChatDoorUnbound(RuntimeError):
    """No composer of a turn's resolvers is bound in this process."""


def bind_turn_resolvers(compose: Callable[[], Any] | None) -> None:
    """Bind the composer of a turn's :class:`MissionChatTurnResolvers` (``None`` unbinds). The last binding wins."""
    _DOOR.resolvers = compose


def bound_turn_resolvers() -> Any:
    """A fresh :class:`MissionChatTurnResolvers` from the bound composer; :class:`MissionChatDoorUnbound` when none is."""
    if _DOOR.resolvers is None:
        raise MissionChatDoorUnbound(
            "no chat-turn resolvers are bound in this process: the harness binds them with the "
            "mission-chat door (plugin registration, harness entry, serve boot), and none has run here"
        )
    return _DOOR.resolvers()
