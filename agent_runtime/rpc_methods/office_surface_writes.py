"""``runtime.office.resolve_conflict``: one office sync conflict, settled."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.vocabulary import Refusal

from agent_runtime.serve_methods import ERR_INVALID_PARAMS, RpcContext, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.vocabulary import SyncTake
from agent_runtime.serve_methods import (
    workspace_id_required,
    unknown_workspace,
    updated_by_invalid,
    ParamRefused,
    _correlation_id_param,
    _workspace_id_param,
)
from agent_runtime.rpc_methods.office_read import log_office_write
from agent_runtime.rpc_methods.account_fence import changes

__layer__ = "lanes"

__all__ = [
    "_runtime_office_resolve_conflict",
]


@method("runtime.office.resolve_conflict", tier=TIER_CONSOLE)
@changes("workspace_id")
def _runtime_office_resolve_conflict(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """ONE realm-sync conflict, ADOPTED — the sync strip's resolve button.

    Params: ``workspace_id``, ``actor_key`` and ``review_version`` (required strings), ``take``
    (required, ``"local"`` or ``"remote"``), ``updated_by`` (optional string,
    defaulting to the argv lane's own ``operator``), and ``correlation_id``
    (optional gesture token — see ``runtime.office.upsert``).

    Result: ``{"actor_key", "take", "state", "revision"?}``. ``revision`` is
    present iff the resolution left an ACTOR behind; its absence is the
    edit-vs-remove tombstone, which is a real outcome of this verb and not an
    error (see below). ``actor_key`` is the STORE's, not the caller's, for the
    reason the upsert's ack records: ``resolve_conflict(take="remote")`` writes
    the key the peer's RECORD carries, and a sidecar's filename and its record
    are allowed to disagree ("payload is truth; the filename is routing only" —
    ``office_sync._read_remote_office``). Echoing the requested key would name a
    row the store did not write. ``take`` is echoed NORMALIZED (stripped,
    lowercased), so a client reading the ack learns which side actually won
    rather than which spelling it happened to send.

    The last office write verb to reach the wire, and the UNFINISHED MAIN PATH
    rather than a fallback deletion: ``harness office resolve-conflict`` stays
    the operator's lane and requires the same review; this method wraps the same
    ``OfficeStore.resolve_conflict`` the CLI verb calls, adding envelope work
    and nothing else.

    Rationale (3 sections) relocated verbatim to
    ``docs/agent-runtime-harness/history/serve_rpc.md`` § `runtime.office.resolve_conflict` (rule 7).
    """

    from agent_runtime.office import OfficeStore
    from agent_runtime.realm_sync import OfficeTakeSettle

    workspace_id = _workspace_id_param(params)
    if workspace_id is None:
        # The same reason string every office method spends on this, on
        # purpose: one client branch covers it whatever the verb was.
        return workspace_id_required(rid)

    raw_key = params.get("actor_key")
    actor_key = raw_key.strip() if isinstance(raw_key, str) else ""
    if not actor_key:
        return err(
            rid,
            ERR_INVALID_PARAMS,
            "invalid params: actor_key must be a non-empty string",
            {"reason": "actor_key_required"},
        )

    raw_take = params.get("take")
    # Normalized the way the store normalizes it, so the handler and the store
    # cannot disagree about which spellings are legal — and echoed from this
    # value, so the ack names the side that won.
    try:
        take = SyncTake(raw_take.strip().lower() if isinstance(raw_take, str) else "").value
    except ValueError:
        return err(
            rid,
            ERR_INVALID_PARAMS,
            'invalid params: take must be "local" or "remote"',
            {"reason": "take_invalid", "workspace_id": workspace_id},
        )

    updated_by = params.get("updated_by")
    if updated_by is not None and not isinstance(updated_by, str):
        return updated_by_invalid(rid)

    try:
        correlation_id = _correlation_id_param(params)
    except ParamRefused as refused:
        return refused.frame(rid, workspace_id=workspace_id)

    store = OfficeStore()
    if not store.surface_exists(workspace_id):
        return unknown_workspace(rid, workspace_id)

    review_version = params.get("review_version")
    if not isinstance(review_version, str) or not review_version.strip():
        return err(rid, ERR_INVALID_PARAMS, "review_version must be a non-empty string",
                   {"reason": "review_version_required", "actor_key": actor_key})

    try:
        actor = store.resolve_conflict(
            workspace_id,
            actor_key,
            take=take,
            review_version=review_version,
            updated_by=updated_by or "operator",
            correlation_id=correlation_id,
            settle=OfficeTakeSettle,
        )
    except Refusal:
        raise
    except ValueError as exc:
        return err(rid, ERR_INVALID_PARAMS, str(exc), {"reason": "actor_invalid"})

    if actor is None:
        # The edit-vs-remove tombstone: the peer removed what this side edited,
        # so the resolution ARCHIVED the local row and there is no revision to
        # present. Reported as a success with no ``revision`` key rather than as
        # a refusal, because the operator's conflict really is resolved — and
        # the missing key is what tells the client not to keep guarding a row
        # that no longer exists.
        log_office_write(
            op="runtime.office.resolve_conflict",
            correlation_id=correlation_id,
            workspace=workspace_id,
            actor_key=actor_key,
            take=take,
            state="archived",
        )
        tombstone: dict[str, Any] = {
            "actor_key": actor_key,
            "take": take,
            "state": "archived",
        }
        if correlation_id is not None:
            tombstone["correlation_id"] = correlation_id
        return ok(rid, tombstone)
    log_office_write(
        op="runtime.office.resolve_conflict",
        correlation_id=correlation_id,
        workspace=workspace_id,
        actor_key=actor.actor_key,
        take=take,
        state=actor.state,
        revision=actor.revision,
    )
    result: dict[str, Any] = {
        "actor_key": actor.actor_key,
        "take": take,
        "state": actor.state,
        "revision": actor.revision,
    }
    if correlation_id is not None:
        result["correlation_id"] = correlation_id
    return ok(rid, result)
