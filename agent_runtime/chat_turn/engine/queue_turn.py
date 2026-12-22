"""``queue_turn`` — one agent turn queued on its chat root (RT-END-ROW-TURNS-BECOME-ONE-QUEUE-TURN).

A claimed row's turn, a scheduled prompt and a messaging inbound each start exactly one turn here. The message is
ENQUEUED on the root through the busy-root send queue (``chat_root_send_queue``) and the queued-send runner is woken,
so the runner's idle-root gate holds it until the root is idle and it runs through the mission-chat door as a queued
operator send does. Idempotent by ``cmid``: a re-presented one converges on its queued entry, or on its ended turn
(``replay``, nothing queued). The caller names the agent and its root; the turn's arguments are built here, once.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, NamedTuple

from agent_runtime.chat_turn.engine import chat_root_send_queue as send_queue

__layer__ = "lanes"
__all__ = ["Queued", "queue_turn", "turn_args"]


class Queued(NamedTuple):
    """The queued turn (``<root>/<cmid>``), when it was queued, its 1-based place on the root (0 once ended), and
    whether it converged on an entry or a turn that already existed."""

    run_id: str
    queued_at: str
    position: int
    replay: bool


def _ended(root: str, cmid: str) -> bool:
    from agent_runtime.chat_turn.engine.mission_chat_turns.reads import mission_chat_turn_record
    from agent_runtime.chat_turn.engine.mission_chat_turns.states import TERMINAL_TURN_STATES

    record = mission_chat_turn_record(session_id=root, client_message_id=cmid)
    return isinstance(record, dict) and record.get("state") in TERMINAL_TURN_STATES


def turn_args(persona_id: str, persona_instance_id: str, root: str, cmid: str, message: str,
              requested_by: str) -> SimpleNamespace:
    """An unattended turn's arguments, on the lane default wall budget."""

    from agent_runtime.runtime_config import mission_chat_default_max_seconds

    return SimpleNamespace(
        persona_id=persona_id, persona_instance_id=persona_instance_id, session_id=root, clarify_token=None,
        new_session=False, task_id=None, goal_id=None, title=None, message=message, provider=None,
        model=None, use_agent_default=False, surface_prompt="", intent_hint="chat",
        requested_by=requested_by, client_message_id=cmid, stream=False,
        max_seconds=float(mission_chat_default_max_seconds()), json=True, requested_by_session=root,
        relay_chain=[], relay_deadline_epoch=None,
    )


def queue_turn(persona_id: str, persona_instance_id: str, root: str, cmid: str, message: str, *, requested_by: str,
               origin: dict[str, Any], workdir: str | None = None) -> Queued:
    """Queue ``message`` as one turn (:func:`turn_args`) of the agent's chat ``root``; ``workdir`` is the turn's own
    working directory (``run_workdir``, on top of the agent's ladder)."""

    from agent_runtime.chat_turn.engine.mission_chat_workdir import RUN_WORKDIR_ARG
    from agent_runtime.chat_media import unmarked
    from agent_runtime.chat_turn.engine.send_runner_wake import wake_queued_send_runner

    # MUTATION: queue it as it came and a platform message's MEDIA: line makes any picture here one of the chat's.
    message = unmarked(message)  # a row's, a schedule's or a platform's text: nobody types here
    if send_queue.find(root, cmid) is None and _ended(root, cmid):
        return Queued(f"{root}/{cmid}", "", 0, True)
    turn = turn_args(persona_id, persona_instance_id, root, cmid, message, requested_by)
    if workdir:
        setattr(turn, RUN_WORKDIR_ARG, workdir)
    entry, position, replay = send_queue.enqueue(root, cmid, send_queue.persistable_args(turn, origin=origin))
    wake_queued_send_runner()
    return Queued(f"{root}/{cmid}", entry.queued_at, int(position), bool(replay))
