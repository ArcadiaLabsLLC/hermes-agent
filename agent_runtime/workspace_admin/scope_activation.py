"""Parking the two scope pointers — ONE implementation, two doors.

`harness workspace use` / `harness realm use` (argv) and
``runtime.workspace.use`` / ``runtime.realm.use`` (the method lane, plan WS4)
are the SAME operation reached two ways. Before this module the argv verbs owned
the whole decision inline in ``hermes_cli/harness.py`` — the ``set_active``
call, the superseded/duplicate arms, the realm switch's workspace reconcile and
the row each answer renders — and a second door would have had to re-say all of
it. Two implementations that agree today is exactly the shape this repo keeps
retiring (the S48 row consolidation is the same lesson one layer up), so the
decision moved HERE and both doors call it.

**Why the ROW projections moved too.** ``_workspace_row`` / ``_realm_row`` were
CLI-private, and the temptation was to leave them there and let the method lane
render something smaller. It should not: "the same accept semantics" is a claim
about the ANSWER as much as the decision, and a method whose result had its own
shape would be a second contract nobody decided on. They are re-keys of
``agent_runtime.snapshot``'s own summary builders (S48, ledger item 4), so
agent_runtime is where they always belonged; ``hermes_cli.harness`` imports
them back under their old private names and every existing CLI call site is
unchanged.

**What is NOT here.** Authorization. The method lane's tier is declared at the
registration (``serve_rpc.method(..., tier=TIER_CONSOLE)``) and evaluated at the
chokepoint (``serve_methods.authorization.authorize_call``) before dispatch, which is
where Ruling A put it. A service-level second check is deliberately absent:
the serve's authority (option A) is asked again by the verbs that mutate a LEVEL, and a
scope pointer is not one — it is a two-scalar preference this install's own
operator sets, and the argv door reaches these functions with no caller object
at all.

**The invariant: the two pointers never durably straddle realms.**
(Operator ruling, 2026-09-01 — "newest explicit gesture wins".) There are two
EXPLICIT gestures, :func:`activate_workspace` and :func:`activate_realm`, and
they are ordered against each other by the ``issued_at`` basis the launcher
stamps once at the gesture. After ANY interleaving of the two, both pointers
land in the scope of the gesture with the strictly newer basis, and the loser
answers ``applied: false, reason: "superseded"``.

What a gesture implies for the other pointer (a realm's workspace, a workspace's
realm) is decided WITH it, under the same basis: ``store.activate_together``
writes both pointers or neither, and tells the two events once both are
written. A gesture that loses either pointer therefore moves nothing.
"""

from __future__ import annotations

import logging

from agent_runtime.store import RealmStore, WorkspaceStore, activate_together
from agent_runtime.vocabulary import NotFound

_log = logging.getLogger(__name__)

__layer__ = "lanes"

__all__ = [
    "REALM_USE_METHOD",
    "WORKSPACE_USE_METHOD",
    "activate_realm",
    "activate_workspace",
    "activation_outcome_row",
    "realm_row",
    "reconcile_active_workspace_to_realm",
    "workspace_row",
]

#: The method names, spelled once. The launcher gates its lowering on membership
#: of these exact strings in the ``rpc.methods`` manifest set (the D12 pattern),
#: so a rename here is a wire change and reads as one in a diff.
WORKSPACE_USE_METHOD = "runtime.workspace.use"
REALM_USE_METHOD = "runtime.realm.use"


# ── the row projections (moved from hermes_cli/harness.py, verbatim) ──────────


def workspace_row(workspace, *, full: bool = False) -> dict:
    """`workspace list|show|…` row — a RE-KEY of the snapshot's own workspace
    builder, never a second projection (S48, ledger item 4).

    The hand-rolled twin this replaces is what shipped the ``tasks`` NameError
    (`a21ab1a2a`): a field the snapshot row had already dropped survived here
    because nothing tied the two together. Every value below now comes from
    ``workspace_summary``; the CLI owns only the key SUBSET (skinny vs
    ``--full``).

    Deliberate deviations, each with a reason:

    * ``created_at`` is CLI-only — the wire never carried it, and an operator
      reading ``workspace show`` does. It is a plain timestamp off the model,
      not a re-derivation of anything the builder computes.
    * timestamps stay as ``datetime`` rather than the builder's value, because
      the Stage-42 printer (``emit_json`` -> ``to_jsonable``) is the
      serialization authority for this lane; pre-serializing here would change
      the ``--output table`` rendering for no reason. ``workspace_summary``
      passes ``updated_at`` through unconverted anyway, so this is a no-op for
      workspaces and kept only for symmetry with the office rows.

    The builder import is FUNCTION-LOCAL on purpose (all six rows do this): a
    module-level ``from … import workspace_summary`` binds whichever
    definition existed at CLI import time, which is itself a second reference
    to the authority. Resolving through the module on every call means there is
    exactly one live definition and it is ``workspace_rows``'s.
    """

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.workspace_admin.workspace_rows import workspace_summary

    summary = workspace_summary(workspace, persona_instances=PersonaInstanceStore().list_all())
    row = {
        key: summary[key]
        for key in (
            "id",
            "name",
            "realm_id",
            "agents",
            "agent_ids",
            "live_scoped_agent_count",
            "live_scoped_agent_ids",
            "roster_agent_count",
            "roster_agent_ids",
            "isolation",
        )
    }
    row["updated_at"] = workspace.updated_at
    if full:
        row.update({key: summary[key] for key in ("kind", "slug", "default_blueprint_id", "max_concurrent_lanes", "archived")})
        row["created_at"] = workspace.created_at
    return row


def realm_row(realm, *, full: bool = False) -> dict:
    """`realm list|show|…` row — a RE-KEY of the snapshot's own realm builder
    (S48, ledger item 4).

    The hand-rolled twin this replaces is where ``"sync": "in_sync"`` was
    hardcoded (`a21ab1a2a`) — the exact fake ``realm_summary`` forbids. The
    honest sidecar read now happens in ONE place, so the CLI cannot drift from
    the wire again. CLI-only additions (never on the wire, both plain model
    scalars): ``sync_manifest_ref`` and ``created_at``.
    """

    from agent_runtime.workspace_admin.workspace_rows import realm_summary

    summary = realm_summary(realm, workspaces=WorkspaceStore().list_all(include_archived=True))
    row = {
        key: summary[key]
        for key in ("id", "name", "server_id", "default_workspace_id", "default_workspace_version", "workspaces", "sync")
    }
    row["updated_at"] = realm.updated_at
    if full:
        row.update({
            key: summary[key]
            for key in ("kind", "slug", "workspace_ids", "default_workspace_name", "archived", "shared_from", "rekeyed_from")
        })
        row["sync_manifest_ref"] = realm.sync_manifest_ref
        row["created_at"] = realm.created_at
    return row


# ── the decision (moved from hermes_cli/harness.py, verbatim) ────────────────


def activation_outcome_row(store, row_builder, outcome: dict, key: str) -> dict:
    """Envelope row for a set_active call the store declined. The row shows
    the pointer's CURRENT owner (what stays active); `applied`/`reason` tell
    the client why its request did not take. `superseded` = a strictly newer
    intent owns the pointer (client should drop its optimistic state);
    `duplicate` = this exact intent already applied (client treats as
    success). Exit code stays 0 — both are valid protocol outcomes, not
    errors."""
    current_id = outcome.get(key)
    try:
        row = row_builder(store.get(current_id)) if current_id else {"id": None, "name": None}
    except Exception:
        row = {"id": current_id, "name": None}
    row["applied"] = False
    row["reason"] = outcome.get("reason")
    row["superseded"] = outcome.get("reason") == "superseded"
    row[f"requested_{key}"] = outcome.get(f"requested_{key}")
    return row


def _workspace_under(realm, store: WorkspaceStore) -> tuple[bool, str | None]:
    """``(kept, workspace id)`` for the active workspace once *realm* is the active one: the present one when it
    belongs there; else the realm's declared default, then its configured order, then listing order, unarchived
    only; ``None`` when the realm has none."""

    active_id = store.active_id()
    if active_id:
        try:
            if store.get(active_id).realm_id == realm.id:
                return True, active_id
        except Exception:  # an unreadable active workspace is replaced
            pass
    order = {wid: index for index, wid in enumerate(realm.workspace_ids or [])}
    candidates = [item for item in store.list_all() if item.realm_id == realm.id]
    first = min(candidates, default=None, key=lambda item: (
        item.id != realm.default_workspace_id, order.get(item.id, len(order)), item.id))
    return False, first.id if first else None


def reconcile_active_workspace_to_realm(realm) -> None:
    """Move the active workspace into *realm* unless it is there already: a delete or a move took the active one
    away. (A realm switch decides both pointers at once, in :func:`activate_realm`.)"""

    store = WorkspaceStore()
    kept, workspace_id = _workspace_under(realm, store)
    if not kept:
        store.set_active(workspace_id)


def activate_workspace(workspace_id: str, *, issued_at: str | None = None) -> dict:
    """Park the workspace pointer, and the realm pointer with it when the workspace is in another realm; answer
    the row BOTH doors render. Declined (``superseded`` / ``duplicate``) is an answer, not an error, and moves
    neither pointer; so does a workspace that does not read, which raises ``NotFound``.

    A workspace whose realm has no record here (a re-key stopped between its steps, a store that lost the file)
    still opens, with no realm selected: its agents and work stay reachable, the row names the realm in
    ``missing_realm_id``, and moving the workspace into another realm gives it one again."""

    store, realms = WorkspaceStore(), RealmStore()
    workspace = store.get(workspace_id) if workspace_id else None
    targets, missing = [(store, workspace_id)], None
    if workspace is not None and (realm_id := workspace.realm_id):
        try:
            realms.get(realm_id)
        except NotFound:
            missing, realm_id = realm_id, None
            _log.warning("workspace %s opened without its realm %s, which has no record here", workspace_id, missing)
        if realms.active_id() != realm_id:
            targets.append((realms, realm_id))
    outcome = activate_together(targets, issued_at=issued_at)
    if not outcome["applied"]:
        return activation_outcome_row(store, workspace_row, outcome, "workspace_id")
    if workspace is None:  # ``--clear``: no workspace to render, no realm to follow
        return {"id": None, "name": None, "applied": True}
    return {**workspace_row(workspace), "applied": True, **({"missing_realm_id": missing} if missing else {})}


def activate_realm(realm_id: str, *, issued_at: str | None = None) -> dict:
    """Park the realm pointer, and the workspace pointer with it when the active workspace is in another realm
    (:func:`_workspace_under`); answer the row. A newer workspace selection wins the whole scope: this switch then
    answers ``superseded`` and moves nothing."""

    store, workspaces = RealmStore(), WorkspaceStore()
    realm = store.get(realm_id)
    kept, workspace_id = _workspace_under(realm, workspaces)
    outcome = activate_together([(store, realm_id)] + ([] if kept else [(workspaces, workspace_id)]), issued_at=issued_at)
    if not outcome["applied"]:
        return activation_outcome_row(store, realm_row, outcome, "realm_id")
    return {**realm_row(realm), "applied": True}
