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

The CLI still binds what stays in the CLI (the table is ``mission_chat_slots``, below this door and the
pipeline): by NAME, the chat verb ``persona instance create``
(``bind_chat_verb`` / ``run_chat_verb``, name :data:`INSTANCE_CREATE_VERB`), bound by
``hermes_cli.harness_parts.mission_chat_door_binding`` at plugin registration and serve boot. Opening and
deleting a chat are the chats feature's own (``agent_runtime.chats``), called without a binding. An unbound
handler raises ``MissionChatDoorUnbound`` — a typed refusal, never a silent no-op.

The same binding hands the turn its context resolvers: ``bind_turn_resolvers`` takes the harness's
composer (``agent_runtime.prompt_observability.chat_turn_resolvers``, above chat-turn) once at
start-up, and the turn asks ``bound_turn_resolvers`` for a fresh
:class:`MissionChatTurnResolvers` per turn. Unbound, it raises ``MissionChatDoorUnbound``.

Layer: ``lanes`` — it runs the turn pipeline (a lane), imported inside the functions that run it, so the
door module itself imports only the models-layer vocabulary and the turn request at load.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_turn.engine.turn_request import TurnRequest, with_turn_request

__layer__ = "lanes"
__all__ = [
    "INSTANCE_CREATE_VERB",
    "run_mission_chat_message",
    "run_mission_chat_turn",
    "run_turn_target",
]

INSTANCE_CREATE_VERB = "persona.instance.create"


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
