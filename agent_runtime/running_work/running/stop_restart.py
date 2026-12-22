"""The operator's Stop of a running row: the row a verb issued at a moment is aimed at (the replay
guard) and ``stop_running``."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agent_runtime.running_work.running.cancel import cancel_work, ended_on_the_owner
from agent_runtime.running_work.running.surface import find_work_row
from agent_runtime.vocabulary import parse_iso_utc

__layer__ = "lanes"

__all__ = [
    "TARGET_NOT_FOUND",
    "TARGET_SUPERSEDED",
    "stop_running",
    "target_work_row",
]


def _cancel_is_superseded(issued_at: str, started_at: str) -> bool:
    """Replay guard. A cancel issued BEFORE this work started cannot have been
    aimed at it: work ids are stable per spawn, so a retried/queued command
    arriving after the original target died and a new one took its place would
    otherwise kill the wrong thing. Superseding is the same ruling the active
    realm/workspace writes make with --issued-at. An unparseable stamp on
    either side never supersedes."""

    if not (issued_at and started_at):
        return False
    issued, started = parse_iso_utc(issued_at), parse_iso_utc(started_at)
    return issued is not None and started is not None and issued < started


#: Why a Stop names no row it may act on (``refused``'s ``code``).
TARGET_NOT_FOUND = "not_found"
TARGET_SUPERSEDED = "stale_revision"


def target_work_row(work_id: str, issued_at: str = "") -> tuple[dict[str, Any] | None, str]:
    """The running row a Stop issued at ``issued_at`` is aimed at, and ``""``; or why it names none:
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


def stop_running(work_id: str, *, issued_at: str = "", reason: str = "operator_cancel",
                 sees: Callable[[dict[str, Any]], bool] | None = None) -> dict[str, Any]:
    """Stop what ``work_id`` names now (``runtime.work.cancel``): :func:`cancel_work`'s answer, or ``status:
    refused`` with the :func:`target_work_row` ``code``, ``work_id`` and the row's ``started_at``. ``sees``: a paired
    account's rule (``build_running_work``)."""

    row, refused = target_work_row(work_id, issued_at)
    if refused == TARGET_NOT_FOUND and (over := ended_on_the_owner(work_id, sees)) is not None:
        return over
    if refused:
        return _refused(refused, work_id, row)
    return cancel_work(row["work_id"], reason=reason)
