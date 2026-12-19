"""The running-now projection and its row lookup: the collector table, ``build_running_work``, the list, the
row lookup and the work-id split."""

from __future__ import annotations

import time
from typing import Any

from agent_runtime.vocabulary import ProjectionAccountant

from agent_runtime.running_work.running.lanes_build import _collect_builds
from agent_runtime.running_work.running.lanes_chat_turn import _collect_chat_turns
from agent_runtime.running_work.running.lanes_delegation import _collect_delegations
from agent_runtime.running_work.running.lanes_dispatch import _collect_dispatches
from agent_runtime.running_work.running.lanes_process import _collect_background_tool_calls, _collect_cron, _collect_mcp_jobs, _collect_terminal
from agent_runtime.running_work.running.lanes_messaging import _collect_messaging_turns
from agent_runtime.running_work.running.lanes_schedule import _collect_scheduled_turns
from agent_runtime.running_work.running.approval_presence import pending_approvals
from agent_runtime.running_work.running.ownership import _ambient_context
from agent_runtime.running_work.running.rows import _source
from agent_runtime.running_work.running.vocabulary import KIND_BUILD, KIND_CHAT_TURN, KIND_CRON_JOB, KIND_DELEGATION, KIND_DISPATCH, KIND_MCP_JOB, KIND_MESSAGING_TURN, KIND_SCHEDULED_TURN, KIND_TERMINAL, KIND_TOOL_CALL, RUNNING_WORK_KINDS, SOURCE_OK, SOURCE_UNAVAILABLE, STATUS_VALUES

__layer__ = "lanes"

__all__ = [
    "_COLLECTORS",
    "UnknownWorkKind",
    "build_running_work",
    "find_work_row",
    "running_counts",
    "running_work_listing",
    "split_work_id",
]


_COLLECTORS = (
    (KIND_TERMINAL, _collect_terminal, True),
    (KIND_DELEGATION, _collect_delegations, True),
    (KIND_CHAT_TURN, _collect_chat_turns, True),
    (KIND_DISPATCH, _collect_dispatches, True),
    (KIND_MCP_JOB, _collect_mcp_jobs, True),
    (KIND_TOOL_CALL, _collect_background_tool_calls, True),
    (KIND_SCHEDULED_TURN, _collect_scheduled_turns, True),
    (KIND_MESSAGING_TURN, _collect_messaging_turns, True),
    # AFTER the terminal lane: it reclassifies the frame's terminal rows in place.
    (KIND_BUILD, _collect_builds, True),
    (KIND_CRON_JOB, _collect_cron, True),
)


def build_running_work(
    accountant: ProjectionAccountant | None = None,
) -> dict[str, Any]:
    """The ``running_work`` projection: rows + per-source health + counts + ambient.

    Never raises. A lane that blows up in an unforeseen way still yields an
    ``unavailable`` source entry, because a projection that can crash the
    snapshot build is worse than one that admits a blind spot.

    ``rows`` / ``sources`` / ``counts`` are CONTRACT. ``ambient`` is not: it is
    machine-local context (see :func:`_ambient_context`), carried in its own
    named block precisely so it can never again be concatenated into a field a
    consumer branches on.
    """

    now = time.time()
    rows: list[dict[str, Any]] = []
    sources: dict[str, Any] = {}

    for name, collector, takes_now in _COLLECTORS:
        kwargs: dict[str, Any] = {"now": now, "accountant": accountant} if takes_now else {"accountant": accountant}
        if getattr(collector, "takes_frame_rows", False):
            # The build lane edits the frame so far IN PLACE (terminal → build), one producer step.
            kwargs["frame_rows"] = rows
        try:
            lane_rows, source = collector(**kwargs)
        except Exception as exc:  # a lane must never break the frame
            lane_rows, source = [], _source(
                SOURCE_UNAVAILABLE,
                reason="collector_failed",
                detail=type(exc).__name__,
            )
        rows.extend(lane_rows)
        sources[name] = source

    return {
        "rows": rows,
        "sources": sources,
        "counts": running_counts(rows, sources),
        "ambient": _ambient_context(),
        # Each pending approval of this process's chats (RT-FU-A-PENDING-APPROVAL-ARRIVES-AS-AN-UPDATE).
        "pending_approvals": pending_approvals(),
    }


def running_counts(rows: list[dict[str, Any]], sources: dict[str, Any]) -> dict[str, int]:
    """``{total, <status>: n for each status present, unavailable_sources}`` over exactly ``rows``: the one
    count the projection, the list (its kind-filtered rows) and the scoped read (its scope's rows) answer."""

    counts = {"total": len(rows)}
    for status in STATUS_VALUES:
        matched = sum(1 for row in rows if row.get("status") == status)
        if matched:
            counts[status] = matched
    counts["unavailable_sources"] = sum(
        1 for entry in sources.values() if isinstance(entry, dict) and entry.get("status") != SOURCE_OK
    )
    return counts


def find_work_row(work_id: str) -> dict[str, Any] | None:
    """The single row matching ``work_id``, or None."""

    target = str(work_id or "").strip()
    if not target:
        return None
    for row in build_running_work().get("rows") or []:
        if row.get("work_id") == target:
            return row
    return None


def split_work_id(work_id: str) -> tuple[str, str]:
    """``("terminal", "sess-1")`` for ``"terminal:sess-1"``; ``("", "")`` if malformed.

    Split on the FIRST colon only — session ids and job ids may contain them.
    """

    text = str(work_id or "").strip()
    kind, sep, stable = text.partition(":")
    if not sep or kind not in RUNNING_WORK_KINDS or not stable:
        return "", ""
    return kind, stable


class UnknownWorkKind(ValueError):
    """A ``kind`` filter that names no running-now kind; ``supported`` lists those that exist."""

    def __init__(self, kind: str):
        super().__init__(f"unknown work kind {kind!r}")
        self.kind = kind
        self.supported = list(RUNNING_WORK_KINDS)


def running_work_listing(*, kind: str = "", limit: int | None = None, sort: str | None = None) -> dict[str, Any]:
    """``harness work list`` / ``runtime.work.running.list``: the running-now list envelope, ONE builder.

    The stage42 list envelope of the projection's rows (filtered by ``kind``, sorted by ``sort``, cut
    at ``limit`` with ``truncated``), plus the per-source health (``sources``), ``counts``, the
    projection's ``ambient`` block when it published one, and the accountant's ``completeness``.
    Raises :class:`UnknownWorkKind` for a kind no lane produces.
    """

    from agent_runtime.vocabulary import list_envelope, sort_rows

    kind = str(kind or "").strip()
    if kind and kind not in RUNNING_WORK_KINDS:
        raise UnknownWorkKind(kind)
    # The snapshot lane accounts its drops through the parity envelope; the list
    # accounts the same rows (exited PIDs, recycled PIDs, capped lanes) the same way.
    accountant = ProjectionAccountant("running_work")
    projection = build_running_work(accountant)
    rows = [row for row in projection["rows"] if not kind or row.get("kind") == kind]
    # Counted before the limit cut: a truncated list still says how much of its kind is running.
    # MUTATION: count projection["rows"] here and test_a_kind_filtered_list_counts_only_its_kind reddens.
    counts = running_counts(rows, projection["sources"])
    rows = sort_rows(rows, sort)
    truncated = False
    if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0 and len(rows) > limit:
        rows, truncated = rows[:limit], True
    envelope = list_envelope("running_work", rows, truncated=truncated)
    # Health rides the SAME envelope as the rows: a reader of the rows without it
    # would read an unreadable lane as "nothing running".
    envelope["sources"] = projection["sources"]
    envelope["counts"] = counts
    # A diagnostic, attached only when published and never defaulted.
    ambient = projection.get("ambient")
    if isinstance(ambient, dict):
        envelope["ambient"] = ambient
    envelope["completeness"] = accountant.summary()
    return envelope
