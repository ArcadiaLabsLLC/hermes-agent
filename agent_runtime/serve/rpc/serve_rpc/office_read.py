"""``runtime.office.get`` / ``subscribe`` / ``unsubscribe`` — the office READ
verbs, the projection they share, and ``log_office_write`` (the one log line
every office write emits).
"""

from __future__ import annotations

from typing import Any

from agent_runtime.store import office_lock
from agent_runtime.vocabulary import TIER_READ

from agent_runtime.serve.rpc.serve_rpc.protocol import (
    ERR_INVALID_REQUEST,
    RpcContext,
    defer_read,
    err,
    logger,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import method
from agent_runtime.serve.rpc.serve_rpc.params import workspace_id_required, unknown_workspace, _workspace_id_param

__layer__ = "lanes"

__all__ = [
    "_office_projection",
    "_runtime_office_get",
    "_runtime_office_subscribe",
    "_runtime_office_unsubscribe",
    "log_office_write",
]


def log_office_write(
    *, op: str, correlation_id: str | None, **fields: Any
) -> None:
    """ONE line per office WRITE, in the serve child's own log (EG-2.3 / CI-2).

    The hermes half of the two-log join. Before this line existed the serve
    child's log named no office write at all — plan §8 item 5 measured 12 MB with
    zero ``office`` lines — so "which RPC produced this launcher update" could
    only be answered by anchoring on the launcher's flush receipt, and that
    anchoring is exactly what produced the confidently wrong "deletes take 3.8 s"
    diagnosis (Plan D's opening).

    Shaped like ``stream.log_stream_attach`` on purpose — ``key=value`` after a
    leading event word, ``-`` for an absent value — because an operator greps the
    two together and a second format would make the join a parse instead of a
    grep. ``corr=-`` rather than an omitted key: a write with no gesture behind
    it is a FACT worth reading, and an omitted key is indistinguishable from an
    old build.

    ``noop`` (the two content writes, ``runtime.office.upsert`` and
    ``runtime.office.surface.update``): ``1`` when the write was content-equal
    and wrote nothing (``office_store/noop.py``; ``revision`` is then the LIVE
    row's), ``0`` when a file was written. Always known, so never ``-`` — it is
    the field the launcher's page-open observation window greps
    (``docs/agent-runtime-harness/planned/office-page-open-write-storm.md`` §8).

    Never raises: an instrument must not be the reason a write fails.
    """

    try:
        extras = " ".join(
            f"{key}={'-' if value is None else value}" for key, value in fields.items()
        )
        logger.info(
            "office_write op=%s corr=%s%s",
            op,
            correlation_id or "-",
            f" {extras}" if extras else "",
        )
    except Exception:  # pragma: no cover - observability must never fail a lane
        pass


@method("runtime.office.get", tier=TIER_READ)
def _runtime_office_get(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """ONE workspace's office projection — canvas-shaped, and bounded.

    Carries per item: ``actor_key``, ``actor_kind``, ``item_id``, ``kind``, ``persona_id`` (the character-class
    POINTER), ``persona_instance_id`` (the owning actor's IDENTITY binding, or
    ``null`` when the actor is class-keyed), ``revision`` (the owning actor's,
    and the token ``runtime.office.upsert`` guards on), ``folder``, ``position``,
    ``scale``, ``display_name``, ``pet_slug``; plus surface-level ``folders``,
    ``revision``, ``updated_at``. The unresolved realm-sync holds are
    ``conflict_actor_keys``, the diagnostic-only ``conflict_guessed_keys``
    subset, ``conflict_kinds`` (the team's changed or removed disposition)
    and ``conflict_review_versions`` keyed by actionable actor key.
    The wire keys are pinned in ``tests/agent_runtime/test_serve_rpc_office.py``.

    ``persona_instance_id`` is the actor's, not the item's — an actor file is
    the binding unit (all of one agent's placements plus its coupled desk live
    in it), so every item flattened out of one actor carries the same value.
    It is NOT derivable client-side: an ``item_id`` such as
    ``personainst_qa_agent_9c8a382f`` is instance-SHAPED but is an item id, and
    reading it as a binding would invent an instance for a class-keyed actor.
    When this field was added every live actor was class-keyed, so it was
    ``null`` across the board and existed precisely so that stopped being
    invisible. The re-key migration has since landed: all eight live actors
    across both workspaces are instance-keyed and carry a populated value. The
    field is now the normal case, not the empty warning it was written as.

    Deliberately NOT carried, though the store holds them: the surface's
    ``archived_actor_keys`` (an append-only ledger capped at 5000 — the one
    genuinely unbounded field in this domain), and the actors' ``updated_by`` /
    ``created_at`` / ``state`` / ``backing_profile``. None of it is renderable
    and the first three are provenance for a different surface. Archived actors
    are excluded outright: ``scan_actors`` without ``include_archived`` is the
    placement set the canvas draws.

    Items are flattened out of their actor files in ``(actor_key, file order)``
    — ``scan_actors`` sorts by ``actor_key`` — so the same store state produces
    the same bytes on every call, which is what makes a caching client able to
    compare them.
    """

    workspace_id = _workspace_id_param(params)
    if workspace_id is None:
        return workspace_id_required(rid)
    return defer_read(rid, "runtime.office.get", context, lambda: _office_answer(rid, params, context, workspace_id))


def _office_refused(rid: Any, params: dict, context: RpcContext | None, workspace_id: str) -> dict | None:
    """The reader may not read the workspace: answered as an unknown one (``membership_unavailable`` when unknown)."""

    from agent_runtime.serve.rpc.serve_rpc.account_fence import access_check, refusal

    # MUTATION: answer None here and test_read_accounts' stranger reads another account's office.
    return refusal(rid, access_check(params, context).workspace(workspace_id), "workspace_id", workspace_id,
                   missing=lambda: unknown_workspace(rid, workspace_id))


def _office_answer(rid: Any, params: dict, context: RpcContext | None, workspace_id: str) -> dict:
    if (refused := _office_refused(rid, params, context, workspace_id)) is not None:
        return refused
    with office_lock(workspace_id):
        projection = _office_projection(workspace_id)
    if projection is None:
        # NOT an empty projection. `office show` answers an unauthored office
        # with an honest empty because a CLI reader is a human who can see the
        # zero; a program told `folders: [], items: []` cannot tell "this
        # workspace has no office yet" from "you asked for a workspace that
        # does not exist", and would render a blank canvas for a typo.
        return unknown_workspace(rid, workspace_id)
    return ok(rid, projection)


def _office_projection(workspace_id: str) -> dict | None:
    """The canvas projection for one workspace, or None when it does not exist.

    Extracted so ``runtime.office.subscribe``'s BASELINE is not a second
    derivation of the same thing. The caller holds the workspace's office lock.
    A subscribe whose baseline could disagree
    with a ``get`` would put the client back in the state this whole lane
    exists to end — two readers of one truth, differing silently.
    """

    from agent_runtime.office import office_item_wire_row
    from agent_runtime.office import OfficeStore
    from agent_runtime.vocabulary import to_jsonable
    from agent_runtime.office import MAX_OFFICE_ACTORS_PROJECTED

    store = OfficeStore()
    if not store.surface_exists(workspace_id):
        return None

    surface = store.get_surface(workspace_id)
    # The cut below is measured against the scan's OWN length, and
    # ``scan.unreadable`` rides the projection beside it: a list that had already
    # dropped its unreadable files made that subtraction answer 0 — a projection
    # shortened by the platform, describing itself as complete.
    scan = store.scan_actors(workspace_id)
    conflicts = store.scan_conflicts(workspace_id)
    actors = scan.actors
    projected = actors[:MAX_OFFICE_ACTORS_PROJECTED]

    # The item shape lives in ``office_models`` and NOT here (plan S2). It is the
    # shape ``runtime.agent.create``'s ack now returns inside ``result.actor``,
    # and ``agent_create`` cannot import this module — that dependency is
    # inverted on purpose. Two copies of these keys is the
    # silent-disagreement shape ``_office_projection`` itself was extracted to
    # end, one level down.
    items = [
        office_item_wire_row(actor, item)
        for actor in projected
        for item in actor.items
    ]

    return {
        "workspace_id": surface.workspace_id,
        "folders": list(surface.folders),
        "revision": surface.revision,
        "updated_at": to_jsonable(surface.updated_at),
        "items": items,
        "conflict_actor_keys": conflicts.keys,
        "conflict_review_versions": conflicts.review_versions,
        "conflict_guessed_keys": conflicts.guessed_keys,
        "conflict_kinds": {key: str(kind) for key, kind in conflicts.kinds.items()},
        # Accounted, never silent. Zero on every real workspace today; a cut
        # that read as a smaller office would be indistinguishable from actors
        # having been removed.
        "actors_truncated": max(0, len(actors) - len(projected)),
        # The OTHER way this projection can be short, and the one it used to
        # hide completely: files that exist and would not decode. Its sibling
        # above counts a cut WE chose; this one counts rows the platform took.
        # Additive — an old launcher ignores the key — and it rides the shared
        # ``_office_projection``, so the subscribe baseline and ``get`` cannot
        # disagree about how complete the office they just handed over was.
        "actors_unreadable": scan.unreadable,
    }


@method("runtime.office.subscribe", tier=TIER_READ)
def _runtime_office_subscribe(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """The baseline AND the watch, in one call.

    Params: ``workspace_id`` (required), ``fold_entities`` (optional; accepted
    and ignored — it no longer changes what is pushed).

    Result: the SAME body ``runtime.office.get`` returns, plus ``watermark``
    ``{"event_offset": N}`` (the event-log offset the baseline was read at,
    ``null`` when the log's tail could not be read), ``fold_entities`` (the
    caller's declaration, sorted; ``[]`` when absent) and ``replaced`` (this
    connection already watched this workspace).

    While watched, every office write in the workspace pushes one
    ``runtime.office.patch`` ``{workspace_id}``
    (``serve_workspace_subscriptions.publish_office_change``, the office's
    change listener), and the client re-reads ``runtime.office.get``. The
    watch is registered BEFORE the baseline is read, so a write landing
    between the two is pushed rather than lost.
    """

    from agent_runtime.office import add_office_change_listener
    from agent_runtime.parity import events_watermark
    from agent_runtime.serve.socket.serve_workspace_subscriptions import (
        OFFICE_SUBSCRIPTIONS,
        publish_office_change,
    )

    # The serve hears the office move by registering its push on the office's listener list (once; idempotent).
    add_office_change_listener(publish_office_change)

    workspace_id = _workspace_id_param(params)
    if workspace_id is None:
        return workspace_id_required(rid)
    fold_entities = _declared_fold_entities(params.get("fold_entities"))
    context = context or RpcContext()
    if context.emit is None:
        return err(
            rid,
            ERR_INVALID_REQUEST,
            "this transport cannot carry pushes; use runtime.office.get",
            {"reason": "push_channel_unavailable", "transport": context.transport},
        )

    return defer_read(rid, "runtime.office.subscribe", context,
                      lambda: _office_watch(rid, params, context, workspace_id, fold_entities))


def _office_watch(rid: Any, params: dict, context: RpcContext, workspace_id: str, fold_entities: list[str]) -> dict:
    from agent_runtime.parity import events_watermark
    from agent_runtime.serve.socket.serve_workspace_subscriptions import OFFICE_SUBSCRIPTIONS

    if (refused := _office_refused(rid, params, context, workspace_id)) is not None:
        return refused
    key = context.connection_key
    replaced = OFFICE_SUBSCRIPTIONS.watches(key, workspace_id)
    if not OFFICE_SUBSCRIPTIONS.register(key, context.emit, workspace_id):
        return err(
            rid,
            ERR_INVALID_REQUEST,
            "this runtime has no push lane",
            {
                "reason": NO_PUSH_LANE,
                "workspace_id": workspace_id,
                "prior_subscription_released": False,
            },
        )
    with office_lock(workspace_id):
        projection = _office_projection(workspace_id)
        watermark = events_watermark()
    if projection is None:
        if not replaced:
            OFFICE_SUBSCRIPTIONS.unwatch(key, workspace_id)
        return unknown_workspace(rid, workspace_id)
    return ok(
        rid,
        {
            **projection,
            "watermark": {"event_offset": _event_offset_of(watermark)},
            "fold_entities": fold_entities,
            "replaced": replaced,
        },
    )


#: The subscribe refusal reason when the connection cannot be watched (no connection to push to).
NO_PUSH_LANE = "push_lane_unavailable"


def _declared_fold_entities(declared: Any) -> list[str]:
    """The caller's ``fold_entities``, sorted, for the receipt: the strings of a list, ``[]`` for anything else.
    Never refused — the declaration no longer changes anything."""

    if not isinstance(declared, (list, tuple)):
        return []
    return sorted({value.strip() for value in declared if isinstance(value, str) and value.strip()})


def _event_offset_of(watermark: Any) -> int | None:
    """The offset ``parity.events_watermark()`` states, or ``None`` when it states none (never a fabricated 0)."""

    if not isinstance(watermark, dict):
        return None
    raw = watermark.get("event_offset")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


@method("runtime.office.unsubscribe", tier=TIER_READ)
def _runtime_office_unsubscribe(
    rid: Any, params: dict, context: RpcContext | None = None
) -> dict:
    """Stop watching ONE workspace, keeping the connection.

    Params: ``workspace_id`` (required).
    Result: ``{"workspace_id": ..., "released": bool}`` — whether this
    connection was watching it. Releasing what is not held is an answer
    (``released: false``), never an error: a recovering client asks to find
    out. No lock and no existence check, so a deleted workspace can still be
    released.
    """

    from agent_runtime.serve.socket.serve_workspace_subscriptions import OFFICE_SUBSCRIPTIONS

    workspace_id = _workspace_id_param(params)
    if workspace_id is None:
        return workspace_id_required(rid)
    context = context or RpcContext()
    released = OFFICE_SUBSCRIPTIONS.unwatch(context.connection_key, workspace_id)
    return ok(rid, {"workspace_id": workspace_id, "released": bool(released)})
