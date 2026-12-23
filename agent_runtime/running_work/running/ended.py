"""Agent work that ended a moment ago: the retention window, the outcome words and the one
marker every agent lane applies to a row it keeps after the work settled.

RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE (review w1118a.58 D2): a chat turn, a
delegation or a background terminal (an agent request's ended turn is its chat turn's row) that ended stays on the projection
for :data:`ENDED_RETENTION_SECONDS` — status ``completed`` (it finished) or ``error`` (it failed,
was stopped or was lost), its ``outcome`` and ``finished_at``, never a Stop — so Eternia's
Finished section reads one answer that survives an Eternia restart. The runtime is the one place that knows a row ended and how; a row that merely
vanishes cannot say stopped from done.

The outcome words are ``running.vocabulary``'s: one vocabulary for "how did
this end" on the whole wire. Each lane reads its own store's words through one table here.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from agent_runtime.running_work.running.rows import _iso
from agent_runtime.running_work.running.vocabulary import (
    FINISHED_RECORD_TTL_SECONDS,
    KIND_CHAT_TURN,
    KIND_DELEGATION,
    KIND_TERMINAL,
    OUTCOME_FAILED,
    OUTCOME_LOST,
    OUTCOME_STOPPED,
    OUTCOME_SUCCEEDED,
    STATUS_COMPLETED,
    STATUS_ERROR,
)

__layer__ = "policy"


#: How long ended agent work stays listed (``vocabulary.FINISHED_RECORD_TTL_SECONDS``, 30 min).
ENDED_RETENTION_SECONDS = FINISHED_RECORD_TTL_SECONDS
#: Per-lane bound on ended rows, newest first, so ended work never crowds running work out of
#: the lane's own cap (``vocabulary._MAX_ROWS_PER_SOURCE``).
MAX_ENDED_ROWS_PER_LANE = 50

#: The kinds whose lanes keep ended rows.
ENDED_KINDS = frozenset({KIND_CHAT_TURN, KIND_DELEGATION, KIND_TERMINAL})


#: The delegation store's settled record words (``agent.subagents.background``) → outcome.
OUTCOME_BY_DELEGATION_STATE: Mapping[str, str] = MappingProxyType({
    "completed": OUTCOME_SUCCEEDED,
    "ok": OUTCOME_SUCCEEDED,
    "success": OUTCOME_SUCCEEDED,
    "interrupted": OUTCOME_STOPPED,
    "cancelled": OUTCOME_STOPPED,
    "error": OUTCOME_FAILED,
    "failed": OUTCOME_FAILED,
    "unknown": OUTCOME_LOST,
})
#: A terminal receipt's ``completion_reason`` (``terminal_backends.process_registry.ProcessSession``) → outcome;
#: ``exited`` and ``already_exited`` are decided by the exit code (:func:`terminal_outcome`).
OUTCOME_BY_COMPLETION_REASON: Mapping[str, str] = MappingProxyType({
    "killed": OUTCOME_STOPPED,
    "lost": OUTCOME_LOST,
    "failed_start": OUTCOME_FAILED,
})


def ended_since(now: float) -> float:
    """The epoch before which ended work has left the projection."""

    return now - ENDED_RETENTION_SECONDS


def delegation_outcome(state: Any, result_json: Any) -> str:
    """A settled delegation's outcome. The store writes ``error`` for a batch nobody finished, also when a person
    stopped every task of it; each task's own status says which. One the stall monitor stopped reads the same there
    and carries its stall, and one that is waiting to be resumed was not stopped: both stay failed."""

    outcome = OUTCOME_BY_DELEGATION_STATE.get(str(state or "").lower(), OUTCOME_LOST)
    if outcome != OUTCOME_FAILED:
        return outcome
    try:
        result = json.loads(result_json or "{}")
    except (TypeError, ValueError):
        return outcome
    if not isinstance(result, dict) or "stall_grace_seconds" in result:
        return outcome
    tasks = result["results"] if isinstance(result.get("results"), list) else [result]
    # MUTATION: ask ``any`` and test_a_stopped_helper_reads_stopped's half-crashed batch reads stopped.
    if not tasks or not all(isinstance(task, dict) and task.get("status") == "interrupted" for task in tasks):
        return outcome
    from agent.subagents.auto_resume import waiting_on_resume

    return outcome if any(waiting_on_resume(task) for task in tasks) else OUTCOME_STOPPED


def terminal_outcome(completion_reason: Any, exit_code: Any) -> str:
    """A finished background process's outcome: how it ended, else its exit code."""

    named = OUTCOME_BY_COMPLETION_REASON.get(str(completion_reason or ""))
    if named is not None:
        return named
    if isinstance(exit_code, int) and not isinstance(exit_code, bool):
        return OUTCOME_SUCCEEDED if exit_code == 0 else OUTCOME_FAILED
    return OUTCOME_LOST


def mark_ended(
    row: dict[str, Any], *, outcome: str, finished: float | None, started: float | None = None
) -> dict[str, Any]:
    """Turn a lane's row into an ended one, in place: status, ``outcome``, ``finished_at``, no Stop.

    ``completed`` only for work that finished; anything else that ended is ``error`` with its
    outcome saying which (stopped, failed, lost). ``elapsed_seconds`` is the work's own span when
    both ends are known, never a clock still running.
    """

    row["status"] = STATUS_COMPLETED if outcome == OUTCOME_SUCCEEDED else STATUS_ERROR
    row["outcome"] = outcome
    row["finished_at"] = _iso(finished)
    row["cancellable"] = False
    if finished is not None and started is not None:
        row["elapsed_seconds"] = int(max(0.0, finished - started))
    return row


def is_ended(row: dict[str, Any]) -> bool:
    """Whether a row is ended agent work :func:`mark_ended` marked (the cancel door refuses it)."""

    return row.get("kind") in ENDED_KINDS and bool(row.get("finished_at")) and bool(row.get("outcome"))
