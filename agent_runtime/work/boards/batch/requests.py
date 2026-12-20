"""One console batch request: authorized, scoped to the workspace its ``owner`` names, run on the serve's dispatcher.

The work half of ``runtime.batch.plan | start | status | stop | land | approve | release`` (``rpc_methods/batch.py`` is the
method: it calls :func:`batch_request` and shapes a refusal). The params each operation reads beyond the scope
(``install_id`` plus the opaque ``owner``) are read here; a bad one refuses ``Reason.INVALID``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE, authority_refusal
from agent_runtime.work.boards.work_store.models import fingerprint
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "lanes"
__all__ = ["BATCH_OPERATIONS", "BATCH_VERSION", "batch_request"]

BATCH_VERSION = 1


def _batch_id(params: Mapping[str, Any]) -> str:
    from agent_runtime.work.boards.model import text

    return text(params.get("batch_id"), maximum=64)


def _personas(params: Mapping[str, Any]) -> dict[str, str]:
    from agent_runtime.work.boards.model import text

    raw = params.get("personas") or {}
    if not isinstance(raw, dict):
        raise WorkRefused(Reason.INVALID, "personas is {lane_id: instance_id}")
    return {text(lane, maximum=16): text(who, maximum=256) for lane, who in raw.items()}


def _rows(params: Mapping[str, Any]) -> dict[str, Any]:
    """``rows?`` — ``[[slot, note, id]]``, the chosen set to plan
    (RT-BATCH-PLAN-ROWS); absent: no keyword, so the dispatcher plans every READY row."""

    from agent_runtime.work.boards.model import text
    from agent_runtime.work.boards.work_store.grammar.rows import RowRef

    raw = params.get("rows")
    if raw is None:
        return {}
    if not isinstance(raw, list) or not raw:
        raise WorkRefused(Reason.INVALID, "rows is a non-empty list of [slot, note, id]")
    refs = []
    for item in raw:
        ref = RowRef.of([text(part, maximum=1024) for part in item]) if isinstance(item, list) else None
        if ref is None:
            raise WorkRefused(Reason.INVALID, "a row is [slot, note, id]")
        refs.append(ref)
    return {"rows": tuple(dict.fromkeys(refs))}


def _optional(params: Mapping[str, Any], key: str) -> str | None:
    from agent_runtime.work.boards.model import text

    return None if params.get(key) is None else text(params[key], maximum=256)


#: operation → what it runs on the dispatcher for one workspace; the result's wire.
_OPS: dict[str, Callable[[Any, str, Mapping[str, Any]], dict[str, Any]]] = {
    "plan": lambda d, ws, p: {"plan": d.plan(ws, **_rows(p)).wire()},
    "start": lambda d, ws, p: {"batch": d.start(ws, _batch_id(p), personas=_personas(p), **_rows(p)).wire()},
    "status": lambda d, ws, p: d.status(ws, _optional(p, "batch_id"), principal=p["_principal"], install=p["install_id"]),
    "stop": lambda d, ws, p: d.reviewed_action(ws, p, release=False) if "review_id" in p else
        {"batch": d.stop(ws, _batch_id(p), _optional(p, "lane")).wire()},
    "land": lambda d, ws, p: {"batch": d.land(ws, _batch_id(p), persona=_optional(p, "persona")).wire()},
    "approve": lambda d, ws, p: {"batch": d.approve(ws, _batch_id(p)).wire()},
    "release": lambda d, ws, p: d.reviewed_action(ws, p, release=True),
}
BATCH_OPERATIONS = tuple(_OPS)


def batch_request(operation: str, params: Mapping[str, Any], authority: Any, *, dispatcher: Any = None) -> dict[str, Any]:
    """Authorize (*authority* is the serve's ``AuthorizedCaller``, asked here again), resolve the workspace from ``owner``, run ``operation`` on ``dispatcher``; the reply body.

    What ``runtime.batch.<operation>`` answers: the serve method checks nothing more, calls this and shapes a
    :class:`WorkRefused` into its error."""

    from agent_runtime.install_roots import read_install_identity
    from agent_runtime.install_roots import store_root
    from agent_runtime.work.boards.model import WorkScope, text
    from agent_runtime.work.boards.work_store.board import workspace_ids
    from agent_runtime.work.boards.work_store.worktrees import git_shipped

    if authority_refusal(authority, method="runtime.batch." + operation, tier=TIER_CONSOLE) is not None:
        raise WorkRefused(Reason.DENIED)
    caller = authority.caller
    install = read_install_identity(store_root()).install_id
    if not install:
        raise WorkRefused(Reason.UNAVAILABLE)
    if text(params.get("install_id")) != install:
        raise WorkRefused(Reason.OWNER_CHANGED)
    if not git_shipped():
        raise WorkRefused(Reason.GIT_UNAVAILABLE, "git is switched off in this bundle")
    owner = text(params.get("owner"))
    scope = next((WorkScope(install, ws) for ws in workspace_ids() if WorkScope(install, ws).owner == owner), None)
    if scope is None:
        raise WorkRefused(Reason.OWNER_CHANGED)
    if dispatcher is None:
        raise WorkRefused(Reason.DOOR_UNBOUND, "no serve session holds a batch dispatcher")
    principal = fingerprint([owner, caller.kind, caller.device_id, caller.computer_id, params.get("client_scope")])
    body = _OPS[operation](dispatcher, scope.workspace_id, {**params, "_principal": principal})
    return {"version": BATCH_VERSION, "install_id": install, "owner": scope.owner, **body}
