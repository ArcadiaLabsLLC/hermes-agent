"""The ``scheduled_turn`` lane — a scheduler fire from the moment it queues until its turn settles.

RT-SCHEDULE-TURN-RUNNING-WORK (RULED 2026-10-18: a scheduled fire is a new kind ``scheduled_turn``, not
``cron_job``). A fire of ``work_store/serve_scheduler.py::ServeTickScheduler`` is a QUEUED send on a chat
root whose origin names its schedule; the send-queue entry exists from the fire until the runner has
recorded the turn's settle and removed it, so the entry IS the durable record — read from any process,
nothing new written. A fire on the session owner is there as its lent run until that is over. ``phase`` says
whether the turn waits for its root (``queued``) or runs (``running``); while it runs the chat-turn lane also
carries the turn itself.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from agent_runtime.chat_turn import chat_root_send_queue as send_queue
from agent_runtime.chat_turn import lent_runs
from agent_runtime.vocabulary import ProjectionAccountant

from agent_runtime.running_work.running.ownership import _owner_of
from agent_runtime.running_work.running.rows import LanePass, _source, bounded_operator_text, elapsed_seconds, work_row
from agent_runtime.running_work.running.vocabulary import KIND_SCHEDULED_TURN, LANE_DURABLE, SOURCE_OK, SOURCE_UNAVAILABLE, STATUS_RUNNING

__layer__ = "lanes"
__all__ = ["ScheduledTurnLane", "_collect_scheduled_turns"]


def _epoch(stamp: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(stamp)).timestamp()
    except (TypeError, ValueError):
        return None


class ScheduledTurnLane(LanePass):
    """Durable: the send-queue entries and the owner's lent runs whose origin carries ``schedule``."""

    kind = KIND_SCHEDULED_TURN

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        try:
            entries = send_queue.entries_from(send_queue.SCHEDULE_ORIGIN_KEY)
        except OSError as exc:
            return [], _source(SOURCE_UNAVAILABLE, lane=LANE_DURABLE, reason="store_unreadable",
                               detail=type(exc).__name__)
        rows = [self.row(entry.root_session_id, entry.client_message_id, entry.args.get(send_queue.ORIGIN_ARG) or {},
                         entry.queued_at, queued=entry.state != send_queue.STATE_RUNNING) for entry in entries]
        # MUTATION: list the queue alone and test_the_switch_alone's fire is nowhere while its owner runs it.
        rows += [self.row(run.root_session_id, run.submission_id, run.origin, None, queued=run.phase == "queued")
                 for run in lent_runs(send_queue.SCHEDULE_ORIGIN_KEY)]
        return self.finish(rows), _source(SOURCE_OK, lane=LANE_DURABLE)

    def row(self, root: str, message_id: str, origin: dict[str, Any], queued_at: Any, *, queued: bool) -> dict[str, Any]:
        self.consider()
        key = bounded_operator_text(origin.get(send_queue.SCHEDULE_ORIGIN_KEY), limit=120)
        persona_id, instance_id = _owner_of(root, memo=self.owners)  # rule 5: one authority
        started = _epoch(origin.get("fired_at")) or _epoch(queued_at)
        return work_row(
            kind=self.kind,
            stable_id=f"{root}/{message_id}",
            label=f"scheduled: {key}",
            status=STATUS_RUNNING,
            source_lane=LANE_DURABLE,
            persona_id=persona_id,
            persona_instance_id=instance_id,
            session_id=root,
            started_at=str(origin.get("fired_at") or queued_at or ""),
            elapsed_seconds=elapsed_seconds(started, now=self.now),
            extra={"schedule_key": key, "fire": bounded_operator_text(origin.get("fire"), limit=160),
                   "phase": "queued" if queued else "running", "work_request": origin.get("work") or None},
        )


def _collect_scheduled_turns(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The scheduled-turn lane's collector: one :class:`ScheduledTurnLane` pass."""

    return ScheduledTurnLane(now=now, accountant=accountant).collect()
