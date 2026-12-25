"""``runtime.level.get`` / ``set`` / ``clear`` — the level document verbs.
"""

from __future__ import annotations

import functools
from dataclasses import replace
from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE

from agent_runtime.serve_methods import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, RpcContext, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.serve_methods import (
    ParamRefused,
    _correlation_id_param,
    _level_expect_param,
    _level_workspace_id_or_error,
)
from agent_runtime.rpc_methods.office_read import log_office_write
from agent_runtime.rpc_methods.account_fence import changes, reads

__layer__ = "lanes"

__all__ = [
    "_runtime_level_clear",
    "_runtime_level_get",
    "_runtime_level_set",
]


def _where_it_may_publish(handler):
    """Under ``@changes``, which asks for a paired device: this computer's own account changes no level of a realm it
    is known only to read, as it adds no agent there. Nobody could say, or a realm with no server: the call goes on."""

    @functools.wraps(handler)
    def asked(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
        from agent_runtime.rpc_methods.account_fence import _server_realms
        from agent_runtime.serve_methods import defer_or_inline

        realms = _server_realms("workspace_id", params)
        if not realms:
            return handler(rid, params, context)

        def answer() -> dict:
            from agent_runtime.workspace_access import account_may_only_read

            for workspace_id, realm in realms:
                # MUTATION: skip this and test_a_level_where_you_may_only_read is changed.
                if realm is not None and account_may_only_read(realm):
                    return err(rid, ERR_HANDLER_FAILED,
                               "This account may only read the realm this workspace is shared in, so its level cannot "
                               "be changed. Someone who may publish the realm can change it.",
                               {"reason": "role_insufficient", "workspace_id": workspace_id})
            return handler(rid, params, context and replace(context, spawn_reply=None))

        # The backend may be asked, so off the reader lane.
        return defer_or_inline(rid, "level.where_it_may_publish", context, answer)

    return asked


# ── runtime.level.* ──────────────────────────────────────────────────────────
#
# A workspace's LEVEL — the environment it stands in — read, written and
# cleared over the method lane. The owner's 2026-09-22 ruling ("one map per
# workspace, it should be in realms") made hermes the STORE of a level for every
# workspace, not merely the transport for a realm's default one: the launcher's
# office `SceneStore` becomes an adapter over these three verbs, so a level
# travels with the realm exactly like the office and the boards do instead of
# living in one machine's SharedPreferences where it can never be shared.
#
# Everything below writes through ``LevelStore``, the same door realm sync's
# pull applier uses, and hands back ``level_document_row`` — the same row the
# CLI's ``level show`` prints. Two builders that happened to agree today would
# be a permanent false conflict tomorrow, because the launcher compares the
# ``sha256`` it read on one lane against the one it is handed on the other.


@method("runtime.level.get", tier=TIER_CONSOLE)
@reads("workspace_id")
def _runtime_level_get(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """ONE workspace's level document, byte for byte as stored.

    Params: ``workspace_id`` (required).

    Result: ``{workspace_id, workspace_token, present, bytes, sha256, version,
    document}`` — ``document`` is the stored bytes as a string and is ``null``
    when ``present`` is false. ``sha256`` is over the STORED BYTES and is the
    token the two writes guard on; it is deliberately NOT the semantic hash
    realm sync merges on (``level_document_hash``), which cannot answer "did my
    document survive the round trip".

    Errors: ``-32602`` ``workspace_id_required``; ``4001``
    ``workspace_not_found``.

    **Tier: ``console``, and it is the row worth arguing.** The one-line rule on
    ``_METHOD_TIERS`` would say ``read`` — nothing is mutated. It says
    ``console`` for ``runtime.media.get``'s reason, reached from the same side:
    this hands back up to 1 MB of a document's RAW BYTES, and the read tier is
    open to ``unknown``, a caller the transport authenticated and could not
    place. A viewer of a level is not automatically entitled to its source. The
    cost is named rather than hidden: a ``read``-tier device cannot load the
    environment its office draws on, which is a live question for the launcher's
    adapter and is filed as a queue row rather than decided here.
    """

    from agent_runtime.realm_families import LevelStore, level_document_row

    workspace_id, refusal = _level_workspace_id_or_error(rid, params)
    if refusal is not None:
        return refusal
    assert workspace_id is not None
    raw = LevelStore().read(workspace_id)
    return ok(rid, level_document_row(workspace_id, raw, full=True))


@method("runtime.level.set", tier=TIER_CONSOLE)
@changes("workspace_id")
@_where_it_may_publish
def _runtime_level_set(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Store one workspace's level VERBATIM, optionally compare-and-set.

    Params: ``workspace_id`` (required), ``document`` (required string — the
    launcher's ``SceneSerializer`` output), ``expect_sha256`` (optional: the hex
    of the bytes the caller read, ``null`` for "there must be nothing stored",
    omitted for unconditional), ``correlation_id`` (optional gesture token).

    Result: ``{workspace_id, workspace_token, present, bytes, sha256, version,
    changed}``. ``changed: false`` means the stored bytes were already identical
    — an accepted write, not a refusal.

    Errors: ``-32602`` ``workspace_id_required`` / ``document_required`` /
    ``expect_sha256_invalid``, and ``-32602`` with
    ``data.reason = LevelDocumentError.code`` for a document this runtime will
    not store (the store door's own four words, carried through rather than
    re-derived here, so a client can say WHICH refusal it was); ``4001``
    ``workspace_not_found``; ``4090`` ``{reason: "sha256_mismatch",
    current_sha256}``; ``-32000`` ``role_insufficient`` where this account may
    only read the workspace's realm.

    **``current_sha256`` IS carried, and the office verbs' ruling not to carry a
    revision is not being contradicted.** There, handing back the number invites
    a blind retry with it — the lost update the guard refused. Here the token is
    a hash OF THE DOCUMENT the caller can already fetch, and the launcher's
    adapter needs it to tell "somebody else wrote this" from "my own earlier
    write landed and I missed the ack": it compares the returned hash against
    the one it just computed. A retry still has to re-read the document to
    produce bytes worth writing, so the number buys no shortcut past the merge.

    The bytes are stored EXACTLY as handed over. hermes validates two facts (it
    is UTF-8 JSON, the object carries a ``version``) and reformats nothing — the
    day the backend's level routes land, the transport is meant to be swappable
    without a format change, and a hermes that had normalised the bytes would
    have made itself a second author of a document it does not own.

    This does NOT publish. hermes already counts unpublished levels in realm
    status and the ordinary publish carries them; an auto-publish here would put
    a half-authored environment into a git repo, where the cost is permanent.
    """

    from agent_runtime.realm_families import LevelStore, level_document_row

    workspace_id, refusal = _level_workspace_id_or_error(rid, params)
    if refusal is not None:
        return refusal
    assert workspace_id is not None

    document = params.get("document")
    if not isinstance(document, str):
        return err(
            rid,
            ERR_INVALID_PARAMS,
            "invalid params: document must be a string",
            {"reason": "document_required", "workspace_id": workspace_id},
        )

    try:
        expect_provided, expect_sha256 = _level_expect_param(params)
    except ParamRefused as bad:
        return bad.frame(rid, workspace_id=workspace_id)

    try:
        correlation_id = _correlation_id_param(params)
    except ParamRefused as bad:
        return bad.frame(rid, workspace_id=workspace_id)

    raw = document.encode("utf-8")
    outcome = LevelStore().write(
        workspace_id, raw, expect_sha256=expect_sha256, expect_provided=expect_provided
    )
    row = level_document_row(workspace_id, raw, full=False)
    row["changed"] = bool(outcome["changed"])
    log_office_write(
        op="runtime.level.set",
        correlation_id=correlation_id,
        workspace=workspace_id,
        bytes=row["bytes"],
        sha256=row["sha256"],
        changed=row["changed"],
    )
    if correlation_id is not None:
        row["correlation_id"] = correlation_id
    return ok(rid, row)


@method("runtime.level.clear", tier=TIER_CONSOLE)
@changes("workspace_id")
@_where_it_may_publish
def _runtime_level_clear(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Remove one workspace's level, optionally compare-and-set.

    Params: ``workspace_id`` (required), ``expect_sha256`` (optional, the same
    three meanings ``runtime.level.set`` gives it), ``correlation_id``
    (optional).

    Result: ``{workspace_id, cleared}`` — ``cleared: false`` when nothing was
    stored, which is an accepted no-op and the reason a retry converges.

    Errors: as ``runtime.level.set``, minus the document ones.

    **A clear is LOCAL and is not a removal from the realm.** The pull's
    ``upstream_absent`` arm is deliberately never a delete, so a level the realm
    still publishes returns on the next pull. That is the family's ruling about
    authored work, and a caller who means "this realm should stop carrying this
    level" is publishing, not clearing.
    """

    from agent_runtime.realm_families import LevelStore

    workspace_id, refusal = _level_workspace_id_or_error(rid, params)
    if refusal is not None:
        return refusal
    assert workspace_id is not None

    try:
        expect_provided, expect_sha256 = _level_expect_param(params)
    except ParamRefused as bad:
        return bad.frame(rid, workspace_id=workspace_id)

    try:
        correlation_id = _correlation_id_param(params)
    except ParamRefused as bad:
        return bad.frame(rid, workspace_id=workspace_id)

    outcome = LevelStore().clear(
        workspace_id, expect_sha256=expect_sha256, expect_provided=expect_provided
    )
    cleared = bool(outcome["changed"])
    log_office_write(
        op="runtime.level.clear",
        correlation_id=correlation_id,
        workspace=workspace_id,
        cleared=cleared,
    )
    result: dict[str, Any] = {"workspace_id": workspace_id, "cleared": cleared}
    if correlation_id is not None:
        result["correlation_id"] = correlation_id
    return ok(rid, result)
