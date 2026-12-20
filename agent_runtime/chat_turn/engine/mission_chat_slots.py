"""The handlers the CLI binds onto the mission-chat door, one table per process.

The CLI binds by NAME the chat verb ``persona instance create`` (:func:`bind_chat_verb` /
:func:`run_chat_verb`) and hands the turn its context resolvers (:func:`bind_turn_resolvers`, asked per
turn through :func:`bound_turn_resolvers`), both from ``hermes_cli.harness_parts.mission_chat_door_binding``
at plugin registration and serve boot. An unbound handler raises :class:`MissionChatDoorUnbound`.

Below the door's runners (``mission_chat_door``) and the turn pipeline, which both read it, so the
pipeline asks for its resolvers without importing the door that runs it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"


class _DoorSlots:
    """The handlers the CLI bound onto this door, one table per process.

    Process scope because the CLI binds once per process (plugin registration, serve boot) and
    every caller in that process runs through the same handlers. The last binding wins.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Unbind every handler, as a fresh import left the door."""

        #: verb capability id -> its handler.
        self.verbs: dict[str, Callable[[Any], int]] = {}
        #: The composer of a turn's context resolvers, or None when unbound.
        self.resolvers: Callable[[], Any] | None = None

    def bind_verb(self, name: str, handler: Callable[[Any], int] | None) -> None:
        if handler is None:
            self.verbs.pop(name, None)
        else:
            self.verbs[name] = handler


_DOOR = _DoorSlots()
register_process_state(__name__, _DOOR.reset, holds=("_DOOR",))


class MissionChatDoorUnbound(RuntimeError):
    """No mission-chat turn handler is bound in this process."""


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


def _run_handler(handler: Callable[[Any], int] | None, what: str, args: Any) -> tuple[int, dict | None]:
    if handler is None:
        raise MissionChatDoorUnbound(
            f"no {what} handler is bound in this process: the harness "
            "plugin binds it at registration and harness serve at boot, and "
            "neither has run here"
        )
    payloads: list[dict] = []
    args.payload_sink = payloads.append
    exit_code = handler(args)
    return exit_code, (payloads[-1] if payloads else None)


def bind_chat_verb(name: str, handler: Callable[[Any], int] | None) -> None:
    """Bind (``None`` unbinds) the handler for one named chat verb."""
    _DOOR.bind_verb(name, handler)


def run_chat_verb(name: str, args: Any) -> tuple[int, dict | None]:
    """Run one named chat verb in-process: same contract as
    :func:`run_mission_chat_turn`."""
    return _run_handler(_DOOR.verbs.get(name), name, args)
