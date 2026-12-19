"""The operator's Stop and Restart of a running row: the row a verb issued at a moment is aimed at (the replay
guard), ``stop_running`` and ``restart_running``."""

from __future__ import annotations

from datetime import datetime, UTC
from typing import Any

from agent_runtime.running_work.running.cancel import cancel_work
from agent_runtime.running_work.running.surface import find_work_row
from agent_runtime.running_work.running.vocabulary import KIND_BUILD

__layer__ = "lanes"

__all__ = [
    "RESTART_UNSUPPORTED",
    "TARGET_NOT_FOUND",
    "TARGET_SUPERSEDED",
    "restart_running",
    "stop_running",
    "target_work_row",
]


def _stamp_epoch(text: str):
    """Epoch seconds for an ISO stamp; naive input is read as UTC.

    Every `started_at` on this wire carries an offset — the projection
    anchors the process registry's naive LOCAL stamps at its boundary
    precisely so this comparison cannot be made against two different
    frames of reference. Before that, a naive local stamp read as UTC
    landed hours in the FUTURE in any UTC-plus timezone, so a
    legitimate cancel issued seconds ago compared as "earlier than the
    work started" and was refused `stale_revision`. The naive branch
    stays as a defensive fallback for a caller-supplied `--issued-at`
    written without an offset, where UTC is the documented reading.
    """

    raw = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


def _cancel_is_superseded(issued_at: str, started_at: str) -> bool:
    """Replay guard. A cancel issued BEFORE this work started cannot have been
    aimed at it: work ids are stable per spawn, so a retried/queued command
    arriving after the original target died and a new one took its place would
    otherwise kill the wrong thing. Superseding is the same ruling the active
    realm/workspace writes make with --issued-at. An unparseable stamp on
    either side never supersedes."""

    if not (issued_at and started_at):
        return False
    issued_epoch, started_epoch = _stamp_epoch(issued_at), _stamp_epoch(started_at)
    return issued_epoch is not None and started_epoch is not None and issued_epoch < started_epoch


#: Why a Stop or Restart names no row it may act on (``refused``'s ``code``).
TARGET_NOT_FOUND = "not_found"
TARGET_SUPERSEDED = "stale_revision"
RESTART_UNSUPPORTED = "restart_unsupported"


def target_work_row(work_id: str, issued_at: str = "") -> tuple[dict[str, Any] | None, str]:
    """The running row a Stop or Restart issued at ``issued_at`` is aimed at, and ``""``; or why it names none:
    :data:`TARGET_NOT_FOUND` (row ``None``), or :data:`TARGET_SUPERSEDED` with the row it would have hit (the
    replay guard, :func:`_cancel_is_superseded`). The one check the console methods and the argv verb share."""

    row = find_work_row(work_id)
    if row is None:
        return None, TARGET_NOT_FOUND
    if _cancel_is_superseded(str(issued_at or "").strip(), str(row.get("started_at") or "")):
        return row, TARGET_SUPERSEDED
    return row, ""


def _refused(code: str, work_id: str, row: dict[str, Any] | None) -> dict[str, Any]:
    return {"status": "refused", "code": code, "work_id": work_id, "started_at": (row or {}).get("started_at")}


def stop_running(work_id: str, *, issued_at: str = "", reason: str = "operator_cancel") -> dict[str, Any]:
    """Stop what ``work_id`` names now (``runtime.work.cancel``): :func:`cancel_work`'s answer, or ``status:
    refused`` with the :func:`target_work_row` ``code``, ``work_id`` and the row's ``started_at``."""

    row, refused = target_work_row(work_id, issued_at)
    if refused:
        return _refused(refused, work_id, row)
    return cancel_work(row["work_id"], reason=reason)


def restart_running(work_id: str, *, issued_at: str = "") -> dict[str, Any]:
    """Restart the build ``work_id`` names (``runtime.work.restart``): ``builds.control.restart_build``'s answer,
    or ``status: refused`` with a :func:`target_work_row` code or :data:`RESTART_UNSUPPORTED` (not a build)."""

    from agent_runtime.running_work.running.builds.control import restart_build

    row, refused = target_work_row(work_id, issued_at)
    if refused:
        return _refused(refused, work_id, row)
    if row.get("kind") != KIND_BUILD:
        return _refused(RESTART_UNSUPPORTED, work_id, row)
    return restart_build(row)
