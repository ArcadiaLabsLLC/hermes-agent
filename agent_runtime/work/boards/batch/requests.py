"""One console batch request: authorized, scoped to the workspace its ``owner`` names, run by ``landing``.

The work half of ``runtime.batch.status | land | approve`` (``rpc_methods/batch.py`` is the method: it calls
:func:`batch_request` and shapes a refusal). ``batch_id`` is the task's id; a bad one refuses ``Reason.INVALID``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE, authority_refusal
from agent_runtime.work.boards.batch import landing
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["BATCH_OPERATIONS", "BATCH_VERSION", "batch_request"]

BATCH_VERSION = 1


def _batch_id(params: Mapping[str, Any]) -> str:
    """The task's row id: it names git branches and worktrees, so only a row id's shape passes."""

    from agent_runtime.work.boards.model import text
    from agent_runtime.work.boards.work_store.grammar.rows import ID_SHAPE

    batch_id = text(params.get("batch_id"), maximum=256)
    if not ID_SHAPE.match(batch_id):
        raise WorkRefused(Reason.INVALID, "batch_id is a task's row id")
    return batch_id


#: operation → what it runs for one workspace; the result's wire.
_OPS: dict[str, Callable[[str, Mapping[str, Any]], dict[str, Any]]] = {
    "status": lambda ws, p: landing.status(ws, None if p.get("batch_id") is None else _batch_id(p)),
    "land": lambda ws, p: {"batch": landing.land(ws, _batch_id(p))},
    "approve": lambda ws, p: {"batch": landing.approve(ws, _batch_id(p))},
}
BATCH_OPERATIONS = tuple(_OPS)


def batch_request(operation: str, params: Mapping[str, Any], authority: Any,
                  reads: Callable[[str], bool | None] | None = None) -> dict[str, Any]:
    """Authorize (*authority* is the serve's ``AuthorizedCaller``, asked here again), resolve the workspace from ``owner``, run ``operation``; the reply body.

    What ``runtime.batch.<operation>`` answers: the serve method checks nothing more, calls this and shapes a
    :class:`WorkRefused` into its error. ``reads``: as ``boards.service.work_request`` takes it."""

    from agent_runtime.install_roots import read_install_identity
    from agent_runtime.install_roots import store_root
    from agent_runtime.work.boards.model import WorkScope, text
    from agent_runtime.work.boards.work_store.accounts_own import refuse_a_board_it_may_not_read
    from agent_runtime.work.boards.work_store.board import workspace_ids
    from agent_runtime.work.boards.work_store.worktrees import git_shipped

    if authority_refusal(authority, method="runtime.batch." + operation, tier=TIER_CONSOLE) is not None:
        raise WorkRefused(Reason.DENIED)
    install = read_install_identity(store_root()).install_id
    if not install:
        raise WorkRefused(Reason.UNAVAILABLE)
    if text(params.get("install_id")) != install:
        raise WorkRefused(Reason.OWNER_CHANGED)
    if not git_shipped():
        raise WorkRefused(Reason.GIT_UNAVAILABLE, "git is switched off in this bundle")
    owner = text(params.get("owner"))
    scope = next((WorkScope(install, ws) for ws in workspace_ids() if WorkScope(install, ws).owner == owner), None)
    refuse_a_board_it_may_not_read(scope, reads)
    body = _OPS[operation](scope.workspace_id, params)
    return {"version": BATCH_VERSION, "install_id": install, "owner": scope.owner, **body}
