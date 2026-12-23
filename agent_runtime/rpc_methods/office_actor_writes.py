"""``runtime.office.upsert`` / ``remove`` — the two actor-row writes (the
prediction/reconciliation leg described in ``protocol``'s docstring).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.vocabulary import Refusal

from agent_runtime.serve_methods import ERR_INVALID_PARAMS, RpcContext, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.serve_methods import (
    workspace_id_required,
    unknown_workspace,
    expect_revision_invalid,
    updated_by_invalid,
    ParamRefused,
    _correlation_id_param,
    _workspace_id_param,
)
from agent_runtime.rpc_methods.office_read import log_office_write
from agent_runtime.rpc_methods.account_fence import changes

__layer__ = "lanes"

__all__ = [
    "_runtime_office_remove",
    "_runtime_office_upsert",
]


@method("runtime.office.upsert", tier=TIER_CONSOLE)
@changes("workspace_id")
def _runtime_office_upsert(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """ONE actor placement, written — and acked LIGHT so a drag can predict.

    Params: ``workspace_id`` (required), ``actor`` (required object — the same
    identity-triple-plus-items payload ``harness office actor-upsert`` takes on
    ``--actor-json``, deliberately not a second schema), ``expect_revision``
    (optional int) and ``updated_by`` (optional string, defaults to the argv
    lane's own ``operator``). ``actor.actor_kind`` (optional, additive,
    ``RT-GENERIC-DESK-WRITE-PAYS``): ``"persona"`` (default) or ``"furniture"`` —
    a furniture actor (a generic desk) may carry desk
    items only (4090 ``actor_kind_mismatch``; an unknown word is -32602
    ``actor_kind_invalid``).

    Result: ``{"actor_key", "revision"}``, plus ``correlation_id`` echoed back
    when the caller sent one. See the module docstring for why the ack is those
    two facts and not the actor.

    ``correlation_id`` (optional string, EG-2.3) is the CALLER's gesture token:
    a generated ``[A-Za-z0-9_.:-]`` id of at most 64 characters, minted once per
    operator gesture and threaded into every event this write appends, so the
    launcher receipt and the serve-child ``office_write`` line join on one grep
    instead of on timestamps. Absent is normal and keeps every payload
    byte-identical; present-but-illegal is REFUSED
    (``data.reason: correlation_id_invalid``) rather than sanitized. It is NOT
    the idempotency key (a replay reuses that by design) and NOT ``issued_at``
    (an ordering basis); a retry of the same gesture carries the SAME token,
    which is the truth and is what makes a retry visible as two receipts under
    one id.

    Rationale (4 sections) relocated verbatim to
    ``docs/agent-runtime-harness/history/serve_rpc.md`` § `runtime.office.upsert` (rule 7).
    """

    from agent_runtime.office import OfficeStore

    workspace_id = _workspace_id_param(params)
    if workspace_id is None:
        # The read leg's reason, on purpose: one client branch for "no workspace" on either lane.
        return workspace_id_required(rid)

    actor_payload = params.get("actor")
    if not isinstance(actor_payload, dict):
        return err(
            rid,
            ERR_INVALID_PARAMS,
            "invalid params: actor must be an object",
            {"reason": "actor_required"},
        )

    expect_revision = params.get("expect_revision")
    # ``bool`` is an ``int`` in Python and ``True`` would silently mean revision
    # 1 — a wrong guard is worse than no guard, so the type check is explicit.
    if expect_revision is not None and (
        isinstance(expect_revision, bool) or not isinstance(expect_revision, int)
    ):
        return expect_revision_invalid(rid)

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

    try:
        outcome = store.upsert_actor_outcome(
            workspace_id,
            actor_payload,
            updated_by=updated_by or "operator",
            expect_revision=expect_revision,
            correlation_id=correlation_id,
        )
    except Refusal:
        raise
    except ValueError as exc:
        return err(rid, ERR_INVALID_PARAMS, str(exc), {"reason": "actor_invalid"})

    # A content-equal placement wrote nothing (``office_store/noop.py``): the
    # ack is the LIVE row's revision, and ``noop=1`` says so in the log line.
    actor = outcome.row
    log_office_write(
        op="runtime.office.upsert",
        correlation_id=correlation_id,
        workspace=workspace_id,
        actor_key=actor.actor_key,
        revision=actor.revision,
        noop=0 if outcome.written else 1,
    )
    # Light, and both fields are things the caller could not have computed.
    # ``correlation_id`` rides only when the caller sent one — the ECHO is what
    # lets the launcher's reply receipt name the token without trusting its own
    # memory of what it sent, and its absence keeps every pre-EG-2.3 reply
    # byte-identical.
    result: dict[str, Any] = {"actor_key": actor.actor_key, "revision": actor.revision}
    if correlation_id is not None:
        result["correlation_id"] = correlation_id
    return ok(rid, result)


@method("runtime.office.remove", tier=TIER_CONSOLE)
@changes("workspace_id")
def _runtime_office_remove(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """ONE actor placement, ARCHIVED — the delete gesture's write leg.

    Params: ``workspace_id`` (required), ``actor_key`` (required string),
    ``expect_revision`` (optional int), ``updated_by`` and ``reason`` (optional
    strings, both defaulting to the argv lane's own ``operator``), and
    ``correlation_id`` (optional gesture token — see ``runtime.office.upsert``).

    Result: ``{"actor_key", "revision", "state"}`` — the store's POST-archive
    revision, not the one the caller was holding. ``_archive_actor_locked``
    bumps the number on its way out and an archived key carries it forward
    through a restore, so the +1 is the token a later guarded write on this key
    must present. Returning the pre-archive number would hand the client a
    guard token that is already one behind.

    ``state`` is on the ack even though it is a constant. The alternative reads
    ``{actor_key, revision}`` exactly like the upsert's ack and means the
    opposite thing, and a client decoder that crossed the two would settle a
    deletion with a placement's ack. One word makes the two frames
    self-describing.

    Rationale (3 sections) relocated verbatim to
    ``docs/agent-runtime-harness/history/serve_rpc.md`` § `runtime.office.remove` (rule 7).
    """

    from agent_runtime.office import OfficeStore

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

    expect_revision = params.get("expect_revision")
    # ``bool`` is an ``int`` in Python and ``True`` would silently mean revision
    # 1 — a wrong guard is worse than no guard, so the type check is explicit.
    if expect_revision is not None and (
        isinstance(expect_revision, bool) or not isinstance(expect_revision, int)
    ):
        return expect_revision_invalid(rid)

    updated_by = params.get("updated_by")
    if updated_by is not None and not isinstance(updated_by, str):
        return updated_by_invalid(rid)

    reason = params.get("reason")
    if reason is not None and not isinstance(reason, str):
        return err(
            rid,
            ERR_INVALID_PARAMS,
            "invalid params: reason must be a string or omitted",
            {"reason": "reason_invalid"},
        )

    try:
        correlation_id = _correlation_id_param(params)
    except ParamRefused as refused:
        return refused.frame(rid, workspace_id=workspace_id)

    store = OfficeStore()
    if not store.surface_exists(workspace_id):
        return unknown_workspace(rid, workspace_id)

    try:
        actor = store.remove_actor(
            workspace_id,
            actor_key,
            reason=reason or "operator",
            updated_by=updated_by or "operator",
            expect_revision=expect_revision,
            correlation_id=correlation_id,
        )
    except Refusal:
        raise
    except ValueError as exc:
        return err(rid, ERR_INVALID_PARAMS, str(exc), {"reason": "actor_invalid"})

    log_office_write(
        op="runtime.office.remove",
        correlation_id=correlation_id,
        workspace=workspace_id,
        actor_key=actor.actor_key,
        revision=actor.revision,
        state=actor.state,
    )
    result: dict[str, Any] = {
        "actor_key": actor.actor_key,
        "revision": actor.revision,
        "state": actor.state,
    }
    if correlation_id is not None:
        result["correlation_id"] = correlation_id
    return ok(rid, result)
