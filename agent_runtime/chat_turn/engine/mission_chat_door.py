"""The runtime's door onto the mission-chat turn (program ruling Q10).

A mission-chat turn has ONE front door, the pipeline's handler
``agent_runtime.chat_turn.engine.turn_pipeline.chat_turn_message._cmd_mission_chat_message``
(session dedup, transcript persistence, prompt observability, the relay
guard). Since the pipeline moved into the chat-turn feature, this door runs it
itself, in the runtime head's home (:func:`_head_scope`), looking the handler up
at CALL time so a test's stub on ``chat_turn_message._cmd_mission_chat_message``
reaches every caller:

- :func:`run_mission_chat_turn` for the in-process callers — an agent request's
  dispatched turn (``agent_runtime/running_work/dispatch/agent_chat_dispatch/native.py``), the
  dispatch delivery's forged turn (``agent_runtime/running_work/dispatch/dispatch_delivery/forge.py``),
  the native discussion worker, the Lens trigger and the queued-send runner —
  answering ``(exit_code, last payload)``;
- :func:`run_mission_chat_message` for the harness CLI and the serve's route
  (``mission-chat message``), answering the exit code and printing as the
  handler does;
- :func:`run_turn_target` — the turn's own target resolver
  (``turn_pipeline.chat_turn_target.admit_turn_target``), asked by the agent-chat
  tool before it accepts a send, so a send the turn would refuse is refused in
  the turn that made it (row RT-FU-A-SEND-TO-AN-UNPLACED-AGENT-…).

A turn run through the door carries who asked for it: both turn functions take a required ``request``
(:class:`~agent_runtime.chat_turn.engine.turn_request.TurnRequest`) and set it on the turn's arguments
before the handler runs — every caller says who it is, no "unbound means CLI" fallback (coordinator
ruling, row ``RT-PKG-A-CHAT-TURNS-ADMIT-RUN-AND-SETTLE-LIVE-IN-THE-CHAT-TURN-FEATURE``).

The CLI still binds what stays in the CLI: its OPEN-CHAT handler
(``chat_open._cmd_persona_instance_open_chat``, :func:`bind_open_chat` / :func:`run_open_chat`, run
in-process by ``runtime.persona.open_chat``'s shim ``agent_runtime/chats/sessions/persona_open_chat.py``)
and, by NAME, the chat verbs ``persona chat delete`` and ``persona instance create``
(:func:`bind_chat_verb` / :func:`run_chat_verb`, names :data:`CHAT_DELETE_VERB` /
:data:`INSTANCE_CREATE_VERB`), all bound by ``hermes_cli.harness_parts.mission_chat_door_binding`` at
plugin registration and serve boot. An unbound handler raises :class:`MissionChatDoorUnbound` — a typed
refusal, never a silent no-op.

The same binding hands the turn its context resolvers: :func:`bind_turn_resolvers` takes the harness's
composer (``hermes_cli.harness_parts.chat_turn_resolvers.chat_turn_resolvers``, above chat-turn) once at
start-up, and the turn asks :func:`bound_turn_resolvers` for a fresh
:class:`MissionChatTurnResolvers` per turn. Unbound, it raises :class:`MissionChatDoorUnbound`.

Layer: ``lanes`` — it runs the turn pipeline (a lane), imported inside the functions that run it, so the
door module itself imports only the models-layer vocabulary and the turn request at load.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.chat_turn.engine.turn_request import TurnRequest, with_turn_request
from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"
__all__ = [
    "CHAT_DELETE_VERB",
    "INSTANCE_CREATE_VERB",
    "MissionChatDoorUnbound",
    "bind_chat_verb",
    "bind_open_chat",
    "bind_turn_resolvers",
    "bound_turn_resolvers",
    "run_chat_verb",
    "run_mission_chat_message",
    "run_mission_chat_turn",
    "run_open_chat",
    "run_turn_target",
]

CHAT_DELETE_VERB = "persona.chat.delete"
INSTANCE_CREATE_VERB = "persona.instance.create"


class _DoorSlots:
    """The handlers the CLI bound onto this door, one table per process.

    Process scope because the CLI binds once per process (plugin registration, serve boot) and
    every caller in that process runs through the same handlers. The last binding wins.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Unbind every handler, as a fresh import left the door."""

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


def _head_scope():
    """The runtime head's home, bound for a caller inside the sender's profile.

    Inline relays (and a send's admission) arrive inside the sender's profile. Admission belongs to
    the runtime head; the chosen persona binds its own profile for execution. Do not invent an
    override for an already-head caller: without an explicit head authority, transcript durability
    must refuse an unbound override.
    """
    from contextlib import nullcontext

    from agent_runtime.install_roots import get_hermes_head_home, process_home_scope
    from hermes_constants import get_hermes_home

    head = get_hermes_head_home()
    return nullcontext() if head == get_hermes_home() else process_home_scope(head)


def _turn(args: Any, request: TurnRequest) -> int:
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_message

    with _head_scope():
        return chat_turn_message._cmd_mission_chat_message(with_turn_request(args, request))


def run_mission_chat_turn(args: Any, *, request: TurnRequest) -> tuple[int, dict | None]:
    """Run one mission-chat turn in-process: ``(exit_code, payload)``.

    *request* is who asked for the turn (its serve request and send origin); it is set on *args*
    before the handler runs, so the turn reads it from its own input.

    The handler hands its payload dict over through ``args.payload_sink`` (never
    stdout — ``redirect_stdout`` rebinds ``sys.stdout`` process-globally); the
    door installs the sink and returns the LAST payload, or ``None`` when the
    handler produced none.
    """
    payloads: list[dict] = []
    args.payload_sink = payloads.append
    exit_code = _turn(args, request)
    return exit_code, (payloads[-1] if payloads else None)


def run_mission_chat_message(args: Any, *, request: TurnRequest) -> int:
    """Run one mission-chat turn for the harness CLI or the serve's route: its exit code.

    The handler prints its answer (or hands it to a sink the caller set on *args*), as the
    ``mission-chat message`` command always has.
    """
    return _turn(args, request)


def run_turn_target(args: Any) -> dict:
    """The turn's own target answer for *args*, asked before a send is accepted: its payload dict.

    ``ok`` when the turn would run on that target, else the refusal the turn itself would return.
    """
    from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_target

    with _head_scope():
        return chat_turn_target.admit_turn_target(args)


def run_open_chat(args: Any) -> tuple[int, dict | None]:
    """Open a chat in-process through the CLI's open-chat handler.

    ``(exit_code, last payload or None)``, as :func:`run_mission_chat_turn`;
    :class:`MissionChatDoorUnbound` when nothing is bound.
    """
    return _run_handler(_DOOR.open_chat, "open-chat", args)


def bind_chat_verb(name: str, handler: Callable[[Any], int] | None) -> None:
    """Bind (``None`` unbinds) the handler for one named chat verb."""
    _DOOR.bind_verb(name, handler)


def run_chat_verb(name: str, args: Any) -> tuple[int, dict | None]:
    """Run one named chat verb in-process: same contract as
    :func:`run_mission_chat_turn`."""
    return _run_handler(_DOOR.verbs.get(name), name, args)
