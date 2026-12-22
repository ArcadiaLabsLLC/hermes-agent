"""The agent-request lane: a request to another agent from the moment it queues until its turn settles.

Row ``RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER``: a request is a QUEUED send on the
target's chat root whose origin carries an ``agent_request`` block (``agent_chat_dispatch.local``); the
send-queue entry lives until the runner has settled the turn, so the entry IS the record, read from any
process, as the ``messaging_turn`` and ``scheduled_turn`` lanes read theirs. ``phase`` says whether the
turn waits for its root (``queued``) or runs (``running``).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.vocabulary import ProjectionAccountant

from agent_runtime.running_work.running.lanes_schedule import _epoch
from agent_runtime.running_work.running.ownership import _owner_of
from agent_runtime.running_work.running.row_context import RowContext
from agent_runtime.vocabulary import bounded_operator_text
from agent_runtime.running_work.running.rows import (
    LanePass,
    _preview,
    _progress,
    _source,
    elapsed_seconds,
    work_row,
)
from agent_runtime.running_work.running.vocabulary import KIND_DISPATCH, LANE_DURABLE, SOURCE_OK, SOURCE_UNAVAILABLE, STATUS_RUNNING

__layer__ = "lanes"
__all__ = ["DispatchLane"]


class DispatchLane(LanePass):
    """Durable: the send-queue entries whose origin carries an ``agent_request`` block."""

    kind = KIND_DISPATCH

    def __init__(self, *, now: float, accountant: ProjectionAccountant | None) -> None:
        super().__init__(now=now, accountant=accountant)
        # instance handle → operator-facing name, resolved AT MOST ONCE per pass (a miss is memoized too).
        self.names: dict[str, str] = {}
        self.context = RowContext()

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        from agent_runtime.running_work.dispatch.agent_chat_dispatch.local import in_flight_requests

        try:
            entries = in_flight_requests()
        except OSError as exc:
            return [], _source(SOURCE_UNAVAILABLE, lane=LANE_DURABLE, reason="store_unreadable",
                               detail=type(exc).__name__)
        return self.finish([self.row(entry) for entry in entries]), _source(SOURCE_OK, lane=LANE_DURABLE)

    def named(self, request: dict[str, Any]) -> str:
        """The target's display name, else its persona id, else ``""``."""

        from agent_runtime.agents import persona_instance_display_name

        persona = bounded_operator_text(request.get("target_persona"), limit=120)
        handle = bounded_operator_text(request.get("target_instance_id"), limit=200)
        if not handle:
            return persona
        if handle not in self.names:
            self.names[handle] = persona_instance_display_name(handle)
        return self.names[handle] or persona

    def row(self, entry: send_queue.QueuedSend) -> dict[str, Any]:
        from agent_runtime.running_work.dispatch.agent_chat_dispatch.local import request_of

        self.consider()
        request = request_of(entry) or {}
        dispatch_id = bounded_operator_text(request.get("dispatch_id"), limit=200)
        target = bounded_operator_text(request.get("target_persona"), limit=120)
        named = self.named(request) or target
        label = bounded_operator_text(request.get("title"), limit=160) or (
            f"{named}: {bounded_operator_text(request.get('ask'), limit=120)}" if named else dispatch_id
        )
        sender = bounded_operator_text(request.get("sender_root"), limit=240)
        sender_persona, sender_instance = _owner_of(sender, memo=self.owners)
        return work_row(
            kind=self.kind,
            stable_id=dispatch_id,
            label=label,
            status=STATUS_RUNNING,
            source_lane=LANE_DURABLE,
            persona_id=target,
            persona_instance_id=bounded_operator_text(request.get("target_instance_id"), limit=200),
            # The SENDER's chat root: the thread the answer is owed to.
            session_id=sender,
            started_at=str(entry.queued_at or ""),
            elapsed_seconds=elapsed_seconds(_epoch(entry.queued_at), now=self.now),
            progress=_progress(available=False),
            tail_preview=_preview(request.get("ask"), self.accountant),
            # Stop is ``cancel._cancel_dispatch`` → ``request_cancel``: the queued entry goes, or the running
            # turn gets its own Stop.
            cancellable=True,
            extra={
                "asked_by": self.context.agent(sender_persona, sender_instance),
                "cwd": None,
                **self.context.workspace(request.get("target_instance_id")),
                "phase": "running" if entry.state == send_queue.STATE_RUNNING else "queued",
            },
        )


def _collect_dispatches(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The dispatch lane's collector: one :class:`DispatchLane` pass."""

    return DispatchLane(now=now, accountant=accountant).collect()
