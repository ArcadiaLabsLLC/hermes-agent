"""The ``scheduled_turn`` lane — a scheduler fire from the moment it queues until its turn settles.

RT-SCHEDULE-TURN-RUNNING-WORK (RULED 2026-10-18: a scheduled fire is a new kind ``scheduled_turn``, not
``cron_job``). A fire of ``work_store/serve_scheduler.py::ServeTickScheduler`` is one lent run of the agent's chat on its
session owner whose origin names its schedule, until that is over. ``phase`` says whether the turn waits for its chat
(``queued``) or runs (``running``); while it runs the chat-turn lane also carries the turn itself, which names this row
as its parent wherever both are answered (:func:`link_turns_to_their_runs`).
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from agent_runtime.turn_requests import scheduled_sends
from agent_runtime.vocabulary import ProjectionAccountant

from agent_runtime.running_work.running.ownership import _owner_of
from agent_runtime.vocabulary import bounded_operator_text
from agent_runtime.running_work.running.rows import LanePass, _source, elapsed_seconds, work_id_of, work_row
from agent_runtime.running_work.running.vocabulary import KIND_SCHEDULED_TURN, LANE_DURABLE, SOURCE_OK, SOURCE_UNAVAILABLE, STATUS_RUNNING

__layer__ = "lanes"
__all__ = ["SENT_AS", "ScheduledTurnLane", "_collect_scheduled_turns", "link_turns_to_their_runs", "unnamed_scheduled_run",
           "without_absent_runs"]

#: On a chat turn's row until the rows are put together: the id its message's row has if a schedule sent it. It may name
#: the schedule, so no answer carries it.
SENT_AS = "sent_as"


def unnamed_scheduled_run(row: dict[str, Any]) -> dict[str, Any]:
    """*row* for a reader of its chat who may not see the schedule: its ids carry the schedule's key too, and nobody
    who may not see it may stop it."""

    named = hashlib.sha256(str(row["work_id"]).encode("utf-8")).hexdigest()[:16]
    return {**row, "work_id": work_id_of(KIND_SCHEDULED_TURN, named), "label": "a scheduled run", "cancellable": False,
            "schedule_key": None, "fire": None, "work_request": None}


def link_turns_to_their_runs(rows: list[dict[str, Any]], runs: dict[str, str]) -> None:
    """Gives each chat turn that a schedule started its run's row as ``parent_work_id``. ``runs``: the scheduled rows of
    the answer, ``{id: the id its reader sees}``."""

    for row in rows:
        sent_as = row.pop(SENT_AS, None)
        # MUTATION: link without asking ``runs`` and a turn a person started names a run that is not there.
        if sent_as in runs:
            row["parent_work_id"] = runs[sent_as]


def without_absent_runs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """*rows* without the links to a scheduled run that a filter or a cut left out of them."""

    here = {row.get("work_id") for row in rows}
    return [{key: value for key, value in row.items() if key != "parent_work_id"}
            if (parent := str(row.get("parent_work_id") or "")).startswith(f"{KIND_SCHEDULED_TURN}:") and parent not in here
            else row for row in rows]


def _epoch(stamp: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(stamp)).timestamp()
    except (TypeError, ValueError):
        return None


class ScheduledTurnLane(LanePass):
    """Durable: the lent runs whose origin carries ``schedule``."""

    kind = KIND_SCHEDULED_TURN

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        try:
            rows = [self.row(*send) for send in scheduled_sends()]
        except OSError as exc:
            return [], _source(SOURCE_UNAVAILABLE, lane=LANE_DURABLE, reason="store_unreadable",
                               detail=type(exc).__name__)
        return self.finish(rows), _source(SOURCE_OK, lane=LANE_DURABLE)

    def row(self, root: str, message_id: str, schedule: Any, origin: dict[str, Any], queued_at: str, queued: bool) -> dict[str, Any]:
        self.consider()
        key = bounded_operator_text(schedule, limit=120)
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
