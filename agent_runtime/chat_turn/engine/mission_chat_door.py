"""The runtime's door onto the CLI's mission-chat turn (program ruling Q10).

A mission-chat turn has ONE front door, the CLI handler
``agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_message._cmd_mission_chat_message``
(session dedup, transcript persistence, prompt observability, the relay
guard). Callers outside the CLI run a turn in-process through it — an agent
request's dispatched turn (``agent_runtime/running_work/dispatch/agent_chat_dispatch/native.py``), the dispatch
delivery's forged turn (``agent_runtime/running_work/dispatch/dispatch_delivery/forge.py``, lane B3)
and the native discussion worker (``agent_runtime/discussions/native.py``) —
and none may import the CLI namespace: that is the runtime reaching UP.

The same door carries the CLI's OPEN-CHAT handler
(``chat_open._cmd_persona_instance_open_chat``), which the method lane's
``runtime.persona.open_chat`` shim (``agent_runtime/chats/sessions/persona_open_chat.py``)
runs in-process: :func:`bind_open_chat` / :func:`run_open_chat`, the same
payload-sink contract and the same typed refusal when unbound (lane W3-B).

And, by NAME, the two chat verbs whose sequence is likewise an argparse handler
with CLI-side helpers — ``persona chat delete`` and ``persona instance create``
(lane h-twins, the ``runtime.persona.chat.delete`` / ``runtime.persona.instance
.create`` methods): :func:`bind_chat_verb` / :func:`run_chat_verb`, same
contract. A name is the verb's capability id, spelled once in
:data:`CHAT_DELETE_VERB` / :data:`INSTANCE_CREATE_VERB`. The turn's own
target resolver rides the same slot as :data:`TURN_TARGET_VERB`: the agent-chat
tool asks it before accepting a send, so a send the turn would refuse is refused
in the turn that made it (row RT-FU-A-SEND-TO-AN-UNPLACED-AGENT-…).

So the CLI registers what the runtime needs. :func:`bind_mission_chat_turn` is
called at plugin registration (``plugins/eternia-harness`` ``register``) and at
serve boot (``ServeSession._boot_and_serve``), both through
``hermes_cli.harness_parts.mission_chat_door_binding``; a caller runs a turn
through :func:`run_mission_chat_turn`. An unbound door raises
:class:`MissionChatDoorUnbound` — a typed refusal, never a silent no-op.

A turn run through the door carries who asked for it: :func:`run_mission_chat_turn` takes a required
``request`` (:class:`~agent_runtime.chat_turn.engine.turn_request.TurnRequest`) and sets it on the
turn's arguments before the handler runs — every caller says who it is, no "unbound means CLI" fallback
(coordinator ruling, row ``RT-PKG-A-CHAT-TURNS-ADMIT-RUN-AND-SETTLE-LIVE-IN-THE-CHAT-TURN-FEATURE``).

The same binding hands the turn its context resolvers: :func:`bind_turn_resolvers` takes the harness's
composer (``hermes_cli.harness_parts.chat_turn_resolvers.chat_turn_resolvers``, above chat-turn) once at
start-up, and the turn asks :func:`bound_turn_resolvers` for a fresh
:class:`MissionChatTurnResolvers` per turn, as it composed one inline before — the pipeline no longer
imports the harness for it. Unbound, it raises :class:`MissionChatDoorUnbound`.

Layer: ``models`` — it imports only the models-layer vocabulary, so every layer may call it (W0-G6).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.chat_turn.engine.turn_request import TurnRequest, with_turn_request
from agent_runtime.vocabulary import register_process_state

__layer__ = "models"
__all__ = [
    "CHAT_DELETE_VERB",
    "INSTANCE_CREATE_VERB",
    "TURN_TARGET_VERB",
    "MissionChatDoorUnbound",
    "bind_chat_verb",
    "bind_mission_chat_turn",
    "bind_open_chat",
    "bind_turn_resolvers",
    "bound_turn_resolvers",
    "mission_chat_turn_bound",
    "run_chat_verb",
    "run_mission_chat_turn",
    "run_open_chat",
]

CHAT_DELETE_VERB = "persona.chat.delete"
INSTANCE_CREATE_VERB = "persona.instance.create"
TURN_TARGET_VERB = "mission.chat.target"



class _DoorSlots:
    """The handlers the CLI bound onto this door, one table per process.

    Process scope because the CLI binds once per process (plugin registration, serve boot) and
    every caller in that process runs through the same handlers. The last binding wins.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Unbind every handler, as a fresh import left the door."""

        #: The mission-chat turn handler, or None when unbound.
        self.turn: Callable[[Any], int] | None = None
        #: The open-chat handler, or None when unbound.
        self.open_chat: Callable[[Any], int] | None = None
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


def bind_mission_chat_turn(handler: Callable[[Any], int] | None) -> None:
    """Bind the turn handler (``None`` unbinds). The last binding wins."""
    _DOOR.turn = handler


def bind_open_chat(handler: Callable[[Any], int] | None) -> None:
    """Bind the open-chat handler (``None`` unbinds). The last binding wins."""
    _DOOR.open_chat = handler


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


def mission_chat_turn_bound() -> bool:
    return _DOOR.turn is not None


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


def run_mission_chat_turn(args: Any, *, request: TurnRequest) -> tuple[int, dict | None]:
    """Run one mission-chat turn in-process: ``(exit_code, payload)``.

    *request* is who asked for the turn (its serve request and send origin); it is set on *args*
    before the handler runs, so the turn reads it from its own input.

    The handler hands its payload dict over through ``args.payload_sink`` (never
    stdout — ``redirect_stdout`` rebinds ``sys.stdout`` process-globally); the
    door installs the sink and returns the LAST payload, or ``None`` when the
    handler produced none.
    """
    return _run_handler(_DOOR.turn, "mission-chat turn", with_turn_request(args, request))


def run_open_chat(args: Any) -> tuple[int, dict | None]:
    """Open a chat in-process through the CLI's open-chat handler.

    Same contract as :func:`run_mission_chat_turn`: ``(exit_code, last payload
    or None)``, :class:`MissionChatDoorUnbound` when nothing is bound.
    """
    return _run_handler(_DOOR.open_chat, "open-chat", args)


def bind_chat_verb(name: str, handler: Callable[[Any], int] | None) -> None:
    """Bind (``None`` unbinds) the handler for one named chat verb."""
    _DOOR.bind_verb(name, handler)


def run_chat_verb(name: str, args: Any) -> tuple[int, dict | None]:
    """Run one named chat verb in-process: same contract as
    :func:`run_mission_chat_turn`."""
    return _run_handler(_DOOR.verbs.get(name), name, args)
