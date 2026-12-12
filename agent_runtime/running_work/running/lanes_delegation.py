"""The background-delegation lane, keyed on a chat session's durable store."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any
from agent_runtime.vocabulary import ProcessIdentity, ProjectionAccountant, same_process
from agent_runtime.running_work.running.builds.vocabulary import OUTCOME_LOST
from agent_runtime.running_work.running.ended import (
    MAX_ENDED_ROWS_PER_LANE,
    OUTCOME_BY_DELEGATION_STATE,
    ended_since,
    mark_ended,
)
from agent_runtime.running_work.running.ownership import _head_home, _owner_of
from agent_runtime.running_work.running.rows import (
    LanePass,
    _iso,
    _module,
    _progress,
    _source,
    _stale_thresholds,
    _store_unreadable,
    bounded_operator_text,
    elapsed_seconds,
    work_row,
)
from agent_runtime.running_work.running.vocabulary import (
    DELEGATION_STATE_FINALIZING,
    KIND_DELEGATION,
    LANE_DURABLE,
    LANE_LIVE,
    SOURCE_OK,
    SOURCE_UNAVAILABLE,
    STATUS_COMPLETED,
    STATUS_ERROR,
    STATUS_FINALIZING,
    STATUS_RUNNING,
    STATUS_STALLED,
    STATUS_STALLING,
    STATUS_UNKNOWN,
    _STATE_DB_FILENAME,
)

__layer__ = "lanes"
__all__ = ["DELEGATION_RECORD_RUNNING", "DELEGATION_STATUS_BY_RECORD", "DelegationLane"]


#: The delegation store's own record words (upstream ``agent.subagents.background``'s
#: ``status`` / ``state`` values) mapped onto the shared status vocabulary — the
#: table :func:`_delegation_status` reads. ``running`` is deliberately NOT a key:
#: it is the one word whose verdict needs the progress token (running vs stalled),
#: so it is read by name below. A word in neither is ``unknown``, never a guess.
DELEGATION_STATUS_BY_RECORD: Mapping[str, str] = MappingProxyType(
    {
        "stalled": STATUS_STALLED,
        "stalling": STATUS_STALLING,
        "finalizing": STATUS_FINALIZING,
        "completed": STATUS_COMPLETED,
        "ok": STATUS_COMPLETED,
        "success": STATUS_COMPLETED,
        "error": STATUS_ERROR,
        "failed": STATUS_ERROR,
        "interrupted": STATUS_ERROR,
    }
)
#: The delegation record's in-flight word. The same spelling as this package's
#: ``STATUS_RUNNING`` and the turn journal's ``TURN_STATE_RUNNING``, but a
#: different question: what the delegation STORE wrote, not what the row says.
DELEGATION_RECORD_RUNNING = "running"



def _delegation_status(
    record: dict[str, Any], *, idle_stale: float, in_tool_stale: float
) -> str:
    """Map a delegation record onto the shared status vocabulary.

    The stale monitor sweeps every 30s, so a child can be frozen well past the
    threshold while its record still reads ``running``. Deriving the verdict
    from the progress token here — the same token and the same thresholds the
    monitor uses — means the projection never shows ``running`` for something
    that demonstrably stopped progressing.
    """

    raw = str(record.get("status") or record.get("state") or "").strip().lower()
    verdict = DELEGATION_STATUS_BY_RECORD.get(raw)
    if verdict is not None:
        return verdict
    if raw != DELEGATION_RECORD_RUNNING:
        return STATUS_UNKNOWN

    quiet = record.get("seconds_since_progress")
    if isinstance(quiet, (int, float)):
        threshold = in_tool_stale if record.get("in_tool") else idle_stale
        if float(quiet) >= threshold:
            return STATUS_STALLED
    return STATUS_RUNNING



class DelegationLane(LanePass):
    """Durable ``async_delegations`` rows, enriched from the live record map.

    The durable read opens the database only when the file already exists and
    never runs DDL: this projection must not be the thing that CREATES a
    ``state.db`` (or upgrades its schema) as a side effect of an operator
    reading a HUD.

    Phases, named as the terminal lane's are (the same shape):
    :meth:`read_durable` → :meth:`durable_row` per record → :meth:`enrich_live`
    (:meth:`live_row` per live record) → :meth:`LanePass.finish`.
    """

    kind = KIND_DELEGATION

    def __init__(self, *, now: float, accountant: ProjectionAccountant | None) -> None:
        super().__init__(now=now, accountant=accountant)
        self.rows: dict[str, dict[str, Any]] = {}
        self.idle_stale, self.in_tool_stale = _stale_thresholds()
        self.lane = LANE_DURABLE
        self.live_error = ""

    def collect(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        head, _provenance = _head_home()
        if head is None:
            return [], _source(SOURCE_UNAVAILABLE, lane=LANE_DURABLE, reason="home_unresolved")

        db_path = head / _STATE_DB_FILENAME
        # Whether `state.db` exists yet is deliberately NOT reported. It is a
        # filesystem observation rather than a fact about work, and — uniquely
        # corrosive — it was one this very projection used to perturb: the
        # chat-turn lane's import chain CREATED the file through the tool
        # singleton's constructor (retired — see the module docstring), so build 1
        # and build 2 of the same process would disagree about it. Keeping the
        # fact off the wire remains correct regardless: storage layout is not
        # lane health.
        if db_path.exists():
            fetched, refusal = self.read_durable(db_path)
            if refusal is not None:
                return [], refusal
            for record in fetched:
                self.durable_row(record)
            for record in self.read_ended(db_path):
                self.ended_row(record)
        self.enrich_live()
        return (
            self.finish(list(self.rows.values())),
            _source(SOURCE_OK, lane=self.lane, live_enrichment_error=self.live_error),
        )

    def read_durable(self, db_path: Path) -> tuple[list[Any], dict[str, Any] | None]:
        """The in-flight rows, read-only, or a typed ``unavailable`` source entry."""

        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        except Exception as exc:
            return [], _store_unreadable(exc)
        try:
            cursor = conn.execute(
                """SELECT delegation_id, origin_session, parent_session_id, state,
                          dispatched_at, owner_pid, owner_started_at, task_json
                   FROM async_delegations
                   WHERE state IN ('running','finalizing')"""
            )
            return cursor.fetchall(), None
        except sqlite3.OperationalError as exc:
            # A state.db that predates the delegation table is a store with no
            # delegations, not an unreadable store — the same answer as a table
            # with no rows. Same ruling as the absent checkpoint: schema layout
            # is not lane health.
            if "no such table" not in str(exc).lower():
                return [], _store_unreadable(exc)
            return [], None
        except Exception as exc:
            return [], _store_unreadable(exc)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def read_ended(self, db_path: Path) -> list[Any]:
        """Delegations that settled inside the retention window, newest first (D2); fail-safe: none."""

        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        except Exception:
            return []
        try:
            return conn.execute(
                """SELECT delegation_id, origin_session, parent_session_id, state,
                          dispatched_at, owner_pid, owner_started_at, task_json, completed_at
                   FROM async_delegations
                   WHERE state NOT IN ('running','finalizing') AND completed_at >= ?
                   ORDER BY completed_at DESC LIMIT ?""",
                (ended_since(self.now), MAX_ENDED_ROWS_PER_LANE),
            ).fetchall()
        except Exception:  # an older store or a busy one: the running rows still stand
            return []
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def ended_row(self, record: tuple[Any, ...]) -> None:
        """A settled delegation's row: its outcome and end stamp, no Stop, no owner-PID check."""

        *head, completed_at = record
        delegation_id = bounded_operator_text(head[0], limit=200)
        if not delegation_id or f"{KIND_DELEGATION}:{delegation_id}" in self.rows:
            return
        self.durable_row(tuple(head), ended=True)
        row = self.rows.get(f"{KIND_DELEGATION}:{delegation_id}")
        if row is not None:
            started = head[4]
            mark_ended(row, outcome=OUTCOME_BY_DELEGATION_STATE.get(str(head[3] or "").lower(), OUTCOME_LOST),
                       finished=float(completed_at) if isinstance(completed_at, (int, float)) else None,
                       started=float(started) if isinstance(started, (int, float)) else None)

    def durable_row(self, record: tuple[Any, ...], *, ended: bool = False) -> None:
        (
            delegation_id,
            origin_session,
            parent_session_id,
            state,
            dispatched_at,
            owner_pid,
            owner_started_at,
            task_json,
        ) = record
        delegation_id = bounded_operator_text(delegation_id, limit=200)
        if not delegation_id:
            return
        self.consider()
        verdict = None if ended else same_process(owner_pid, owner_started_at)
        verified = verdict is ProcessIdentity.VERIFIED
        if verdict is ProcessIdentity.DEAD:
            # The owning process is gone. ``recover_abandoned_delegations``
            # is the authority that reclassifies these; reporting them as
            # running here would contradict it.
            self.drop(
                "owner_exited",
                entity_id=delegation_id,
                detail="delegation owner process no longer exists",
                by_design=True,
            )
            return
        if verdict is ProcessIdentity.RECYCLED:
            self.drop(
                "pid_recycled",
                entity_id=delegation_id,
                detail="owner PID was recycled",
                by_design=True,
            )
            return
        try:
            task = json.loads(task_json or "{}")
        except Exception:
            task = {}
        goal = task.get("goal") if isinstance(task, dict) else ""
        status = (
            STATUS_FINALIZING
            if str(state or "") == DELEGATION_STATE_FINALIZING
            else (STATUS_RUNNING if verified else STATUS_UNKNOWN)
        )
        session_id = bounded_operator_text(parent_session_id or origin_session, limit=200)
        owner_persona, owner_instance = _owner_of(session_id, memo=self.owners)
        durable = work_row(
            kind=KIND_DELEGATION,
            stable_id=delegation_id,
            label=bounded_operator_text(goal, limit=160) or delegation_id,
            status=status,
            source_lane=LANE_DURABLE,
            pid=owner_pid,
            pid_verified=verified,
            persona_id=owner_persona,
            persona_instance_id=owner_instance,
            session_id=session_id,
            started_at=_iso(dispatched_at),
            elapsed_seconds=elapsed_seconds(
                float(dispatched_at) if isinstance(dispatched_at, (int, float)) else None,
                now=self.now,
            ),
            # No progress token survives a process boundary — say so rather
            # than emitting zeros that would read as "idle".
            progress=_progress(available=False),
            cancellable=True,
        )
        self.rows[durable["work_id"]] = durable

    def enrich_live(self) -> None:
        mod = _module("agent.subagents.background")
        if mod is None:
            return
        try:
            live_records = mod.list_async_delegations()
            # Same rule as the terminal lane: rows prove ownership, residency
            # does not.
            if live_records:
                self.lane = LANE_LIVE
            for record in live_records:
                self.live_row(record)
        except Exception as exc:
            self.live_error = type(exc).__name__

    def live_row(self, record: Any) -> None:
        if not isinstance(record, dict):
            return
        delegation_id = bounded_operator_text(record.get("delegation_id"), limit=200)
        if not delegation_id:
            return
        status = _delegation_status(
            record, idle_stale=self.idle_stale, in_tool_stale=self.in_tool_stale
        )
        work_id = f"{KIND_DELEGATION}:{delegation_id}"
        if status in {STATUS_COMPLETED, STATUS_ERROR}:
            # An ended row the store already settled stays (D2); a running row the store has not
            # settled yet leaves until the store's own settle lists it as ended.
            if self.rows.get(work_id, {}).get("finished_at"):
                return
            if self.rows.pop(work_id, None) is not None:
                self.drop(
                    "delegation_settled",
                    entity_id=delegation_id,
                    detail="live record reports a terminal status",
                    by_design=True,
                )
            return
        existing = self.rows.get(work_id)
        if existing is None:
            existing = self.rows[work_id] = self._live_only_row(record, delegation_id, status)
        else:
            existing["source_lane"] = LANE_LIVE
            existing["status"] = status
            if not existing.get("label") or existing["label"] == delegation_id:
                existing["label"] = (
                    bounded_operator_text(record.get("goal"), limit=160) or delegation_id
                )
        existing["progress"] = _progress(
            api_calls=_first_child_api_calls(record),
            in_tool=record.get("in_tool"),
            seconds_since_progress=record.get("seconds_since_progress"),
            available=True,
        )

    def _live_only_row(self, record: dict[str, Any], delegation_id: str, status: str) -> dict[str, Any]:
        """A delegation the live map holds and the durable store did not list."""

        self.consider()
        dispatched = record.get("dispatched_at")
        session_id = bounded_operator_text(
            record.get("parent_session_id") or record.get("session_key"),
            limit=200,
        )
        owner_persona, owner_instance = _owner_of(session_id, memo=self.owners)
        return work_row(
            kind=KIND_DELEGATION,
            stable_id=delegation_id,
            label=bounded_operator_text(record.get("goal"), limit=160) or delegation_id,
            status=status,
            source_lane=LANE_LIVE,
            persona_id=owner_persona,
            persona_instance_id=owner_instance,
            session_id=session_id,
            started_at=_iso(dispatched),
            elapsed_seconds=elapsed_seconds(
                float(dispatched) if isinstance(dispatched, (int, float)) else None,
                now=self.now,
            ),
            cancellable=True,
        )


def _first_child_api_calls(record: dict[str, Any]) -> Any:
    """The first child's ``api_calls`` off a live record, else None."""

    activity = record.get("children_activity")
    if isinstance(activity, list) and activity and isinstance(activity[0], dict):
        return activity[0].get("api_calls")
    return None


def _collect_delegations(
    *, now: float, accountant: ProjectionAccountant | None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The delegation lane's collector: one :class:`DelegationLane` pass."""

    return DelegationLane(now=now, accountant=accountant).collect()
