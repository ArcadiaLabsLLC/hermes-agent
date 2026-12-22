"""The ``messaging_turn`` lane — a platform message from the moment it queues until its turn settles.

p10-messaging §2.5 / §3 M4 (RT-MESSAGING-M4-APPROVALS-OFF-DESKTOP), the ``scheduled_turn`` precedent: a
message the messaging bridge accepted is a QUEUED send on the bound instance's chat root whose origin
carries a ``messaging`` block (``messaging/bridge.py``); the send-queue entry lives until the runner has
recorded the settle and removed it, so the entry IS the durable record — read from any process, nothing
new written. A message on the session owner is there as its lent run until that is over, and can be stopped.
``phase`` says whether the turn waits for its root (``queued``) or runs (``running``).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_turn import messaging_sends
from agent_runtime.vocabulary import ProjectionAccountant

from agent_runtime.running_work.running.lanes_schedule import _epoch
from agent_runtime.running_work.running.ownership import _owner_of
from agent_runtime.vocabulary import bounded_operator_text
from agent_runtime.running_work.running.rows import LanePass, _source, elapsed_seconds, work_row
from agent_runtime.running_work.running.vocabulary import KIND_MESSAGING_TURN, LANE_DURABLE, SOURCE_OK, SOURCE_UNAVAILABLE, STATUS_RUNNING

__layer__ = "lanes"
__all__ = ["MessagingTurnLane", "_collect_messaging_turns"]


class MessagingTurnLane(LanePass):
    """Durable: the send-queue entries and the session owner's lent runs whose origin carries a ``messaging`` block."""

    kind = KIND_MESSAGING_TURN

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        try:
            rows = [self.row(send) for send in messaging_sends()]
        except OSError as exc:
            return [], _source(SOURCE_UNAVAILABLE, lane=LANE_DURABLE, reason="store_unreadable",
                               detail=type(exc).__name__)
        return self.finish(rows), _source(SOURCE_OK, lane=LANE_DURABLE)

    def row(self, send: Any) -> dict[str, Any]:
        self.consider()
        block = send.key
        platform = bounded_operator_text(block.get("platform"), limit=40)
        persona_id, instance_id = _owner_of(send.root_session_id, memo=self.owners)  # rule 5: one authority
        return work_row(
            kind=self.kind,
            stable_id=f"{send.root_session_id}/{send.message_id}",
            label=f"{platform or 'messaging'}: message",
            status=STATUS_RUNNING,
            source_lane=LANE_DURABLE,
            persona_id=persona_id,
            persona_instance_id=instance_id,
            session_id=send.root_session_id,
            started_at=str(send.queued_at or ""),
            elapsed_seconds=elapsed_seconds(_epoch(send.queued_at), now=self.now),
            cancellable=send.on_owner,
            extra={"platform": platform, "chat_id": bounded_operator_text(block.get("chat_id"), limit=80),
                   "thread_id": block.get("thread_id"), "phase": "queued" if send.queued else "running"},
        )


def _collect_messaging_turns(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The messaging-turn lane's collector: one :class:`MessagingTurnLane` pass."""

    return MessagingTurnLane(now=now, accountant=accountant).collect()
